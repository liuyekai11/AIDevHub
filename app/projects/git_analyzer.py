"""Git Analyzer: read-only collection of Git repository state.

Everything here goes through one command runner, :meth:`GitAnalyzer._run`,
which only accepts subcommands from :data:`ALLOWED_SUBCOMMANDS`, never uses a
shell, always passes an argument list, and always applies a timeout with
``GIT_TERMINAL_PROMPT=0`` and ``GIT_OPTIONAL_LOCKS=0`` so nothing can block
on a credential prompt or take a lock. No command can modify the index, the
working tree, refs or config, and nothing touches the network (no fetch).

The analyzer never raises for ordinary "this is not a repository" cases: it
returns a :class:`GitInfo` with ``is_repo=False`` and the reason in
``errors``. That includes a directory that merely lies inside another
repository's work tree (with no ``.git`` of its own): such a directory is
reported as not a repository rather than inheriting the enclosing repo's
branch, HEAD and history. Database access is not part of this module.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .context import sanitize_remote_url


GIT_ANALYZER_VERSION = "1.0"

#: The only Git subcommands this analyzer is allowed to run. Read-only by
#: construction; ``app/projects/git_analyzer.py`` tests assert that no
#: mutating subcommand appears in the runner call sites.
ALLOWED_SUBCOMMANDS: Tuple[str, ...] = (
    "rev-parse",
    "status",
    "branch",
    "remote",
    "log",
    "rev-list",
)

#: Number of recent commits collected into :attr:`GitInfo.recent_commits`.
RECENT_COMMIT_LIMIT = 10
#: Default per-command timeout, in seconds.
DEFAULT_TIMEOUT_SECONDS = 10.0
#: Field separator for parsers that must survive spaces and non-ASCII names.
FIELD_SEP = "\x1f"
RECORD_SEP = "\x1e"


class GitNotInstalledError(Exception):
    """The ``git`` executable could not be found on this machine."""


class GitTimeoutError(Exception):
    """A Git command exceeded its timeout and was killed."""


class GitCommandError(Exception):
    """A Git command exited non-zero (e.g. not a repository, corrupt repo)."""


@dataclass
class GitCommit:
    """One recent commit; present only in :attr:`GitInfo.recent_commits`."""

    commit_hash: str
    author: str
    date: str
    subject: str


@dataclass
class GitInfo:
    """Snapshot of what the analyzer could read from one project directory."""

    is_repo: bool = False
    repository_root: Optional[str] = None
    branch: Optional[str] = None
    commit_hash: Optional[str] = None
    is_detached: bool = False
    is_dirty: Optional[bool] = None
    modified_count: int = 0
    added_count: int = 0
    deleted_count: int = 0
    untracked_count: int = 0
    ahead: Optional[int] = None
    behind: Optional[int] = None
    upstream: Optional[str] = None
    remote_url: Optional[str] = None
    recent_commits: List[GitCommit] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    git_available: bool = True

    def to_status_summary(self) -> Dict[str, Any]:
        """JSON-serialisable status written to a Git snapshot.

        Holds workspace counts, ahead/behind (``None`` = no upstream) and the
        dirty flag. The remote URL is not included: the snapshot row stores
        it in its own sanitised column, and recent commits are deliberately
        not persisted.
        """
        return {
            "analyzer_version": GIT_ANALYZER_VERSION,
            "is_repo": self.is_repo,
            "is_detached": self.is_detached,
            "is_dirty": self.is_dirty,
            "modified": self.modified_count,
            "added": self.added_count,
            "deleted": self.deleted_count,
            "untracked": self.untracked_count,
            "ahead": self.ahead,
            "behind": self.behind,
            "upstream": self.upstream,
            "errors": self.errors[:20],
            "error_count": len(self.errors),
        }


class GitAnalyzer:
    """Collect Git state for one directory. Read-only; safe to construct per call."""

    def __init__(self, *, git_executable: Optional[str] = None,
                 timeout: float = DEFAULT_TIMEOUT_SECONDS,
                 recent_limit: int = RECENT_COMMIT_LIMIT) -> None:
        self._git_executable = git_executable
        self._timeout = float(timeout)
        self._recent_limit = max(0, int(recent_limit))

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def analyze(self, project_path: str) -> GitInfo:
        """Analyse ``project_path`` and return a :class:`GitInfo`.

        Never raises for a missing/not-a-repository/corrupt directory; the
        reason is collected in :attr:`GitInfo.errors`. Only programming
        errors escape.
        """
        info = GitInfo()
        if project_path is None or not str(project_path).strip():
            info.git_available = False
            info.errors.append("project path is empty")
            return info
        cwd = Path(str(project_path)).expanduser()
        if not cwd.is_dir():
            info.git_available = False
            info.errors.append(f"project path is not a directory: {cwd.as_posix()}")
            return info

        try:
            self._analyze_into(info, cwd)
        except GitNotInstalledError as error:
            info.git_available = False
            info.is_repo = False
            info.errors.append(str(error))
        except GitTimeoutError as error:
            info.errors.append(str(error))
        except GitCommandError as error:
            info.errors.append(str(error))
        except OSError as error:
            info.errors.append(f"cannot run git: {error}")
            info.git_available = False
        return info

    # ------------------------------------------------------------------
    # Collection steps
    # ------------------------------------------------------------------
    def _analyze_into(self, info: GitInfo, cwd: Path) -> None:
        own = (cwd / ".git").exists()
        root = self._resolve_toplevel(cwd)
        if root is None:
            info.is_repo = False
            if own:
                info.errors.append(
                    f"git repository is not readable: {cwd.as_posix()}")
            else:
                info.errors.append(f"not a git repository: {cwd.as_posix()}")
            return
        info.is_repo = True
        info.repository_root = root.as_posix()
        self._read_head(info, root)
        self._read_worktree(info, root)
        if (info.commit_hash is None and info.is_dirty is None
                and any(error.startswith("git status failed")
                        for error in info.errors)):
            # ``rev-parse --show-toplevel`` resolved, but Git refuses to
            # read the repository metadata. Report an unreadable repository
            # instead of an empty, healthy one.
            info.is_repo = False
            info.repository_root = None
            self._replace_git_errors(
                info, f"git repository is not readable: {cwd.as_posix()}")
            return
        self._read_upstream(info, root)
        self._read_remote(info, root)
        self._read_recent_commits(info, root)

    @staticmethod
    def _replace_git_errors(info: GitInfo, message: str) -> None:
        info.errors.clear()
        info.errors.append(message)

    def _resolve_toplevel(self, cwd: Path) -> Optional[Path]:
        """Locate the work-tree root for ``cwd``, honouring ``cwd`` only.

        ``git rev-parse --show-toplevel`` is authoritative when it names
        ``cwd`` or something below it (Windows may echo a different letter
        case than the directory on disk, so the comparison is
        case-tolerant). When Git points anywhere else it is answering about
        an enclosing repository that merely contains ``cwd`` — an accidental
        ``git init`` in the home directory makes every directory under it
        look like a repository. Such an answer is discarded: a project is a
        repository only when ``cwd`` itself holds the ``.git`` marker.
        """
        reported = self._repository_root(cwd)
        if reported is not None and self._contains_work_tree(reported, cwd):
            return reported
        if self._has_git_marker(cwd):
            # Git found a root but its text was unusable (unusual); the
            # directory's own ``.git`` is the root.
            return Path(os.path.abspath(str(cwd)))
        return None

    @staticmethod
    def _has_git_marker(cwd: Path) -> bool:
        try:
            return ".git" in os.listdir(os.path.abspath(str(cwd)))
        except OSError:
            return False

    def _contains_work_tree(self, root: Path, cwd: Path) -> bool:
        """True when the reported repository root is ``cwd`` or below it.

        ``cwd`` may be the project root (root == cwd) or any directory the
        project root lies inside (root below cwd). A root *above* ``cwd``
        means the directory is merely inside someone else's work tree,
        which is not this project's repository.
        """
        return self._is_within(cwd, root)

    @staticmethod
    def _is_within(child: Path, parent: Path) -> bool:
        """True when ``child`` is ``parent`` or lies inside it.

        Comparison is component-wise with ``os.path.normcase`` applied to
        each component (case folding only where the platform does it), and
        on text that never came through a shell. ``C:\\Dev`` therefore
        matches ``c:\\dev`` and ``C:\\Dev2`` does not.
        """
        try:
            child_parts = [os.path.normcase(part)
                           for part in Path(str(child)).parts]
            parent_parts = [os.path.normcase(part)
                            for part in Path(str(parent)).parts]
        except (TypeError, ValueError):
            return False
        if not parent_parts or len(child_parts) < len(parent_parts):
            return False
        return child_parts[:len(parent_parts)] == parent_parts

    def _repository_root(self, cwd: Path) -> Optional[Path]:
        try:
            result = self._run(["rev-parse", "--show-toplevel"], cwd,
                               allow_failure=True)
        except GitNotInstalledError:
            raise
        if result.returncode != 0:
            return None
        text = result.stdout.strip()
        if not text:
            return None
        try:
            return Path(text).resolve(strict=True)
        except OSError:
            return Path(os.path.abspath(text))

    def _read_head(self, info: GitInfo, root: Path) -> None:
        result = self._run(
            ["rev-parse", "--verify", "--quiet", "HEAD"], root,
            allow_failure=True)
        if result.returncode == 0 and result.stdout.strip():
            info.commit_hash = result.stdout.strip()
        else:
            info.errors.append("repository has no commits yet")

        symbolic = self._run(
            ["rev-parse", "--abbrev-ref", "HEAD"], root, allow_failure=True)
        branch_name = symbolic.stdout.strip()
        if symbolic.returncode == 0 and branch_name and branch_name != "HEAD":
            info.branch = branch_name
        else:
            info.branch = None
            info.is_detached = info.commit_hash is not None

    def _read_worktree(self, info: GitInfo, root: Path) -> None:
        # porcelain v1 with NUL separators: survives spaces, quotes, Chinese
        # file names, and renames ("R  old -> new" becomes two entries).
        result = self._run(
            ["status", "--porcelain=v1", "-z", "--untracked-files=normal",
             "--no-renames"],
            root, allow_failure=True)
        if result.returncode != 0:
            info.is_dirty = None
            info.errors.append(
                "git status failed: " + (result.stderr.strip() or
                                         f"exit {result.returncode}"))
            return

        modified = added = deleted = untracked = 0
        for entry in result.stdout.split("\0"):
            if len(entry) < 3:
                continue
            code, rest = entry[:2], entry[3:]
            if not rest:
                continue
            if code == "??":
                untracked += 1
            elif "A" in code:
                added += 1
            elif "D" in code:
                deleted += 1
            elif "M" in code or "T" in code or "R" in code or "C" in code:
                modified += 1
        info.modified_count = modified
        info.added_count = added
        info.deleted_count = deleted
        info.untracked_count = untracked
        info.is_dirty = (modified + added + deleted + untracked) > 0

    def _read_upstream(self, info: GitInfo, root: Path) -> None:
        if info.is_detached:
            return
        result = self._run(
            ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
            root, allow_failure=True)
        upstream = result.stdout.strip()
        if result.returncode != 0 or not upstream:
            # No upstream: ahead/behind stay None, never a fabricated 0.
            return
        info.upstream = upstream
        counts = self._run(
            ["rev-list", "--left-right", "--count", "@{u}...HEAD"], root,
            allow_failure=True)
        if counts.returncode != 0:
            info.errors.append(
                "cannot compute ahead/behind: "
                + (counts.stderr.strip() or f"exit {counts.returncode}"))
            return
        parts = counts.stdout.split()
        if len(parts) == 2 and all(part.isdigit() for part in parts):
            info.behind = int(parts[0])
            info.ahead = int(parts[1])
        else:
            info.errors.append("unexpected rev-list output for ahead/behind")

    def _read_remote(self, info: GitInfo, root: Path) -> None:
        result = self._run(["remote", "get-url", "--", "origin"], root,
                           allow_failure=True)
        if result.returncode != 0 or not result.stdout.strip():
            info.remote_url = None
            return
        info.remote_url = sanitize_remote_url(result.stdout.strip())

    def _read_recent_commits(self, info: GitInfo, root: Path) -> None:
        if info.commit_hash is None or self._recent_limit == 0:
            return
        result = self._run(
            ["log", f"-n{self._recent_limit}",
             f"--pretty=format:%H{FIELD_SEP}%an{FIELD_SEP}%aI{FIELD_SEP}%s{RECORD_SEP}"],
            root, allow_failure=True)
        if result.returncode != 0:
            info.errors.append(
                "git log failed: " + (result.stderr.strip() or
                                      f"exit {result.returncode}"))
            return
        for record in result.stdout.split(RECORD_SEP):
            record = record.strip("\n\r")
            if not record:
                continue
            fields = record.split(FIELD_SEP, 3)
            if len(fields) != 4:
                continue
            info.recent_commits.append(GitCommit(
                commit_hash=fields[0], author=fields[1],
                date=fields[2], subject=fields[3]))

    # ------------------------------------------------------------------
    # Command runner — the single place Git is executed
    # ------------------------------------------------------------------
    def _run(self, args: Sequence[str], cwd: Path, *,
             allow_failure: bool = False) -> subprocess.CompletedProcess:
        """Run one whitelisted Git command.

        Raises :class:`GitNotInstalledError`, :class:`GitTimeoutError` or
        (unless ``allow_failure``) :class:`GitCommandError`.
        """
        self._check_allowed(args)
        executable = self._git_executable or shutil.which("git")
        if not executable:
            raise GitNotInstalledError("git executable not found on PATH")
        env = self._environment()
        try:
            result = subprocess.run(
                [executable, *args],
                cwd=str(cwd),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
                shell=False,
                env=env,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            raise GitTimeoutError(
                f"git {args[0]} timed out after {self._timeout:g}s") from None
        except FileNotFoundError:
            raise GitNotInstalledError(
                f"git executable not found: {executable}") from None
        except OSError as error:
            raise GitCommandError(f"git {args[0]} failed to start: {error}") from error
        if result.returncode != 0 and not allow_failure:
            raise GitCommandError(
                f"git {args[0]} exited {result.returncode}: "
                f"{result.stderr.strip()}")
        return result

    @staticmethod
    def _check_allowed(args: Sequence[str]) -> None:
        if not args:
            raise ValueError("git command must not be empty")
        subcommand = str(args[0])
        if subcommand not in ALLOWED_SUBCOMMANDS:
            raise ValueError(
                f"git subcommand {subcommand!r} is not allowed "
                f"(read-only whitelist: {', '.join(ALLOWED_SUBCOMMANDS)})")
        for arg in args:
            if str(arg) in ("--output", "-c") or str(arg).startswith("--output="):
                raise ValueError(f"git argument {arg!r} is not allowed")

    @staticmethod
    def _environment() -> Dict[str, str]:
        env = dict(os.environ)
        env["GIT_OPTIONAL_LOCKS"] = "0"
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["LC_ALL"] = "C.UTF-8"
        env["LANG"] = "C.UTF-8"
        env.pop("GIT_DIR", None)
        env.pop("GIT_WORK_TREE", None)
        return env


__all__ = [
    "ALLOWED_SUBCOMMANDS",
    "GitAnalyzer",
    "GitCommandError",
    "GitCommit",
    "GitInfo",
    "GitNotInstalledError",
    "GitTimeoutError",
    "RECENT_COMMIT_LIMIT",
]
