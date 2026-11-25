"""Executable and working-directory identity — the interface only (F4-B1).

The research round split validation into two questions: *may it be asked
for* (:mod:`.validate`, pure) and *is it, right now, the thing the text
says* (this module). This task implements the **boundary**, not the check:
the data types, the interface, and a default implementation that reports
everything as unproven. It deliberately performs **no file system access** —
B1 runs nothing and inspects nothing.

The later task (B2) supplies a real :class:`IdentityChecker` built on the
same rules :mod:`app.projects.file_access` already uses for reads (real
path containment, every component link-free — symbolic links and Windows
junctions alike), plus the executable's identity ``(st_dev, st_ino)``. This
module's docstring is the contract that implementation must satisfy:

* a **proven** working directory is a directory inside the project whose
  real path, after resolving every component, is still inside the project;
* a **proven** executable is the candidate the catalog's per-entry
  resolution order picked, and its identity is remembered from validation
  to launch so the launch can refuse a changed file;
* an identity check that cannot run (missing directory, missing file,
  unsupported host) answers :data:`STATE_UNPROVEN` — never "fine".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol, Tuple

#: The three answers an identity check can give.
STATE_PROVEN = "proven"
STATE_UNPROVEN = "unproven"
STATE_CHANGED = "changed"

IDENTITY_STATES: Tuple[str, ...] = (STATE_PROVEN, STATE_UNPROVEN,
                                   STATE_CHANGED)

#: Stable codes this layer may report.
CODE_IDENTITY_UNPROVEN = "command_identity_unproven"
CODE_CWD_UNPROVEN = "command_cwd_unproven"
CODE_EXECUTABLE_CHANGED = "command_executable_changed"
CODE_CHECK_UNAVAILABLE = "command_identity_check_unavailable"


@dataclass(frozen=True)
class FileIdentity:
    """What the identity of a file is remembered by.

    ``size`` and ``sha256`` are display evidence for the confirmation
    panel; ``device``/``inode`` are what a later launch compares against.
    """

    path: str
    device: Optional[int] = None
    inode: Optional[int] = None
    size: Optional[int] = None
    sha256: str = ""

    @property
    def proven(self) -> bool:
        return self.device is not None and self.inode is not None

    def to_dict(self):
        return {
            "path": self.path, "device": self.device, "inode": self.inode,
            "size": self.size, "sha256": self.sha256,
            "proven": self.proven,
        }


@dataclass(frozen=True)
class IdentityReport:
    """The identity layer's verdict on one executable/cwd pair."""

    executable: str = ""
    cwd: str = ""
    executable_state: str = STATE_UNPROVEN
    cwd_state: str = STATE_UNPROVEN
    executable_identity: Optional[FileIdentity] = None
    codes: Tuple[str, ...] = ()
    notes: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("executable_state", "cwd_state"):
            if getattr(self, name) not in IDENTITY_STATES:
                raise TypeError(f"IdentityReport.{name} must be one of "
                                f"{IDENTITY_STATES}")

    @property
    def proven(self) -> bool:
        """Both halves proven; anything else is not a green light."""
        return self.executable_state == STATE_PROVEN and \
            self.cwd_state == STATE_PROVEN

    def to_dict(self):
        return {
            "executable": self.executable,
            "cwd": self.cwd,
            "executable_state": self.executable_state,
            "cwd_state": self.cwd_state,
            "codes": list(self.codes),
            "notes": list(self.notes),
            "target_proven": self.proven,
            "executable_identity": (
                self.executable_identity.to_dict()
                if self.executable_identity is not None else None),
        }


class IdentityChecker(Protocol):
    """The interface the B2 executor will receive."""

    def resolve_executable(self, key: str,
                           project_root: Optional[str]) -> Optional[str]:
        """The absolute executable for a catalog key, or ``None``."""
        ...

    def inspect(self, executable: str, *, project_root: str,
                cwd: str) -> IdentityReport:
        """Identity and containment of one executable/cwd pair."""
        ...


class UnprovenIdentity:
    """The B1 checker: it answers nothing and claims nothing.

    It is what the service uses until the B2 implementation arrives, so a
    plan can be built and displayed with its target explicitly marked
    *unproven*. This is a refusal to assert, not a pass.
    """

    def resolve_executable(self, key: str,
                           project_root: Optional[str]) -> Optional[str]:
        return None

    def inspect(self, executable: str, *, project_root: str,
                cwd: str) -> IdentityReport:
        return IdentityReport(
            executable=executable or "", cwd=cwd or "",
            executable_state=STATE_UNPROVEN, cwd_state=STATE_UNPROVEN,
            codes=(CODE_CHECK_UNAVAILABLE,),
            notes=("identity checking is not implemented in this version",
                   ))


def executable_identity(path: str, *, device: Optional[int] = None,
                        inode: Optional[int] = None,
                        size: Optional[int] = None,
                        sha256: str = "") -> FileIdentity:
    """Build a :class:`FileIdentity` from values a caller measured."""
    return FileIdentity(path=str(path), device=device, inode=inode,
                        size=size, sha256=str(sha256))


__all__ = [
    "CODE_CHECK_UNAVAILABLE", "CODE_CWD_UNPROVEN",
    "CODE_EXECUTABLE_CHANGED", "CODE_IDENTITY_UNPROVEN", "FileIdentity",
    "IDENTITY_STATES", "IdentityChecker", "IdentityReport", "STATE_CHANGED",
    "STATE_PROVEN", "STATE_UNPROVEN", "UnprovenIdentity",
    "executable_identity",
]
