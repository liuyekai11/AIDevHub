"""Pure presentation helpers shared by the GUI pages.

Nothing here imports Qt: every function turns a Service result into plain
strings, rows or lists so the mapping can be unit-tested without a display,
and the widgets stay a thin layer over it.

Presentation never invents data. A missing value is shown as the same
placeholder (:data:`EMPTY`), evidence levels are copied verbatim from the
result, and error text is built from the stable error code Service layers
already expose — never from raw exception text, which could carry request
details or credentials.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from urllib.parse import urlsplit
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

EMPTY = "—"

#: Stable labels for the evidence levels (strings come from P1.5-A).
EVIDENCE_LABELS: Dict[str, str] = {
    "detected": "已检测",
    "knowledge": "用户知识",
    "inferred": "AI 推断",
    "unknown": "无依据",
}

#: Stable Chinese text for provider error codes. Unknown codes fall back to
#: the code itself so nothing is hidden; the code is never translated away.
ERROR_LABELS: Dict[str, str] = {
    "timeout": "模型请求超时",
    "rate_limited": "请求被限流，请稍后重试",
    "unauthorized": "Provider 拒绝了凭据，请检查 API Key",
    "no_api_key": "Provider 未配置 API Key",
    "truncated": "模型回答被截断",
    "reasoning_exhausted": "模型推理耗尽了输出预算",
    "empty_content": "模型返回了空内容",
    "content_filtered": "模型回答被内容过滤器拦截",
    "connection_failed": "无法连接 Provider",
    "connect_timeout": "连接模型服务超时",
    "read_timeout": "等待模型响应超时",
    "dns_resolution_failed": "无法解析模型服务域名",
    "connection_refused": "模型服务拒绝连接",
    "connection_reset": "连接被模型服务重置",
    "proxy_error": "代理导致无法连接模型服务",
    "tls_error": "与模型服务建立安全连接失败",
    "server_error": "Provider 服务端错误",
    "invalid_response": "Provider 返回了不可用的响应",
    "request_failed": "模型请求失败",
    "provider_failed": "模型请求失败",
    "provider_unavailable": "Provider 不可用（检查模型配置或 API Key）",
    "invalid_provider_result": "Provider 返回了意外结果",
    # Raised by the understanding Service when the model's answer is not
    # usable structured JSON; the code is the exception class name.
    "UnderstandingFormatError": "模型返回的内容无法解析为结构化结果",
    "UnderstandingProviderError": "AI 理解调用失败",
    "UnderstandingError": "AI 理解失败",
    "project_not_found": "项目不存在（可能已被删除）",
}

#: Next step shown after the label, so a user can act on the error instead
#: of only reading its name. Kept separate from the label: the label names
#: the problem, the advice says what to do.
ERROR_ADVICE: Dict[str, str] = {
    "timeout": "建议：稍后重试，或检查网络与代理设置。",
    "rate_limited": "建议：等待一段时间后重试。",
    "unauthorized": "建议：核对 .env 中的 API Key 是否有效。",
    "no_api_key": "建议：在 .env 中配置 DEEPSEEK_API_KEY 后重启。",
    "truncated": "建议：重试一次；若持续出现，请检查上下文是否过大。",
    "reasoning_exhausted": "建议：重试一次；该请求已关闭推理模式，若仍出现请稍后重试。",
    "empty_content": "建议：重试一次。",
    "content_filtered": "建议：调整项目知识或上下文内容后重试。",
    "connection_failed": "建议：检查网络连接与代理设置后重试。",
    "connect_timeout": "建议：检查网络连接或代理后重试。",
    "read_timeout": "建议：稍后重试；网络较慢时可增大超时设置。",
    "dns_resolution_failed": "建议：检查网络与 DNS，或确认 DEEPSEEK_BASE_URL 正确。",
    "connection_refused": "建议：确认 DEEPSEEK_BASE_URL 正确，并检查防火墙或代理。",
    "connection_reset": "建议：稍后重试；若持续出现请检查代理或 VPN。",
    "proxy_error": "建议：检查系统代理或 HTTP(S)_PROXY 设置。",
    "tls_error": "建议：检查系统证书与代理，或确认 DEEPSEEK_BASE_URL 为 https。",
    "server_error": "建议：稍后重试。",
    "invalid_response": "建议：稍后重试；若持续出现请检查网关配置。",
    "request_failed": "建议：稍后重试。",
    "provider_failed": "建议：稍后重试。",
    "provider_unavailable": "建议：检查模型配置与 API Key 后重试。",
    "invalid_provider_result": "建议：稍后重试。",
    "UnderstandingFormatError": "建议：重试一次；若持续出现，请检查日志中的解析信息与上下文是否过大。",
    "UnderstandingProviderError": "建议：稍后重试，或检查网络与模型配置。",
    "UnderstandingError": "建议：稍后重试。",
    "project_not_found": "建议：刷新项目列表后重新选择。",
}


def text(value: Any) -> str:
    """A display string for a possibly empty value."""
    if value is None:
        return EMPTY
    rendered = str(value).strip()
    return rendered if rendered else EMPTY


def error_label(code: Optional[str]) -> str:
    """Human text, the next step, and the stable code.

    Never includes exception text. The code stays visible untranslated so a
    user can report it exactly.
    """
    if not code:
        return "操作失败"
    label = ERROR_LABELS.get(str(code), "操作失败")
    advice = ERROR_ADVICE.get(str(code))
    if advice:
        return f"{label}。{advice}（错误码：{code}）"
    return f"{label}（错误码：{code}）"


def time_text(value: Any) -> str:
    if value is None:
        return EMPTY
    try:
        return value.strftime("%Y-%m-%d %H:%M:%S")
    except AttributeError:
        return text(value)


def size_text(total_bytes: Any) -> str:
    try:
        number = float(total_bytes)
    except (TypeError, ValueError):
        return EMPTY
    if number < 0:
        return EMPTY
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if number < 1024 or unit == "TB":
            return f"{number:.0f} {unit}" if unit == "B" else \
                f"{number:.1f} {unit}"
        number /= 1024
    return EMPTY


# ----------------------------------------------------------------------
# Projects
# ----------------------------------------------------------------------
PROJECT_HEADERS = ("ID", "名称", "类型", "路径", "最近扫描", "状态")


def project_row(record: Any) -> List[str]:
    """One row of the project table."""
    status = "已归档" if getattr(record, "archived_at", None) else "正常"
    if getattr(record, "enabled", True) is False:
        status += " / 已禁用"
    return [str(record.id), text(record.name), text(record.project_type),
            text(record.path), time_text(record.last_scan_at), status]


def project_rows(records: Sequence[Any]) -> List[List[str]]:
    return [project_row(record) for record in records]


# ----------------------------------------------------------------------
# Technical stack
# ----------------------------------------------------------------------
STACK_HEADERS = ("类型", "名称", "语言", "框架", "包管理器", "版本", "证据", "置信度")


def stack_row(stack: Any) -> List[str]:
    """Accepts a ``TechStack`` or its ``to_dict`` form."""
    data = _as_dict(stack)
    evidence = data.get("evidence") or []
    return [
        text(data.get("kind")),
        text(data.get("name")),
        text(data.get("language")),
        text(data.get("framework")),
        text(data.get("package_manager")),
        text(data.get("version")),
        ", ".join(str(item) for item in evidence) or EMPTY,
        _confidence(data.get("confidence")),
    ]


def stack_rows(stacks: Iterable[Any]) -> List[List[str]]:
    return [stack_row(stack) for stack in stacks]


def _confidence(value: Any) -> str:
    try:
        return f"{float(value):.0%}"
    except (TypeError, ValueError):
        return EMPTY


# ----------------------------------------------------------------------
# Git
# ----------------------------------------------------------------------
GIT_FIELDS = ("仓库", "分支", "提交", "工作区", "改动", "领先/落后",
              "上游", "远端主机", "采集时间", "错误")
_GIT_DEFAULTS = ("is_repo", "branch", "commit_hash", "is_dirty", "modified",
                 "added", "deleted", "untracked", "ahead", "behind",
                 "upstream", "captured_at", "errors", "remote_host")


def git_values(git: Any) -> List[Tuple[str, str]]:
    """Label/value pairs for a ``GitSection``, a ``GitInfo`` or a dict.

    ``GitInfo`` (the analyzer's result) and ``GitSection`` (the stored
    context) are both accepted; the analyzer's ``*_count`` names are
    normalised into the stored names first.
    """
    data = _git_data(git)
    if not data or not any(key in data for key in _GIT_DEFAULTS):
        return [(label, EMPTY) for label in GIT_FIELDS]
    dirty = data.get("is_dirty")
    workspace = EMPTY if dirty is None else ("有未提交改动" if dirty
                                             else "干净")
    ahead, behind = data.get("ahead"), data.get("behind")
    if ahead is None and behind is None:
        tracking = "无上游"
    else:
        tracking = f"+{ahead or 0} / -{behind or 0}"
    errors = data.get("errors") or []
    if isinstance(errors, str):
        errors = [errors]
    repo = data.get("is_repo")
    return [
        ("仓库", EMPTY if repo is None else
         ("是" if repo else "否（不是 Git 仓库）")),
        ("分支", text(data.get("branch"))),
        ("提交", _short_hash(data.get("commit_hash"))),
        ("工作区", workspace),
        ("改动", f"修改 {text(data.get('modified'))} / "
                 f"新增 {text(data.get('added'))} / "
                 f"删除 {text(data.get('deleted'))} / "
                 f"未跟踪 {text(data.get('untracked'))}"),
        ("领先/落后", tracking),
        ("上游", text(data.get("upstream"))),
        ("远端主机", text(data.get("remote_host"))),
        ("采集时间", time_text(data.get("captured_at"))),
        ("错误", "；".join(str(item) for item in errors) or EMPTY),
    ]


def _git_data(git: Any) -> Dict[str, Any]:
    if git is None:
        return {}
    data = _as_dict(git)
    if "modified_count" in data or "remote_url" in data:
        return _analyzer_git(data)
    for source, target in (("modified_count", "modified"),
                           ("added_count", "added"),
                           ("deleted_count", "deleted"),
                           ("untracked_count", "untracked")):
        if source in data and target not in data:
            data[target] = data[source]
    return data


def _analyzer_git(data: Dict[str, Any]) -> Dict[str, Any]:
    """Map a live ``GitInfo`` onto the fields shown for a stored section.

    The analyzer names its counts ``*_count``, keeps the raw remote URL, and
    has no ``remote_host`` or ``captured_at``. Only the host of the URL is
    shown (the same reduction the stored context applies), and a fresh
    analysis is captured now.
    """
    mapped = dict(data)
    for source, target in (("modified_count", "modified"),
                           ("added_count", "added"),
                           ("deleted_count", "deleted"),
                           ("untracked_count", "untracked")):
        if source in mapped and target not in mapped:
            mapped[target] = mapped[source]
    if "remote_host" not in mapped:
        url = mapped.get("remote_url")
        if isinstance(url, str) and url.strip():
            try:
                mapped["remote_host"] = (
                    urlsplit(url.strip()).hostname or None)
            except ValueError:
                mapped["remote_host"] = None
    if mapped.get("captured_at") is None:
        mapped["captured_at"] = datetime.now()
    return mapped


def _short_hash(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return EMPTY
    return value.strip()[:8]


# ----------------------------------------------------------------------
# Scan runs
# ----------------------------------------------------------------------
SCAN_HEADERS = ("ID", "状态", "文件数", "大小", "截断", "开始", "结束", "错误")


def scan_row(run: Any) -> List[str]:
    data = _as_dict(run)
    error = data.get("error_message")
    return [
        text(data.get("id")),
        text(data.get("status")),
        text(data.get("files_scanned")),
        size_text(data.get("total_bytes")),
        "是" if data.get("truncated") else "否",
        time_text(data.get("started_at")),
        time_text(data.get("finished_at")),
        text(error),
    ]


def scan_rows(runs: Iterable[Any]) -> List[List[str]]:
    return [scan_row(run) for run in runs]


# ----------------------------------------------------------------------
# Context
# ----------------------------------------------------------------------
def context_summary(read: Any) -> List[Tuple[str, str]]:
    """Status fields shown above the context JSON."""
    sources = getattr(read, "sources", {}) or {}
    source_text = ", ".join(f"{key}={value}" for key, value in sources.items())
    return [
        ("项目 ID", text(getattr(read, "project_id", None))),
        ("完整度", text(getattr(read, "completeness", None))),
        ("整体状态", text(getattr(read, "status", None))),
        ("缺失来源", ", ".join(getattr(read, "missing_sources", ()))
         or "无"),
        ("知识完整度", text(getattr(getattr(read, "context", None),
                                    "knowledge_completeness", None))),
        ("读取时间", time_text(getattr(read, "read_at", None))),
        ("来源状态", source_text or EMPTY),
    ]


def context_warnings(read: Any) -> List[str]:
    return [str(item) for item in getattr(read, "warnings", ()) or ()]


def context_json(read: Any) -> str:
    """The context as indented JSON (deterministic, same as the backend)."""
    context = getattr(read, "context", None)
    if context is None:
        return "{}"
    return context.to_json(indent=2)


def git_snapshot_values(snapshot: Any) -> List[Tuple[str, str]]:
    """Label/value pairs for one stored ``GitSnapshotRecord``.

    The stored row is ``{"branch", "commit_hash", "status_summary" (JSON
    text), "remote_url", "captured_at"}``; the summary is merged under the
    row's own values so the display matches a live ``GitInfo``.
    """
    data: Dict[str, Any] = {}
    summary = getattr(snapshot, "status_summary", None)
    if isinstance(summary, str) and summary.strip():
        try:
            parsed = json.loads(summary)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            data.update(parsed)
    data.setdefault("branch", getattr(snapshot, "branch", None))
    data.setdefault("commit_hash", getattr(snapshot, "commit_hash", None))
    data["captured_at"] = getattr(snapshot, "captured_at", None)
    return git_values(data)


# ----------------------------------------------------------------------
# Understanding
# ----------------------------------------------------------------------
SECTION_TITLES: Tuple[Tuple[str, str], ...] = (
    ("overview", "项目概览"),
    ("technical_stack_analysis", "技术栈分析"),
    ("architecture", "架构分析"),
    ("core_modules", "核心模块"),
    ("dependencies", "依赖"),
    ("project_status", "项目状态"),
    ("risks", "风险"),
    ("recommendations", "建议"),
)

EVIDENCE_HEADERS = ("内容", "证据等级", "依据")
MODULE_HEADERS = ("模块", "职责", "证据等级", "依据")


def overview_text(result: Any) -> str:
    value = getattr(result, "overview", None)
    return value if isinstance(value, str) and value.strip() else \
        "（模型未给出概览）"


def evidence_row(item: Any) -> List[str]:
    """One row of an evidence table: text, level label, basis."""
    level = getattr(item, "evidence", "") or ""
    basis = getattr(item, "basis", ()) or ()
    return [str(getattr(item, "text", "")),
            EVIDENCE_LABELS.get(level, level or EMPTY),
            ", ".join(str(part) for part in basis) or EMPTY]


def evidence_rows(items: Sequence[Any]) -> List[List[str]]:
    return [evidence_row(item) for item in items]


def module_row(module: Any) -> List[str]:
    level = getattr(module, "evidence", "") or ""
    roles = getattr(module, "roles", ()) or ()
    basis = getattr(module, "basis", ()) or ()
    return [str(getattr(module, "name", "")),
            "、".join(str(role) for role in roles) or EMPTY,
            EVIDENCE_LABELS.get(level, level or EMPTY),
            ", ".join(str(part) for part in basis) or EMPTY]


def module_rows(modules: Sequence[Any]) -> List[List[str]]:
    return [module_row(module) for module in modules]


def result_summary(result: Any) -> List[Tuple[str, str]]:
    """Context status shown above the understanding sections."""
    warnings = getattr(result, "context_warnings", []) or []
    return [
        ("项目", text(getattr(result, "project_name", None))),
        ("上下文完整度", text(getattr(result, "context_completeness", None))),
        ("知识完整度", text(getattr(result, "knowledge_completeness", None))),
        ("上下文警告", "；".join(str(item) for item in warnings) or "无"),
        ("生成时间", time_text(getattr(result, "generated_at", None))),
    ]


def model_info_rows(result: Any) -> List[Tuple[str, str]]:
    """Model call provenance — never the prompt text or any credential."""
    info = getattr(result, "model_info", None) or {}
    options = info.get("options") if isinstance(info.get("options"), dict) \
        else {}
    budget = options.get("budget") if isinstance(options.get("budget"),
                                                   dict) else {}
    budget_text = EMPTY
    if budget:
        budget_text = f"max_chars={budget.get('max_chars') or '默认'}"
    request_options = options.get("request_options")
    if not isinstance(request_options, dict):
        request_options = {}
    thinking = request_options.get("thinking")
    thinking_mode = "默认"
    if isinstance(thinking, dict):
        thinking_mode = text(thinking.get("type")) or "默认"
    elif isinstance(request_options.get("reasoning_effort"), str):
        thinking_mode = f"effort={request_options['reasoning_effort']}"
    return [
        ("模型", text(info.get("model"))),
        ("Provider", text(info.get("provider"))),
        ("传输方式", text(info.get("transport"))),
        ("提示词版本", text(info.get("prompt_version"))),
        ("提示词字数", text(info.get("prompt_chars"))),
        ("上下文字数", text(info.get("context_chars"))),
        ("输入 tokens", text(info.get("prompt_tokens"))),
        ("输出 tokens", text(info.get("completion_tokens"))),
        ("预算", budget_text),
        ("温度", text(options.get("temperature"))),
        ("推理模式", thinking_mode),
    ]


# ----------------------------------------------------------------------
# Models page
# ----------------------------------------------------------------------
PROVIDER_HEADERS = ("Provider", "名称", "状态", "已缓存实例", "模型")


def provider_row(provider_id: str, display_name: str, state: Any,
                 has_instance: bool, models: Sequence[str]) -> List[str]:
    return [str(provider_id), text(display_name),
            text(getattr(state, "value", state)),
            "是" if has_instance else "否",
            ", ".join(models) or EMPTY]


def provider_rows(services: Any, provider_ids: Sequence[str]
                  ) -> List[List[str]]:
    """Query the manager (no instantiation) and build the provider table."""
    manager = services.ai_service.manager
    rows: List[List[str]] = []
    for provider_id in provider_ids:
        registration = manager.get_registration(provider_id)
        models = [model.model_id
                  for model in manager.list_models(provider_id)]
        rows.append(provider_row(
            provider_id,
            getattr(registration, "display_name", None) or provider_id,
            services.provider_state(provider_id),
            services.has_instance(provider_id),
            models))
    return rows


MODEL_HEADERS = ("模型 ID", "Provider", "用途", "级别", "启用", "默认")


def model_row(model: Any, default_model: str) -> List[str]:
    return [text(getattr(model, "model_id", None)),
            text(getattr(model, "provider", None)),
            text(getattr(model, "purpose", None)),
            text(getattr(model, "level", None)),
            "是" if getattr(model, "enabled", True) else "否",
            "是" if getattr(model, "model_id", None) == default_model else ""]


def model_rows(models: Sequence[Any], default_model: str) -> List[List[str]]:
    return [model_row(model, default_model) for model in models]


CONNECTION_HEADERS = ("检查项", "结果")


def connection_rows(provider_id: str, result: Any) -> List[List[str]]:
    """Rows for one ``check_provider`` result."""
    if not isinstance(result, dict):
        return [[provider_id, "Provider 返回了意外结果"]]
    ok = bool(result.get("ok"))
    rows = [[f"{provider_id} 连通性", "通过" if ok else "失败"]]
    if result.get("error"):
        rows.append(["错误码", str(result["error"])])
    transport = result.get("transport")
    if transport:
        rows.append(["传输方式", str(transport)])
    elapsed = result.get("elapsed")
    if isinstance(elapsed, (int, float)):
        rows.append(["耗时", f"{elapsed:.2f} s"])
    models_found = result.get("models")
    if isinstance(models_found, list):
        rows.append(["远端模型", ", ".join(str(item) for item in models_found)
                     or EMPTY])
    return rows


def api_key_state(has_key: bool) -> str:
    """Key presence only — the value is never read into the GUI."""
    return "已配置（值不显示）" if has_key else "未配置"


# ----------------------------------------------------------------------
# Errors
# ----------------------------------------------------------------------
def exception_code(error: BaseException) -> str:
    """The stable error code of a Service exception, or its class name."""
    code = getattr(error, "code", None)
    if isinstance(code, str) and code.strip():
        return code
    if type(error).__name__ == "ProjectNotFoundError":
        return "project_not_found"
    return type(error).__name__


def error_text(error: BaseException) -> str:
    """One-line message for a dialog/status bar: label + stable code."""
    return error_label(exception_code(error))


def _as_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        try:
            data = to_dict()
        except Exception:  # noqa: BLE001 - a broken record displays as empty
            return {}
        return dict(data) if isinstance(data, dict) else {}
    # Frozen dataclasses (GitInfo, ScanRunRecord, TechStack, …) carry the
    # fields as attributes; mapping them keeps one code path for every shape.
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dict(vars(value))
    return {}


def pretty_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, indent=2, default=str)
    except (TypeError, ValueError):
        return text(value)


# ----------------------------------------------------------------------
# Project knowledge (Task E: user-maintained, never written by scanners)
# ----------------------------------------------------------------------
#: Knowledge types offered by the page. Any other stored value is still
#: shown verbatim — the list only seeds the editor's choices.
KNOWLEDGE_TYPES: Tuple[str, ...] = (
    "note", "architecture", "convention", "business", "glossary",
)

KNOWLEDGE_TYPE_LABELS: Dict[str, str] = {
    "note": "说明",
    "architecture": "架构",
    "convention": "约定",
    "business": "业务",
    "glossary": "术语",
}

KNOWLEDGE_HEADERS = ("ID", "类型", "标题", "内容", "更新时间")

#: Per-entry content preview length in the table; the editor shows all text.
_KNOWLEDGE_PREVIEW = 120


def knowledge_type_label(value: Any) -> str:
    """The Chinese label for a stored type, or the type itself verbatim."""
    raw = str(value or "").strip()
    if not raw:
        return EMPTY
    return KNOWLEDGE_TYPE_LABELS.get(raw, raw)


def knowledge_preview(content: Any) -> str:
    """One line of content for a table cell; never invents text."""
    if content is None:
        return EMPTY
    flat = " ".join(str(content).split())
    if not flat:
        return "(空)"
    if len(flat) <= _KNOWLEDGE_PREVIEW:
        return flat
    return flat[:_KNOWLEDGE_PREVIEW] + "…"


def knowledge_row(entry: Any) -> List[str]:
    return [
        str(getattr(entry, "id", "")),
        knowledge_type_label(getattr(entry, "knowledge_type", None)),
        text(getattr(entry, "title", None)),
        knowledge_preview(getattr(entry, "content", None)),
        time_text(getattr(entry, "updated_at", None)),
    ]


def knowledge_rows(entries: Iterable[Any]) -> List[List[str]]:
    return [knowledge_row(entry) for entry in entries]


def knowledge_count_text(count: int) -> str:
    if not count:
        return "该项目暂无用户知识；添加后会自动进入 AI 上下文。"
    return f"共 {count} 条用户知识；修改后下一次 AI 理解即生效。"


# ----------------------------------------------------------------------
# AI assistant (Task F1: dialogue over one project's context)
# ----------------------------------------------------------------------
#: Error codes raised by the assistant layer itself. Provider codes are
#: already in :data:`ERROR_LABELS`.
ASSISTANT_ERROR_LABELS: Dict[str, str] = {
    "empty_question": "问题不能为空",
    # Task F2: the codes the file access layer records per request.
    "invalid_path": "文件路径无效",
    "path_outside_project": "路径超出项目目录，已拒绝",
    "ignored_path": "路径位于被忽略的目录（如 .git、node_modules）",
    "path_not_found": "项目中没有这个文件",
    "not_a_file": "该路径不是文件",
    "not_a_directory": "该路径不是目录",
    "symlink_rejected": "符号链接不被读取",
    "file_too_large": "文件超过读取大小上限",
    "binary_file": "文件是二进制内容，未读取",
    "file_unreadable": "文件无法读取（权限或占用）",
    "project_root_unavailable": "项目目录不可访问",
    "search_budget_exhausted": "搜索已用尽预算",
    "invalid_keyword": "搜索关键词无效",
    "materials_truncated": "附加材料超出总长度，部分未包含",
    "no_search_hits": "没有匹配结果",
}

ASSISTANT_ERROR_ADVICE: Dict[str, str] = {
    "empty_question": "建议：输入一个问题后再发送。",
    "path_outside_project": "建议：只用项目内的相对路径。",
    "ignored_path": "建议：不要附加构建产物或依赖目录中的文件。",
    "path_not_found": "建议：检查路径拼写，或先确认文件存在。",
    "file_too_large": "建议：改为附加更小的文件，或用关键词搜索定位。",
    "binary_file": "建议：二进制文件不能作为文本材料。",
    "project_root_unavailable": "建议：确认项目路径存在且可访问，必要时重新登记项目。",
    "materials_truncated": "建议：减少附加文件数量，或拆分提问。",
    "no_search_hits": "建议：换一个更短或更准确的关键词。",
}


def assistant_error_text(error: Any) -> str:
    """Chinese label + advice + stable code, never the exception text.

    The assistant raises ``UnderstandingProviderError`` subclasses, whose
    codes are already translated; only the assistant-only codes are added
    here. An unknown code is shown as-is so nothing is hidden.
    """
    code = str(getattr(error, "code", "") or "")
    if code in ASSISTANT_ERROR_LABELS:
        return (f"{ASSISTANT_ERROR_LABELS[code]}。"
                f"{ASSISTANT_ERROR_ADVICE.get(code, '')}"
                f"（错误码：{code}）")
    return error_text(error)


def chat_bubble(who: str, text_value: Any) -> str:
    """One conversation block for the transcript view."""
    body = str(text_value or "").strip() or EMPTY
    return f"【{who}】\n{body}"


def turn_footer(turn: Any) -> str:
    """A small line under an answer: model, size, timing, completeness."""
    parts = [
        f"模型 {text(getattr(turn, 'model', None))}",
        f"上下文 {getattr(turn, 'context_chars', 0)} 字符",
        f"耗时 {getattr(turn, 'elapsed_ms', 0)} ms",
        f"历史 {getattr(turn, 'history_turns', 0)} 轮",
        f"完整度 {text(getattr(turn, 'completeness', None))}",
    ]
    tokens_in = getattr(turn, "prompt_tokens", None)
    tokens_out = getattr(turn, "completion_tokens", None)
    if tokens_in is not None or tokens_out is not None:
        parts.append(f"tokens {text(tokens_in)}/{text(tokens_out)}")
    if getattr(turn, "knowledge_entries", 0):
        parts.append(f"用户知识 {turn.knowledge_entries} 条")
    files_read = getattr(turn, "files_read", 0) or 0
    search_queries = getattr(turn, "search_queries", 0) or 0
    if files_read or search_queries:
        summary = f"附加文件 {files_read} 个"
        if search_queries:
            summary += (f" · 搜索 {search_queries} 组 / 命中 "
                        f"{getattr(turn, 'search_hits', 0) or 0} 处")
        if getattr(turn, "materials_truncated", False):
            summary += " · 材料已截断"
        parts.append(summary)
    return " · ".join(parts)


def material_error_text(error: Any) -> str:
    """Chinese label for one ``{request, code}`` material failure."""
    if isinstance(error, dict):
        request, code = error.get("request"), error.get("code")
    else:
        request = getattr(error, "request", None)
        code = getattr(error, "code", None)
    code_text = str(code or "")
    label = ASSISTANT_ERROR_LABELS.get(code_text, code_text or "未知错误")
    return f"{text(request)}：{label}（错误码：{code_text or EMPTY}）"


def material_errors_text(errors: Any) -> str:
    """One line per failed request; empty when every request succeeded."""
    lines = [material_error_text(error) for error in errors or ()]
    return "\n".join(lines)


def chat_transcript(turns: Any) -> str:
    """Render the finished turns (``AssistantTurn`` or ``AssistantMessage``)."""
    blocks: List[str] = []
    for turn in turns or ():
        question = getattr(turn, "question", None)
        answer = getattr(turn, "answer", "")
        blocks.append(chat_bubble("用户", question))
        blocks.append(chat_bubble("助手", answer))
        if hasattr(turn, "elapsed_ms"):
            blocks.append(turn_footer(turn))
        blocks.append("")
    return "\n".join(blocks)


__all__ = [
    "EMPTY",
    "EVIDENCE_LABELS",
    "ERROR_LABELS",
    "KNOWLEDGE_HEADERS",
    "KNOWLEDGE_TYPES",
    "ASSISTANT_ERROR_ADVICE",
    "ASSISTANT_ERROR_LABELS",
    "KNOWLEDGE_TYPE_LABELS",
    "api_key_state",
    "assistant_error_text",
    "connection_rows",
    "context_json",
    "context_summary",
    "chat_bubble",
    "chat_transcript",
    "context_warnings",
    "error_label",
    "error_text",
    "evidence_rows",
    "exception_code",
    "git_values",
    "knowledge_count_text",
    "knowledge_preview",
    "knowledge_row",
    "knowledge_rows",
    "knowledge_type_label",
    "material_error_text",
    "material_errors_text",
    "model_info_rows",
    "model_rows",
    "module_rows",
    "overview_text",
    "pretty_json",
    "project_rows",
    "provider_rows",
    "result_summary",
    "scan_rows",
    "size_text",
    "stack_rows",
    "text",
    "time_text",
    "turn_footer",
]
