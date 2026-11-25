"""The program catalog: what may run, with which arguments, at which risk.

This module is **data and pure functions**. It never looks at the file
system: an entry says *how* a program's executable would be resolved
(:attr:`ProgramEntry.candidates` — the later identity layer chooses the
first that exists), what argument grammar it accepts, and what a working
directory or timeout means for it. The single exception is
:func:`project_python_candidates`, which turns a project's registered
path into candidate `.venv` interpreter names — a pure string operation.

Shipped entries (first version)
-------------------------------

``git``            read-only subcommands only — the same six the project
                   already runs through :mod:`app.projects.git_analyzer`,
                   with the research round's extra refusals
                   (``-c``, ``--exec-path``, ``--config-env`` …). The AI
                   may propose these six through the same allow-lists;
                   a proposal still only becomes a plan the user confirms.
``python_pytest``  the project's own ``.venv`` interpreter running
                   ``pytest``; user-initiated only, fixed argv
                   (``-X utf8 -I -m pytest -p no:cacheprovider``).

``python`` (the bare interpreter) exists as an entry so that a request
naming it gets the *specific* refusal ``command_ai_proposal_refused`` (or,
for a user, ``command_arg_not_allowed``) instead of a generic "unknown
program": running *arbitrary* Python is outside the first version whether
a user or the model asks.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .models import (
    CODE_AI_PROPOSAL_REFUSED, CODE_ARG_INJECTION, CODE_ARG_NOT_ALLOWED,
    CODE_BAD_ARGS, DEFAULT_TIMEOUT_SECONDS, ORIGIN_AI, RISK_LOW,
    RISK_MEDIUM, max_timeout_for,
)

#: A program key and an argument are text with a bounded alphabet.
_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

#: Characters that mean "this is shell syntax, not an argument". They are
#: refused wherever they appear in an argument: the executor never passes
#: anything to a shell, so their presence is either a mistake or an
#: attempt at injection — both are refused rather than interpreted.
_INJECTION_CHARS: Tuple[str, ...] = (
    "`", "$", "\x00", "\n", "\r", "*", "?", "|", ";", "<", ">")

#: ``git`` options never accepted, whatever their position. Each one
#: either writes, runs another program, or loads configuration: the
#: read-only whitelist names what is allowed, and this list additionally
#: refuses the option *families* that can change git's behaviour.
_GIT_FORBIDDEN_EXACT: Tuple[str, ...] = (
    "--output", "--exec-path", "--work-tree", "--git-dir", "--paginate",
    "-p", "--no-pager", "--pager", "--bare", "--namespace", "--cd",
    "--config-env", "--config", "--pathspec-from-file")
_GIT_FORBIDDEN_PREFIXES: Tuple[str, ...] = (
    "--output=", "--exec-path=", "--work-tree=", "--git-dir=", "--cd=",
    "--config-env=", "--config=", "--pathspec-from-file=")

#: ``git status`` options accepted (letters and the long forms). The
#: short clusters are checked letter by letter.
_STATUS_SHORT = frozenset("sbuv")
_STATUS_LONG: Tuple[str, ...] = (
    "--short", "--branch", "--porcelain", "--porcelain=v1",
    "--porcelain=v2", "--porcelain=1", "--porcelain=2", "--untracked-files",
    "--untracked-files=no", "--untracked-files=normal",
    "--untracked-files=all", "--ignored", "--ignored=no", "--ignored=matching",
    "--ignored=traditional", "--long", "--show-stash", "--no-renames",
    "--renames", "--column", "--no-column", "--ahead-behind",
    "--no-ahead-behind", "--find-renames", "-z")

_LOG_SUBCOMMANDS: Tuple[str, ...] = ("log", "rev-list")

_REF_OR_PATTERN_OK = re.compile(r"^[A-Za-z0-9_./@~^{}=:,+-]+$")


def _is_ref_like(value: str) -> bool:
    """A revision-range argument the option grammar accepts as a value."""
    return bool(value) and not value.startswith("-") and \
        bool(_REF_OR_PATTERN_OK.match(value))


# ----------------------------------------------------------------------
# Program entry
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class ProgramEntry:
    """One program the catalog knows, and its argument grammar.

    ``candidates`` are absolute Windows-style and POSIX-style spellings
    for the executable, in preference order. ``fixed_argv`` is prepended
    to every accepted argument list and is not editable; an entry with
    ``fixed_argv`` and ``no extra arguments`` (``allow_extra_args=False``)
    is a single fixed command. ``propose_origin`` says whether the **AI**
    may propose the program (``"ai"`` ⇒ it may, through the same grammar
    a user request passes; ``"user"`` ⇒ user-initiated only) — it gates
    AI-originated requests only, never a user's.
    """

    key: str
    display_name: str
    candidates: Tuple[str, ...]
    risk: str = RISK_LOW
    propose_origin: str = "user"
    fixed_argv: Tuple[str, ...] = ()
    allow_extra_args: bool = True
    arg_checker: Optional[Any] = None       # Callable[[str], Optional[str]]
    stdin_name: str = "pytest_question.txt"
    answer_started: bool = False
    max_timeout_seconds: Optional[int] = None
    description: str = ""
    #: A marker that exists only to produce a *specific* refusal.
    refusal_only: bool = False
    #: The entry's candidates are filled from the project root per call.
    per_project_candidates: bool = False

    def __post_init__(self) -> None:
        if not _KEY_PATTERN.match(self.key):
            raise TypeError(f"bad program key {self.key!r}")
        if self.risk not in (RISK_LOW, RISK_MEDIUM):
            raise TypeError("a catalog entry's floor risk is low or medium")
        if self.propose_origin not in ("user", "ai"):
            raise TypeError("propose_origin must be 'user' or 'ai'")
        if not self.candidates and not (self.refusal_only
                                        or self.per_project_candidates):
            raise TypeError("a program entry needs at least one candidate")
        if self.max_timeout_seconds is not None and \
                self.max_timeout_seconds < 0:
            raise TypeError("max_timeout_seconds must be non-negative")

    @property
    def effective_timeout(self) -> int:
        """The entry's own upper bound (the entry never authors a time)."""
        limit = self.max_timeout_seconds
        if limit is None:
            return DEFAULT_TIMEOUT_SECONDS
        from .models import MAX_TIMEOUT_SECONDS
        return min(int(limit), MAX_TIMEOUT_SECONDS)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "display_name": self.display_name,
            "candidates": list(self.candidates),
            "risk": self.risk,
            "propose_origin": self.propose_origin,
            "fixed_argv": list(self.fixed_argv),
            "allow_extra_args": self.allow_extra_args,
            "stdin_name": self.stdin_name,
            "max_timeout_seconds": self.max_timeout_seconds,
            "description": self.description,
            "refusal_only": self.refusal_only,
        }


# ----------------------------------------------------------------------
# git — argument grammar
# ----------------------------------------------------------------------
def check_git_args(args: Sequence[str]) -> Optional[str]:
    """Refuse a git argument list; ``None`` means accepted.

    The first element must be an allowed read-only subcommand; the rest is
    checked by that subcommand's own grammar. Order-independent options,
    values attached with ``=``, and ``--`` separating revisions from
    paths are the only shapes accepted.
    """
    if not args:
        return CODE_ARG_NOT_ALLOWED
    sub = args[0]
    if not isinstance(sub, str) or sub not in _GIT_SUBCOMMANDS:
        return CODE_ARG_NOT_ALLOWED
    rest = list(args[1:])
    for item in rest:
        if not isinstance(item, str):
            return CODE_BAD_ARGS
        if any(char in item for char in _INJECTION_CHARS):
            return CODE_ARG_INJECTION
        if "&&" in item:
            return CODE_ARG_INJECTION
        if item in _GIT_FORBIDDEN_EXACT or item.startswith(
                _GIT_FORBIDDEN_PREFIXES):
            return CODE_ARG_NOT_ALLOWED
    if sub == "rev-parse":
        return _check_rev_parse_grammar(rest)
    if sub in ("branch", "remote"):
        return _check_plain_grammar(rest)
    if sub in _LOG_SUBCOMMANDS:
        return _check_log_grammar(rest)
    if sub == "status":
        return _check_status_grammar(rest)
    return CODE_ARG_NOT_ALLOWED


_GIT_SUBCOMMANDS: Tuple[str, ...] = (
    "rev-parse", "status", "branch", "remote", "log", "rev-list")


def _check_rev_parse_grammar(rest: Sequence[str]) -> Optional[str]:
    """``rev-parse``: flags for names and full hashes, never paths.

    ``--path-format``, ``--local-env-vars``, ``--git-dir`` … either print
    private state or resolve a name outside this grammar, so the option
    vocabulary is an explicit allow-list.
    """
    if len(rest) > 6:
        return CODE_ARG_NOT_ALLOWED
    for item in rest:
        if item == "--":
            continue
        if item in ("--abbrev-ref", "--short", "--verify", "--quiet",
                    "--symbolic", "--symbolic-full-name", "--is-inside-work-tree",
                    "--is-inside-git-dir", "--is-bare-repository",
                    "--show-toplevel", "--show-current", "--show-prefix",
                    "--git-common-dir", "--abbrev-commit"):
            continue
        if item.startswith(("--abbrev-ref=", "--symbolic-full-name=",
                            "--abbrev=", "--default=", "--short=",
                            "--verify=")):
            continue
        if _is_ref_like(item):
            continue
        return CODE_ARG_NOT_ALLOWED
    return None


def _check_plain_grammar(rest: Sequence[str]) -> Optional[str]:
    """``rev-parse``/``branch``/``remote``: option-free values only.

    Their useful read-only forms are flag-only (``rev-parse HEAD``,
    ``branch --list``, ``remote -v``), so the grammar stays deliberately
    small: at most a handful of flag-like or ref-like words.
    """
    if len(rest) > 8:
        return CODE_ARG_NOT_ALLOWED
    for item in rest:
        if item == "--" or _is_ref_like(item):
            continue
        if item in ("--list", "--show-current", "--all", "--remotes", "-v",
                    "-a", "-r", "--verbose"):
            continue
        return CODE_ARG_NOT_ALLOWED
    return None


def _check_log_grammar(rest: Sequence[str]) -> Optional[str]:
    """``log``/``rev-list``: a bounded list of display options and ranges."""
    if len(rest) > 12:
        return CODE_ARG_NOT_ALLOWED
    for item in rest:
        if item == "--":
            continue
        if item in ("--left-right", "--count"):
            continue
        if item.startswith("-n") or re.fullmatch(r"--max-count=\d{1,4}",
                                                 item):
            continue
        if item in ("--oneline", "--short", "--name-only", "--name-status",
                    "--stat", "--no-color", "--reverse", "--all", "--topo-order",
                    "--date-order", "--first-parent", "--no-merges",
                    "--merges", "--decorate", "--skip", "--left-right",
                    "--count"):
            continue
        if item.startswith("--pretty="):
            # A format string is free text: `%` sequences and the widths
            # inside them are exactly the sort of client-side formatting
            # that has no place in a read-only grammar. Only the named
            # formats are accepted.
            if item in ("--pretty=oneline", "--pretty=short",
                        "--pretty=medium", "--pretty=full", "--pretty=reference",
                        "--pretty=%h", "--pretty=%s", "--pretty=%H",
                        "--pretty=%h %s", "--pretty=%H%x09%s"):
                continue
            return CODE_ARG_NOT_ALLOWED
        if item.startswith(("--format=", "--abbrev-commit",
                            "--max-count=", "--skip=", "--since=",
                            "--until=", "--author=", "--grep=")):
            continue
        if _is_ref_like(item):
            continue
        return CODE_ARG_NOT_ALLOWED
    return None


def _check_status_grammar(rest: Sequence[str]) -> Optional[str]:
    """``status``: short flags, short clusters and the long forms listed."""
    if len(rest) > 8:
        return CODE_ARG_NOT_ALLOWED
    for item in rest:
        if item in _STATUS_LONG:
            continue
        if item.startswith("-") and not item.startswith("--") \
                and len(item) > 1:
            if all(letter in _STATUS_SHORT for letter in item[1:]):
                continue
            return CODE_ARG_NOT_ALLOWED
        # git status takes no revision/path arguments in this grammar.
        return CODE_ARG_NOT_ALLOWED
    return None


GIT_ENTRY = ProgramEntry(
    key="git",
    display_name="Git（只读子命令）",
    # Absolute spellings only, in preference order. Windows installs in
    # the research round resolved through ``C:\Program Files\Git\...``;
    # ``/usr/bin/git`` and ``/usr/local/bin/git`` cover POSIX hosts.
    candidates=(
        r"C:\Program Files\Git\cmd\git.exe",
        r"C:\Program Files\Git\bin\git.exe",
        r"C:\Program Files\Git\mingw64\bin\git.exe",
        r"C:\Program Files (x86)\Git\cmd\git.exe",
        "/usr/bin/git", "/usr/local/bin/git"),
    risk=RISK_LOW,
    # AI-proposable within the read-only grammar: the model may suggest
    # these six subcommands, and validation enforces the same allow-lists
    # for AI and user requests alike. An accepted proposal still only
    # becomes a plan the user must confirm and authorize — it is never
    # executable on the model's say-so. The user also starts git directly;
    # ``propose_origin`` gates AI-originated requests only.
    propose_origin=ORIGIN_AI,
    allow_extra_args=True,
    arg_checker=check_git_args,
    max_timeout_seconds=60,
    description="git status/log/rev-parse/branch/remote/rev-list, read-only",
)


# ----------------------------------------------------------------------
# python — refused entry, and the pytest entry
# ----------------------------------------------------------------------
def _refuse_any_python_args(_args: Sequence[str]) -> str:
    return CODE_AI_PROPOSAL_REFUSED


PYTHON_ENTRY = ProgramEntry(
    key="python",
    display_name="Python（首版不开放任意执行）",
    candidates=(),                     # never resolvable: a marker only
    risk=RISK_MEDIUM,
    propose_origin="user",
    allow_extra_args=False,
    arg_checker=_refuse_any_python_args,
    description="-c / 任意 -m / 脚本路径均不开放；需要时请用 python_pytest",
    refusal_only=True,
)

#: The fixed pytest invocation. Every element is fixed and not editable.
PYTEST_FIXED_ARGV: Tuple[str, ...] = (
    "-X", "utf8", "-I", "-m", "pytest", "-p", "no:cacheprovider")

PYTEST_ENTRY = ProgramEntry(
    key="python_pytest",
    display_name="项目 .venv 的 pytest",
    candidates=(),                     # filled per project, see below
    risk=RISK_MEDIUM,
    propose_origin="user",             # AI may never propose it
    fixed_argv=PYTEST_FIXED_ARGV,
    allow_extra_args=False,
    arg_checker=None,
    stdin_name="pytest_question.txt",
    answer_started=True,
    # A full test suite legitimately takes minutes; the user may raise
    # the timeout up to the global maximum.
    max_timeout_seconds=None,
    description="python -X utf8 -I -m pytest -p no:cacheprovider（用户发起）",
    # Its candidates come from the project's own root (see entry_for);
    # the catalog object itself names none.
    per_project_candidates=True,
)


def project_python_candidates(project_root: Optional[str]) -> Tuple[str, ...]:
    """The project's own ``.venv`` interpreter names, Windows first.

    A pure string operation on the registered project path; whether the
    interpreter exists is the identity layer's question (later task).
    """
    text = str(project_root or "").strip().rstrip("\\/")
    if not text:
        return ()
    return (
        text + r"\.venv\Scripts\python.exe",
        text + "/.venv/bin/python3",
        text + "/.venv/bin/python",
    )


def entry_for(key: str, *, project_root: Optional[str] = None
              ) -> Optional[ProgramEntry]:
    """The catalog entry for ``key``, with per-project candidates bound."""
    if not isinstance(key, str):
        return None
    if key == "git":
        return GIT_ENTRY
    if key == "python":
        return PYTHON_ENTRY
    if key == "python_pytest":
        candidates = project_python_candidates(project_root)
        if not candidates:
            return PYTEST_ENTRY
        return ProgramEntry(
            key=PYTEST_ENTRY.key, display_name=PYTEST_ENTRY.display_name,
            candidates=candidates, risk=PYTEST_ENTRY.risk,
            propose_origin=PYTEST_ENTRY.propose_origin,
            fixed_argv=PYTEST_ENTRY.fixed_argv,
            allow_extra_args=False,
            stdin_name=PYTEST_ENTRY.stdin_name,
            answer_started=PYTEST_ENTRY.answer_started,
            max_timeout_seconds=None,
            description=PYTEST_ENTRY.description,
            per_project_candidates=True)
    return None


def catalog_keys() -> Tuple[str, ...]:
    return ("git", "python", "python_pytest")


def ai_proposable_keys() -> Tuple[str, ...]:
    """Keys the AI may propose (``propose_origin == 'ai'``)."""
    return tuple(key for key in catalog_keys()
                 if entry_for(key).propose_origin == ORIGIN_AI)


def resolve_executable(entry: ProgramEntry,
                       existing: Optional[Sequence[str]] = None
                       ) -> Optional[str]:
    """The first candidate the caller reports as existing.

    ``existing`` is the identity layer's answer (later task); with
    ``None`` no resolution is possible here, so the first candidate name
    is returned as the *assumed* one and the validator marks it unproven.
    """
    if not entry.candidates:
        return None
    if existing is None:
        return entry.candidates[0]
    known = {str(item) for item in existing}
    for candidate in entry.candidates:
        if candidate in known:
            return candidate
    return None


def describing_rows(entries: Optional[Sequence[ProgramEntry]] = None
                    ) -> List[Dict[str, Any]]:
    """A JSON-ready description of the catalog (for prompts and docs)."""
    chosen = entries if entries is not None else tuple(
        entry_for(key) for key in catalog_keys())
    return [entry.to_dict() for entry in chosen if entry is not None]


#: Exposed for the prompt builder and for tests.
INJECTION_CHARS: Tuple[str, ...] = _INJECTION_CHARS
GIT_SUBCOMMANDS: Tuple[str, ...] = _GIT_SUBCOMMANDS
FORBIDDEN_GIT_OPTIONS: Tuple[str, ...] = (
    _GIT_FORBIDDEN_EXACT + _GIT_FORBIDDEN_PREFIXES)


__all__ = [
    "FORBIDDEN_GIT_OPTIONS", "GIT_ENTRY", "GIT_SUBCOMMANDS", "INJECTION_CHARS",
    "PYTHON_ENTRY", "PYTEST_ENTRY", "PYTEST_FIXED_ARGV", "ProgramEntry",
    "ai_proposable_keys", "catalog_keys", "check_git_args", "describing_rows",
    "entry_for", "project_python_candidates", "resolve_executable",
]
