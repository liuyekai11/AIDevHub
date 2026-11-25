"""Task F3-A: the local structure layer.

Two halves:

* the extractors, driven on text only (no file access at all) — Python
  through ``ast``, the other languages through F2's definition rules;
* :class:`AnalysisService`, driven against a real temporary project, where
  every byte must come through F2's :class:`ProjectFileAccess` and every
  refusal must surface as a *skipped* entry, never as an exception.

The one architectural rule this file pins down as code: the analysis layer
must not import the AI layer, the database or the UI, and must not open
files by path.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.projects import file_access as fa
from app.projects.analysis import (
    AnalysisService,
    FileStructure,
    StructureBudget,
    extract_python,
    extract_regex,
    is_python,
    suffix_of,
    supports,
)
from app.projects.analysis.models import (
    CODE_CLASS,
    CODE_FUNCTION,
    TRUNCATED_FILE_CONTENT,
    ImportEdge,
)
from app.projects.file_access import FileAccessError, ProjectFileAccess


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _kinds(structure: FileStructure):
    return [(symbol.qualname, symbol.kind, symbol.line,
             symbol.end_line, symbol.parent) for symbol in structure.symbols]


# ----------------------------------------------------------------------
# Suffix helpers
# ----------------------------------------------------------------------
def test_suffix_and_support_follow_the_f2_rule_set():
    assert suffix_of("a/b/C.PY") == ".py"
    assert suffix_of("Makefile") == ""
    assert suffix_of("a/b.tar.gz") == ".gz"
    assert is_python("x.pyw")
    assert supports("x.ts") and supports("x.cs") and supports("x.py")
    assert not supports("README.md")
    assert not supports("Makefile")


# ----------------------------------------------------------------------
# Python: ast is exact where the F2 regex is not
# ----------------------------------------------------------------------
def test_python_definitions_carry_qualname_parent_and_lines():
    text = (
        "import os\n"
        "from . import util as u\n"
        "from pkg.sub import thing\n"
        "\n"
        "class Loader:\n"
        "    @staticmethod\n"
        "    def parse(text):\n"
        "        def helper():\n"
        "            pass\n"
        "        return helper\n"
        "\n"
        "    async def load(self):\n"
        "        pass\n"
        "\n"
        "def run():\n"
        "    return Loader.parse('')\n"
    )
    structure = extract_python("pkg/loader.py", text)
    assert structure.parse == "ast"
    assert not structure.approximate
    assert _kinds(structure) == [
        ("Loader", CODE_CLASS, 5, 13, None),
        ("Loader.parse", CODE_FUNCTION, 7, 10, "Loader"),
        ("Loader.parse.helper", CODE_FUNCTION, 8, 9, "parse"),
        ("Loader.load", CODE_FUNCTION, 12, 13, "Loader"),
        ("run", CODE_FUNCTION, 15, 16, None),
    ]
    decorators = [symbol.decorators
                  for symbol in structure.symbols if symbol.name == "parse"]
    assert decorators == [("staticmethod",)]


def test_python_imports_keep_module_names_aliases_and_lines():
    text = ("import a.b\n"
            "import c as d\n"
            "from e.f import g\n"
            "from .h import i as j\n")
    structure = extract_python("m.py", text)
    assert structure.imports == [
        ImportEdge(module="a.b", path="m.py", alias="a", line=1),
        ImportEdge(module="c", path="m.py", alias="d", line=2),
        ImportEdge(module="e.f", path="m.py", names=("g",), alias="g",
                   line=3),
        ImportEdge(module=".h", path="m.py", names=("i",), alias="j", line=4),
    ]


def test_text_in_comments_and_strings_is_not_a_definition():
    text = (
        "# class Fake:\n"
        "# def fake():\n"
        "DOC = '''\n"
        "class InString:\n"
        "def in_string():\n"
        "'''\n"
        "class Real:\n"
        "    pass\n"
    )
    structure = extract_python("a.py", text)
    assert [symbol.name for symbol in structure.symbols] == ["Real"]


def test_a_broken_python_file_degrades_and_is_reported():
    structure = extract_python("broken.py", "def (:\n")
    assert structure.parse == "regex"
    assert structure.symbols == []
    assert structure.warnings == ["python_syntax_error: line 1: invalid "
                                  "syntax"]


def test_ast_rejects_what_python_rejects():
    # ``match`` is a real statement in 3.12 and must parse, not degrade.
    structure = extract_python("m.py", "match x:\n    case 1:\n        pass\n")
    assert structure.parse == "ast"


# ----------------------------------------------------------------------
# Other languages: F2 rules, comments filtered, explicitly approximate
# ----------------------------------------------------------------------
def test_typescript_symbols_are_approximate_and_comments_are_ignored():
    text = (
        "// export class Fake {\n"
        "/* export class Bogus {\n"
        "} */\n"
        "export class Real {\n"
        "  run() {}\n"
        "}\n"
        "export function go() {}\n"
        "export const thing = 1;\n"
    )
    structure = extract_regex("ui/app.ts", text)
    assert structure.parse == "regex"
    assert structure.approximate
    # F2's rule set, reused as is: an ``export const`` is a variable; the
    # arrow-function rule only exists for .js/.ts, not .tsx.
    assert [(symbol.name, symbol.kind) for symbol in structure.symbols] == [
        ("Real", CODE_CLASS), ("go", CODE_FUNCTION), ("thing", "variable")]
    assert all(symbol.end_line is None for symbol in structure.symbols)


def test_csharp_class_and_method_rules_are_reused_from_f2():
    text = (
        "public class Player : MonoBehaviour\n"
        "{\n"
        "    [Tooltip(\"speed\")]\n"
        "    public void Move() {}\n"
        "    // public void Fake() {}\n"
        "    private static int Count() { return 0; }\n"
        "}\n"
    )
    structure = extract_regex("Scripts/Player.cs", text)
    found = {symbol.name: symbol.kind for symbol in structure.symbols}
    assert found["Player"] == CODE_CLASS
    assert found["Move"] == "method"      # F2's kind, kept as is
    assert found["Count"] == "method"
    assert "Fake" not in found


def test_a_suffix_without_rules_says_so_instead_of_guessing():
    structure = extract_regex("notes.md", "# class Heading\n")
    assert structure.symbols == []
    assert structure.warnings == ["no_definition_rules"]


# ----------------------------------------------------------------------
# AnalysisService: every byte through F2
# ----------------------------------------------------------------------
@pytest.fixture()
def project(tmp_path):
    root = tmp_path / "proj"
    _write(root, "pkg/loader.py",
           "class Loader:\n"
           "    def parse(self):\n"
           "        pass\n"
           "\n"
           "def run():\n"
           "    return Loader().parse()\n")
    _write(root, "pkg/broken.py", "def (:\n")
    _write(root, "app.js", "export function start() {}\n")
    _write(root, "README.md", "hello\n")
    _write(root, "node_modules/lib.js", "export function hidden() {}\n")
    _write(root, "big.py", "x = 1\n" + "# pad\n" * 60_000)
    (root / "blob.py").write_bytes(b"X = 1\x00\x01\x02")
    return root


def test_service_reads_through_f2_and_records_refusals_as_skips(project):
    access = ProjectFileAccess(str(project))
    service = AnalysisService(access=access)
    index = service.analyze([
        "pkg/loader.py", "app.js", "README.md", "node_modules/lib.js",
        "big.py", "blob.py", "pkg/loader.py", "",
    ])
    assert [summary.path for summary in index.files] == [
        "pkg/loader.py", "app.js"]
    assert index.analyzed == 2
    skipped = {item.path: item.code for item in index.skipped}
    assert skipped == {
        "README.md": "no_definition_rules",
        "node_modules/lib.js": "file_unreadable",
        "big.py": "file_too_large",
        "blob.py": "binary_file",
    }
    details = {item.path: item.detail for item in index.skipped}
    assert details["big.py"] == "file_too_large"
    assert details["node_modules/lib.js"] == "ignored_path"


def test_service_output_is_json_ready_and_ordered(project):
    service = AnalysisService(access=ProjectFileAccess(str(project)))
    index = service.analyze(["app.js", "pkg/loader.py"])
    assert [summary.path for summary in index.files] == [
        "app.js", "pkg/loader.py"]
    payload = index.to_dict()
    assert payload["analyzed"] == 2
    assert payload["files"][1]["parse"] == "ast"
    assert payload["files"][0]["approximate"] is True
    assert isinstance(payload["files"][1]["symbols"][0], dict)
    assert payload["truncated"] is False and payload["chars_used"] > 0


def test_a_truncated_read_is_marked_on_the_file(project):
    # A structure pass reads a named file whole by default (the F3-B
    # decision: up to 256 KiB); ``full_reads=False`` keeps F2's own
    # 20 000-character default, and a read cut there is marked as such.
    service = AnalysisService(
        access=ProjectFileAccess(str(project), max_text_chars=64),
        full_reads=False)
    index = service.analyze(["pkg/loader.py"])
    assert index.truncated
    assert index.truncated_reason == TRUNCATED_FILE_CONTENT
    assert TRUNCATED_FILE_CONTENT in index.files[0].warnings


def test_a_named_file_is_read_whole_by_default(project):
    service = AnalysisService(
        access=ProjectFileAccess(str(project), max_text_chars=64))
    assert service.read_chars == fa.DEFAULT_MAX_FILE_BYTES == 256 * 1024
    index = service.analyze(["pkg/loader.py"])
    assert not index.truncated
    assert index.files[0].parse == "ast"
    # The allowance is per *read*, never a raise of F2's file ceiling: a
    # file F2 refuses for its size still lands in ``skipped``.
    assert AnalysisService(
        access=ProjectFileAccess(str(project), max_file_bytes=32)
    ).read_chars == 32


def test_char_budget_stops_the_pass_and_names_the_limit(project):
    exact = AnalysisService(access=ProjectFileAccess(str(project)))
    first = exact.analyze(["pkg/loader.py"])
    used = first.chars_used
    assert used > 0
    # A file that exactly fills the budget is analysed; the index is still
    # marked partial (a limit was reached), never claimed complete.
    tight = exact.analyze(["pkg/loader.py"], max_chars=used)
    assert tight.analyzed == 1
    assert tight.truncated and tight.truncated_reason == "chars"
    assert tight.skipped == []
    # The budget is a ceiling on the whole pass, not a per-file allowance:
    # a pass that stops at ``max_chars`` says so.
    assert tight.chars_used <= used


def test_a_file_over_the_char_budget_is_skipped_by_name(project):
    service = AnalysisService(access=ProjectFileAccess(str(project)))
    one = service.analyze(["pkg/loader.py"])
    assert one.analyzed == 1
    # Room for the first file, not for a second one: the second is named
    # in ``skipped`` and the pass stops there.
    tight = service.analyze(["pkg/loader.py", "app.js"],
                            max_chars=one.chars_used)
    assert [summary.path for summary in tight.files] == ["pkg/loader.py"]
    assert [(item.path, item.code) for item in tight.skipped] == [
        ("app.js", "structure_budget")]
    assert tight.truncated and tight.truncated_reason == "chars"
    # A budget smaller than any single file reports that file by name.
    tiny = service.analyze(["pkg/loader.py"], max_chars=1)
    assert tiny.analyzed == 0
    assert [(item.path, item.code) for item in tiny.skipped] == [
        ("pkg/loader.py", "structure_budget")]
    assert tiny.truncated and tiny.truncated_reason == "chars"


def test_file_budget_stops_the_pass_and_names_the_limit(project):
    service = AnalysisService(
        access=ProjectFileAccess(str(project)),
        budget=StructureBudget(max_chars=10_000, max_files=1))
    index = service.analyze(["pkg/loader.py", "app.js"])
    assert index.analyzed == 1
    assert index.chars_used < 10_000
    assert index.truncated and index.truncated_reason == "files"


def test_analyze_text_never_bypasses_the_size_ceiling(project):
    service = AnalysisService(access=ProjectFileAccess(
        str(project), max_file_bytes=32))
    with pytest.raises(FileAccessError) as caught:
        service.analyze_text("x.py", "x = 1\n" * 100)
    assert caught.value.code == "file_too_large"
    assert service.analyze_text("x.py", "x = 1\n").parse == "ast"


def test_an_empty_request_is_an_empty_index(project):
    index = AnalysisService(
        access=ProjectFileAccess(str(project))).analyze([])
    assert index.files == [] and index.skipped == []
    assert index.truncated is False


# ----------------------------------------------------------------------
# Architecture: no AI, no database, no UI, no direct file opening
# ----------------------------------------------------------------------
def test_analysis_layer_imports_only_the_standard_library_and_f2():
    package = Path(__file__).resolve().parents[1] / "app" / "projects" / \
        "analysis"
    forbidden = ("from ...ai", "from app.ai", "import openai",
                 "from ...database", "import sqlalchemy", "app.ui",
                 "PySide6")
    for module in sorted(package.glob("*.py")):
        source = module.read_text(encoding="utf-8")
        for name in forbidden:
            assert name not in source, f"{module.name} imports {name}"
    service = (package / "service.py").read_text(encoding="utf-8")
    # The service must not open files itself; every read goes through F2.
    assert "open(" not in service
    assert "os.scandir" not in service and "os.walk" not in service


def test_the_service_uses_the_injected_f2_reader(project):
    access = ProjectFileAccess(str(project))
    service = AnalysisService(access=access)
    assert service.access is access
    assert service.budget.max_chars == 20_000
    assert fa.DEFAULT_MAX_FILE_BYTES == 256 * 1024
