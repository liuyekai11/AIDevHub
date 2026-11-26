"""GUI-1: presenter mapping tests (no Qt required).

Every function in :mod:`app.ui.presenters` turns Service results into plain
strings and rows. These tests drive the real dataclasses and records — the
same shapes the pages receive — and pin the mapping so the widget layer
stays a thin shell.
"""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from app.core.exceptions import ProjectNotFoundError
from app.projects.adapter_base import TechStack
from app.projects.context import (
    GitSnapshotRecord,
    ProjectRecord,
    ScanRunRecord,
)
from app.projects.git_analyzer import GitInfo
from app.projects.understanding.exceptions import (
    UnderstandingFormatError,
    UnderstandingProviderError,
)
from app.projects.understanding.models import (
    EVIDENCE_DETECTED,
    EVIDENCE_INFERRED,
    EVIDENCE_UNKNOWN,
    EvidenceItem,
    ModuleSummary,
)
from app.ui import presenters as view


# ----------------------------------------------------------------------
# Basic formatting
# ----------------------------------------------------------------------
def test_text_uses_placeholder_for_missing_values():
    assert view.text(None) == view.EMPTY
    assert view.text("") == view.EMPTY
    assert view.text("   ") == view.EMPTY
    assert view.text("Python") == "Python"
    assert view.text(3.12) == "3.12"


def test_time_text_formats_datetimes():
    assert view.time_text(None) == view.EMPTY
    assert view.time_text(
        datetime(2026, 11, 9, 10, 30, 5)) == "2026-11-09 10:30:05"
    assert view.time_text("not a date") == "not a date"


def test_size_text_renders_units():
    assert view.size_text(None) == view.EMPTY
    assert view.size_text(-1) == view.EMPTY
    assert view.size_text("x") == view.EMPTY
    assert view.size_text(0) == "0 B"
    assert view.size_text(2048) == "2.0 KB"
    assert view.size_text(5 * 1024 * 1024) == "5.0 MB"


def test_error_label_translates_known_codes_and_keeps_the_code():
    text = view.error_label("no_api_key")
    assert "no_api_key" in text
    assert view.error_label("definitely_not_a_code").endswith(
        "definitely_not_a_code）")
    assert view.error_label(None) == "操作失败"


def test_error_label_of_new_connection_codes_shows_advice():
    for code in ("reasoning_exhausted", "connect_timeout", "read_timeout",
                 "dns_resolution_failed", "connection_refused",
                 "connection_reset", "proxy_error", "tls_error"):
        label = view.error_label(code)
        assert code in label
        assert "建议" in label
        assert label.endswith(f"{code}）")


def test_error_text_of_reasoning_exhaustion_shows_advice():
    error = UnderstandingProviderError(
        "the model spent its output budget on reasoning",
        code="reasoning_exhausted")
    text = view.error_text(error)
    assert "推理耗尽了输出预算" in text
    assert "建议" in text
    assert text.endswith("reasoning_exhausted）")


# ----------------------------------------------------------------------
# Project rows
# ----------------------------------------------------------------------
def _project(**overrides):
    data = dict(id=7, name="demo", path="D:/proj/demo", enabled=True,
                project_type="python", created_at=None, updated_at=None,
                last_scan_at=datetime(2026, 11, 8, 9, 0, 0),
                archived_at=None)
    data.update(overrides)
    return ProjectRecord(**data)


def test_project_row_shows_all_columns():
    row = view.project_row(_project())
    assert row[0] == "7"
    assert row[1] == "demo"
    assert row[2] == "python"
    assert row[3] == "D:/proj/demo"
    assert row[4] == "2026-11-08 09:00:00"
    assert row[5] == "正常"


def test_project_row_marks_archived_and_disabled():
    assert "已归档" in view.project_row(_project(
        archived_at=datetime(2026, 11, 1)))[5]
    assert "已禁用" in view.project_row(_project(enabled=False))[5]


def test_project_rows_keeps_input_order():
    rows = view.project_rows([_project(id=1), _project(id=2)])
    assert [row[0] for row in rows] == ["1", "2"]


# ----------------------------------------------------------------------
# Stack rows
# ----------------------------------------------------------------------
def test_stack_row_accepts_techstack_and_dict():
    stack = TechStack(kind="python", name="Python",
                      evidence=["pyproject.toml"], confidence=1.0,
                      language="Python", framework="FastAPI",
                      package_manager="poetry", version="3.12")
    row = view.stack_row(stack)
    assert row[0] == "python"
    assert row[1] == "Python"
    assert row[2] == "Python"
    assert row[3] == "FastAPI"
    assert row[4] == "poetry"
    assert row[5] == "3.12"
    assert row[6] == "pyproject.toml"
    assert row[7] == "100%"


def test_stack_row_empty_fields_become_placeholder():
    row = view.stack_row({"kind": "web", "name": "React",
                          "evidence": [], "confidence": None})
    assert row[2] == view.EMPTY
    assert row[6] == view.EMPTY
    assert row[7] == view.EMPTY


# ----------------------------------------------------------------------
# Git
# ----------------------------------------------------------------------
def test_git_values_from_analyzer_info():
    info = GitInfo(is_repo=True, branch="main",
                   commit_hash="a" * 40, is_dirty=False,
                   modified_count=2, added_count=1, deleted_count=0,
                   untracked_count=3, ahead=1, behind=2,
                   upstream="origin/main")
    pairs = dict(view.git_values(info))
    assert pairs["仓库"] == "是"
    assert pairs["分支"] == "main"
    assert pairs["提交"] == "a" * 8
    assert pairs["工作区"] == "干净"
    assert "修改 2" in pairs["改动"] and "未跟踪 3" in pairs["改动"]
    assert pairs["领先/落后"] == "+1 / -2"


def test_git_values_from_stored_snapshot_json():
    summary = json.dumps({"is_repo": True, "is_dirty": True, "modified": 4,
                          "added": 0, "deleted": 0, "untracked": 1,
                          "ahead": None, "behind": None,
                          "upstream": None, "errors": []})
    snapshot = GitSnapshotRecord(id=1, project_id=7, branch="release/2.0",
                                 commit_hash="b" * 40,
                                 status_summary=summary,
                                 captured_at=datetime(2026, 11, 9, 8, 0, 0))
    pairs = dict(view.git_snapshot_values(snapshot))
    assert pairs["分支"] == "release/2.0"
    assert pairs["工作区"] == "有未提交改动"
    assert pairs["领先/落后"] == "无上游"
    assert pairs["采集时间"] == "2026-11-09 08:00:00"


def test_git_values_marks_non_repository():
    pairs = dict(view.git_values(GitInfo(is_repo=False)))
    assert pairs["仓库"] == "否（不是 Git 仓库）"


def test_git_values_empty_when_no_data():
    pairs = dict(view.git_values(None))
    assert set(pairs.values()) == {view.EMPTY}


# ----------------------------------------------------------------------
# Scan rows
# ----------------------------------------------------------------------
def test_scan_row_renders_all_columns():
    run = ScanRunRecord(id=3, project_id=7, status="completed",
                        files_scanned=120, total_bytes=4096, truncated=False,
                        error_message=None,
                        started_at=datetime(2026, 11, 9, 10, 0, 0),
                        finished_at=datetime(2026, 11, 9, 10, 0, 2))
    row = view.scan_row(run)
    assert row == ["3", "completed", "120", "4.0 KB", "否",
                   "2026-11-09 10:00:00", "2026-11-09 10:00:02",
                   view.EMPTY]


def test_scan_row_flags_truncation_and_error():
    row = view.scan_row({"id": 4, "status": "truncated", "truncated": True,
                         "error_message": "budget: max_files"})
    assert row[4] == "是"
    assert row[7] == "budget: max_files"


# ----------------------------------------------------------------------
# Context
# ----------------------------------------------------------------------
class _FakeRead:
    def __init__(self):
        from types import SimpleNamespace

        self.project_id = 7
        self.completeness = "partial"
        self.status = "read"
        self.missing_sources = ("git",)
        self.sources = {"project": "read", "git": "not_collected"}
        self.warnings = ("read: git snapshot has not been collected",)
        self.read_at = datetime(2026, 11, 9, 11, 0, 0)
        self.context = SimpleNamespace(
            knowledge_completeness="complete",
            to_json=lambda indent=None: json.dumps(
                {"project": {"project_id": 7}}, ensure_ascii=False,
                indent=indent))


def test_context_summary_lists_status_fields():
    pairs = dict(view.context_summary(_FakeRead()))
    assert pairs["项目 ID"] == "7"
    assert pairs["完整度"] == "partial"
    assert pairs["缺失来源"] == "git"
    assert pairs["知识完整度"] == "complete"
    assert "git=not_collected" in pairs["来源状态"]


def test_context_warnings_are_copied():
    assert view.context_warnings(_FakeRead()) == [
        "read: git snapshot has not been collected"]


def test_context_json_is_indented_deterministic_json():
    rendered = view.context_json(_FakeRead())
    assert json.loads(rendered)["project"]["project_id"] == 7
    assert "\n" in rendered
    assert view.context_json(None) == "{}"


# ----------------------------------------------------------------------
# Understanding
# ----------------------------------------------------------------------
def _result(**overrides):
    from types import SimpleNamespace

    result = SimpleNamespace(
        project_name="demo", overview="A small service.",
        technical_stack_analysis=[EvidenceItem(
            text="Uses FastAPI.", evidence=EVIDENCE_DETECTED,
            basis=("pyproject.toml",))],
        architecture=[EvidenceItem(
            text="Cannot tell.", evidence=EVIDENCE_UNKNOWN)],
        core_modules=[ModuleSummary(name="app", roles=("entry",),
                                    evidence=EVIDENCE_INFERRED)],
        dependencies=[], project_status=[], risks=[], recommendations=[],
        context_completeness="complete",
        knowledge_completeness="complete", context_warnings=[],
        model_info={"model": "deepseek-flash", "provider": "deepseek",
                    "transport": "http", "prompt_version": "1.0",
                    "prompt_chars": 4000, "context_chars": 2600,
                    "prompt_tokens": 900, "completion_tokens": 200,
                    "options": {"temperature": 0.2,
                                "budget": {"max_chars": 120000}}},
        generated_at=datetime(2026, 11, 9, 12, 0, 0))
    for key, value in overrides.items():
        setattr(result, key, value)
    return result


def test_overview_text_falls_back_when_missing():
    assert view.overview_text(_result()) == "A small service."
    assert "未给出概览" in view.overview_text(_result(overview=None))
    assert "未给出概览" in view.overview_text(_result(overview="  "))


def test_evidence_row_translates_level_and_joins_basis():
    row = view.evidence_row(_result().technical_stack_analysis[0])
    assert row[0] == "Uses FastAPI."
    assert row[1] == "已检测"
    assert row[2] == "pyproject.toml"


def test_evidence_row_unknown_keeps_label_and_empty_basis():
    row = view.evidence_row(_result().architecture[0])
    assert row[1] == "无依据"
    assert row[2] == view.EMPTY


def test_module_row_joins_roles():
    row = view.module_row(_result().core_modules[0])
    assert row[0] == "app"
    assert row[1] == "entry"
    assert row[2] == "AI 推断"


def test_result_summary_and_model_info_rows():
    summary = dict(view.result_summary(_result()))
    assert summary["项目"] == "demo"
    assert summary["上下文警告"] == "无"
    info = dict(view.model_info_rows(_result()))
    assert info["模型"] == "deepseek-flash"
    assert info["输入 tokens"] == "900"
    assert info["预算"] == "max_chars=120000"
    assert info["温度"] == "0.2"


def test_model_info_rows_tolerate_missing_fields():
    from types import SimpleNamespace

    info = dict(view.model_info_rows(SimpleNamespace(model_info={})))
    assert info["模型"] == view.EMPTY
    assert info["预算"] == view.EMPTY


def test_section_titles_cover_all_eight_sections():
    keys = [key for key, _title in view.SECTION_TITLES]
    assert keys == ["overview", "technical_stack_analysis", "architecture",
                    "core_modules", "dependencies", "project_status",
                    "risks", "recommendations"]


# ----------------------------------------------------------------------
# Models page
# ----------------------------------------------------------------------
def test_provider_row_and_model_rows():
    from types import SimpleNamespace

    row = view.provider_row("deepseek", "DeepSeek",
                            SimpleNamespace(value="available"),
                            False, ["deepseek-flash"])
    assert row == ["deepseek", "DeepSeek", "available", "否", "deepseek-flash"]

    model = SimpleNamespace(model_id="deepseek-flash", provider="deepseek",
                            purpose="daily analysis", level="flash",
                            enabled=True)
    assert view.model_row(model, "deepseek-flash") == [
        "deepseek-flash", "deepseek", "daily analysis", "flash", "是", "是"]
    assert view.model_row(model, "deepseek-v4-pro")[-1] == ""


def test_connection_rows_show_outcome_and_details():
    rows = view.connection_rows("deepseek", {
        "ok": True, "models": ["deepseek-chat"], "transport": "http",
        "elapsed": 0.42})
    assert rows[0] == ["deepseek 连通性", "通过"]
    flat = [cell for row in rows for cell in row]
    assert "http" in flat and "deepseek-chat" in flat

    rows = view.connection_rows("deepseek", {"ok": False,
                                              "error": "no_api_key"})
    assert ["错误码", "no_api_key"] in rows

    assert view.connection_rows("deepseek", None) == [
        ["deepseek", "Provider 返回了意外结果"]]


def test_api_key_state_never_reveals_the_value():
    assert view.api_key_state(True) == "已配置（值不显示）"
    assert view.api_key_state(False) == "未配置"


def test_api_key_source_text_names_the_source_only():
    assert "环境变量" in view.api_key_source_text("env")
    assert "本应用" in view.api_key_source_text("saved")
    assert view.api_key_source_text("none") == "未配置"
    assert view.api_key_source_text(None) == "未配置"
    assert view.api_key_source_text("something-else") == "未配置"


def test_api_key_hint_explains_the_current_route():
    assert "尚未配置" in view.api_key_hint("none")
    assert "立即生效" in view.api_key_hint("saved")
    assert "环境变量" in view.api_key_hint("env")
    assert "清除" in view.api_key_hint("env")
    off = view.api_key_hint("env", saving_enabled=False)
    assert "AI_SAVE_API_KEY" in off and "环境变量" in off


def test_key_error_text_uses_the_rejection_reason():
    from app.ai.credential_store import KeyRejected

    text = view.key_error_text(KeyRejected("key_has_whitespace"))
    assert "空白" in text and "key_has_whitespace" in text
    from app.ai.credential_store import CredentialError

    text = view.key_error_text(CredentialError("key_saving_disabled"))
    assert "key_saving_disabled" in text


# ----------------------------------------------------------------------
# Errors
# ----------------------------------------------------------------------
def test_exception_code_uses_stable_codes():
    from app.projects.understanding.exceptions import (
        UnderstandingProviderError,
    )

    error = UnderstandingProviderError("x", code="rate_limited")
    assert view.exception_code(error) == "rate_limited"
    assert view.error_text(error).endswith("rate_limited）")
    assert view.exception_code(ProjectNotFoundError("nope")) == \
        "project_not_found"
    assert view.exception_code(ValueError("boom")) == "ValueError"


# ----------------------------------------------------------------------
# AI assistant (Task F1)
# ----------------------------------------------------------------------
def _turn(**overrides):
    from app.projects.assistant import AssistantTurn

    fields = dict(project_id=1, question="入口在哪？", answer="main.py。",
                  model="deepseek-chat", provider="deepseek", transport="http",
                  elapsed_ms=820, context_chars=10979, prompt_chars=11200,
                  knowledge_entries=2, history_turns=1,
                  completeness="complete", prompt_tokens=3000,
                  completion_tokens=60)
    fields.update(overrides)
    return AssistantTurn(**fields)


def test_chat_transcript_shows_each_turn_with_its_footer():
    text_value = view.chat_transcript([_turn()])
    assert "【用户】\n入口在哪？" in text_value
    assert "【助手】\nmain.py。" in text_value
    assert "模型 deepseek-chat" in text_value
    assert "上下文 10979 字符" in text_value
    assert "耗时 820 ms" in text_value
    assert "用户知识 2 条" in text_value


def test_chat_transcript_handles_empty_answer_and_messages():
    from app.projects.assistant import AssistantMessage

    assert "【助手】\n—" in view.chat_bubble("助手", "")
    text_value = view.chat_transcript([AssistantMessage("q", "")])
    assert "【助手】\n—" in text_value
    assert "模型" not in text_value  # a message has no footer


def test_assistant_error_text_maps_its_own_code():
    from app.projects.assistant import AssistantEmptyQuestionError

    message = view.assistant_error_text(AssistantEmptyQuestionError())
    assert "问题不能为空" in message and "empty_question" in message


def test_assistant_error_text_reuses_provider_labels():
    from app.projects.assistant import AssistantProviderFailure

    message = view.assistant_error_text(
        AssistantProviderFailure(code="rate_limited", model=None))
    assert "限流" in message and "rate_limited" in message


def test_error_text_of_unparseable_answer_is_chinese_not_a_class_name():
    error = UnderstandingFormatError("answer is not structured JSON")
    text = view.error_text(error)
    assert text.startswith("模型返回的内容无法解析为结构化结果")
    assert "建议：" in text
    assert text.endswith("UnderstandingFormatError）")
    assert "not structured JSON" not in text


def test_live_git_info_shows_remote_host_and_capture_time():
    """A fresh analysis is as complete as the stored snapshot view.

    ``GitInfo`` has no ``remote_host`` or ``captured_at``; without mapping
    them from ``remote_url`` and "now", refreshing Git on the Projects page
    showed "—" for both where the stored snapshot shows a host and a time.
    """
    info = GitInfo(
        is_repo=True, repository_root=r"D:/x", branch="main",
        commit_hash="a" * 40, is_detached=False, is_dirty=True,
        modified_count=3, added_count=0, deleted_count=0,
        untracked_count=2, ahead=None, behind=None, upstream=None,
        remote_url="https://user:secret@github.com/owner/repo.git",
        recent_commits=(), errors=[], git_available=True)
    values = dict(view.git_values(info))
    assert values["远端主机"] == "github.com"
    assert values["采集时间"] != view.EMPTY
    assert values["改动"] == "修改 3 / 新增 0 / 删除 0 / 未跟踪 2"
    assert "secret" not in json.dumps(values, ensure_ascii=False)


def test_error_text_of_plain_exception_shows_class_name():
    assert "ValueError" in view.error_text(ValueError("secret detail"))
    # The exception text itself never enters the message.
    assert "secret detail" not in view.error_text(ValueError("secret detail"))


# ----------------------------------------------------------------------
# AI assistant attachments (Task F2)
# ----------------------------------------------------------------------
def test_turn_footer_shows_attachments_only_when_present():
    assert "附加文件" not in view.turn_footer(_turn())
    footer = view.turn_footer(_turn(files_read=2, search_queries=1,
                                    search_hits=5, materials_truncated=True))
    assert "附加文件 2 个" in footer
    assert "搜索 1 组 / 命中 5 处" in footer
    assert "材料已截断" in footer


def test_material_error_text_uses_the_chinese_label_and_code():
    line = view.material_error_text({"request": "a.py",
                                     "code": "path_not_found"})
    assert line.startswith("a.py：")
    assert "项目中没有这个文件" in line and "path_not_found" in line
    unknown = view.material_error_text({"request": "b", "code": "odd_code"})
    assert "odd_code" in unknown


def test_material_errors_text_is_empty_without_failures():
    assert view.material_errors_text(()) == ""
    text_value = view.material_errors_text(
        [{"request": "x", "code": "binary_file"},
         {"request": "y", "code": "no_search_hits"}])
    assert text_value.count("\n") == 1
    assert "二进制" in text_value and "没有匹配结果" in text_value


# ----------------------------------------------------------------------
# P1.3-B: connectivity check names the key source it used
# ----------------------------------------------------------------------
def test_connection_rows_name_the_source_the_probe_used():
    rows = view.connection_rows("deepseek", {
        "ok": False, "error": "unauthorized", "transport": "http",
        "elapsed": 0.2, "api_key_source": "saved"})
    assert ["错误码", "unauthorized"] in rows
    assert ["本次使用的 Key 来源", "本应用已保存"] in rows
    assert ["传输方式", "http"] in rows


def test_connection_rows_show_an_absent_source_explicitly():
    rows = view.connection_rows("deepseek", {
        "ok": False, "error": "no_api_key", "api_key_source": "none",
        "transport": "http"})
    assert ["本次使用的 Key 来源", "未配置"] in rows


def test_connection_rows_without_a_source_keep_the_old_shape():
    # A manager that does not stamp: no invented source line.
    rows = view.connection_rows("deepseek", {"ok": True, "transport": "http"})
    assert all("Key 来源" not in cell for row in rows for cell in row)


def test_connection_source_line_names_the_source_or_its_absence():
    line = view.connection_source_line("deepseek", "env")
    assert "deepseek" in line and "环境变量" in line
    absent = view.connection_source_line("deepseek", "none")
    assert "未使用 API Key" in absent and "不代表账号可用性" in absent
    # Unknown shapes never render as a half-empty source.
    assert "未使用 API Key" in view.connection_source_line("deepseek", None)


def test_save_check_hint_reports_the_source_and_suggests_a_check():
    hint = view.save_check_hint("deepseek", "saved")
    assert "即生效" in hint and "本应用已保存" in hint
    assert "检查连通性" in hint
    env = view.save_check_hint("deepseek", "env")
    assert "环境变量" in env and "检查连通性" in env
    none = view.save_check_hint("deepseek", "none")
    assert "即生效" in none and "检查连通性" not in none
