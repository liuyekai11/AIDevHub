"""Pure local validation of a command request (Task F4-B1).

Everything here is a **pure function**: same inputs, same
:class:`~.models.ValidationReport`, no file system access, no process, no
network, no clock. Whether the executable or the working directory
actually *is* what the text says is the identity layer's question
(:mod:`.identity`, later task); this module answers "may it be asked for
at all, and how dangerous would it be".

Rules, in the order they are applied (the first refusal wins, but every
independent refusal is collected so the GUI can list them):

1. the program key must exist in the catalog and not be a refusal marker;
2. the argument list must satisfy the entry's grammar (and the grammar
   never sees a string: arguments are elements);
3. the working directory must be a relative path that stays inside the
   project, without ``..``, links cannot be judged here, and not an
   ignored directory;
4. the timeout must be an integer inside ``[5, 120]``;
5. environment values, if a caller passes any, must use the variable-name
   whitelist — the executor builds the environment from the whitelist,
   never from the caller;
6. risk = entry floor, raised (never lowered) by directory and checks;
7. an AI-originated request may propose only a catalog entry whose
   ``propose_origin`` is ``"ai"`` (first version: ``git``), passes the very
   same grammar, and carries no timeout or environment of its own (either
   one is ``command_ai_proposal_refused``); it can never grade above
   ``RISK_MAX_AI``. An accepted AI proposal is still only a ``draft`` plan:
   the user confirms and authorizes it, and nothing runs before that.

The function is total: malformed *values* become refusal codes; a
malformed *call* (``args`` given as a bare string) is an ``ArgumentError``
— a string is never accepted where an argument list is expected, so a
caller can never accidentally hand over "a", " " joined syntax.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

from .catalog import (
    INJECTION_CHARS, ProgramEntry, entry_for,
)
from .exceptions import ArgumentError
from .models import (
    CODE_AI_PROPOSAL_REFUSED, CODE_AI_CAP_RAISED, CODE_ARG_INJECTION,
    CODE_ARG_NOT_ALLOWED, CODE_BAD_CWD, CODE_BAD_ENV, CODE_BAD_TIMEOUT,
    CODE_COMMAND_NOT_ALLOWED, CODE_CWD_ESCAPE, CODE_EXECUTABLE_UNKNOWN,
    CODE_PROGRAM_UNKNOWN, DEFAULT_TIMEOUT_SECONDS, MAX_TIMEOUT_SECONDS,
    MAX_TIMEOUT_SECONDS as _MAX_T, MIN_TIMEOUT_SECONDS, ORIGIN_AI,
    RISK_HIGH, RISK_LOW, RISK_MAX_AI, RISK_MEDIUM, CommandRequest,
    CommandSpec, ValidationReport, cap_risk, raise_risk,
)

#: Directory names that hold generated output rather than project work —
#: the same stand-in list the write layer refuses, kept as data here so the
#: validator stays free of file system access.
IGNORED_DIRECTORIES: Tuple[str, ...] = (
    ".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv",
    ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".idea", ".vscode",
    "dist", "build", ".next", ".gradle", "target", ".cache", ".eggs",
    "htmlcov", ".hypothesis")

#: Environment names the executor may set. Anything else a caller passes
#: is refused; the AI never passes values at all.
ENV_WHITELIST: Tuple[str, ...] = (
    "PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE",
    "PYTHONIOENCODING", "PYTHONUTF8", "PYTHONDONTWRITEBYTECODE",
    "PYTHONPYCACHEPREFIX", "LANG", "LC_ALL", "LC_CTYPE",
    "GIT_TERMINAL_PROMPT", "GIT_OPTIONAL_LOCKS", "GIT_PAGER", "PAGER",
    "TERM", "COLUMNS", "LINES", "NO_COLOR", "CI")

#: Values refused for the names above when the caller supplies them: a
#: value for ``PATH`` or a proxy is a way to redirect what runs.
_ENV_ALLOWED_VALUES: Dict[str, Tuple[str, ...]] = {
    "PYTHONIOENCODING": ("utf-8", "utf8", "utf-8:replace"),
    "PYTHONUTF8": ("0", "1"),
    "PYTHONDONTWRITEBYTECODE": ("0", "1"),
    "GIT_TERMINAL_PROMPT": ("0",),
    "GIT_OPTIONAL_LOCKS": ("0",),
    "GIT_PAGER": ("cat",),
    "PAGER": ("cat",),
    "TERM": ("dumb", "xterm-256color"),
    "NO_COLOR": ("1",),
    "CI": ("1", "true"),
    "LANG": ("C.UTF-8", "C", "en_US.UTF-8"),
    "LC_ALL": ("C.UTF-8", "C", "en_US.UTF-8"),
    "LC_CTYPE": ("C.UTF-8", "C"),
}

#: A variable name made of anything but these is refused outright, which
#: also refuses ``OPENAI_API_KEY=x``-style injection by *name* shape.
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")

_SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL",
                 "AUTH", "API", "PROXY", "SSH", "SDK")

_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:|[/\\]|~)")

#: Executable-file extensions refused as *arguments* to git or pytest.
_SCRIPT_SUFFIXES = (".bat", ".cmd", ".ps1", ".sh", ".vbs", ".js", ".pyw",
                    ".exe", ".com")


def _coding_char_set() -> Tuple[str, ...]:
    """Characters refused in any argument value."""
    return INJECTION_CHARS


def check_environment(pairs: Sequence[Tuple[str, str]]
                      ) -> Tuple[Tuple[str, ...], Tuple[Tuple[str, str], ...]]:
    """Split the caller's environment into (refusal codes, accepted pairs).

    A name outside the whitelist, a name shaped like a secret
    (``*KEY*``/``*TOKEN*``/…), or a value outside that name's allowed set
    is refused. Accepted pairs are returned in input order.
    """
    codes = []
    accepted = []
    for item in pairs:
        if not (isinstance(item, tuple) and len(item) == 2):
            codes.append(CODE_BAD_ENV)
            continue
        name, value = item
        if not isinstance(name, str) or not _ENV_NAME.match(name):
            codes.append(CODE_BAD_ENV)
            continue
        upper = name.upper()
        if upper not in ENV_WHITELIST:
            codes.append(CODE_BAD_ENV)
            continue
        if any(hint in upper for hint in _SECRET_HINTS):
            codes.append(CODE_BAD_ENV)
            continue
        if not isinstance(value, str):
            codes.append(CODE_BAD_ENV)
            continue
        allowed = _ENV_ALLOWED_VALUES.get(upper)
        if allowed is not None and value not in allowed:
            codes.append(CODE_BAD_ENV)
            continue
        if any(char in value for char in ("\x00", "\n", "\r")):
            codes.append(CODE_BAD_ENV)
            continue
        accepted.append((upper, value))
    return tuple(codes), tuple(accepted)


def check_args(args: Sequence[str], entry: ProgramEntry) -> Tuple[str, ...]:
    """The argument list against the entry's grammar (pure)."""
    if not isinstance(args, (tuple, list)):
        raise ArgumentError("args must be a sequence of strings, not a "
                            "single string")
    for item in args:
        if not isinstance(item, str):
            raise ArgumentError("every argument must be a str")
    codes = []
    if not entry.allow_extra_args and args:
        # The fixed entry takes no editable arguments at all.
        return (CODE_ARG_NOT_ALLOWED,)
    for item in args:
        if any(char in item for char in _coding_char_set()):
            codes.append(CODE_ARG_INJECTION)
        elif _ABSOLUTE.match(item):
            codes.append(CODE_ARG_NOT_ALLOWED)
        elif item.lower().endswith(_SCRIPT_SUFFIXES):
            codes.append(CODE_ARG_NOT_ALLOWED)
    if codes:
        return tuple(dict.fromkeys(codes))
    if entry.arg_checker is not None:
        verdict = entry.arg_checker(tuple(args))
        if verdict:
            return (verdict,)
    return ()


def check_cwd(cwd: Any) -> Tuple[str, ...]:
    """The working directory as a project-relative, non-escaping path."""
    if not isinstance(cwd, str) or not cwd.strip():
        return (CODE_BAD_CWD,)
    text = cwd.strip()
    if "\x00" in text:
        return (CODE_BAD_CWD,)
    normalised = text.replace("\\", "/")
    if _ABSOLUTE.match(normalised) or normalised.startswith("//"):
        return (CODE_BAD_CWD,)
    parts = [part for part in normalised.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        return (CODE_CWD_ESCAPE,)
    if parts and parts[0].lower() in {name.lower()
                                      for name in IGNORED_DIRECTORIES}:
        return (CODE_BAD_CWD,)
    return ()


def check_timeout(value: Any, entry: Optional[ProgramEntry]) -> Tuple[str, int]:
    """(codes, effective seconds) for a requested timeout."""
    if value is None:
        effective = DEFAULT_TIMEOUT_SECONDS
    elif isinstance(value, bool) or not isinstance(value, int):
        # The second element is the reported one; only the first is a code.
        return (CODE_BAD_TIMEOUT,), DEFAULT_TIMEOUT_SECONDS
    else:
        effective = int(value)
    if effective < MIN_TIMEOUT_SECONDS or effective > MAX_TIMEOUT_SECONDS:
        return (CODE_BAD_TIMEOUT,), effective
    return (), effective


def _directory_risk(cwd: str) -> str:
    """A directory inside the project is low; the root itself is medium.

    Running at the project root may touch more files than a run inside a
    subdirectory, so the root is graded up. (A later task may grade a
    known-output directory up as well once the identity layer reports it.)
    """
    return RISK_LOW if cwd not in ("", ".", "./") else RISK_MEDIUM


def validate_request(request: CommandRequest, *,
                     project_root: Optional[str] = None,
                     executable: Optional[str] = None,
                     ) -> ValidationReport:
    """Validate one request; never raises for a bad *value*.

    ``project_root`` is the registered project path (used only to bind the
    catalog's per-project candidates, a string operation). ``executable``
    is the identity layer's resolution; when ``None`` the report notes
    that the program's path is unproven (``executable_unknown``) and is
    allowed only so the GUI can show a plan — the later executor refuses
    to start an unproven executable.
    """
    if not isinstance(request, CommandRequest):
        raise ArgumentError("request must be a CommandRequest")
    codes = []
    notes = []
    entry = entry_for(request.program, project_root=project_root)
    if entry is None:
        codes.append(CODE_PROGRAM_UNKNOWN)
    elif not entry.candidates and entry.key != "python":
        # python_pytest without a project root has no interpreter to name.
        codes.append(CODE_PROGRAM_UNKNOWN)
    elif entry.key == "python":
        # Explicit refusal for the marker entry; for the AI the dedicated
        # code, for a user "running arbitrary Python is not available".
        codes.append(CODE_AI_PROPOSAL_REFUSED
                     if request.from_ai else CODE_COMMAND_NOT_ALLOWED)

    arg_codes = check_args(request.args, entry) if entry is not None else ()
    codes.extend(arg_codes)
    codes.extend(check_cwd(request.cwd))
    env_codes, env_pairs = check_environment(request.env)
    codes.extend(env_codes)
    timeout_codes, seconds = check_timeout(request.timeout_seconds, entry)
    if request.from_ai and (request.timeout_seconds is not None
                            or request.env):
        # The AI chooses neither the time budget nor the environment.
        codes.append(CODE_AI_PROPOSAL_REFUSED)

    risk = entry.risk if entry is not None else RISK_HIGH
    risk = raise_risk(risk, _directory_risk(request.cwd))
    if arg_codes:
        risk = raise_risk(risk, RISK_MEDIUM)
    ceiling = None
    if request.from_ai:
        ceiling = RISK_MAX_AI
        if risk != cap_risk(risk, ceiling):
            notes.append(CODE_AI_CAP_RAISED)
        risk = cap_risk(risk, ceiling)
        if entry is not None and entry.propose_origin != ORIGIN_AI:
            codes.append(CODE_AI_PROPOSAL_REFUSED)

    # De-duplicate while keeping the first (most specific) occurrence.
    codes = list(dict.fromkeys(codes))
    if codes:
        return ValidationReport(allowed=False, risk=risk, codes=tuple(codes),
                                notes=tuple(notes), risk_ceiling=ceiling)
    if timeout_codes:
        return ValidationReport(allowed=False, risk=risk,
                                codes=timeout_codes, notes=tuple(notes),
                                risk_ceiling=ceiling)

    resolved = executable if executable is not None else (
        _first_candidate(entry))
    if executable is None:
        notes.append(CODE_EXECUTABLE_UNKNOWN)
    argv = tuple(entry.fixed_argv) + tuple(request.args)
    spec = CommandSpec(
        program=entry.key, executable=str(resolved or ""), argv=argv,
        cwd=request.cwd.strip() or ".", env=env_pairs,
        timeout_seconds=min(seconds, entry.effective_timeout)
        if entry.max_timeout_seconds is not None else seconds)
    return ValidationReport(allowed=True, risk=risk, codes=(), notes=tuple(
        notes), risk_ceiling=ceiling, spec=spec)


def _first_candidate(entry: Optional[ProgramEntry]) -> str:
    if entry is None or not entry.candidates:
        return ""
    return entry.candidates[0]


def env_names_text(pairs: Sequence[Tuple[str, str]]) -> str:
    """``A, B`` — the names only, for a confirmation panel."""
    return ", ".join(name for name, _value in pairs)


__all__ = [
    "ENV_WHITELIST", "IGNORED_DIRECTORIES", "check_args", "check_cwd",
    "check_environment", "check_timeout", "env_names_text",
    "validate_request",
]
