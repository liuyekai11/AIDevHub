"""B3-02-A-T: seed the command page with review plans, launch nothing.

Plans are a *session intent*: ``live.py`` says they stay in memory. So a
separate seeder process would be useless — the plans would die with it.
This module is meant to be imported by whatever process shows the window
(``task_f4_b3_02_t_manual_window.py`` for the reviewer,
``task_f4_b3_02_t_seed_check.py`` for a headless self-check), and it seeds
through **the window's own service** — the one the Commands page reads.

Rules this module keeps:

* every plan is created with ``CommandRunService.create_plan`` and moved
  with ``confirm`` / ``authorize`` / ``refuse`` — never by touching the
  plans dict, and never re-implementing a transition;
* the commands are read-only git subcommands (allow-listed, no side
  effects); none is ever started — ``start_run`` and every process
  factory are spied on, and the spies must stay at zero;
* every plan's ``reason`` starts with ``MARKER`` so it cannot be mistaken
  for a real user plan;
* nothing is written to disk: no plans on disk by design, and no run, so
  ``run_history.json`` is never touched.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

#: Prefix of every seeded plan's ``reason`` (shown in the page's 说明 column).
MARKER = "【B3-02-A-T 验收】"


@dataclass
class Seed:
    name: str                         # what the reviewer is meant to try
    plan_id: str
    state: str                        # the state right after seeding
    command: str
    expectation: str


@dataclass
class SeedResult:
    seeds: List[Seed] = field(default_factory=list)
    error: Optional[str] = None
    start_calls: int = 0
    popen_calls: int = 0
    notes: List[str] = field(default_factory=list)


class _Spy:
    """Count calls to the service's start and to every process factory."""

    def __init__(self) -> None:
        self.starts = 0
        self.popens = 0
        self._saved: List[Tuple[object, str, object]] = []

    def _wrap(self, owner, name, counter):
        original = getattr(owner, name, None)
        if original is None:
            return

        def _recorded(*args, **kwargs):
            setattr(self, counter, getattr(self, counter) + 1)
            return original(*args, **kwargs)

        self._saved.append((owner, name, original))
        setattr(owner, name, _recorded)

    def __enter__(self):
        from app.projects.command_runs import launcher as launcher_mod
        from app.projects.command_runs.service import CommandRunService

        self._wrap(CommandRunService, "start_run", "starts")
        self._wrap(launcher_mod.subprocess, "Popen", "popens")
        self._wrap(subprocess, "Popen", "popens")
        return self

    def __exit__(self, *exc):
        for owner, name, original in reversed(self._saved):
            setattr(owner, name, original)
        del self._saved[:]
        return False


def _project(window) -> Optional[int]:
    state = window.state
    project = state.current
    project_id = getattr(project, "id", None)
    if project_id is not None:
        return int(project_id)
    if state.projects:
        return int(state.projects[0].id)
    return None


def seed(window) -> SeedResult:
    """Create the four review plans on ``window``'s own command service."""
    from app.projects.command_runs.models import (
        ORIGIN_AI, ORIGIN_USER, CommandRequest,
    )
    from app.ui.commands_page import CommandsPage

    result = SeedResult()
    page = None
    for candidate in window.pages:
        if isinstance(candidate, CommandsPage):
            page = candidate
            break
    if page is None:
        result.error = "the window has no CommandsPage"
        return result

    project_id = _project(window)
    # The project's own directory — the same root the page's gate inspects.
    cwd = "." if project_id is not None else ""
    service = page.command_service
    result.notes.append(f"service: {type(service).__name__} "
                        f"project_id={project_id} cwd={cwd!r}")

    def request(program, args, origin, reason):
        return CommandRequest(program=program, args=tuple(args),
                              origin=origin, project_id=project_id or 0,
                              cwd=cwd, reason=MARKER + reason)

    def shown(plan):
        return f"{plan.request.program} " + " ".join(plan.request.args)

    # Read-only git subcommands only: allow-listed, and nothing is started.
    # The first stays a draft; the next two are moved from it below.
    draft = service.create_plan(request(
        "git", ("status", "--short"), ORIGIN_USER,
        "草稿：请测试「确认计划」「拒绝计划」"))
    if draft.state != "draft":
        result.error = (f"草稿 plan was created as {draft.state!r}, "
                        f"code={getattr(draft, 'code', None)!r}")
        return result

    pending = service.create_plan(request(
        "git", ("log", "--oneline", "-n5"), ORIGIN_USER,
        "待确认：请测试「授权执行」「拒绝计划」"))
    pending = service.confirm(pending.plan_id)

    authorized = service.create_plan(request(
        "git", ("branch",), ORIGIN_USER, "已授权：三个操作都应不可用"))
    authorized = service.confirm(authorized.plan_id)
    authorized = service.authorize(authorized.plan_id)

    # The catalog refuses an AI-originated command outright, so the plan is
    # born terminal — the service owns that decision, this module does not.
    refused = service.create_plan(request(
        "python", ("-c", "print(1)"), ORIGIN_AI,
        "已拒绝：AI 提议的命令（无需任何操作）"))
    if refused.state != "refused":
        result.error = (f"已拒绝 plan was created as {refused.state!r}, "
                        f"code={getattr(refused, 'code', None)!r}")
        return result

    # The order here is only the order they were made in; the table sorts.
    result.seeds = [
        Seed("草稿计划", draft.plan_id, draft.state, shown(draft),
             "选中它：「确认计划」「拒绝计划」可用，「授权执行」不可用"),
        Seed("待确认计划", pending.plan_id, pending.state, shown(pending),
             "选中它：「授权执行」「拒绝计划」可用，「确认计划」不可用"),
        Seed("已授权计划", authorized.plan_id, authorized.state,
             shown(authorized), "选中它：三个操作都应不可用"),
        Seed("已拒绝计划", refused.plan_id, refused.state, shown(refused),
             "选中它：三个操作都应不可用，说明列显示拒绝原因"),
    ]

    # Read back through the same public queries the page uses.
    open_ids = {plan.plan_id for plan in service.open_plans()}
    refused_ids = {plan.plan_id for plan in service.refused_plans()}
    for item in result.seeds:
        if item.state == "refused":
            ok = item.plan_id in refused_ids and item.plan_id not in open_ids
        else:
            ok = item.plan_id in open_ids and item.plan_id not in refused_ids
        result.notes.append(
            f"{item.name}: state={item.state} listed={'yes' if ok else 'NO'}")

    page.refresh_plans()
    result.start_calls = 0
    return result


def seed_counted(window) -> SeedResult:
    """``seed`` plus the start/process counts observed while seeding."""
    spy = _Spy()
    with spy:
        result = seed(window)
    result.start_calls = spy.starts
    result.popen_calls = spy.popens
    return result
