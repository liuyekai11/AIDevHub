"""Custom exceptions for AI Dev Hub."""


class AIHubError(Exception):
    """Base exception for the application."""


class ProviderError(AIHubError):
    """Errors raised by AI providers."""


class ProjectError(AIHubError):
    """Errors raised by the project registry and project context layer."""


class ProjectNotFoundError(ProjectError):
    """The requested project or project-scoped record does not exist."""


class ProjectDataIsolationError(ProjectError):
    """A record does not belong to the project the caller addressed."""


class ProjectContextError(ProjectError, ValueError):
    """A project context operation was refused (P1.4-A protocol errors).

    Also a ``ValueError``: bad arguments to the context layer are argument
    errors first, and callers that already guard ``ValueError`` keep working.
    """


class ProjectPathViolation(ProjectContextError):
    """A path escapes its project root (``..``, a symlink, another root)."""


class ScanBudgetExceeded(ProjectContextError):
    """A scan budget would be exceeded when a hard limit was requested.

    Scanners report a truncated result for budget hits by default; this
    error is for callers that ask for a hard stop instead.
    """


class ProjectPathConflictError(ProjectError):
    """Two or more existing projects resolve to the same canonical path.

    Raised by migration before any DDL runs; the conflicting project ids and
    raw paths are attached on :attr:`conflicts` so callers can report them
    without the migration deleting, merging or overwriting any data.
    """

    def __init__(self, message: str, conflicts: list | None = None):
        super().__init__(message)
        self.conflicts = conflicts or []


class MigrationPathKeyError(ProjectError):
    """A legacy row's canonical path key could not be computed reliably.

    Raised by migration instead of silently falling back to a different key
    rule (which would put one batch of historical rows on a different
    uniqueness basis than the rest). The offending rows — id and original
    ``path`` — are attached on :attr:`projects` so the operator sees exactly
    which records blocked the migration. Nothing has been deleted, merged or
    rewritten: the migration transaction rolls back entirely.
    """

    def __init__(self, message: str, projects: list | None = None):
        super().__init__(message)
        self.projects = projects or []


class MigrationRestoreError(ProjectError):
    """Restoring ``PRAGMA foreign_keys=ON`` after migration failed.

    Raised only when the migration itself succeeded but the connection could
    not be returned to its foreign-keys-on state — the connection has already
    been invalidated (it will be closed instead of pooled), so the database
    is safe, but the caller must not assume the pool is in its normal state.
    When the migration itself failed, this error is not raised; the original
    migration exception propagates with the restore failure chained onto it.
    """


class DuplicateProjectPathError(ProjectError):
    """A registration violated the database-level unique path constraint.

    Wraps SQLAlchemy's ``IntegrityError`` so callers never see a raw driver
    exception and the message never carries credentials or raw SQL.
    """


class ProjectKnowledgeConflictError(ProjectError):
    """Existing knowledge rows repeat a ``(project, type, title)``.

    Raised by migration before any DDL runs; the duplicated groups are
    attached on :attr:`conflicts` (project id, type, title and row ids) so
    the operator can resolve them without the migration deleting, merging or
    rewriting any data.
    """

    def __init__(self, message: str, conflicts: list | None = None):
        super().__init__(message)
        self.conflicts = conflicts or []


class DuplicateProjectKnowledgeError(ProjectError):
    """A knowledge entry repeats an existing ``(project, type, title)``.

    Wraps the database-level unique constraint so the services, the GUI and
    the migration never surface a raw ``IntegrityError`` (which carries SQL).
    The triple is the project's own data and is repeated in the message; no
    row is modified.
    """
