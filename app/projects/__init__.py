"""Project registration, user knowledge and project context data layer.

Only ``ProjectService`` and ``repositories`` are exported here; scanning,
Git analysis and context building belong to later phases.
"""

from .context import (
    GitSnapshotRecord,
    KnowledgeRecord,
    KnowledgeType,
    ProfileRecord,
    ProjectRecord,
    ProjectType,
    ScanRunRecord,
    ScanStatus,
    sanitize_remote_url,
)
from .adapter_base import ProjectAdapter, ProjectInfo
from .registry import AdapterRegistry
from .repositories import (
    GitSnapshotRepository,
    KnowledgeRepository,
    ProfileRepository,
    ProjectRepository,
    ScanRunRepository,
)
from .service import ProjectService

__all__ = [
    "AdapterRegistry",
    "GitSnapshotRecord",
    "GitSnapshotRepository",
    "KnowledgeRecord",
    "KnowledgeRepository",
    "KnowledgeType",
    "ProfileRecord",
    "ProfileRepository",
    "ProjectAdapter",
    "ProjectInfo",
    "ProjectRecord",
    "ProjectRepository",
    "ProjectService",
    "ProjectType",
    "ScanRunRecord",
    "ScanRunRepository",
    "ScanStatus",
    "sanitize_remote_url",
]
