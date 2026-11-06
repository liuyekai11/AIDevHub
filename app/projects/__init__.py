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
from .git_analyzer import (
    GIT_ANALYZER_VERSION,
    GitAnalyzer,
    GitCommandError,
    GitCommit,
    GitInfo,
    GitNotInstalledError,
    GitTimeoutError,
)
from .registry import AdapterRegistry
from .repositories import (
    GitSnapshotRepository,
    KnowledgeRepository,
    ProfileRepository,
    ProjectRepository,
    ScanRunRepository,
)
from .service import ProjectContextService, ProjectService
from .scanner import (
    ProjectScanner,
    SCANNER_VERSION,
    ScanBudget,
    ScanPathError,
    ScanResult,
)

__all__ = [
    "AdapterRegistry",
    "GIT_ANALYZER_VERSION",
    "GitAnalyzer",
    "GitCommandError",
    "GitCommit",
    "GitInfo",
    "GitNotInstalledError",
    "GitSnapshotRecord",
    "GitSnapshotRepository",
    "GitTimeoutError",
    "KnowledgeRecord",
    "KnowledgeRepository",
    "KnowledgeType",
    "ProfileRecord",
    "ProfileRepository",
    "ProjectAdapter",
    "ProjectContextService",
    "ProjectInfo",
    "ProjectRecord",
    "ProjectRepository",
    "ProjectScanner",
    "ProjectService",
    "ProjectType",
    "SCANNER_VERSION",
    "ScanBudget",
    "ScanPathError",
    "ScanResult",
    "ScanRunRecord",
    "ScanRunRepository",
    "ScanStatus",
    "sanitize_remote_url",
]
