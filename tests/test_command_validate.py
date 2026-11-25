"""Pure local validation of command requests (Task F4-B1).

Every case here is a pure function call: no process, no file, no clock.
The matrix follows the task's required cases — legal git commands,
non-whitelisted subcommands, dangerous options, injection, illegal cwd,
path traversal, illegal environment variables, timeout bounds, the fixed
Python entry, and the AI/Python refusals.
"""
from __future__ import annotations

import pytest

from app.projects.command_runs.exceptions import ArgumentError
from app.projects.command_runs.models import (
    CODE_AI_PROPOSAL_REFUSED, CODE_ARG_INJECTION, CODE_ARG_NOT_ALLOWED,
    CODE_BAD_CWD, CODE_BAD_ENV, CODE_BAD_TIMEOUT, CODE_COMMAND_NOT_ALLOWED,
    CODE_CWD_ESCAPE, CODE_EXECUTABLE_UNKNOWN, CODE_PROGRAM_UNKNOWN,
    DEFAULT_TIMEOUT_SECONDS, MAX_TIMEOUT_SECONDS, MIN_TIMEOUT_SECONDS,
    ORIGIN_AI, ORIGIN_USER, RISK_HIGH, RISK_LOW, RISK_MAX_AI, RISK_MEDIUM,
    CommandRequest,
)
from app.projects.command_runs.validate import (
    ENV_WHITELIST, check_args, check_cwd, check_environment, check_timeout,
    validate_request,
)

ROOT = r"D:\work\demo"


def _request(program: str, args=(), *, cwd: str = ".", origin: str =
             ORIGIN_USER, timeout=None, env=(), project_id: int = 1):
    return CommandRequest(program=program, args=tuple(args), cwd=cwd,
                          origin=origin, timeout_seconds=timeout,
                          env=tuple(env), project_id=project_id)


def _codes(report):
    return set(report.codes)


# ----------------------------------------------------------------------
# Legal git commands
# ----------------------------------------------------------------------
@pytest.mark.parametrize("args", [
    ("status", "--short"),
    ("log", "-n5", "--oneline"),
    ("rev-parse", "--abbrev-ref", "HEAD"),
    ("branch", "--list"),
    ("remote", "-v"),
    ("rev-list", "--count", "HEAD"),
])
def test_a_user_git_read_only_command_is_allowed(args):
    report = validate_request(_request("git", args), project_root=ROOT)
    assert report.allowed is True
    assert report.codes == ()
    assert report.spec is not None
    assert report.spec.program == "git"
    assert report.spec.argv == args
    assert report.spec.cwd == "."


def test_the_spec_records_the_unproven_executable_as_a_note():
    report = validate_request(_request("git", ["status"]), project_root=ROOT)
    assert report.allowed is True
    assert CODE_EXECUTABLE_UNKNOWN in report.notes
    assert report.spec.executable.endswith("git.exe")


def test_the_root_directory_grades_medium_and_a_subdirectory_low():
    at_root = validate_request(_request("git", ["status"]),
                               project_root=ROOT)
    in_sub = validate_request(_request("git", ["status"], cwd="app/"),
                              project_root=ROOT)
    assert at_root.risk == RISK_MEDIUM
    assert in_sub.risk == RISK_LOW


def test_an_explicit_executable_resolution_is_carried_into_the_spec():
    resolved = r"C:\Program Files\Git\cmd\git.exe"
    report = validate_request(_request("git", ["status"]),
                              project_root=ROOT, executable=resolved)
    assert report.allowed and report.spec.executable == resolved
    assert CODE_EXECUTABLE_UNKNOWN not in report.notes


# ----------------------------------------------------------------------
# Non-whitelisted programs and subcommands
# ----------------------------------------------------------------------
@pytest.mark.parametrize("program", ["cmd", "powershell", "pwsh", "bash",
                                     "sh", "zsh", "wsl", "node", "python3",
                                     "ruby", "perl"])
def test_a_program_outside_the_catalog_is_refused(program):
    report = validate_request(_request(program, ["-c", "x"]),
                              project_root=ROOT)
    assert report.allowed is False
    assert CODE_PROGRAM_UNKNOWN in _codes(report)


@pytest.mark.parametrize("subcommand", ["clean", "push", "reset", "commit",
                                        "checkout", "config", "fetch"])
def test_a_writing_git_subcommand_is_refused(subcommand):
    report = validate_request(_request("git", [subcommand]),
                              project_root=ROOT)
    assert report.allowed is False
    assert CODE_ARG_NOT_ALLOWED in _codes(report)


@pytest.mark.parametrize("option", ["--output=x", "-c", "--exec-path=/tmp",
                                    "--git-dir=/tmp", "--work-tree=/tmp"])
def test_dangerous_git_options_are_refused(option):
    report = validate_request(_request("git", ["status", option]),
                              project_root=ROOT)
    assert report.allowed is False
    assert CODE_ARG_NOT_ALLOWED in _codes(report)


# ----------------------------------------------------------------------
# Injection
# ----------------------------------------------------------------------
@pytest.mark.parametrize("value", ["a;b", "a|b", "a&&b", "a>b", "$(id)",
                                   "`id`", "a${X}", "a\nb", "a\x00b"])
def test_injection_attempts_are_refused(value):
    report = validate_request(_request("git", ["log", value]),
                              project_root=ROOT)
    assert report.allowed is False
    assert CODE_ARG_INJECTION in _codes(report)


def test_a_script_or_executable_argument_is_refused():
    report = validate_request(_request("git", ["log", "run.bat"]),
                              project_root=ROOT)
    assert report.allowed is False
    assert CODE_ARG_NOT_ALLOWED in _codes(report)


def test_a_bare_string_is_never_accepted_as_an_argument_list():
    with pytest.raises(ArgumentError):
        check_args("status --short", object())


def test_a_non_string_argument_is_an_api_misuse():
    with pytest.raises(ArgumentError):
        check_args(["status", 1], object())


# ----------------------------------------------------------------------
# Working directory and path traversal
# ----------------------------------------------------------------------
@pytest.mark.parametrize("cwd", ["..", "../outside", "app/../../x",
                                 "a/../../.."])
def test_a_cwd_that_escapes_is_refused(cwd):
    assert check_cwd(cwd) == (CODE_CWD_ESCAPE,)
    report = validate_request(_request("git", ["status"], cwd=cwd),
                              project_root=ROOT)
    assert report.allowed is False


@pytest.mark.parametrize("cwd", [r"C:\Windows", "/etc", "~/home",
                                 "\\\\server\\share", "", "   ",
                                 ".git", "node_modules"])
def test_an_absolute_empty_or_ignored_cwd_is_refused(cwd):
    assert check_cwd(cwd) == (CODE_BAD_CWD,)


@pytest.mark.parametrize("cwd", [".", "./", "app", "app/ui",
                                 "tests/unit"])
def test_a_relative_inside_cwd_is_accepted(cwd):
    assert check_cwd(cwd) == ()


# ----------------------------------------------------------------------
# Environment
# ----------------------------------------------------------------------
def test_the_whitelist_excludes_every_secret_shaped_name():
    for name in ENV_WHITELIST:
        for hint in ("KEY", "TOKEN", "SECRET", "PASSWORD"):
            assert hint not in name.upper() or name == "OPENSSL_CONF"


@pytest.mark.parametrize("name,value", [
    ("OPENAI_API_KEY", "sk-x"),
    ("DEEPSEEK_API_KEY", "x"),
    ("GITHUB_TOKEN", "x"),
    ("HTTPS_PROXY", "http://evil"),
    ("PATHEXT", ".BAT"),
    ("COMSPEC", "cmd.exe"),
    ("PYTHONPATH", "evil"),
    ("LD_PRELOAD", "x"),
    ("bad name", "x"),
])
def test_illegal_environment_variables_are_refused(name, value):
    codes, accepted = check_environment(((name, value),))
    assert codes == (CODE_BAD_ENV,)
    assert accepted == ()


@pytest.mark.parametrize("name,value", [
    ("PYTHONIOENCODING", "utf-8"),
    ("GIT_TERMINAL_PROMPT", "0"),
    ("LC_ALL", "C.UTF-8"),
    ("NO_COLOR", "1"),
])
def test_allowed_environment_variables_with_allowed_values_pass(name, value):
    codes, accepted = check_environment(((name, value),))
    assert codes == ()
    assert accepted == ((name, value),)


def test_an_allowed_name_with_a_redirecting_value_is_refused():
    assert check_environment((("PYTHONIOENCODING", "utf-8\nX=1"),))[0] == \
        (CODE_BAD_ENV,)


def test_an_ai_request_citing_any_environment_is_refused():
    report = validate_request(_request(
        "git", ["status"], origin=ORIGIN_AI,
        env=(("NO_COLOR", "1"),)), project_root=ROOT)
    assert report.allowed is False
    assert CODE_AI_PROPOSAL_REFUSED in _codes(report)


# ----------------------------------------------------------------------
# Timeout bounds
# ----------------------------------------------------------------------
@pytest.mark.parametrize("value,ok", [
    (None, True),
    (MIN_TIMEOUT_SECONDS, True),
    (DEFAULT_TIMEOUT_SECONDS, True),
    (MAX_TIMEOUT_SECONDS, True),
    (MIN_TIMEOUT_SECONDS - 1, False),
    (MAX_TIMEOUT_SECONDS + 1, False),
    (0, False),
    (-1, False),
    (True, False),
    (1.5, False),
    ("30", False),
])
def test_timeout_bounds(value, ok):
    codes, seconds = check_timeout(value, None)
    assert (codes == ()) is ok
    if not ok:
        assert codes == (CODE_BAD_TIMEOUT,)


def test_a_timeout_out_of_bounds_refuses_the_plan():
    report = validate_request(_request("git", ["status"], timeout=600),
                              project_root=ROOT)
    assert report.allowed is False
    assert CODE_BAD_TIMEOUT in _codes(report)


# ----------------------------------------------------------------------
# Python: the fixed pytest entry, and every arbitrary form refused
# ----------------------------------------------------------------------
def test_the_fixed_pytest_entry_is_allowed_for_a_user():
    report = validate_request(_request("python_pytest"), project_root=ROOT)
    assert report.allowed is True
    assert report.spec.executable == r"D:\work\demo\.venv\Scripts\python.exe"
    assert report.spec.argv == ("-X", "utf8", "-I", "-m", "pytest", "-p",
                                "no:cacheprovider")


def test_pytest_needs_a_project_root_to_name_an_interpreter():
    report = validate_request(_request("python_pytest"), project_root=None)
    assert report.allowed is False
    assert CODE_PROGRAM_UNKNOWN in _codes(report)


@pytest.mark.parametrize("args", [
    ("-c", "import os"),
    ("-m", "http.server"),
    ("-m", "unittest"),
    ("-u", "-m", "pytest"),
    ("-p", "no:cacheprovider", "tests/"),
    ("script.py",),
])
def test_pytest_takes_no_extra_arguments_at_all(args):
    report = validate_request(_request("python_pytest", args),
                              project_root=ROOT)
    assert report.allowed is False
    assert CODE_ARG_NOT_ALLOWED in _codes(report)


@pytest.mark.parametrize("origin", [ORIGIN_USER, ORIGIN_AI])
def test_python_c_is_refused_for_everybody(origin):
    report = validate_request(
        _request("python", ("-c", "print(1)"), origin=origin),
        project_root=ROOT)
    assert report.allowed is False
    if origin == ORIGIN_USER:
        assert CODE_COMMAND_NOT_ALLOWED in _codes(report)
    else:
        assert CODE_AI_PROPOSAL_REFUSED in _codes(report)


@pytest.mark.parametrize("args", [
    ("-m", "pytest"),
    ("script.py",),
    ("-u", "script.py"),
    (),
])
def test_the_bare_python_entry_is_refused_for_a_user(args):
    report = validate_request(_request("python", args), project_root=ROOT)
    assert report.allowed is False
    assert CODE_COMMAND_NOT_ALLOWED in _codes(report)


# ----------------------------------------------------------------------
# AI proposals: git read-only yes, everything else no
# ----------------------------------------------------------------------
@pytest.mark.parametrize("args", [
    ("status", "--short"),
    ("log", "-n5", "--oneline"),
    ("rev-parse", "--abbrev-ref", "HEAD"),
    ("branch", "--list"),
    ("remote", "-v"),
    ("rev-list", "--left-right", "--count", "@{u}...HEAD"),
])
def test_a_legal_read_only_git_proposal_is_allowed(args):
    report = validate_request(
        _request("git", args, origin=ORIGIN_AI), project_root=ROOT)
    assert report.allowed is True
    assert report.spec is not None
    assert report.spec.argv == tuple(args)
    assert report.risk == RISK_MEDIUM
    assert report.risk_ceiling == RISK_MAX_AI


@pytest.mark.parametrize("args", [
    ("clean", "-fdx"),
    ("push",),
    ("status", "--output=x"),
    ("log", "a;b"),
    ("status", "-c"),
])
def test_an_illegal_git_proposal_is_refused_by_the_same_grammar(args):
    report = validate_request(
        _request("git", args, origin=ORIGIN_AI), project_root=ROOT)
    assert report.allowed is False
    assert report.risk_ceiling == RISK_MAX_AI


def test_an_ai_proposal_escaping_the_project_is_refused():
    report = validate_request(
        _request("git", ["status"], cwd="..", origin=ORIGIN_AI),
        project_root=ROOT)
    assert report.allowed is False


@pytest.mark.parametrize("program,args,code", [
    ("python", ("status",), CODE_AI_PROPOSAL_REFUSED),
    ("python", ("-c", "x"), CODE_AI_PROPOSAL_REFUSED),
    ("python_pytest", (), CODE_AI_PROPOSAL_REFUSED),
    ("cmd", ("/c", "dir"), CODE_PROGRAM_UNKNOWN),
    ("powershell", ("-Command", "x"), CODE_PROGRAM_UNKNOWN),
])
def test_an_ai_proposal_of_python_pytest_or_a_shell_is_refused(
        program, args, code):
    report = validate_request(
        _request(program, args, origin=ORIGIN_AI), project_root=ROOT)
    assert report.allowed is False
    assert code in _codes(report)


def test_an_ai_request_cannot_choose_its_own_timeout():
    report = validate_request(
        _request("git", ["status"], origin=ORIGIN_AI, timeout=60),
        project_root=ROOT)
    assert report.allowed is False
    assert CODE_AI_PROPOSAL_REFUSED in _codes(report)


@pytest.mark.parametrize("pair", [
    (("NO_COLOR", "1"),),
    (("PATH", "C:/tmp"),),
])
def test_an_ai_request_cannot_cite_an_environment_variable(pair):
    report = validate_request(
        _request("git", ["status"], origin=ORIGIN_AI, env=pair),
        project_root=ROOT)
    assert report.allowed is False
    assert CODE_AI_PROPOSAL_REFUSED in _codes(report)


def test_a_user_request_has_no_ceiling():
    report = validate_request(_request("git", ["status"]),
                              project_root=ROOT)
    assert report.risk_ceiling is None


def test_the_ai_cap_is_recorded_when_local_risk_would_exceed_it():
    # A refused hazard (low floor raised to medium/high) under an AI origin
    # must be capped at medium, and the cap itself is noted.
    report = validate_request(
        _request("git", ["log", "a;b"], origin=ORIGIN_AI), project_root=ROOT)
    assert report.allowed is False
    assert report.risk <= RISK_MAX_AI
    assert report.risk == RISK_MAX_AI


def test_risk_is_never_lowered_by_a_clean_argument_list():
    # A refused request keeps its graded risk (the entry floor at least).
    report = validate_request(_request("cmd", ["/c", "echo"]),
                              project_root=ROOT)
    assert report.allowed is False
    assert report.risk == RISK_HIGH


# ----------------------------------------------------------------------
# Report invariants
# ----------------------------------------------------------------------
def test_an_allowed_report_carries_a_spec_and_no_codes():
    report = validate_request(_request("git", ["status"]),
                              project_root=ROOT)
    assert report.allowed and report.spec is not None and not report.codes
    assert report.primary_code == ""


def test_a_refused_report_carries_its_first_code_as_primary():
    report = validate_request(_request("git", ["clean"]),
                              project_root=ROOT)
    assert report.allowed is False
    assert report.primary_code == report.codes[0]


def test_identical_requests_produce_identical_spec_hashes():
    first = validate_request(_request("git", ["status"]), project_root=ROOT)
    second = validate_request(_request("git", ["status"]),
                              project_root=ROOT)
    assert first.spec.spec_hash == second.spec.spec_hash


def test_any_difference_changes_the_spec_hash():
    base = validate_request(_request("git", ["status"]), project_root=ROOT)
    changed = validate_request(_request("git", ["status", "--short"]),
                               project_root=ROOT)
    moved = validate_request(_request("git", ["status"], cwd="app"),
                             project_root=ROOT)
    timed = validate_request(_request("git", ["status"], timeout=45),
                             project_root=ROOT)
    hashes = {base.spec.spec_hash, changed.spec.spec_hash,
              moved.spec.spec_hash, timed.spec.spec_hash}
    assert len(hashes) == 4
