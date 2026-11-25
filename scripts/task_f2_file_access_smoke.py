"""Task F2: read-only verification of project file access.

Two parts, neither of which writes anything:

1. **Offline.** Drives :class:`ProjectFileAccess` against a real project
   directory (``--root``, default ``D:/mon/DFHMI03``) and against a
   directory outside it, prints the security refusals and a few searches,
   and compares every file's size and mtime before and after to prove the
   tree was not modified.
2. **Real model** (``--ask``). Asks the assistant one question with an
   attached file (``--file``) and one keyword search (``--keyword``)
   through the stored context of the project registered at
   ``--project-root`` (read-only database access).

Usage:
  .venv/Scripts/python.exe scripts/task_f2_file_access_smoke.py
  .venv/Scripts/python.exe scripts/task_f2_file_access_smoke.py --ask
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.projects.file_access import (  # noqa: E402
    FileAccessError,
    ProjectFileAccess,
)


def _snapshot(root: str) -> dict:
    state = {}
    for directory, _dirs, names in os.walk(root):
        for name in names:
            path = os.path.join(directory, name)
            try:
                stats = os.lstat(path)
            except OSError:
                continue
            state[path] = (stats.st_size, stats.st_mtime_ns)
    return state


def _attempt(label: str, call) -> None:
    try:
        result = call()
        print(f"  {label}: OK {result}")
    except FileAccessError as error:
        print(f"  {label}: refused [{error.code}] {error.path or ''}")


def _offline(root: str) -> int:
    root = os.path.abspath(root)
    outside = os.path.dirname(root)
    print(f"root: {root}")
    before = _snapshot(root)
    access = ProjectFileAccess(root)
    started = time.monotonic()

    print("security:")
    _attempt("read ../../Windows/win.ini", lambda: access.read_text(
        "../../Windows/win.ini"))
    _attempt("read absolute", lambda: access.read_text(
        os.path.join(root, "Assets") if os.path.isdir(
            os.path.join(root, "Assets")) else root))
    _attempt("read Library (ignored)", lambda: access.read_text(
        "Library/foo"))
    _attempt("read .git/config", lambda: access.read_text(".git/config"))
    _attempt("read missing", lambda: access.read_text("__missing__.txt"))

    print("listing:")
    # On Windows a listing is refused whole (no descriptor enumeration);
    # the smoke run reports that stable code instead of a count.
    _attempt("list root", lambda: access.list_dir(""))

    print("reading:")
    text_files = []
    for directory, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d.lower() not in (".git", "library",
                                                        "temp", "logs")]
        for name in names:
            text_files.append(os.path.relpath(
                os.path.join(directory, name), root).replace("\\", "/"))
            if len(text_files) >= 3:
                break
        if len(text_files) >= 3:
            break
    for relative in text_files:
        try:
            result = access.read_text(relative)
            print(f"  {relative}: {result.size_bytes} B, "
                  f"{result.line_count} lines, truncated={result.truncated}")
        except FileAccessError as error:
            print(f"  {relative}: refused [{error.code}]")

    print("search:")
    for keyword in ("class ", "void ", "public "):
        found = access.search(keyword)
        print(f"  {keyword!r}: {found.hit_count} hits in "
              f"{found.files_searched} files, {found.elapsed_ms} ms, "
              f"truncated={found.truncated}/{found.truncated_reason}")
    definitions = access.find_definitions("Start")
    print(f"  definition Start: {definitions.hit_count} hits, kinds="
          f"{sorted({hit.kind for hit in definitions.hits})}")

    print("materials:")
    materials = access.collect(text_files[:2], ["class "])
    print(f"  files={len(materials.files)} searches="
          f"{len(materials.searches)} errors="
          f"{[error.code for error in materials.errors]} "
          f"chars={materials.total_chars}")
    _attempt("collect outside file", lambda: access.collect(
        [os.path.join(outside, "x.txt")]) and "collect returns errors, "
        "never raises")

    after = _snapshot(root)
    changed = [path for path in before if before[path] != after.get(path)]
    print(f"read-only check: {len(before)} files, changed={len(changed)}, "
          f"added={len(set(after) - set(before))}, elapsed="
          f"{int((time.monotonic() - started) * 1000)} ms")
    return 0 if not changed and set(after) == set(before) else 1


def _ask(project_root: str, file: str, keyword: str,
         model: str | None = None, max_tokens: int = 8192) -> int:
    from app.ui.app_services import AppServices

    services = AppServices()
    target = os.path.abspath(project_root)
    project = next((item for item in services.list_projects()
                    if os.path.normcase(os.path.abspath(item.path))
                    == os.path.normcase(target)), None)
    if project is None:
        print(f"no registered project at {target}")
        return 2
    turn = services.assistant_service.ask(
        project.id,
        f"根据附加的 {file} 和「{keyword}」的搜索结果，指出程序入口在哪个文件的第几行，"
        "并列出搜索命中的 3 个位置（格式 路径:行号），说明搜索结果是否完整。",
        file_paths=[file], search_keywords=[keyword], model=model,
        max_tokens=max_tokens)
    print(f"project {project.id} · {project.name}")
    print(f"files_read={turn.files_read} search_queries={turn.search_queries} "
          f"hits={turn.search_hits} chars={turn.materials_chars} "
          f"truncated={turn.materials_truncated}")
    print(f"material_errors={list(turn.material_errors)}")
    print(f"{turn.elapsed_ms} ms, tokens {turn.prompt_tokens}/"
          f"{turn.completion_tokens}\n{turn.answer}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=r"D:/mon/DFHMI03")
    parser.add_argument("--project-root", default=os.getcwd())
    parser.add_argument("--ask", action="store_true")
    parser.add_argument("--file", default="README.md")
    parser.add_argument("--keyword", default="python -m app.main")
    parser.add_argument("--model", default=None)
    parser.add_argument("--max-tokens", type=int, default=8192)
    args = parser.parse_args()
    if args.ask:
        return _ask(args.project_root, args.file, args.keyword,
                    args.model, args.max_tokens)
    if not os.path.isdir(args.root):
        print(f"not a directory: {args.root}")
        return 2
    return _offline(args.root)


if __name__ == "__main__":
    raise SystemExit(main())
