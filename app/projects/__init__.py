"""Project registration, user knowledge and project context data layer.

Exports cover the services, repositories, the scanner, the Git analyzer
and the stack-detection adapters. The Project Context Builder belongs to a
later phase.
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
from .adapter_base import STACK_KINDS, ProjectAdapter, ProjectInfo, TechStack
from .git_analyzer import (
    GIT_ANALYZER_VERSION,
    GitAnalyzer,
    GitCommandError,
    GitCommit,
    GitInfo,
    GitNotInstalledError,
    GitTimeoutError,
)
from .adapters.stack_detector import StackDetector, sort_stacks
from .registry import AdapterRegistry, default_registry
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
    "STACK_KINDS",
    "StackDetector",
    "TechStack",
    "default_registry",
    "sort_stacks",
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
