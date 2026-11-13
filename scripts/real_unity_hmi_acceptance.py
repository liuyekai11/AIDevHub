"""P1 real-project acceptance: a Unity HMI project through T1-T6.

Read-only with respect to the production database: every write (registering
the project, scanning, stack detection, Git snapshot) goes to a *copy* of
``data/ai_dev_hub.db`` under a temporary directory. The production file is
fingerprinted (size+mtime+SHA1) before and after and is only ever opened
through a SQLite ``mode=ro`` URI, to prove it was not written.

Usage (from the repository root, with the venv interpreter):

    .venv\\Scripts\\python.exe scripts\\real_unity_hmi_acceptance.py \\
        --project D:\\mon\\DFHMI03 --out docs/reports/REAL_UNITY_HMI_RUN.json \\
        [--understand]

Without ``--understand`` T6 is reported as "not verified" and no API call is
made.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PRODUCTION_DB = ROOT / "data" / "ai_dev_hub.db"


def _fingerprint(path: Path) -> dict:
    """Size, mtime and SHA1 of a file — the "was it written?" evidence."""
    stat = path.stat()
    digest = hashlib.sha1(path.read_bytes()).hexdigest()
    return {"path": str(path), "size": stat.st_size,
            "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "sha1": digest}


def _ro_uri(path: Path) -> str:
    """A read-only SQLite URI, so even an accidental write cannot commit."""
    return "file:" + path.as_posix().replace("?", "%3f") + "?mode=ro"


def _read_project_rows_readonly(db_path: Path) -> dict:
    """Open the production DB read-only and count its rows."""
    import sqlite3

    connection = sqlite3.connect(_ro_uri(db_path), uri=True)
    try:
        tables = [row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        counts = {}
        for table in tables:
            counts[table] = connection.execute(
                f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        return {"tables": tables, "counts": counts}
    finally:
        connection.close()


def _build_services(db_copy: Path, logs: Path):
    """AppServices over the copy, with a private log file."""
    from types import SimpleNamespace

    from app.core import logging_config
    from app.core.config import get_settings
    from app.database import database as db
    from app.ui.app_services import AppServices

    settings = get_settings()
    settings.database_path = db_copy
    # ``setup_logging`` reads ``logging_config.get_settings()``; patching
    # the module attribute makes the file handler write our private log.
    logging_config.get_settings = lambda: SimpleNamespace(
        logs_path=logs, app_name=logging_config.APP_LOGGER_NAME)
    app_logger = logging_config.setup_logging()
    file_handlers = [h for h in app_logger.handlers
                     if hasattr(h, "baseFilename")]
    log_target = str(file_handlers[0].baseFilename) if file_handlers \
        else "<no file handler>"
    print("log target:", log_target)

    engine = db.create_engine_for(db_copy)
    the_session = db.sessionmaker(bind=engine, autoflush=False,
                                  autocommit=False, future=True)
    db.engine = engine
    db.SessionLocal = the_session
    services = AppServices(session_factory=the_session, settings=settings)
    return services, engine


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--understand", action="store_true")
    parser.add_argument("--dump-raw", action="store_true",
                        help="dump the raw model answer to the temp dir")
    parser.add_argument("--keep", action="store_true",
                        help="keep the temporary copy for inspection")
    args = parser.parse_args(argv)

    project_path = Path(args.project).resolve()
    out_path = Path(args.out)
    report: dict = {
        "started_at": datetime.now().isoformat(),
        "project_path": str(project_path),
        "production_db_before": _fingerprint(PRODUCTION_DB),
        "production_db_rows_before": _read_project_rows_readonly(PRODUCTION_DB),
        "steps": {},
    }

    workdir = Path(tempfile.mkdtemp(prefix="aidh_accept_"))
    db_copy = workdir / "ai_dev_hub_copy.db"
    logs = workdir / "logs" / "acceptance.log"
    logs.parent.mkdir(parents=True)
    shutil.copy2(PRODUCTION_DB, db_copy)

    services = None
    try:
        services, _engine = _build_services(db_copy, logs)

        # --- T1: add the project ------------------------------------
        started = time.monotonic()
        try:
            record = services.add_project(str(project_path))
            report["steps"]["T1_add_project"] = {
                "ok": True, "elapsed": round(time.monotonic() - started, 2),
                "project_id": record.id, "name": record.name,
                "project_type": getattr(record, "project_type", None),
                "path": record.path}
            project_id = record.id
        except Exception as error:      # already registered in the copy
            existing = [p for p in services.list_projects()
                        if Path(p.path).resolve() == project_path]
            report["steps"]["T1_add_project"] = {
                "ok": bool(existing), "reused_existing": bool(existing),
                "detail": f"{type(error).__name__}"}
            if not existing:
                raise
            project_id = existing[0].id

        # --- T2: scan ------------------------------------------------
        started = time.monotonic()
        scan = services.scan_project(project_id)
        runs = services.list_scan_runs(project_id)
        latest = runs[0] if runs else None
        report["steps"]["T2_scan"] = {
            "ok": True, "elapsed": round(time.monotonic() - started, 2),
            "status": getattr(latest, "status", None),
            "files_scanned": getattr(latest, "files_scanned", None),
            "total_bytes": getattr(latest, "total_bytes", None),
            "truncated": getattr(latest, "truncated", None),
            "error_message": getattr(latest, "error_message", None),
            "returned": type(scan).__name__}

        # --- T3: stack detection -------------------------------------
        started = time.monotonic()
        stacks, stack_errors = services.detect_stack(project_id)
        report["steps"]["T3_stack"] = {
            "ok": True, "elapsed": round(time.monotonic() - started, 2),
            "stacks": [{"kind": s.kind, "name": s.name,
                        "language": s.language, "framework": s.framework,
                        "version": s.version,
                        "package_manager": s.package_manager,
                        "confidence": s.confidence,
                        "evidence": list(s.evidence)} for s in stacks],
            "errors": list(stack_errors)}

        # --- T4: git analysis ----------------------------------------
        started = time.monotonic()
        info, snapshot = services.refresh_git(project_id)
        report["steps"]["T4_git"] = {
            "ok": True, "elapsed": round(time.monotonic() - started, 2),
            "is_repo": info.is_repo, "branch": info.branch,
            "commit_hash": info.commit_hash, "is_dirty": info.is_dirty,
            "modified": info.modified_count, "added": info.added_count,
            "deleted": info.deleted_count,
            "untracked": info.untracked_count,
            "ahead": info.ahead, "behind": info.behind,
            "upstream": info.upstream,
            "remote_url": getattr(info, "remote_url", None),
            "snapshot_saved": snapshot is not None,
            "errors": list(info.errors)}

        # --- T5: context ---------------------------------------------
        started = time.monotonic()
        read = services.read_context(project_id)
        report["steps"]["T5_context"] = {
            "ok": True, "elapsed": round(time.monotonic() - started, 2),
            "completeness": read.completeness,
            "sources": dict(read.sources),
            "missing_sources": list(read.missing_sources),
            "warnings": list(read.warnings),
            "knowledge_completeness": read.context.knowledge_completeness,
            "context_chars": len(read.context.to_json()),
            "schema_version": read.context.schema_version}

        # --- T6: understanding (optional) ----------------------------
        if not args.understand:
            report["steps"]["T6_understanding"] = {
                "ok": None, "status": "not verified",
                "detail": "not requested (pass --understand)"}
        else:
            from app.projects.understanding.exceptions import (
                UnderstandingProviderError,
                )
            # Capture the raw model answer without touching production code:
            # wrap the service's private chat step for this call only.
            captured: dict = {}
            original_chat = services.understanding_service._chat

            def _capturing_chat(prompt, options):
                result = original_chat(prompt, options)
                captured["text"] = result.get("text")
                captured["result"] = {k: v for k, v in result.items()
                                      if k not in ("text", "thinking")}
                return result

            services.understanding_service._chat = _capturing_chat
            started = time.monotonic()
            try:
                result = services.understand(project_id)
                info_map = dict(result.model_info or {})
                report["steps"]["T6_understanding"] = {
                    "ok": True,
                    "elapsed": round(time.monotonic() - started, 2),
                    "sections": {
                        "overview": bool(result.overview),
                        "technical_stack_analysis":
                            len(result.technical_stack_analysis),
                        "architecture": len(result.architecture),
                        "core_modules": len(result.core_modules),
                        "dependencies": len(result.dependencies),
                        "project_status": len(result.project_status),
                        "risks": len(result.risks),
                        "recommendations": len(result.recommendations)},
                    "model_info": info_map,
                    "context_completeness": result.context_completeness,
                    "knowledge_completeness": result.knowledge_completeness,
                    "context_warnings": list(result.context_warnings)}
            except UnderstandingProviderError as error:
                report["steps"]["T6_understanding"] = {
                    "ok": False, "error_code": error.code,
                    "error_message": str(error),
                    "elapsed": round(time.monotonic() - started, 2)}
            except Exception as error:
                report["steps"]["T6_understanding"] = {
                    "ok": False, "error_code": type(error).__name__,
                    "error_message": "unexpected exception",
                    "elapsed": round(time.monotonic() - started, 2)}
                excerpt = getattr(error, "excerpt", None)
                if excerpt:
                    report["steps"]["T6_understanding"]["excerpt"] = excerpt
            finally:
                services.understanding_service._chat = original_chat
                raw = captured.get("text")
                if raw is not None:
                    report["steps"]["T6_understanding"]["raw_chars"] = len(raw)
                    report["steps"]["T6_understanding"]["raw_head"] = \
                        raw[:400]
                    report["steps"]["T6_understanding"]["raw_tail"] = \
                        raw[-400:]
                    if args.dump_raw:
                        dump = workdir / "raw_answer.txt"
                        dump.write_text(str(raw), encoding="utf-8")
                        report["steps"]["T6_understanding"]["raw_dump"] = \
                            str(dump)
                if captured.get("result"):
                    report["steps"]["T6_understanding"]["provider_result"] = \
                        captured["result"]
    finally:
        try:
            if services is not None:
                services.ai_service.manager.close_all() \
                    if hasattr(services.ai_service.manager, "close_all") else None
        except Exception:
            pass

    # --- log security check -----------------------------------------
    log_text = logs.read_text(encoding="utf-8") if logs.exists() else ""
    api_key = os.getenv("DEEPSEEK_API_KEY", "")
    forbidden = [fragment for fragment in
                 (api_key, "Bearer", "Authorization", "authorization",
                  "api_key=", "sk-")
                 if fragment]
    report["log_check"] = {
        "log_path": str(logs),
        "log_chars": len(log_text),
        "forbidden_fragments_tested": [f"len={len(f)}" if f == api_key else f
                                       for f in forbidden],
        "leaks": [f for f in forbidden if f and f in log_text],
        "lines": log_text.splitlines()}

    report["finished_at"] = datetime.now().isoformat()
    report["production_db_after"] = _fingerprint(PRODUCTION_DB)
    report["production_db_rows_after"] = _read_project_rows_readonly(
        PRODUCTION_DB)
    report["production_db_unchanged"] = (
        report["production_db_before"]["sha1"]
        == report["production_db_after"]["sha1"])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    if not args.keep:
        shutil.rmtree(workdir, ignore_errors=True)
    else:
        print("temporary copy kept at:", workdir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["production_db_unchanged"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
