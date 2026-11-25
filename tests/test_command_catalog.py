"""The program catalog and each entry's argument grammar (Task F4-B1).

Pure data and pure functions: no file, no process. The cases pin the
grammar the research round fixed — git's six read-only subcommands with
their allow-lists, the refusal-only ``python`` marker, and the fixed
pytest invocation.
"""
from __future__ import annotations

import pytest

from app.projects.command_runs.catalog import (
    FORBIDDEN_GIT_OPTIONS, GIT_ENTRY, PYTEST_ENTRY, PYTEST_FIXED_ARGV,
    PYTHON_ENTRY, ai_proposable_keys, catalog_keys, check_git_args,
    entry_for, project_python_candidates,
)
from app.projects.command_runs.models import (
    CODE_ARG_INJECTION, CODE_ARG_NOT_ALLOWED, CODE_BAD_ARGS,
)


# ----------------------------------------------------------------------
# Catalog shape
# ----------------------------------------------------------------------
def test_the_catalog_names_exactly_the_first_version_programs():
    assert catalog_keys() == ("git", "python", "python_pytest")


def test_only_git_may_be_proposed_by_the_ai():
    assert ai_proposable_keys() == ("git",)
    assert GIT_ENTRY.propose_origin == "ai"


def test_git_proposals_pass_the_same_grammar_and_candidates_are_absolute():
    for candidate in GIT_ENTRY.candidates:
        assert candidate.startswith(("C:\\", "/")), candidate
    assert not any(name.lower() == "git" for name in GIT_ENTRY.candidates)


def test_python_and_pytest_are_user_initiated_only():
    assert PYTHON_ENTRY.propose_origin == "user"
    assert PYTEST_ENTRY.propose_origin == "user"
    assert entry_for("python_pytest").propose_origin == "user"


def test_python_is_a_refusal_marker_with_no_executable():
    assert PYTHON_ENTRY.refusal_only is True
    assert PYTHON_ENTRY.candidates == ()
    assert entry_for("python").key == "python"


def test_an_unknown_key_has_no_entry():
    assert entry_for("cmd") is None
    assert entry_for("powershell") is None
    assert entry_for("bash") is None
    assert entry_for("") is None
    assert entry_for(123) is None


# ----------------------------------------------------------------------
# git grammar: accepted
# ----------------------------------------------------------------------
@pytest.mark.parametrize("args", [
    ("status",),
    ("status", "--short"),
    ("status", "--porcelain=v2", "--branch"),
    ("status", "-sb"),
    ("status", "-z"),
    ("log", "-n5", "--oneline"),
    ("log", "--oneline", "--max-count=10", "HEAD"),
    ("log", "--pretty=%h %s", "--no-color", "--", "HEAD"),
    ("rev-list", "--left-right", "--count", "@{u}...HEAD"),
    ("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"),
    ("rev-parse", "HEAD"),
    ("rev-parse", "--show-toplevel"),
    ("branch", "--list"),
    ("branch", "--show-current"),
    ("remote", "-v"),
    ("remote", "get-url", "--", "origin"),
])
def test_these_git_forms_are_accepted(args):
    assert check_git_args(args) is None


# ----------------------------------------------------------------------
# git grammar: refused
# ----------------------------------------------------------------------
@pytest.mark.parametrize("args", [
    ("clean", "-fdx"),
    ("push",),
    ("reset", "--hard"),
    ("checkout", "--", "."),
    ("config", "user.name", "x"),
    ("commit", "-m", "x"),
    ("clone", "http://example.invalid/repo"),
    ("fetch",),
    ("rm", "file"),
    ("",),
])
def test_non_whitelisted_subcommands_are_refused(args):
    assert check_git_args(args) == CODE_ARG_NOT_ALLOWED


@pytest.mark.parametrize("arg", FORBIDDEN_GIT_OPTIONS)
def test_every_forbidden_git_option_is_refused(arg):
    assert check_git_args(("log", arg)) == CODE_ARG_NOT_ALLOWED


@pytest.mark.parametrize("arg", [
    "-c", "-ccore.pager=more", "--exec-path=C:/tmp", "-C", "-C..",
    "--config-env=X=ENV", "--output=file", "--no-pager",
])
def test_the_other_forms_of_the_same_hazards_are_refused(arg):
    # ``status`` takes none of these; whatever the checker's own reason,
    # the answer must be a refusal, never acceptance.
    assert check_git_args(("status", arg)) == CODE_ARG_NOT_ALLOWED


@pytest.mark.parametrize("arg", [
    "a;b", "a|b", "a&&b", "a>b", "a<b", "$(id)", "`id`", "a`id", "a${X}",
    "a\necho", "a\x00b", "*.py", "?.py",
])
def test_shell_syntax_inside_an_argument_is_refused_as_injection(arg):
    # ``_INJECTION_CHARS`` is checked before the grammar, so any of these
    # is reported as an injection attempt.
    assert check_git_args(("log", arg, "--oneline")) == CODE_ARG_INJECTION


@pytest.mark.parametrize("args", [
    ("log", "--pretty=format:%h"),                 # unbounded format text
    ("log", "-c"),                                 # forbidden option family
    ("status", "some/path"),                       # status takes no path
    ("status", "--untracked-files=weird"),
    ("log", *("HEAD" for _ in range(13))),         # over the bound
    ("branch", "--format=x"),
    ("rev-parse", "--path-format=relative"),
])
def test_out_of_grammar_forms_are_refused(args):
    assert check_git_args(args) == CODE_ARG_NOT_ALLOWED


def test_a_non_string_argument_is_reported_as_bad_args():
    assert check_git_args(("status", 3)) == CODE_BAD_ARGS


def test_an_empty_argument_list_has_no_subcommand():
    assert check_git_args(()) == CODE_ARG_NOT_ALLOWED


# ----------------------------------------------------------------------
# pytest entry
# ----------------------------------------------------------------------
def test_the_pytest_invocation_is_fixed_and_user_only():
    assert PYTEST_FIXED_ARGV == ("-X", "utf8", "-I", "-m", "pytest", "-p",
                                 "no:cacheprovider")
    assert PYTEST_ENTRY.propose_origin == "user"


def test_pytest_candidates_come_from_the_project_venv():
    candidates = project_python_candidates(r"D:\work\proj")
    assert candidates[0] == r"D:\work\proj\.venv\Scripts\python.exe"
    assert any(candidate.endswith("/.venv/bin/python") for candidate in
               candidates)
    bound = entry_for("python_pytest", project_root=r"D:\work\proj")
    assert bound.candidates == candidates


def test_pytest_without_a_project_root_has_no_interpreter_to_name():
    assert project_python_candidates(None) == ()
    assert project_python_candidates("") == ()
    assert entry_for("python_pytest").candidates == ()


def test_no_entry_names_a_windows_store_or_bare_interpreter():
    """The research round's trap: a ``WindowsApps`` shim on PATH."""
    for candidate in project_python_candidates(r"C:\p"):
        assert "WindowsApps" not in candidate
    for candidate in GIT_ENTRY.candidates:
        assert candidate.lower().endswith("git.exe") or \
            candidate.endswith("/git")
