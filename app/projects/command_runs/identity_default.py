"""The default identity checker: read-only proof of a target's identity.

Task F4-B2-A. :mod:`.identity` fixed the contract and answered "unproven"
for everything; this module answers with evidence. It performs **reads
only** — ``os.stat``, ``ioctl``-free attribute probing, a bounded SHA-256
over the executable, and a plain-text read of git configuration files.
It never runs a process (inspecting git's configuration by *running* git
would be the very execution being guarded against).

Two questions, both answered from the file system alone:

*executable*  the catalog's absolute candidates are tried in order; the
first that exists and is a regular, link-free file is the target. Its
``FileIdentity`` records ``device``/``inode``/``size``/``sha256``, which
a launch compares against to refuse a file swapped after authorization
(TOCTOU).

*working directory*  the project-relative ``cwd`` must resolve inside the
project with every path component link-free (symbolic links and Windows
junctions alike) — the same rule :mod:`app.projects.file_access` applies
to reads.

The third judgement — *is git configured to run something else?* — is
:meth:`SystemIdentity.git_config_unsafe`. It reads the three gitconfig
locations and every file they include (``include.path`` /
``includeIf.path``, expanded recursively), because an ``fsmonitor`` or
``filter`` hook hiding in an included file is exactly as dangerous as one
in the main file. It is read on every execution, never cached: the file
audited must be the file git would load.

Host policy: on Windows a proven executable and cwd are still not enough
to launch a process safely (whole-tree termination cannot be proven), so
:mod:`.launcher` refuses there regardless of what this module proves.
This module reports what it can see, and marks what it cannot as
unproven — never "fine".
"""
from __future__ import annotations

import hashlib
import os
import stat
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .catalog import entry_for
from .identity import (
    CODE_CHECK_UNAVAILABLE, CODE_CWD_UNPROVEN, CODE_EXECUTABLE_CHANGED,
    CODE_IDENTITY_UNPROVEN, STATE_CHANGED, STATE_PROVEN, STATE_UNPROVEN,
    FileIdentity, IdentityChecker, IdentityReport,
)
from .models import CommandSpec

#: Stable code for "git is configured to run an external program".
CODE_GIT_CONFIG_UNSAFE = "command_git_config_unsafe"

#: How much of an executable is hashed for the identity snapshot. The
#: whole file: a Windows service binary or a git wrapper is well under it,
#: and a larger one is refused rather than partially trusted.
MAX_HASH_BYTES = 256 * 1024 * 1024

#: Bounds for include expansion (D3: over-limit is a conservative refusal).
MAX_INCLUDE_DEPTH = 10
MAX_INCLUDE_FILES = 32

#: A gitconfig larger than this is refused rather than read partially.
MAX_CONFIG_BYTES = 4 * 1024 * 1024

#: Directories whose binaries are Windows "app execution aliases": the
#: file may exist and stat cleanly yet launch a store-provided stub.
_WINDOWS_ALIAS_MARKERS = ("\\windowsapps\\", "/windowsapps/")

#: Keys whose *presence with a non-empty value* means git may run another
#: program. ``core.pager`` is the one with a safe value (``cat``), handled
#: separately. Suffix ``*`` matches any subsection (``difftool.x.cmd``).
DANGEROUS_CONFIG_KEYS: Tuple[str, ...] = (
    "core.fsmonitor",
    "core.fsmonitorhook",
    "core.editor",
    "core.askpass",
    "core.sshcommand",
    "core.attributesfile",
    "core.hookspath",
    "core.pager",
    "credential.helper",
    "credential.*.helper",
    "gpg.program",
    "gpg.ssh.program",
    "diff.external",
    "difftool.*.cmd",
    "difftool.*.path",
    "merge.tool",
    "mergetool.*.cmd",
    "mergetool.*.path",
    "pager.*",
    "sequence.editor",
    "http.proxy",
    "remote.*.proxy",
    "filter.*.clean",
    "filter.*.smudge",
    "filter.*.process",
    "submodule.*.update",
    # ``protocol.<name>.allow`` with a ``*`` name (``protocol.allowed``), and
    # the named one — ``protocol.allow`` — which has no middle part.
    "protocol.*.allow", "protocol.allow",
)

#: The value that makes a dangerous key harmless. ``core.pager = cat`` is
#: how a user turns the pager off; anything else may be a program.
SAFE_VALUES: Dict[str, Tuple[str, ...]] = {
    "core.pager": ("cat",),
    "submodule.*.update": ("none",),
}

#: ``protocol.<name>.allow = always`` is the dangerous value; every other
#: value (``never``, ``user``) narrows what git will do.
WIDE_PROTOCOL_VALUE = "always"

#: Names that mean an environment variable may reach into git's execution.
#: The runner uses the same list when building the environment (R9).
SECRET_NAME_HINTS: Tuple[str, ...] = (
    "KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTH",
    "PROXY", "SSH", "SDK")


# ----------------------------------------------------------------------
# Small file helpers (read-only)
# ----------------------------------------------------------------------
def _is_link(st: os.stat_result) -> bool:
    """A symbolic link or a Windows reparse point."""
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0)
                & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _stat_or_none(path: str) -> Optional[os.stat_result]:
    try:
        return os.stat(path, follow_symlinks=False)
    except OSError:
        return None


def _hash_file(path: str) -> Optional[str]:
    """SHA-256 of the whole file, or ``None`` when it cannot be read."""
    digest = hashlib.sha256()
    total = 0
    try:
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_HASH_BYTES:
                    return None
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _inside(root: str, path: str) -> bool:
    """``path`` is ``root`` or below it, after normalising separators."""
    try:
        real_root = os.path.normcase(os.path.realpath(root))
        real_path = os.path.normcase(os.path.realpath(path))
    except OSError:
        return False
    if real_path == real_root:
        return True
    prefix = real_root if real_root.endswith(os.sep) else real_root + os.sep
    return real_path.startswith(prefix)


def _inside_lexical(root: str, path: str) -> bool:
    """``path`` is ``root`` or below it, judged on the written path only.

    The *other* containment test (:func:`_inside`) resolves links; this
    one does not, so an include target that is itself a link is judged
    where it sits (and then refused as a link), instead of being reported
    as "outside" because its resolved location differs.
    """
    real_root = os.path.normcase(os.path.abspath(root))
    real_path = os.path.normcase(os.path.abspath(path))
    if real_path == real_root:
        return True
    prefix = real_root if real_root.endswith(os.sep) else real_root + os.sep
    return real_path.startswith(prefix)


def _components_link_free(root: str, relative: str) -> bool:
    """Every component of ``root/relative`` is link-free (B1 §identity).

    The project root itself is a registered path, not user text; the
    components below it are what a request may steer.
    """
    current = root
    for part in _split_relative(relative):
        current = os.path.join(current, part)
        st = _stat_or_none(current)
        if st is None:
            return False
        if _is_link(st):
            return False
    return True


def _split_relative(relative: str) -> List[str]:
    text = str(relative or "").replace("\\", "/").strip()
    return [part for part in text.split("/") if part not in ("", ".")]


# ----------------------------------------------------------------------
# git configuration (read, never run)
# ----------------------------------------------------------------------
class GitConfigError(Exception):
    """A configuration file exists but cannot be proven safe to read.

    Internal to this module: the caller turns it into a refusal code so
    the decision stays visible at the boundary.
    """


def parse_git_config(text: str) -> List[Tuple[str, str]]:
    """``(section.key, value)`` pairs from gitconfig text.

    A deliberately small INI reader: ``[section]`` and ``[section "sub"]``
    headers, ``key = value`` lines, ``;``/``#`` comments, backslash
    escapes in bare values, and continued lines (a trailing ``\\``). Keys
    are lower-cased and printed as ``section.key`` or, for subsections,
    ``section.sub.key`` — the shape the dangerous-key list matches.
    """
    pairs: List[Tuple[str, str]] = []
    section = ""
    pending: Optional[str] = None
    for raw in text.splitlines():
        line = pending + raw if pending is not None else raw
        pending = None
        if line.endswith("\\") and not line.endswith("\\\\"):
            pending = line[:-1]
            continue
        if not line.strip() or line.lstrip().startswith((";", "#")):
            continue
        header = _parse_header(line)
        if header is not None:
            section = header
            continue
        name, value = _parse_entry(line)
        if not name:
            continue
        full = f"{section}.{name}" if section else name
        pairs.append((full.lower(), value))
    return pairs


def _parse_header(line: str) -> Optional[str]:
    stripped = line.strip()
    if not stripped.startswith("["):
        return None
    if "]" not in stripped:
        raise GitConfigError("unterminated section header")
    body = stripped[1:stripped.index("]")].strip()
    if '"' in body:
        name, _, rest = body.partition('"')
        subsection = rest.split('"', 1)[0]
        return "%s.%s" % (name.strip().lower(), subsection.lower())
    return body.lower()


def _parse_entry(line: str) -> Tuple[str, str]:
    stripped = line.strip()
    if "=" in stripped:
        name, _, value = stripped.partition("=")
    else:
        # A bare key means "true" in git's grammar.
        name, value = stripped, "true"
    name = name.strip().lower()
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return name, value


def _key_pattern(pattern: str, key: str) -> bool:
    """Match ``section.key`` / ``section.*.key`` against a config key.

    A ``*`` stands for exactly one section part (``remote.*.proxy`` matches
    ``remote.origin.proxy``), never for several and never for none.
    """
    if pattern.count(".") != key.count("."):
        return False
    pattern_parts = pattern.split(".")
    key_parts = key.split(".")
    return all(p == "*" or p == k for p, k in zip(pattern_parts, key_parts))


def _is_include_path(key: str) -> bool:
    """``include.path`` (one section) — not ``includeif.<condition>.path``."""
    return key.count(".") == 1 and _key_pattern("include.path", key)


def _is_include_if_path(key: str) -> bool:
    """``includeif.<condition>.path`` — three parts, any condition text."""
    parts = key.split(".")
    return len(parts) == 3 and parts[0] == "includeif" and parts[2] == "path"


def dangerous_reason(key: str, value: str) -> Optional[str]:
    """Why one config entry is unsafe, or ``None`` when it is fine."""
    for pattern in DANGEROUS_CONFIG_KEYS:
        if not _key_pattern(pattern, key):
            continue
        if pattern in ("protocol.*.allow", "protocol.allow"):
            # Checked before the safe-value table: ``protocol.*.allow`` has
            # no safe value, and its one dangerous value is ``always``.
            # ``protocol.allowed = always`` is the whole namespace.
            parts = key.split(".")
            if len(parts) == 3 and parts[0] == "protocol" and \
                    parts[2] == "allow":
                return (None if value.strip().lower() != WIDE_PROTOCOL_VALUE
                        else f"{key}=always")
            return f"{key}={value}" if value.strip() else None
        safe = SAFE_VALUES.get(pattern, ())
        if value.strip().lower() in safe:
            return None
        if not value.strip():
            # An empty dangerous key changes nothing.
            return None
        return f"{key}={value}"
    return None


def _expand_path(value: str, base_dir: str) -> str:
    text = value.strip().strip('"')
    if text.startswith("~/") or text.startswith("~\\"):
        return os.path.join(os.path.expanduser("~"), text[2:])
    if os.path.isabs(text):
        return os.path.normpath(text)
    return os.path.normpath(os.path.join(base_dir, text))


def read_git_config(
        project_root: Optional[str],
        *,
        environ: Optional[Dict[str, str]] = None,
        home: Optional[str] = None,
        system_paths: Optional[Sequence[str]] = None,
        roots_override: Optional[Sequence[str]] = None,
) -> Tuple[str, ...]:
    """Reasons git's configuration is unsafe; empty means safe to run.

    Reads the project's ``.git/config``, the global file
    (``$XDG_CONFIG_HOME/git/config`` then ``~/.gitconfig``) and the system
    file, plus every file they ``include``/``includeIf``. A file that does
    not exist is skipped; a file that exists but cannot be read, points
    outside the allowed roots, is a link, or pushes the include expansion
    past its bounds is a **refusal** (D3: cannot prove = unsafe). The
    reasons are stable strings for the log; the caller reports
    :data:`CODE_GIT_CONFIG_UNSAFE`.
    """
    env = dict(os.environ if environ is None else environ)
    reasons: List[str] = []
    visited: List[str] = []
    roots: List[str] = []

    home_dir = home if home is not None else os.path.expanduser("~")
    roots.append(home_dir)
    if project_root:
        roots.append(project_root)
    if system_paths is None:
        system_paths = default_system_gitconfig_paths()
    for path in system_paths:
        roots.append(os.path.dirname(path))
    if roots_override is not None:
        # Tests pass an explicit root set; production never does.
        roots = [str(root) for root in roots_override]

    def read_one(path: str, depth: int,
                 base_dir: str) -> None:
        if depth > MAX_INCLUDE_DEPTH:
            reasons.append(f"include-depth:{path}")
            return
        st = _stat_or_none(path)
        if st is None:
            return                                  # does not exist (or a
            # link this host refuses to stat; nothing can be read either)
        try:
            real = os.path.normcase(os.path.realpath(path))
        except OSError:
            real = os.path.normcase(os.path.abspath(path))
        if real in visited:
            return                                  # cycle / diamond
        visited.append(real)
        if len(visited) > MAX_INCLUDE_FILES:
            reasons.append(f"include-count:{path}")
            return
        if _is_link(st):
            # A reparse point's realpath can resolve *through* the link
            # (or raise, on a Windows junction); the visited set is only a
            # cycle guard after this point, its key is not a verdict.
            reasons.append(f"config-is-link:{path}")
            return
        if not stat.S_ISREG(st.st_mode):
            reasons.append(f"config-not-regular:{path}")
            return
        if st.st_size > MAX_CONFIG_BYTES:
            reasons.append(f"config-too-large:{path}")
            return
        text = _read_text(path)
        if text is None:
            reasons.append(f"config-unreadable:{path}")
            return
        text = _replace_conditional_headers(text)
        try:
            pairs = parse_git_config(text)
        except GitConfigError:
            reasons.append(f"config-malformed:{path}")
            return
        for key, value in pairs:
            if _is_include_path(key):
                _follow(value, depth, base_dir)
                continue
            if _is_include_if_path(key):
                # The condition cannot be evaluated statically: treat the
                # include as possibly active (D3) and audit its target.
                _follow(value, depth, base_dir)
                continue
            reason = dangerous_reason(key, value)
            if reason is not None:
                reasons.append(f"{reason}@{path}")

    def _follow(value: str, depth: int, base_dir: str) -> None:
        # The containment check uses the lexical path on purpose: a link
        # must be judged where it *sits* (inside or outside), and ``read_one``
        # then refuses it as a link. Resolving here would report an outside
        # link only as "outside" and hide the link itself.
        target = os.path.normpath(_expand_path(value, base_dir))
        allowed = (_inside(root, target) or _inside_lexical(root, target)
                   for root in roots)
        if not any(allowed):
            reasons.append(f"include-outside:{target}")
            return
        read_one(target, depth + 1, os.path.dirname(target))

    for path in candidate_gitconfig_paths(project_root, environ=env,
                                          home=home_dir,
                                          system_paths=system_paths):
        read_one(path, 0, os.path.dirname(path))
    return tuple(dict.fromkeys(reasons))


def _replace_conditional_headers(text: str) -> str:
    """Keep ``[includeIf "gitdir: …"] path = …`` visible to the parser.

    The header parser would drop the condition; for the audit the
    condition is irrelevant (the include is treated as possibly active),
    so the header is rewritten to its plain ``[include]`` form.
    """
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("[includeif"):
            out.append("[include]")
            continue
        out.append(line)
    return "\n".join(out)


def _read_text(path: str) -> Optional[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(MAX_CONFIG_BYTES + 1)
    except OSError:
        return None


def default_system_gitconfig_paths() -> Tuple[str, ...]:
    if os.name == "nt":
        return (os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                             "Git", "etc", "gitconfig"),)
    return ("/etc/gitconfig",)


def candidate_gitconfig_paths(project_root: Optional[str], *,
                              environ: Dict[str, str],
                              home: str,
                              system_paths: Sequence[str]
                              ) -> Tuple[str, ...]:
    """The three levels, project first; each may simply not exist."""
    paths: List[str] = []
    if project_root:
        paths.append(os.path.join(project_root, ".git", "config"))
    xdg = environ.get("XDG_CONFIG_HOME") or ""
    if xdg:
        paths.append(os.path.join(xdg, "git", "config"))
    paths.append(os.path.join(home, ".gitconfig"))
    paths.extend(system_paths)
    return tuple(dict.fromkeys(paths))


# ----------------------------------------------------------------------
# The checker
# ----------------------------------------------------------------------
class SystemIdentity:
    """The real identity checker (read-only)."""

    #: Marks this implementation as one that *can* prove a target. The
    #: service refuses authorization on an unproven target only for a
    #: checker that declares this; the default ``UnprovenIdentity`` does
    #: not, so B1 behaviour is unchanged.
    strict_identity = True

    def __init__(self, *, system_gitconfig: Optional[Sequence[str]] = None,
                 home: Optional[str] = None) -> None:
        self._system_gitconfig = (tuple(system_gitconfig) if
                                  system_gitconfig is not None else None)
        self._home = home

    # -- executable ----------------------------------------------------
    def resolve_executable(self, key: str,
                           project_root: Optional[str]) -> Optional[str]:
        """The first absolute catalog candidate that is a real file."""
        entry = entry_for(key, project_root=project_root)
        if entry is None:
            return None
        for candidate in entry.candidates:
            st = _stat_or_none(candidate)
            if st is None or _is_link(st) or not stat.S_ISREG(st.st_mode):
                continue
            lowered = candidate.replace("\\", "/").lower()
            if os.name == "nt" and any(marker in "/" + lowered
                                       for marker in _WINDOWS_ALIAS_MARKERS):
                continue                            # app execution alias
            return candidate
        return None

    def inspect(self, executable: str, *, project_root: str,
                cwd: str) -> IdentityReport:
        codes: List[str] = []
        notes: List[str] = []
        executable_state = STATE_UNPROVEN
        cwd_state = STATE_UNPROVEN
        identity: Optional[FileIdentity] = None

        if executable and os.path.isabs(executable):
            identity = self._file_identity(executable)
            if identity is not None:
                executable_state = STATE_PROVEN
            else:
                notes.append("executable is not a readable regular file")
        else:
            notes.append("no absolute executable to inspect")
        if executable_state != STATE_PROVEN:
            codes.append(CODE_IDENTITY_UNPROVEN)

        if project_root and _inside(project_root, project_root):
            if _cwd_proven(project_root, cwd):
                cwd_state = STATE_PROVEN
            else:
                codes.append(CODE_CWD_UNPROVEN)
        else:
            codes.append(CODE_CWD_UNPROVEN)

        return IdentityReport(
            executable=executable or "", cwd=cwd or "",
            executable_state=executable_state, cwd_state=cwd_state,
            executable_identity=identity, codes=tuple(dict.fromkeys(codes)),
            notes=tuple(notes))

    def reverify(self, snapshot: IdentityReport,
                 spec: CommandSpec, *, project_root: str = "") -> Tuple[str, str]:
        """Compare the target now with the snapshot taken at authorization.

        Returns ``("", "")`` when it still matches; otherwise a stable code
        and the reason. Positions are compared, not just contents: the
        same bytes at a different path are a different decision when the
        last thing that ran was replaced.
        """
        fresh = self.inspect(spec.executable,
                             project_root=_root_of(spec, project_root),
                             cwd=spec.cwd)
        if fresh.executable_state != STATE_PROVEN or \
                snapshot.executable_state != STATE_PROVEN:
            return CODE_IDENTITY_UNPROVEN, "the executable cannot be proven"
        if fresh.cwd_state != STATE_PROVEN:
            return CODE_CWD_UNPROVEN, "the working directory cannot be proven"
        before = snapshot.executable_identity
        after = fresh.executable_identity
        if before is None or after is None:
            return CODE_CHECK_UNAVAILABLE, "no identity was recorded"
        if (before.path != after.path or before.device != after.device
                or before.inode != after.inode or before.size != after.size
                or before.sha256 != after.sha256):
            return CODE_EXECUTABLE_CHANGED, \
                "the executable changed since it was authorized"
        # The state reported for a difference is ``changed`` — the caller
        # can show it; the code above is what a launch refuses with.
        return "", ""

    def changed_report(self, snapshot: IdentityReport,
                       spec: CommandSpec, *, project_root: str = ""
                       ) -> IdentityReport:
        """The fresh report, with the executable marked ``changed`` when it
        no longer matches the snapshot (display and tests)."""
        fresh = self.inspect(spec.executable,
                             project_root=_root_of(spec, project_root),
                             cwd=spec.cwd)
        before = snapshot.executable_identity
        after = fresh.executable_identity
        if before is None or after is None:
            return fresh
        if (before.path, before.device, before.inode, before.size,
                before.sha256) == (after.path, after.device, after.inode,
                                   after.size, after.sha256):
            return fresh
        return IdentityReport(
            executable=fresh.executable, cwd=fresh.cwd,
            executable_state=STATE_CHANGED, cwd_state=fresh.cwd_state,
            executable_identity=after,
            codes=tuple(dict.fromkeys(fresh.codes +
                                      (CODE_EXECUTABLE_CHANGED,))),
            notes=fresh.notes)

    def git_config_unsafe(self, project_root: Optional[str]) -> Tuple[str, ...]:
        """Reasons git's configuration may run another program (or empty)."""
        kwargs: Dict[str, object] = {}
        if self._system_gitconfig is not None:
            kwargs["system_paths"] = self._system_gitconfig
        if self._home is not None:
            kwargs["home"] = self._home
        return read_git_config(project_root, **kwargs)

    # -- helpers -------------------------------------------------------
    def _file_identity(self, path: str) -> Optional[FileIdentity]:
        st = _stat_or_none(path)
        if st is None or _is_link(st) or not stat.S_ISREG(st.st_mode):
            return None
        digest = _hash_file(path)
        if digest is None:
            return None
        device = getattr(st, "st_dev", None)
        inode = getattr(st, "st_ino", None)
        if device is None or inode is None:
            return None
        return FileIdentity(path=path, device=int(device), inode=int(inode),
                            size=int(st.st_size), sha256=digest)


def _cwd_proven(project_root: str, cwd: str) -> bool:
    if not isinstance(cwd, str):
        return False
    parts = _split_relative(cwd)
    if any(part == ".." for part in parts):
        return False
    target = project_root
    for part in parts:
        target = os.path.join(target, part)
    st = _stat_or_none(target)
    if st is None or not stat.S_ISDIR(st.st_mode):
        return False
    return _components_link_free(project_root, cwd) and _inside(project_root,
                                                                target)


def _root_of(spec: CommandSpec, project_root: str = "") -> str:
    """The project root a spec's relative ``cwd`` resolves against.

    The caller usually passes it (the service knows it); the registry is
    the fallback for when only the spec is at hand. An empty root leaves
    the cwd unprovable — a refusal, never a pass.
    """
    return project_root or _SPEC_ROOTS.get(spec.spec_hash, "")


#: Which project root a spec was validated against — filled by
#: :func:`remember_spec_root` at authorization. A plain module dict, bounded
#: by construction because the service passes the root on every call.
_SPEC_ROOTS: Dict[str, str] = {}


def remember_spec_root(spec: CommandSpec, project_root: str) -> None:
    _SPEC_ROOTS[spec.spec_hash] = project_root


def forget_spec_root(spec_hash: str) -> None:
    _SPEC_ROOTS.pop(spec_hash, None)


__all__ = [
    "CODE_GIT_CONFIG_UNSAFE", "DANGEROUS_CONFIG_KEYS", "MAX_CONFIG_BYTES",
    "MAX_HASH_BYTES", "MAX_INCLUDE_DEPTH", "MAX_INCLUDE_FILES",
    "SAFE_VALUES", "SECRET_NAME_HINTS", "SystemIdentity",
    "candidate_gitconfig_paths", "dangerous_reason",
    "default_system_gitconfig_paths", "forget_spec_root", "parse_git_config",
    "read_git_config", "remember_spec_root",
]
