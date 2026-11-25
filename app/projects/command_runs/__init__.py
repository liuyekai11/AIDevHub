"""Command-run planning and execution (Tasks F4-B1/B2).

The package wires the layers the tasks fixed: the **catalog** says what
may ever run; :mod:`.validate` (pure functions) says whether one request
fits it; :class:`~.service.CommandRunService` owns the plans and the
single-use authorization gate; :mod:`.identity_default` proves a target's
identity by reading the file system; :mod:`.launcher` is the one place a
process is created — only on a host the probe proves (POSIX; Windows
still refuses in this phase); :mod:`.runner` holds the execution
policy (environment, pytest marking, stable codes).
:meth:`~.service.CommandRunService.start_run` performs the atomic
``authorized → running`` transition and asks the launcher; where the
host cannot be proven it answers ``command_launch_unavailable`` and
leaves the plan ``authorized`` and usable. The GUI is the later task (B3).

Design rules (all enforced by tests):

* **structured argv only.** An argument list is a tuple of strings; a
  single command-line string is refused everywhere it could appear —
  parsing, validation, editing. No shell, no interpreter, ever.
* **AI proposes, the user disposes.** The AI may propose a command only
  through the catalog entries marked for it (the six read-only git
  subcommands in this version), under the same grammar and allow-lists a
  user request passes, with no timeout or environment of its own. A
  proposal becomes a ``draft`` plan that only the user can confirm and
  authorize; a proposal that breaks the grammar is a terminal ``refused``
  plan, so no sequence of calls can walk a refusal to ``authorized``.
* **risk is local and ratchet-only.** A catalog entry fixes a floor;
  validation can raise it, never lower it, and an AI-originated request is
  capped at ``medium``.
* **identity is proven or refused.** The B1 checker answers "unproven"
  for everything; the B2 checker reads the file system, photographs the
  executable at authorization and re-verifies it before a launch. An
  unprovable target is a refusal, never an assumption.
* **pytest runs project code.** ``python_pytest`` is marked
  :data:`~.runner.PYTEST_IS_CODE_EXECUTION`; it is a code execution, not
  a read-only command.
"""
from .catalog import (
    GIT_ENTRY, PYTEST_ENTRY, PYTEST_FIXED_ARGV, PYTHON_ENTRY, ProgramEntry,
    ai_proposable_keys, catalog_keys, check_git_args, entry_for,
    project_python_candidates,
)
from .exceptions import (
    ArgumentError, CommandRunError, PlanStateError, ProposalFormatError,
)
from .history import (
    HISTORY_LIMIT, MemoryHistoryStore, RunHistoryStore,
)
from .identity import (
    CODE_CHECK_UNAVAILABLE, FileIdentity, IDENTITY_STATES, IdentityReport,
    IdentityChecker, STATE_CHANGED, STATE_PROVEN, STATE_UNPROVEN,
    UnprovenIdentity,
)
from .identity_default import (
    CODE_GIT_CONFIG_UNSAFE, DANGEROUS_CONFIG_KEYS, SystemIdentity,
    dangerous_reason, parse_git_config, read_git_config,
)
from .launcher import (
    LaunchUnavailable, Launcher, RawResult, host_supports_launch,
    launch_supported,
)
from .models import (
    CODE_AI_PROPOSAL_REFUSED, CODE_ARG_INJECTION, CODE_ARG_NOT_ALLOWED,
    CODE_BAD_ARGS, CODE_BAD_CWD, CODE_BAD_ENV, CODE_BAD_TIMEOUT,
    CODE_COMMAND_BUSY, CODE_COMMAND_NOT_ALLOWED, CODE_CWD_ESCAPE,
    CODE_EXECUTABLE_UNKNOWN, CODE_PLAN_ALREADY_RUN,
    CODE_PLAN_INVALID_TRANSITION, CODE_PLAN_NOT_CONFIRMABLE, CODE_PLAN_STALE,
    CODE_PROGRAM_UNKNOWN, CODE_PROPOSAL_INVALID, CODE_RUNNER_BOUNDARY,
    COMMAND_RUN_VERSION, CommandPlan, CommandRequest, CommandSpec,
    DEFAULT_TIMEOUT_SECONDS, MAX_RECORDS_KEPT, MAX_STREAM_BYTES,
    MAX_TIMEOUT_SECONDS, MIN_TIMEOUT_SECONDS, ORIGIN_AI, ORIGIN_USER,
    ORIGINS, RISK_GRADES, RISK_HIGH, RISK_LOW, RISK_MAX_AI, RISK_MEDIUM,
    RUN_CANCELLED, RUN_DONE, RUN_FAILED, RUN_STATUSES, RUN_TIMEOUT,
    RunOutcome, RunRecord, STATES, STATE_AUTHORIZED, STATE_CANCELLED,
    STATE_CODES, STATE_DRAFT, STATE_EXPIRED, STATE_FAILED, STATE_FINISHED,
    STATE_PENDING_CONFIRM, STATE_REFUSED, STATE_RUNNING, STATE_TIMEOUT,
    TERMINAL_STATES, TRANSITIONS, ValidationReport, cap_risk, raise_risk,
    risk_rank, summarise_output,
)
from .prompt import (
    MAX_TOP_LEVEL_OBJECTS, PROMPT_VERSION, ParsedProposal,
    build_command_prompt, parse_proposal,
)
from .service import CONFIRMERS, OPEN_STATES, CommandRunService
from .runner import (
    CODE_EXECUTION_PROGRAMS, CODE_LAUNCH_UNAVAILABLE, CODE_PLAN_SUPERSEDED,
    CODE_PROCESS_FAILED, CODE_START_CANCELLED, EXECUTION_CODES,
    FORCED_ENVIRONMENT, PYTEST_IS_CODE_EXECUTION, authorization_refusal,
    build_environment, execution_refusal, is_code_execution, to_outcome,
)
from .validate import (
    ENV_WHITELIST, IGNORED_DIRECTORIES, check_args, check_cwd,
    check_environment, check_timeout, validate_request,
)

__all__ = [
    "ArgumentError", "CODE_AI_PROPOSAL_REFUSED", "CODE_ARG_INJECTION",
    "CODE_ARG_NOT_ALLOWED", "CODE_BAD_ARGS", "CODE_BAD_CWD", "CODE_BAD_ENV",
    "CODE_BAD_TIMEOUT", "CODE_CHECK_UNAVAILABLE", "CODE_COMMAND_BUSY",
    "CODE_COMMAND_NOT_ALLOWED", "CODE_CWD_ESCAPE", "CODE_EXECUTABLE_UNKNOWN",
    "CODE_EXECUTION_PROGRAMS", "CODE_GIT_CONFIG_UNSAFE",
    "CODE_LAUNCH_UNAVAILABLE", "CODE_PLAN_ALREADY_RUN",
    "CODE_PLAN_INVALID_TRANSITION", "CODE_PLAN_NOT_CONFIRMABLE",
    "CODE_PLAN_STALE", "CODE_PLAN_SUPERSEDED", "CODE_PROCESS_FAILED",
    "CODE_PROGRAM_UNKNOWN", "CODE_PROPOSAL_INVALID", "CODE_RUNNER_BOUNDARY",
    "CODE_START_CANCELLED", "COMMAND_RUN_VERSION",
    "CommandPlan", "CommandRequest", "CommandRunError", "CommandRunService",
    "CommandSpec", "CONFIRMERS", "DANGEROUS_CONFIG_KEYS",
    "DEFAULT_TIMEOUT_SECONDS", "ENV_WHITELIST", "EXECUTION_CODES",
    "FORCED_ENVIRONMENT", "FileIdentity", "GIT_ENTRY", "HISTORY_LIMIT",
    "IDENTITY_STATES",
    "IGNORED_DIRECTORIES", "IdentityChecker", "IdentityReport",
    "LaunchUnavailable", "Launcher", "MAX_RECORDS_KEPT", "MAX_STREAM_BYTES",
    "MAX_TIMEOUT_SECONDS", "MAX_TOP_LEVEL_OBJECTS", "MIN_TIMEOUT_SECONDS",
    "MemoryHistoryStore", "OPEN_STATES", "ORIGIN_AI", "ORIGIN_USER",
    "ORIGINS", "PROMPT_VERSION",
    "PYTEST_ENTRY", "PYTEST_FIXED_ARGV", "PYTEST_IS_CODE_EXECUTION",
    "PYTHON_ENTRY", "ParsedProposal", "ProgramEntry", "RISK_GRADES",
    "RISK_HIGH", "RISK_LOW", "RISK_MAX_AI", "RISK_MEDIUM", "RUN_CANCELLED",
    "RUN_DONE", "RUN_FAILED", "RUN_STATUSES", "RUN_TIMEOUT", "RawResult",
    "RunHistoryStore", "RunOutcome", "RunRecord", "STATE_AUTHORIZED",
    "STATE_CANCELLED",
    "STATE_CHANGED", "STATE_CODES", "STATE_DRAFT", "STATE_EXPIRED",
    "STATE_FAILED", "STATE_FINISHED", "STATE_PENDING_CONFIRM",
    "STATE_PROVEN", "STATE_REFUSED", "STATE_RUNNING", "STATE_TIMEOUT",
    "STATE_UNPROVEN", "STATES", "SystemIdentity", "TERMINAL_STATES",
    "TRANSITIONS", "UnprovenIdentity", "ValidationReport",
    "ai_proposable_keys", "authorization_refusal", "build_command_prompt",
    "build_environment", "cap_risk", "catalog_keys", "check_args",
    "check_cwd", "check_environment", "check_git_args", "check_timeout",
    "dangerous_reason", "entry_for", "execution_refusal",
    "host_supports_launch", "is_code_execution", "launch_supported",
    "parse_git_config", "parse_proposal", "project_python_candidates",
    "raise_risk", "read_git_config", "risk_rank", "summarise_output",
    "to_outcome", "validate_request",
]
