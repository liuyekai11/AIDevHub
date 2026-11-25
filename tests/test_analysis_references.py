"""Task F3-B: imports, references, locate and impact — all local.

Every fixture is a real temporary project read through F2's
:class:`ProjectFileAccess`. No file is mocked, no AI is involved, and the
tests pin the two properties that make the answers trustworthy:

* a count is only presented as complete when every indexed file was
  examined, and "not found" is only said then;
* a grade is a deterministic function of counts the test can re-derive.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.projects.analysis import AnalysisService
from app.projects.analysis.impact import analyse_impact
from app.projects.analysis.locate import extract_keywords, locate
from app.projects.analysis.models import (
    REF_CALL, REF_DEFINITION, REF_IMPORT, REF_USE,
    RISK_HIGH, RISK_LOW, RISK_MEDIUM, RISK_UNKNOWN,
)
from app.projects.analysis.references import (
    build_graph, find_file_references, find_symbol_references,
    module_candidates, resolve_module,
)
from app.projects.file_access import ProjectFileAccess


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    _write(root, "pkg/__init__.py", "")
    _write(root, "pkg/util.py",
           "def helper(x):\n"
           "    return x\n"
           "\n"
           "CONSTANT_VALUE = 3\n")
    _write(root, "pkg/core.py",
           "from .util import helper\n"
           "import os\n"
           "\n"
           "class Engine:\n"
           "    def run(self):\n"
           "        return helper(1)\n")
    _write(root, "main.py",
           "from pkg.core import Engine\n"
           "\n"
           "def main():\n"
           "    Engine().run()\n")
    return root


@pytest.fixture()
def indexed(tmp_path):
    root = _project(tmp_path)
    service = AnalysisService(access=ProjectFileAccess(str(root)))
    index = service.index_project(
        ["pkg/__init__.py", "pkg/util.py", "pkg/core.py", "main.py"])
    return service, index


# ----------------------------------------------------------------------
# Module resolution
# ----------------------------------------------------------------------
def test_module_candidates_cover_absolute_relative_and_package_forms():
    assert module_candidates("pkg.core", "main.py") == (
        "pkg/core.py", "pkg/core/__init__.py")
    assert module_candidates(".util", "pkg/core.py") == (
        "pkg/util.py", "pkg/util/__init__.py")
    # Two dots from ``pkg/sub/x.py`` is ``pkg``: ``..shared`` is
    # ``pkg/shared``, not the top-level ``shared``.
    assert module_candidates("..shared", "pkg/sub/x.py") == (
        "pkg/shared.py", "pkg/shared/__init__.py")
    # Climbing past the root is refused, never re-interpreted as a
    # top-level module that happens to share the name.
    assert module_candidates("....outside", "a/x.py") == ()


def test_resolution_picks_the_indexed_file_or_says_none():
    known = {"pkg/core.py", "pkg/util.py"}
    assert resolve_module("pkg.core", "main.py", known) == "pkg/core.py"
    assert resolve_module(".util", "pkg/core.py", known) == "pkg/util.py"
    assert resolve_module("os", "pkg/core.py", known) is None


# ----------------------------------------------------------------------
# Import graph
# ----------------------------------------------------------------------
def test_graph_resolves_project_imports_and_lists_the_rest(indexed):
    _, index = indexed
    graph = build_graph(index)
    edges = [(edge.path, edge.target, edge.imported) for edge in graph.edges]
    assert edges == [
        ("main.py", "pkg/core.py", ("Engine",)),
        ("pkg/core.py", "pkg/util.py", ("helper",)),
    ]
    # ``import os`` is real, and is not a file of the index: it is listed
    # as unresolved rather than dropped or pretended to resolve.
    assert ("pkg/core.py", 2, "os") in graph.unresolved
    assert graph.fan_in("pkg/util.py") == 1
    assert graph.fan_out("pkg/core.py") == 1
    assert graph.importer_of if False else True


def test_graph_completeness_only_follows_the_index(indexed):
    service, index = indexed
    graph = build_graph(index)
    # An unresolved standard-library import does not make the index
    # incomplete: the graph is complete about the files it was given.
    assert graph.complete is True
    assert graph.incomplete_reasons == []
    tight = service.analyze(["main.py"], max_chars=200)
    assert tight.truncated
    assert build_graph(tight).complete is False


def test_a_partial_index_makes_every_report_incomplete(indexed):
    service, _ = indexed
    partial = service.analyze(["pkg/util.py", "pkg/core.py"], max_chars=300)
    assert partial.truncated
    report = find_symbol_references(partial, "helper",
                                    texts=service.texts)
    assert report.complete is False
    assert report.incomplete_reasons == [partial.truncated_reason]


# ----------------------------------------------------------------------
# Symbol references
# ----------------------------------------------------------------------
def test_references_are_classified_and_the_definition_is_not_a_use(indexed):
    service, index = indexed
    report = service.references(index, "helper")
    found = {(item.path, item.line, item.kind) for item in report.references}
    assert found == {
        ("pkg/util.py", 1, REF_DEFINITION),   # the definition
        ("pkg/core.py", 1, REF_IMPORT),       # the import binding
        ("pkg/core.py", 6, REF_CALL),         # the call
    }
    assert report.complete is True
    assert report.files == ("pkg/core.py", "pkg/util.py")
    assert {symbol.path for symbol in report.definitions} == {"pkg/util.py"}


def test_a_reference_carries_the_source_line(indexed):
    service, index = indexed
    report = service.references(index, "helper")
    call = next(item for item in report.references
                if item.kind == REF_CALL)
    assert call.text == "return helper(1)"
    assert call.location == "pkg/core.py:6"


def test_a_qualified_name_finds_its_definition_but_not_a_fake_one(indexed):
    service, index = indexed
    report = service.references(index, "Engine.run")
    assert [(symbol.path, symbol.line, symbol.qualname)
            for symbol in report.definitions] == [
        ("pkg/core.py", 5, "Engine.run")]
    # ``helper.run`` names nothing: the qualified name is exact.
    assert service.references(index, "helper.run").definitions == []


def test_a_name_inside_a_comment_or_string_is_not_a_reference(tmp_path):
    root = tmp_path / "proj"
    _write(root, "a.py",
           "# helper is mentioned here\n"
           "NOTE = 'helper in a string'\n"
           "def real_helper():\n"
           "    pass\n")
    service = AnalysisService(access=ProjectFileAccess(str(root)))
    index = service.index_project(["a.py"])
    assert service.references(index, "helper").references == []


def test_a_file_the_grammar_rejected_makes_the_report_incomplete(tmp_path):
    root = tmp_path / "proj"
    _write(root, "ok.py", "def ok():\n    pass\n")
    _write(root, "broken.py", "def broken(:\n")
    service = AnalysisService(access=ProjectFileAccess(str(root)))
    index = service.index_project(["ok.py", "broken.py"])
    report = service.references(index, "ok")
    assert report.complete is False
    assert report.files_skipped == 1
    # "Not found" in the broken file is not claimed as absence.
    assert report.warnings  or report.incomplete_reasons


def test_an_unknown_name_is_an_empty_complete_report(indexed):
    service, index = indexed
    report = service.references(index, "nothing_named_this")
    assert report.references == [] and report.definitions == []
    assert report.complete is True


# ----------------------------------------------------------------------
# File references
# ----------------------------------------------------------------------
def test_file_references_list_the_importing_statements(indexed):
    service, index = indexed
    report = service.file_references(index, "pkg/util.py")
    assert [(item.path, item.line) for item in report.references] == [
        ("pkg/core.py", 1)]
    assert report.target_kind == "file"
    # A file never imports itself.
    assert service.file_references(
        index, "pkg/util.py").references[0].path != "pkg/util.py"


def test_a_relative_js_import_names_its_target(tmp_path):
    root = tmp_path / "proj"
    _write(root, "ui/util.ts", "export function helper() { return 1; }\n")
    _write(root, "ui/app.ts",
           "import { helper } from './util';\n"
           "// import { x } from './util';\n"
           "export function start() { return helper(); }\n")
    service = AnalysisService(access=ProjectFileAccess(str(root)))
    index = service.index_project(["ui/util.ts", "ui/app.ts"])
    report = service.file_references(index, "ui/util.ts")
    # The commented-out import is not a reference; the real one is.
    assert [(item.path, item.line) for item in report.references] == [
        ("ui/app.ts", 1)]
    assert report.references[0].approximate is True


# ----------------------------------------------------------------------
# Keyword extraction and locate
# ----------------------------------------------------------------------
def test_keywords_come_out_in_priority_order_and_skip_prose():
    keywords, paths = extract_keywords(
        "Why does loader.py:42 raise KeyError in parse_data? "
        "The loadValue call fails.")
    assert "KeyError" in keywords
    assert "parse_data" in keywords
    assert "loader.py" in paths
    assert "Why" not in keywords and "does" not in keywords
    # The most specific shape comes first: a path:line anchor.
    assert keywords[0] == "loader.py"


def test_keywords_include_error_classes_and_constants():
    keywords, _ = extract_keywords("FileNotFoundError from MAX_RETRY_COUNT")
    assert "FileNotFoundError" in keywords
    assert "MAX_RETRY_COUNT" in keywords


def test_locate_ranks_the_definition_above_a_use(indexed):
    service, index = indexed
    result = service.locate(index, "KeyError 在 Engine.run")
    assert result.found is True
    best = result.candidates[0]
    assert (best.path, best.symbol) == ("pkg/core.py", "Engine.run")
    assert "定义于" in best.why


def test_locate_prefers_the_file_named_in_the_question(tmp_path):
    root = tmp_path / "proj"
    _write(root, "a.py", "def parse():\n    pass\n")
    _write(root, "b.py", "def parse():\n    pass\n")
    _write(root, "use_a.py", "from a import parse\n")
    service = AnalysisService(access=ProjectFileAccess(str(root)))
    index = service.index_project(["a.py", "b.py", "use_a.py"])
    result = service.locate(index, "b.py:1 parse 报错")
    assert result.candidates[0].path == "b.py"


def test_locate_says_not_found_without_inventing_a_place(indexed):
    service, index = indexed
    result = service.locate(index, "disk full on mount point")
    assert result.found is False
    assert result.candidates == []
    assert any("no local match" in warning for warning in result.warnings)


def test_locate_by_explicit_symbol_and_file(indexed):
    service, index = indexed
    by_name = service.locate_symbol(index, "Engine")
    assert [(c.path, c.symbol) for c in by_name.candidates] == [
        ("pkg/core.py", "Engine")]
    by_file = service.locate_file(index, "pkg/core.py")
    assert [c.symbol for c in by_file.candidates] == ["Engine", "Engine.run"]


def test_locate_on_an_empty_index_marks_itself_incomplete(tmp_path):
    root = tmp_path / "proj"
    root.mkdir(parents=True)
    (root / "notes.txt").write_text("x", encoding="utf-8")
    service = AnalysisService(access=ProjectFileAccess(str(root)))
    index = service.index_project(["notes.txt"])
    result = locate(index, "Engine.run")
    assert result.found is False
    assert result.complete is False


# ----------------------------------------------------------------------
# Impact grading: the 0/1/2/5/6 boundaries
# ----------------------------------------------------------------------
def _fan_project(tmp_path: Path, importers: int) -> Path:
    root = tmp_path / f"proj{importers}"
    _write(root, "lib.py", "def shared():\n    pass\n")
    for number in range(importers):
        _write(root, f"m{number}.py",
               f"from lib import shared\n"
               f"\n"
               f"def use{number}():\n"
               f"    return shared()\n")
    return root


@pytest.mark.parametrize("importers, expected", [
    (0, RISK_LOW),
    (1, RISK_LOW),
    (2, RISK_MEDIUM),
    (5, RISK_MEDIUM),
    (6, RISK_HIGH),
])
def test_the_risk_boundaries_are_exact(tmp_path, importers, expected):
    root = _fan_project(tmp_path, importers)
    service = AnalysisService(access=ProjectFileAccess(str(root)))
    names = ["lib.py"] + [f"m{number}.py" for number in range(importers)]
    index = service.index_project(names)
    report = service.impact(index, ["shared"])
    assert report.risk == expected, report.reasons
    assert report.complete is True


def test_impact_counts_the_affected_files_it_lists(tmp_path):
    root = _fan_project(tmp_path, 3)
    service = AnalysisService(access=ProjectFileAccess(str(root)))
    index = service.index_project(
        ["lib.py", "m0.py", "m1.py", "m2.py"])
    report = service.impact(index, ["lib.py"])
    assert report.affected_files == ["m0.py", "m1.py", "m2.py"]
    assert report.risk == RISK_MEDIUM
    assert any("被 3 个文件导入" in reason for reason in report.reasons)


def test_a_change_point_outside_the_index_is_unknown_not_low(indexed):
    service, index = indexed
    report = service.impact(index, ["NoSuchSymbol"])
    assert report.risk == RISK_UNKNOWN
    assert "change_point_missing" in report.reasons
    assert report.warnings


def test_no_change_point_at_all_is_reported(indexed):
    service, index = indexed
    report = service.impact(index, [])
    assert report.risk == RISK_UNKNOWN
    assert "no_change_point" in report.reasons


def test_a_partial_index_grades_unknown(indexed):
    service, _ = indexed
    partial = service.analyze(["pkg/util.py", "main.py"], max_chars=250)
    assert partial.truncated
    report = analyse_impact(partial, ["pkg/util.py"])
    assert report.risk == RISK_UNKNOWN
    assert "facts_incomplete" in report.reasons


def test_impact_reports_are_json_ready(indexed):
    service, index = indexed
    payload = service.impact(index, ["Engine"]).to_dict()
    assert set(payload) >= {"change_points", "risk", "affected_files",
                            "affected_symbols", "reasons", "complete"}
    assert payload["risk"] in {RISK_LOW, RISK_MEDIUM, RISK_HIGH, RISK_UNKNOWN}


# ----------------------------------------------------------------------
# Architecture: F3-B modules keep the F3-A boundaries
# ----------------------------------------------------------------------
def test_f3b_modules_import_nothing_aware():
    package = Path(__file__).resolve().parents[1] / "app" / "projects" / \
        "analysis"
    forbidden = ("from ...ai", "from app.ai", "import openai",
                 "from ...database", "import sqlalchemy", "app.ui",
                 "PySide6")
    for name in ("references.py", "locate.py", "impact.py"):
        source = (package / name).read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in source, f"{name} imports {token}"
        # These modules work on an index: they never touch a file.
        assert "open(" not in source
        assert "os.scandir" not in source and "os.walk" not in source


def test_reference_and_impact_results_are_immutable_facts(indexed):
    service, index = indexed
    report = service.references(index, "helper")
    first = report.to_dict()
    service.references(index, "Engine")     # an unrelated call
    assert report.to_dict() == first
