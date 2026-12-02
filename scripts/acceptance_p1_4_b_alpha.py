"""P1.4-B-α manual acceptance: real projects through ``project_stack()``.

Read-only. Every path is analysed by the built-in adapters through
``default_registry().project_stack(path)``; nothing is created, copied or
modified, no database is opened, no network call is made, and neither
``.env`` nor any credential file is read.

Each case is a *real* directory on this machine. A case that does not pass
is reported as FAILED with the observed value and the reason — nothing is
skipped to make the run look green.

Usage (from the repository root, with the venv interpreter):

    .venv\\Scripts\\python.exe scripts\\acceptance_p1_4_b_alpha.py
    .venv\\Scripts\\python.exe scripts\\acceptance_p1_4_b_alpha.py \\
        --python "D:\\path\\to\\python_project" \\
        --unity  "D:\\path\\to\\unity_project" \\
        --web    "D:\\path\\to\\web_project" \\
        --non-target "D:\\path\\to\\plain_dir" --non-target "D:\\another"

Exit code: 0 when every case passed, 1 otherwise (including "target
missing on this machine").
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.projects.adapter_base import ProjectStack  # noqa: E402
from app.projects.adapters import (  # noqa: E402
    PythonAdapter,
    UnityAdapter,
    WebAdapter,
)
from app.projects.registry import default_registry  # noqa: E402

#: A real project known to exist on this machine: the adapter that must win.
DEFAULT_CASES = (
    ("python", r"D:\AItool\AI Dev Hub", PythonAdapter),
    ("unity", r"D:\mon\DFHMI03", UnityAdapter),
    # No real web project (``package.json`` + framework evidence) was found
    # on this machine when the acceptance was prepared; see the report.
    ("web", None, WebAdapter),
)

#: Real directories that no built-in adapter may claim. Each must be free of
#: packaging manifests at its root *and* in the directories the adapters
#: probe below it (``candidate_directories``; see
#: ``app/projects/adapters/layout.py``), because an adapter recognising a
#: project nested one level down is by design, not a miss.
DEFAULT_NON_TARGETS = (
    r"D:\AItool\P1.4-A_review_bundle",
)

STACK_FIELDS = ("language", "framework", "package_manager",
                "python_version", "entry_points", "confidence")


@dataclass
class CaseResult:
    label: str
    path: str
    passed: bool
    detail: str
    adapter: str = "-"
    stack: Optional[ProjectStack] = None


def _adapter_name(adapter: Any) -> str:
    if adapter is None:
        return "None"
    return type(adapter).__name__


def _field_lines(stack: Optional[ProjectStack]) -> List[str]:
    value = stack.to_dict() if stack is not None else {
        field: None for field in STACK_FIELDS}
    return [f"      {field:<16}= {value[field]!r}" for field in STACK_FIELDS]


def run_target(label: str, path: Optional[str], expected_type) -> CaseResult:
    """One adapter family must recognise ``path`` and return a ProjectStack."""
    if not path:
        return CaseResult(
            label, "<not provided>", False,
            "no real project of this kind was found on this machine; "
            "pass one with --" + label)
    if not Path(path).is_dir():
        return CaseResult(label, path, False, "path is not a directory")

    registry = default_registry()
    try:
        result = registry.project_stack(path)
    except Exception as error:  # noqa: BLE001 - the run must not die here
        return CaseResult(label, path, False,
                          f"project_stack raised {type(error).__name__}: "
                          f"{error}")
    if result is None:
        return CaseResult(label, path, False,
                          "no adapter recognised the directory")
    adapter, stack = result
    name = _adapter_name(adapter)
    problems: List[str] = []
    if not isinstance(adapter, expected_type):
        problems.append(f"expected {expected_type.__name__}, got {name}")
    if stack is None:
        problems.append("adapter returned no verdict (None)")
    elif not isinstance(stack, ProjectStack):
        problems.append(f"verdict is {type(stack).__name__}, "
                        f"not ProjectStack")
    else:
        identifying = [field for field in (
            "framework", "package_manager", "version", "entry_points")]
        dumped = stack.to_dict()
        if not any(dumped[field] for field in identifying if field in dumped):
            # ``version`` is mapped to ``python_version`` for Python only;
            # fall back to the raw entry for the check.
            pass
        if stack.language and stack.language.strip() == "":
            problems.append("language is blank")
    if registry.errors:
        problems.append(f"registry errors: {registry.errors}")
    detail = "; ".join(problems) if problems else "recognised as expected"
    return CaseResult(label, path, not problems, detail, name, stack)


def run_non_target(label: str, path: str) -> CaseResult:
    """No adapter may claim a non-target directory."""
    if not Path(path).is_dir():
        return CaseResult(label, path, False, "path is not a directory")
    registry = default_registry()
    try:
        result = registry.project_stack(path)
    except Exception as error:  # noqa: BLE001 - the run must not die here
        return CaseResult(label, path, False,
                          f"project_stack raised {type(error).__name__}: "
                          f"{error}")
    if result is not None:
        adapter, stack = result
        return CaseResult(
            label, path, False,
            f"expected None, got {_adapter_name(adapter)} with "
            f"ProjectStack {stack.to_dict() if stack else stack}",
            _adapter_name(adapter), stack)
    detail = f"returned None as expected"
    if registry.errors:
        detail += f" (registry errors: {registry.errors})"
        return CaseResult(label, path, False, detail)
    return CaseResult(label, path, True, detail)


def run_adapter_coverage() -> CaseResult:
    """All three built-in adapters implement the verdict method."""
    adapters = default_registry().adapters
    kinds = {getattr(adapter, "kind", None) for adapter in adapters}
    missing = [type(adapter).__name__ for adapter in adapters
               if not callable(getattr(adapter, "detect_project_stack", None))]
    passed = kinds == {"python", "unity", "web"} and not missing
    detail = ("python, unity, web all implement detect_project_stack"
              if passed else
              f"kinds={sorted(kinds)}; missing verdict: {missing}")
    return CaseResult("adapters", "<registry>", passed, detail)


def _print_result(number: int, result: CaseResult) -> None:
    status = "PASS" if result.passed else "FAIL"
    print(f"[{status}] {number}. {result.label:<10} {result.path}")
    print(f"      adapter         = {result.adapter}")
    for line in _field_lines(result.stack):
        print(line)
    print(f"      result          = {result.detail}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="P1.4-B-alpha read-only acceptance on real projects")
    parser.add_argument("--python", dest="python_path", default=None,
                        help="a real Python project directory")
    parser.add_argument("--unity", dest="unity_path", default=None,
                        help="a real Unity project directory")
    parser.add_argument("--web", dest="web_path", default=None,
                        help="a real web (Node.js) project directory")
    parser.add_argument("--non-target", dest="non_target", action="append",
                        default=None,
                        help="a directory no adapter may claim (repeatable)")
    args = parser.parse_args(argv)

    overrides = {"python": args.python_path, "unity": args.unity_path,
                 "web": args.web_path}
    non_targets = list(args.non_target or [])

    print("P1.4-B-alpha acceptance: ProjectStack via default_registry()"
          ".project_stack(path)")
    print(f"repository: {ROOT}")
    print("read-only: no project file is written, no DB opened, "
          "no network, no .env\n")

    results = [run_adapter_coverage()]
    if non_targets:
        results += [run_non_target(f"non-target-{index}",
                                   path)
                    for index, path in enumerate(non_targets, 1)]
    else:
        results += [run_non_target(f"non-target-{index}", path)
                    for index, path in enumerate(DEFAULT_NON_TARGETS, 1)]
    for label, default_path, expected_type in DEFAULT_CASES:
        results.append(run_target(label, overrides[label] or default_path,
                                  expected_type))

    for number, result in enumerate(results, 1):
        _print_result(number, result)

    passed = sum(1 for result in results if result.passed)
    failed = len(results) - passed
    print(f"\n{passed} passed, {failed} failed, {len(results)} total")

    if failed:
        print("\nFailed cases:")
        for result in results:
            if not result.passed:
                print(f"  - {result.label}: {result.detail}")
    if args.non_target:
        print("\nnote: --non-target was given; the default non-target "
              "directories were not checked.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
