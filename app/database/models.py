"""ORM models for AI Dev Hub.

The provider layer (``app.ai``) has no database dependency; everything here is
platform data: configuration, registered projects and their context records.

Automatic data (``ProjectProfile``, ``ProjectGitSnapshot``, ``ProjectScanRun``)
is written by scanners and may be replaced freely. ``ProjectKnowledge`` is user
maintained data and must never be written by a scanner.

Timestamps are generated in Python (UTC, naive) rather than by SQLite
``CURRENT_TIMESTAMP`` so that values are consistent on every connection and
comparable in tests.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

from ..core.paths import normalise_project_path, path_key_for

Base = declarative_base()


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (the storage convention here)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class SystemConfig(Base):
    __tablename__ = "system_config"
    id = Column(Integer, primary_key=True)
    key = Column(String(128), unique=True, nullable=False)
    value = Column(Text, nullable=True)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("path_key", name="uq_projects_path_key"),
    )
    id = Column(Integer, primary_key=True)
    name = Column(String(256), nullable=False)
    path = Column(String(1024), nullable=False)
    # Canonical, uniqueness-comparable form of ``path`` (see
    # app/projects/paths.py). The raw ``path`` column keeps whatever the
    # user registered and is never rewritten for uniqueness purposes.
    # A raw-path UNIQUE constraint (design §4) is deliberately not added:
    # ``path_key`` is the real registration rule and follows the filesystem's
    # case behaviour; see P1_4_A_REPORT.md §3.
    path_key = Column(String(1024), nullable=False)
    # "enabled" means the project participates in the app; it is NOT the
    # archive flag. Archived projects keep enabled as-is and set archived_at.
    enabled = Column(Boolean, default=True, nullable=False)
    project_type = Column(String(32), nullable=False, default="unknown")
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)
    last_scan_at = Column(DateTime, nullable=True)
    archived_at = Column(DateTime, nullable=True)

    @classmethod
    def make(cls, *, name: str, path: str, enabled: bool = True,
             project_type: str = "unknown", **extra) -> "Project":
        """Build a row from a raw path, filling ``path`` and ``path_key`` once.

        Single entry point so no caller can write a row whose ``path_key``
        disagrees with ``path``.
        """
        return cls(name=name, path=path,
                   path_key=path_key_for(path),
                   enabled=enabled, project_type=project_type, **extra)

    @property
    def normalised_path(self) -> str:
        return normalise_project_path(self.path)

    profile = relationship(
        "ProjectProfile", back_populates="project", uselist=False,
        cascade="save-update, merge")
    # Knowledge/snapshots/scan runs are removed explicitly, never by cascading
    # from a simple remove operation (see ProjectService.permanently_delete).


class ProjectProfile(Base):
    """Automatic, scanner-produced summary of one project. One row per project."""

    __tablename__ = "project_profiles"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"),
                        nullable=False, unique=True)
    detected_stack = Column(Text, nullable=True)     # JSON text
    structure_summary = Column(Text, nullable=True)  # JSON text
    meta = Column(Text, nullable=True)               # JSON text, structured only
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)
    # P1.4-A (design §4): the scan summary is a machine product and may be
    # replaced freely. These columns are nullable and are not written by the
    # current services; ``structure_summary``/``meta`` above remain the
    # fields readers use, so existing stored data and code paths still work.
    file_stats_json = Column(Text, nullable=True)    # JSON text (histogram)
    entry_points_json = Column(Text, nullable=True)  # JSON text
    truncated = Column(Boolean, nullable=True)       # budget hit during scan
    scanned_at = Column(DateTime, nullable=True)

    project = relationship("Project", back_populates="profile")


class ProjectKnowledge(Base):
    """User-maintained project knowledge. Never written by scanners."""

    __tablename__ = "project_knowledge"
    __table_args__ = (
        # P1.4-A (design §4): one entry per (project, type, title). The
        # column is still named ``knowledge_type`` (the services and the
        # context builder read that name); the constraint is the design's
        # ``UNIQUE(project_id, kind, title)``.
        UniqueConstraint("project_id", "knowledge_type", "title",
                         name="uq_project_knowledge_title"),
    )
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    knowledge_type = Column(String(32), nullable=False)
    title = Column(String(256), nullable=False)
    content = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)


class ProjectGitSnapshot(Base):
    """Point-in-time Git state. At most ``MAX_SNAPSHOTS_PER_PROJECT`` retained."""

    __tablename__ = "project_git_snapshots"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    branch = Column(String(256), nullable=True)
    commit_hash = Column(String(128), nullable=True)
    status_summary = Column(Text, nullable=True)
    remote_url = Column(String(1024), nullable=True)  # sanitised before storing
    captured_at = Column(DateTime, nullable=False)
    # P1.4-A (design §4): recent commits, JSON text; not written yet.
    commits_json = Column(Text, nullable=True)


MAX_SNAPSHOTS_PER_PROJECT = 10


class ProjectScanRun(Base):
    """Audit record of one (future) scan attempt."""

    __tablename__ = "project_scan_runs"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    status = Column(String(32), nullable=False)
    files_scanned = Column(Integer, nullable=False, default=0)
    total_bytes = Column(Integer, nullable=False, default=0)
    truncated = Column(Boolean, nullable=False, default=False)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    # P1.4-A (design §4): which adapter produced the run; not written yet.
    adapter = Column(String(32), nullable=True)


__all__ = [
    "Base",
    "MAX_SNAPSHOTS_PER_PROJECT",
    "Project",
    "ProjectGitSnapshot",
    "ProjectKnowledge",
    "ProjectProfile",
    "ProjectScanRun",
    "SystemConfig",
    "utcnow",
]
