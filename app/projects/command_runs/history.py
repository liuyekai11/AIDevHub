"""The last N finished runs, persisted across sessions.

Task F4-B2-B. The service keeps its history in memory and loses it when
the window closes; this tiny store writes each finished record to a JSON
document so the next session can show what ran. It is deliberately
*outside* the service — the service takes a ``history=`` sink and only
calls ``append`` — so the store never decides a state, never touches a
plan, and can be replaced with an in-memory sink in tests.

What is stored and what is not:

* a record's plan id, spec hash, program, argv, cwd, origin, the two
  timestamps and the whole outcome (:class:`~.models.RunRecord` already
  holds only a tail of each stream). The environment is never stored, so
  no secret-shaped pair can leak through here;
* the file is the *only* copy of the history — a corrupt or unreadable
  file is reported (``last_error``) and skipped, never raised: a bad
  history must not stop the window from opening;
* every save writes a sibling temporary file and renames it into place
  (``Path.replace``, an atomic same-directory rename), so a crash leaves
  either the previous document or the new one, never half. This is a
  *data file* rename, not a project file replacement — the F4-A rule
  (only ``app/projects/file_write.py`` replaces project files, and only
  on POSIX) is untouched: no repository file is ever written here;
* a write failure is printable (``last_error``) and swallowed at the
  service boundary: history is evidence, not a gate, and it must never
  turn a finished run into a failed one.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .models import MAX_RECORDS_KEPT, RunOutcome, RunRecord, ORIGINS

logger = logging.getLogger(__name__)

#: How many records the on-disk history keeps (newest kept).
HISTORY_LIMIT = 200

#: The file format marker; bumped only if the shape changes.
HISTORY_VERSION = 1


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _parse_time(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def record_to_dict(record: RunRecord) -> Dict[str, Any]:
    """One record exactly as :class:`RunRecord.to_dict` renders it."""
    return record.to_dict()


def record_from_dict(row: Dict[str, Any]) -> RunRecord:
    """The inverse; raises ``ValueError`` on a shape it cannot accept."""
    if not isinstance(row, dict) or not isinstance(row.get("outcome"), dict):
        raise ValueError("not a run record")
    outcome_row = row["outcome"]
    outcome = RunOutcome(
        status=str(outcome_row.get("status", "")),
        exit_code=outcome_row.get("exit_code"),
        stdout_tail=str(outcome_row.get("stdout_tail", "") or ""),
        stderr_tail=str(outcome_row.get("stderr_tail", "") or ""),
        stdout_truncated=bool(outcome_row.get("stdout_truncated")),
        stderr_truncated=bool(outcome_row.get("stderr_truncated")),
        elapsed_ms=int(outcome_row.get("elapsed_ms") or 0),
        code=str(outcome_row.get("code", "") or ""),
        message=str(outcome_row.get("message", "") or ""))
    origin = row.get("origin")
    if origin not in ORIGINS:
        raise ValueError("unknown origin")
    return RunRecord(
        plan_id=str(row.get("plan_id", "")),
        spec_hash=str(row.get("spec_hash", "")),
        program=str(row.get("program", "")),
        argv=tuple(str(item) for item in row.get("argv") or ()),
        cwd=str(row.get("cwd", "")),
        origin=origin,
        started_at=_parse_time(row.get("started_at")),
        finished_at=_parse_time(row.get("finished_at")),
        outcome=outcome)


class RunHistoryStore:
    """A bounded JSON document of finished runs, written atomically."""

    def __init__(self, path: str, *,
                 limit: int = HISTORY_LIMIT) -> None:
        self._path = str(path)
        self._limit = max(1, int(limit))
        self._lock = threading.Lock()
        #: The last read/write problem, for the settings page to show.
        self.last_error = ""
        #: Records skipped as unreadable by the last :meth:`load`.
        self.skipped = 0

    @property
    def path(self) -> str:
        return self._path

    # -- writing -------------------------------------------------------
    def append(self, record: RunRecord) -> bool:
        """Add one record to the end of the stored history.

        ``False`` when nothing was written (the reason is ``last_error``).
        Never raises.
        """
        try:
            row = record_to_dict(record)
            json.dumps(row, ensure_ascii=False)      # shape check
        except (TypeError, ValueError, AttributeError) as error:
            self.last_error = f"serialise: {type(error).__name__}"
            logger.warning("run_history_serialise_failed: %s", self.last_error)
            return False
        with self._lock:
            rows = self._read_rows()
            rows.append(row)
            rows = rows[-self._limit:]
            ok = self._write_rows(rows)
        if ok:
            self.last_error = ""
        return ok

    def _read_rows(self) -> List[Dict[str, Any]]:
        try:
            with open(self._path, encoding="utf-8") as stream:
                document = json.load(stream)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            self.last_error = f"read: {type(error).__name__}"
            logger.warning("run_history_read_failed: %s", self.last_error)
            return []
        rows = document.get("records") if isinstance(document, dict) else None
        return [row for row in rows or [] if isinstance(row, dict)]

    def _write_rows(self, rows: Sequence[Dict[str, Any]]) -> bool:
        temp = self._path + ".tmp"
        try:
            directory = os.path.dirname(self._path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(temp, "w", encoding="utf-8", newline="\n") as stream:
                json.dump({"version": HISTORY_VERSION,
                           "records": list(rows)}, stream,
                          ensure_ascii=False, indent=1)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            # A same-directory rename into a sibling ``.tmp`` path — an
            # app data file, never a project file (see the module note).
            Path(temp).replace(Path(self._path))
            return True
        except (OSError, TypeError, ValueError) as error:
            self.last_error = f"write: {type(error).__name__}"
            logger.warning("run_history_write_failed: %s", self.last_error)
            try:
                os.remove(temp)
            except OSError:
                pass
            return False

    # -- reading -------------------------------------------------------
    def load(self, limit: Optional[int] = None
             ) -> Tuple[RunRecord, ...]:
        """Stored records, oldest first; unreadable entries are skipped."""
        with self._lock:
            rows = self._read_rows()
        records: List[RunRecord] = []
        self.skipped = 0
        for row in rows:
            try:
                records.append(record_from_dict(row))
            except (TypeError, ValueError):
                self.skipped += 1
        if limit is not None:
            records = records[-max(0, int(limit)):]
        return tuple(records)


class MemoryHistoryStore:
    """The in-memory twin: same sink, bounded like the service list."""

    def __init__(self, limit: int = MAX_RECORDS_KEPT) -> None:
        self._limit = max(1, int(limit))
        self._lock = threading.Lock()
        self.records: List[RunRecord] = []
        self.last_error = ""

    def append(self, record: RunRecord) -> bool:
        with self._lock:
            self.records.append(record)
            del self.records[:-self._limit]
        return True

    def load(self, limit: Optional[int] = None) -> Tuple[RunRecord, ...]:
        with self._lock:
            records = list(self.records)
        if limit is not None:
            records = records[-max(0, int(limit)):]
        return tuple(records)


__all__ = [
    "HISTORY_LIMIT", "HISTORY_VERSION", "MemoryHistoryStore",
    "RunHistoryStore", "record_from_dict", "record_to_dict",
]
