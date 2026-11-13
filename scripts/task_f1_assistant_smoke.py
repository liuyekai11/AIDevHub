"""Task F1: one real DeepSeek round trip through the assistant service.

Reads the first registered project's stored context (read-only), asks one
short question and one follow-up, and prints the answers, timing and the
context size that went to the model. Nothing is written to the database.

Usage:  .venv/Scripts/python.exe scripts/task_f1_assistant_smoke.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.ui.app_services import AppServices  # noqa: E402


def main() -> int:
    services = AppServices()
    projects = services.list_projects()
    if not projects:
        print("no registered projects")
        return 2
    project = projects[0]
    print(f"project {project.id} · {project.name}")

    first = services.ask(project.id, "用三句话介绍这个项目的整体结构。")
    print(f"\n[1] {first.elapsed_ms} ms, context {first.context_chars} chars, "
          f"model {first.model}, tokens {first.prompt_tokens}/"
          f"{first.completion_tokens}\n{first.answer}\n")

    second = services.ask(
        project.id, "上一轮你说了什么？另外这个项目登录认证在哪？",
        history=[first.as_message()])
    print(f"[2] {second.elapsed_ms} ms, context {second.context_chars} chars, "
          f"history {second.history_turns} turn(s)\n{second.answer}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
