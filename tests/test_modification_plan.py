"""Task F4-A / A2: ``ModificationPlan`` — diff snippet to checked plan.

The planner is pure: it takes a ``DiffSnippet`` and the text (and raw
bytes) a caller already read, applies the hunks in memory, re-checks every
``-`` and context line, and returns a plan or a stable refusal. These tests
pin the refusals, the applied content and line counts, ``sha256_before``
over the raw bytes, immutability, and that the plan layer never touches a
file.
"""
from __future__ import annotations

import hashlib
import inspect
import os
from pathlib import Path

import pytest

from app.projects import modification
from app.projects.analysis_advisor.check import parse_snippet
from app.projects.analysis_advisor.models import FactPack
from app.projects.modification.models import (
    CODE_PLAN_BAD_HUNK,
    CODE_PLAN_CONTEXT_MISMATCH,
    CODE_PLAN_NO_DIFF,
    CODE_PLAN_TOO_LARGE,
    CODE_PLAN_UNCHANGED,
    CODE_PLAN_UNVERIFIED_DIFF,
    ModificationPlan,
    ModificationRefusal,
)
from app.projects.modification.plan import build_plan, render_diff

SOURCE = (
    "def load(name):\n"
    "    return name\n"
    "\n"
    "\n"
    "def read(path):\n"
    "    data = load(path)\n"
    "    return data\n")

PACK = FactPack(files=("pkg/core.py",), symbols=(), citations=())


def _snippet(body: str, source: str = SOURCE, path: str = "pkg/core.py"):
    raw = ("--- a/{0}\n+++ b/{0}\n".format(path)) + body
    return parse_snippet(raw, FactPack(files=(path,), symbols=(),
                                       citations=()),
                         {path: source})


def _plan(snippet, source: str = SOURCE, raw: bytes = None, **kwargs):
    return build_plan(snippet, text=source,
                      raw=raw if raw is not None else source.encode("utf-8"),
                      max_bytes=kwargs.pop("max_bytes", 256 * 1024), **kwargs)


GOOD = ("@@ -5,3 +5,4 @@\n"
        " def read(path):\n"
        "+    if path is None:\n"
        "+        return None\n"
        "     data = load(path)\n"
        "     return data\n")


# ----------------------------------------------------------------------
# The happy path
# ----------------------------------------------------------------------
def test_a_checked_snippet_becomes_a_plan():
    plan = _plan(_snippet(GOOD), suggestion_title="为 read 增加空值校验")
    assert isinstance(plan, ModificationPlan)
    assert plan.path == "pkg/core.py"
    assert plan.new_text == SOURCE.replace(
        "    data = load(path)\n",
        "    if path is None:\n        return None\n    data = load(path)\n")
    assert plan.original_lines == 7
    assert plan.new_lines == 9
    assert plan.line_delta == 2
    assert plan.suggestion_title == "为 read 增加空值校验"
    assert plan.sha256_before == hashlib.sha256(SOURCE.encode()).hexdigest()
    assert plan.sha256_after == hashlib.sha256(plan.new_text.encode()
                                               ).hexdigest()
    assert plan.line_ending == modification.EOL_LF


def test_the_diff_shows_the_whole_change():
    plan = _plan(_snippet(GOOD))
    assert plan.unified_diff.startswith("--- a/pkg/core.py\n")
    assert "+++ b/pkg/core.py\n" in plan.unified_diff
    assert "+    if path is None:\n" in plan.unified_diff
    assert " def read(path):" in plan.unified_diff


def test_removed_lines_are_removed():
    body = ("@@ -5,3 +5,3 @@\n"
            " def read(path):\n"
            "-    data = load(path)\n"
            "+    data = load(path) or {}\n"
            "     return data\n")
    plan = _plan(_snippet(body))
    assert "    data = load(path) or {}\n" in plan.new_text
    assert "    data = load(path)\n    return data\n" not in plan.new_text


def test_several_hunks_apply_in_order():
    body = ("@@ -1,2 +1,3 @@\n"
            " def load(name):\n"
            "+    name = str(name)\n"
            "     return name\n"
            "@@ -5,3 +6,3 @@\n"
            " def read(path):\n"
            "-    data = load(path)\n"
            "+    data = load(path or '')\n"
            "     return data\n")
    plan = _plan(_snippet(body))
    assert isinstance(plan, ModificationPlan)
    assert plan.new_text.startswith("def load(name):\n    name = str(name)\n")
    assert "    data = load(path or '')\n" in plan.new_text


def test_crlf_source_keeps_crlf():
    source = "a\r\nb\r\nc\r\n"
    snippet = _snippet("@@ -1,3 +1,3 @@\n a\n-b\n+B\n c\n", source=source)
    plan = _plan(snippet, source=source, raw=source.encode())
    assert plan.line_ending == modification.EOL_CRLF
    assert plan.sha256_after == hashlib.sha256(b"a\r\nB\r\nc\r\n").hexdigest()


# ----------------------------------------------------------------------
# The refusals
# ----------------------------------------------------------------------
def _code(value):
    assert isinstance(value, ModificationRefusal), value
    return value.code


def _forced(body: str):
    """A snippet carrying F3-C's ``verified`` flag: the planner's own pass.

    F3-C would refuse these hunks first; the plan check must hold on its
    own, so the flag is set directly and only the body varies.
    """
    base = _snippet(GOOD)
    row = base.lines[0].__class__
    built = [row(kind="hunk", text="@@ -5,3 +5,3 @@")]
    for line in body.split("\n"):
        if not line.strip():
            continue
        if line.startswith("@@"):
            built.append(row(kind="hunk", text=line))
        elif line[0] in "+- " and line[:1] in ("+", "-", " "):
            built.append(row(kind=line[0], text=line[1:]))
        else:
            built.append(row(kind=" ", text=line))
    return base.__class__(path=base.path, header=base.header,
                          lines=tuple(built), verified=True)


def test_an_unverified_snippet_is_refused():
    snippet = _snippet(GOOD)
    unverified = snippet.__class__(path=snippet.path, header=snippet.header,
                                   lines=snippet.lines, verified=False)
    assert _code(_plan(unverified)) == CODE_PLAN_UNVERIFIED_DIFF


def test_a_snippet_without_lines_is_refused():
    snippet = _snippet(GOOD)
    empty = snippet.__class__(path=snippet.path, header=snippet.header,
                              lines=(), verified=True)
    assert _code(_plan(empty)) == CODE_PLAN_NO_DIFF


def test_a_hunk_past_the_end_is_refused():
    body = "@@ -40,1 +40,2 @@\n x\n+y\n"
    assert _code(_plan(_forced(body))) == CODE_PLAN_BAD_HUNK


def test_a_hunk_before_any_position_is_refused():
    body = "@@ -0,1 +0,2 @@\n x\n+y\n"
    assert _code(_plan(_forced(body))) == CODE_PLAN_BAD_HUNK


def test_a_hunk_that_moves_backwards_is_refused():
    body = ("@@ -5,1 +5,2 @@\n def read(path):\n+x\n"
            "@@ -1,1 +1,2 @@\n def load(name):\n+y\n")
    assert _code(_plan(_forced(body))) == CODE_PLAN_BAD_HUNK


def test_an_unreadable_hunk_header_is_refused():
    body = "@@ nonsense @@\n def read(path):\n+x\n"
    assert _code(_plan(_forced(body))) == CODE_PLAN_BAD_HUNK


def test_a_context_mismatch_is_refused():
    """The snippet verified against the advice's text, not this text."""
    snippet = _snippet(GOOD)
    changed = SOURCE.replace("    data = load(path)\n",
                             "    data = load(path)\n    pass\n")
    assert _code(_plan(snippet, source=changed)) == CODE_PLAN_CONTEXT_MISMATCH


def test_a_change_that_changes_nothing_is_refused():
    body = ("@@ -5,2 +5,2 @@\n"
            " def read(path):\n"
            "-    data = load(path)\n"
            "+    data = load(path)\n")
    assert _code(_plan(_snippet(body))) == CODE_PLAN_UNCHANGED


def test_content_over_the_budget_is_refused():
    body = ("@@ -5,2 +5,3 @@\n def read(path):\n+x\n"
            "     data = load(path)\n")
    assert _code(_plan(_snippet(body), max_bytes=32)) == CODE_PLAN_TOO_LARGE


def test_a_removal_only_change_produces_a_shorter_file():
    body = ("@@ -5,3 +5,0 @@\n"
            "-def read(path):\n"
            "-    data = load(path)\n"
            "-    return data\n")
    plan = _plan(_snippet(body))
    assert isinstance(plan, ModificationPlan)
    assert plan.new_lines < plan.original_lines


# ----------------------------------------------------------------------
# Immutability and purity
# ----------------------------------------------------------------------
def test_a_plan_is_frozen():
    plan = _plan(_snippet(GOOD))
    with pytest.raises(Exception):
        plan.path = "elsewhere.py"


def test_a_plan_serialises_without_its_text():
    plan = _plan(_snippet(GOOD))
    data = plan.to_dict()
    assert data["line_delta"] == 2
    assert "new_text" not in data and "original_text" not in data


def test_the_planner_is_pure():
    """No I/O anywhere in the plan layer: no open, no os.replace, no I/O."""
    root = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    folder = root / "app" / "projects" / "modification"
    for name in ("models.py", "plan.py"):
        source = (folder / name).read_text(encoding="utf-8")
        import ast
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        assert not imported & {"os", "subprocess", "shutil", "tempfile"}
    assert "open(" not in inspect.getsource(modification.plan)


def test_the_diff_renderer_is_stable():
    assert render_diff("a.py", ["x"], ["x"]) == ""
    rendered = render_diff("a.py", ["x"], ["y"])
    assert rendered.startswith("--- a/a.py\n+++ b/a.py\n")
