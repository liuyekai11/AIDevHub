"""Project context contracts: value types shared by services and repositories.

This module holds data only. Scanners, Git analysis and context assembly are
later phases; nothing here touches the filesystem or the network.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional


class ProjectType(str, Enum):
    PYTHON = "python"
    UNITY = "unity"
    WEB = "web"
    UNKNOWN = "unknown"


class KnowledgeType(str, Enum):
    """User-maintained knowledge categories supported in the first version."""

    ARCHITECTURE = "architecture"
    MODULE = "module"
    DECISION = "decision"


class ScanStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TRUNCATED = "truncated"


@dataclass(frozen=True)
class ProjectRecord:
    """Detached snapshot of a project row (no ORM object escapes the layer)."""

    id: int
    name: str
    path: str
    enabled: bool
    project_type: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    last_scan_at: Optional[datetime] = None
    archived_at: Optional[datetime] = None

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None


@dataclass(frozen=True)
class ProfileRecord:
    id: int
    project_id: int
    detected_stack: Optional[Dict[str, Any]] = None
    structure_summary: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


@dataclass(frozen=True)
class KnowledgeRecord:
    id: int
    project_id: int
    knowledge_type: str
    title: str
    content: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


@dataclass(frozen=True)
class GitSnapshotRecord:
    id: int
    project_id: int
    branch: Optional[str] = None
    commit_hash: Optional[str] = None
    status_summary: Optional[str] = None
    remote_url: Optional[str] = None
    captured_at: Optional[datetime] = None


@dataclass(frozen=True)
class ScanRunRecord:
    id: int
    project_id: int
    status: str
    files_scanned: int = 0
    total_bytes: int = 0
    truncated: bool = False
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


# ----------------------------------------------------------------------
# Remote URL sanitisation
# ----------------------------------------------------------------------
_SCP_LIKE = re.compile(r"^(?P<user>[^@/\s]+)@(?P<host>[^:/\s]+):")
_GENERIC_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_TOKEN_PASSWORD = "***"


def sanitize_remote_url(url: str | None) -> str | None:
    """Strip credentials from a Git remote URL before it is stored or logged.

    Handles ``https://user:password@host/...``, ``https://<token>@host/...``
    (also ``token:x-oauth-basic@``), credential-bearing SSH schemes and
    ``ssh://user@host/...`` (the user name is replaced too), and leaves plain
    HTTPS and scp-style URLs (``git@host:owner/repo.git``) untouched. ``None``
    and empty input return ``None``; malformed input never raises and its
    userinfo part, if any, is still removed.
    """
    if url is None:
        return None
    if not isinstance(url, str):
        url = str(url)
    text_url = url.strip()
    if not text_url:
        return None

    if _SCP_LIKE.match(text_url) and "://" not in text_url:
        return text_url  # scp-style has no secret component

    scheme_match = _GENERIC_SCHEME.match(text_url)
    if scheme_match:
        scheme = text_url[:scheme_match.end()]
        rest = text_url[scheme_match.end():]
        # Authority ends at the first "/" (or "?"/"#"); userinfo before "@".
        end = len(rest)
        for sep in ("/", "?", "#"):
            index = rest.find(sep)
            if index != -1:
                end = min(end, index)
        authority, tail = rest[:end], rest[end:]
        if "@" in authority:
            host_part = authority.rsplit("@", 1)[1]
            # ssh:// and git+ssh:// carry the secret in the user name.
            if scheme.lower() in ("ssh://", "git+ssh://", "ssh+git://"):
                return f"{scheme}{_TOKEN_PASSWORD}@{host_part}{tail}"
            return f"{scheme}{host_part}{tail}"
        return text_url

    # Unknown / malformed shape: remove anything that looks like userinfo so a
    # credential cannot slip through, but keep the rest readable.
    if "@" in text_url and "/" in text_url:
        head, tail = text_url.split("/", 1)
        if "@" in head:
            return f"{_TOKEN_PASSWORD}@{head.rsplit('@', 1)[1]}/{tail}"
    return text_url


__all__ = [
    "GitSnapshotRecord",
    "KnowledgeRecord",
    "KnowledgeType",
    "ProfileRecord",
    "ProjectRecord",
    "ProjectType",
    "ScanRunRecord",
    "ScanStatus",
    "sanitize_remote_url",
]
