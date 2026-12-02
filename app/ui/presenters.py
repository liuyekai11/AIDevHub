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
    "key_saving_disabled": "此应用不允许保存 API Key，请改用环境变量。",
    "key_from_environment": "环境变量已提供 API Key，优先级高于应用内保存。",
    "key_not_text": "API Key 必须是文本。",
    "key_empty": "API Key 不能为空。",
    "key_has_whitespace": "API Key 首尾或内部含有空白字符，请重新粘贴。",
    "key_not_ascii": "API Key 含非 ASCII 字符，请重新粘贴。",
    "key_length": "API Key 长度应为 8–200 个字符。",
    "provider_unknown": "没有这个 Provider，无法保存。",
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
    "DuplicateProjectKnowledgeError": "该项目已有相同类型和标题的知识条目",
}

#: Next step shown after the label, so a user can act on the error instead
#: of only reading its name. Kept separate from the label: the label names
#: the problem, the advice says what to do.
ERROR_ADVICE: Dict[str, str] = {
    "timeout": "建议：稍后重试，或检查网络与代理设置。",
    "rate_limited": "建议：等待一段时间后重试。",
    "unauthorized": "建议：核对 .env 或本页保存的 API Key 是否有效。",
    "no_api_key": "建议：在 .env 中配置 DEEPSEEK_API_KEY，或在模型页保存 API Key。",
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
    "DuplicateProjectKnowledgeError": "建议：修改标题，或编辑或删除已有的那条知识。",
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
    # P1.3-B: which key the probe used — shown even for its absence, since
    # "no key" is exactly what a user checking connectivity needs to know.
    if "api_key_source" in result:
        rows.append(["本次使用的 Key 来源",
                     api_key_source_text(result.get("api_key_source"))])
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
# API key saving (P1.3: in-app configuration + hot reload)
# ----------------------------------------------------------------------
KEY_SOURCE_TEXT: Dict[str, str] = {
    "env": "环境变量（优先级最高）",
    "saved": "本应用已保存",
    "none": "未配置",
}


def api_key_source_text(source: Any) -> str:
    """Where the key comes from — never the key itself."""
    return KEY_SOURCE_TEXT.get(str(source or "none"), "未配置")


def api_key_hint(source: Any, saving_enabled: bool = True) -> str:
    """One line under the key controls: what saving will (not) do."""
    if not saving_enabled:
        return ("本应用已关闭“保存 API Key”（AI_SAVE_API_KEY），"
                "请使用环境变量。")
    key_source = str(source or "none")
    if key_source == "env":
        return ("环境变量已提供 API Key，优先级高于应用内保存；"
                "清除已保存的 Key 不会影响环境变量。")
    if key_source == "saved":
        return "当前使用本应用保存的 Key；保存新 Key 后立即生效，无需重启。"
    return "尚未配置 API Key：可在下方粘贴并保存，保存后立即生效，无需重启。"


def connection_source_line(provider_id: str, source: Any) -> str:
    """What a just-finished check used, and where to look if it failed."""
    if str(source or "none") == "none":
        return ("{} 连通性检查：本次未使用 API Key（来源：未配置），"
                "结果不代表账号可用性。".format(provider_id))
    return "{} 连通性检查：本次使用的 Key 来源为 {}。".format(
        provider_id, api_key_source_text(source))


def save_check_hint(provider_id: str, source: Any) -> str:
    """After a save: the new source plus the one step that proves it works."""
    if str(source or "none") == "none":
        return "API Key 已保存，下一次 AI 请求即生效（无需重启）。"
    return ("API Key 已保存，下一次 AI 请求即生效（无需重启）；"
            "当前来源：{}。建议点击「检查连通性」验证新 Key。".format(
                api_key_source_text(source)))


def api_key_save_line(provider_id: str, source: Any) -> str:
    """Status line after a save/clear: the new source, verified by re-query."""
    return "{}：{}".format(provider_id, api_key_source_text(source))


def key_error_text(error: BaseException) -> str:
    """One line for a refused save/clear: label + stable code.

    ``KeyRejected`` carries a ``reason``; service refusals carry a ``code``.
    Never includes the typed value.
    """
    reason = getattr(error, "reason", None)
    if isinstance(reason, str) and reason.strip():
        return error_label(reason)
    return error_text(error)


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
    "ADVICE_EVIDENCE_LABELS",
    "ADVICE_STATUS_TEXT",
    "ANALYSIS_ERROR_ADVICE",
    "ANALYSIS_ERROR_LABELS",
    "ASSISTANT_ERROR_ADVICE",
    "ASSISTANT_ERROR_LABELS",
    "CHANGE_KIND_ADVICE",
    "CHANGE_KIND_LABELS",
    "DIFF_DISPLAY_ONLY",
    "EMPTY",
    "ERROR_LABELS",
    "EVIDENCE_LABELS",
    "KNOWLEDGE_HEADERS",
    "KNOWLEDGE_TYPES",
    "KNOWLEDGE_TYPE_LABELS",
    "MISMATCH_LABELS",
    "RISK_LABELS",
    "advice_evidence_label",
    "advice_item_rows",
    "advice_model_rows",
    "advice_problem_text",
    "advice_status_text",
    "advice_summary_rows",
    "analysis_error_text",
    "api_key_state",
    "assistant_error_text",
    "change_kind_label",
    "chat_bubble",
    "chat_transcript",
    "connection_rows",
    "connection_source_line",
    "context_json",
    "context_summary",
    "context_warnings",
    "definition_rows",
    "diff_view",
    "error_label",
    "error_text",
    "evidence_row",
    "evidence_rows",
    "exception_code",
    "git_snapshot_values",
    "git_values",
    "graph_rows",
    "impact_rows",
    "knowledge_count_text",
    "knowledge_preview",
    "knowledge_row",
    "knowledge_rows",
    "knowledge_type_label",
    "location_note",
    "location_rows",
    "material_error_text",
    "material_errors_text",
    "mismatch_row",
    "model_info_rows",
    "model_row",
    "model_rows",
    "module_row",
    "module_rows",
    "overview_text",
    "pretty_json",
    "project_row",
    "project_rows",
    "provider_row",
    "provider_rows",
    "reference_note",
    "reference_rows",
    "result_summary",
    "risk_label",
    "run_info_rows",
    "scan_row",
    "scan_rows",
    "size_text",
    "skipped_rows",
    "stack_row",
    "stack_rows",
    "suggestion_advice_text",
    "suggestion_mismatch_rows",
    "suggestion_rows",
    "suggestion_title",
    "text",
    "time_text",
    "turn_footer",
    "unknown_rows",
    "unresolved_rows",
]
# F4-A: the change flow's labels and result lines (appended below; kept out
# of the list above so its existing order is unchanged).
__all__ += [
    "COMMAND_RUN_PHASE_RUNNING",
    "COMMAND_RUN_PHASE_WAITING",
    "CHANGES_CODE_LABELS",
    "apply_outcome_text",
    "command_output_pending",
    "command_output_view",
    "command_run_error_text",
    "command_run_hint",
    "command_run_line",
    "command_run_phase",
    "command_timeout_of",
    "changes_code_label",
    "changes_error_text",
    "line_ending_text",
    "plan_refusal_text",
    "save_check_hint",
    "simple_rows_widget",
    "undo_outcome_text",
]


# ----------------------------------------------------------------------
# Code analysis (F3-D: the advisor's checked advice, display-only)
# ----------------------------------------------------------------------
#: The advisor's evidence levels (``app.projects.analysis_advisor.models``).
#: Separate from the understanding labels: ``verified`` here means every
#: citation of the item was checked against the local facts, which is a
#: stronger statement than the understanding layer makes.
ADVICE_EVIDENCE_LABELS: Dict[str, str] = {
    "verified": "已校验",
    "inferred": "AI 推断",
    "unknown": "无依据",
}

#: One status line per advice status.
ADVICE_STATUS_TEXT: Dict[str, str] = {
    "answered": "已给出修改建议",
    "no_facts": "没有可依据的事实",
    "insufficient": "事实不足，模型未给出修改方案",
}

#: The model's own change kinds.
CHANGE_KIND_LABELS: Dict[str, str] = {
    "fix": "修复",
    "refactor": "重构",
    "defensive": "防御性处理",
    "test": "补充测试",
}

CHANGE_KIND_ADVICE: Dict[str, str] = {
    "fix": "建议：按差异逐行复核后再手工修改。",
    "refactor": "建议：重构前先确认影响范围中的文件都已阅读。",
    "defensive": "建议：确认新增的校验分支不会改变既有行为。",
    "test": "建议：确认新增测试在未修改前会失败（先红后绿）。",
}

#: Why a citation failed local checking (``MISMATCH_*``).
MISMATCH_LABELS: Dict[str, str] = {
    "unknown_path": "引用的文件不在本次分析范围内",
    "line_not_in_facts": "引用的行号不是本地分析产出的事实",
    "line_out_of_range": "diff 行号超出文件长度",
    "unknown_symbol": "引用的符号未被本地分析发现",
    "diff_unknown_file": "diff 的文件不在本次分析范围内",
    "diff_empty_hunk": "diff 没有删除或新增行",
    "diff_removed_line_unverified": "diff 的删除/上下文行与源码不符",
}

#: Impact risk grades (``RISK_*`` of F3-B).
RISK_LABELS: Dict[str, str] = {
    "low": "低",
    "medium": "中",
    "high": "高",
    "unknown": "无法评估",
}

#: Stable Chinese labels for the error codes the analysis layer raises.
#: Provider codes are already in :data:`ERROR_LABELS`; the advisor's own
#: codes are added here, and an unknown code falls back to ``error_text``
#: so the code itself is always shown.
ANALYSIS_ERROR_LABELS: Dict[str, str] = {
    "empty_question": "请先输入要分析的问题",
    "invalid_request": "分析请求无效",
}

ANALYSIS_ERROR_ADVICE: Dict[str, str] = {
    "empty_question": "建议：输入一个问题（可附文件名或符号名）后再分析。",
    "binary_file": "建议：二进制文件不能作为分析对象。",
    "project_root_unavailable": ("建议：确认项目路径存在且可访问，"
                                 "必要时重新登记项目。"),
    "invalid_request": "建议：检查输入后重试。",
}

#: The fixed label every diff carries: it is never applied or written.
DIFF_DISPLAY_ONLY = "仅供查看：不会写入磁盘，也不会执行"

#: Rows of the “运行信息” tab: (label, ``AnalysisAdvice`` attribute).
_RUN_INFO_FIELDS = (
    ("状态", "status"),
    ("分析版本", "advisor_version"),
    ("问题", "question"),
    ("意图", "intent"),
    ("摘要", "summary"),
    ("影响等级", "impact_risk"),
    ("影响文件", "impact_files"),
    ("警告", "warnings"),
    ("耗时", "elapsed_ms"),
    ("生成时间", "created_at"),
)


def advice_evidence_label(level: Any) -> str:
    """The Chinese label for one evidence level (verbatim when unknown)."""
    raw = str(level or "").strip()
    if not raw:
        return EMPTY
    return ADVICE_EVIDENCE_LABELS.get(raw, raw)


def advice_status_text(advice: Any) -> str:
    status = str(getattr(advice, "status", "") or "")
    return ADVICE_STATUS_TEXT.get(status, status or EMPTY)


def advice_summary_rows(advice: Any) -> List[Tuple[str, str]]:
    """The header strip above the advice tables."""
    facts = getattr(advice, "facts", None)
    counts: List[str] = []
    if facts is not None:
        if getattr(facts, "files", ()):
            counts.append(f"{len(facts.files)} 个文件")
        if getattr(facts, "symbols", ()):
            counts.append(f"{len(facts.symbols)} 个定义")
        if getattr(facts, "citations", ()):
            counts.append(f"{len(facts.citations)} 条引用事实")
    warnings = getattr(advice, "warnings", ()) or ()
    completion = "完整"
    if getattr(facts, "index_truncated", False):
        completion = f"部分（{text(getattr(facts, 'index_reason', None))}）"
    elif getattr(facts, "files_skipped", ()):
        completion = "部分（有文件未分析）"
    model = getattr(advice, "model_info", None) or {}
    return [
        ("状态", advice_status_text(advice)),
        ("问题", text(getattr(advice, "question", None))),
        ("分析范围", "，".join(counts) or EMPTY),
        ("事实完整性", completion),
        ("影响等级", risk_label(getattr(advice, "impact_risk", None))),
        ("模型", text(model.get("model"))),
        ("调用耗时", f"{getattr(advice, 'elapsed_ms', 0) or 0} ms"),
        ("警告", "；".join(str(item) for item in warnings) or "无"),
    ]


def advice_problem_text(advice: Any) -> str:
    """Problem statement as the model wrote it (never padded).

    The two statuses that ask for nothing from the model say what to do
    instead — they must come first, because their ``summary`` is a fixed
    sentence, not something the user wrote.
    """
    status = str(getattr(advice, "status", "") or "")
    if status == "no_facts":
        return ("本地分析没有获得可依据的事实，因此未调用模型。\n"
                "请先在上方“分析文件 / 符号”中提供要分析的文件，或填写"
                "能定位到文件的问题。")
    if status == "insufficient":
        return ("模型认为现有事实不足以给出修改方案；"
                "请查看“未知项”与“分析范围”，补充文件或更具体的问题后重试。")
    statement = getattr(advice, "problem_statement", None)
    if isinstance(statement, str) and statement.strip():
        return statement
    summary = getattr(advice, "summary", None)
    if isinstance(summary, str) and summary.strip():
        return summary
    return "（模型未给出问题说明）"


def mismatch_row(mismatch: Any) -> Tuple[str, str]:
    """(label, ``where（detail）``) for one failed citation."""
    kind = str(getattr(mismatch, "kind", "") or "")
    label = MISMATCH_LABELS.get(kind, kind or EMPTY)
    where = str(getattr(mismatch, "where", "") or "")
    detail = str(getattr(mismatch, "detail", "") or "")
    if where and detail:
        rest = f"{where}（{detail}）"
    else:
        rest = where or detail
    return label, rest or EMPTY


def advice_item_rows(items: Iterable[Any]) -> List[List[str]]:
    """Rows for the 定位结果 table: text, evidence, basis, mismatches."""
    rows: List[List[str]] = []
    for item in items or ():
        basis = getattr(item, "basis", ()) or ()
        mismatches = getattr(item, "mismatches", ()) or ()
        evidence = advice_evidence_label(getattr(item, "evidence", None))
        if mismatches:
            evidence += "（已降级）"
        failed = ["：".join(mismatch_row(entry)) for entry in mismatches]
        rows.append([
            str(getattr(item, "text", "")),
            evidence,
            ", ".join(str(part) for part in basis) or EMPTY,
            "；".join(failed) or EMPTY,
        ])
    return rows


def unknown_rows(items: Iterable[Any]) -> List[List[str]]:
    """The unknowns table: what the model could not establish, and why."""
    rows: List[List[str]] = []
    for item in items or ():
        basis = getattr(item, "basis", ()) or ()
        rows.append([
            str(getattr(item, "text", "")),
            advice_evidence_label(getattr(item, "evidence", None)),
            ", ".join(str(part) for part in basis) or EMPTY,
        ])
    return rows


def location_rows(locate: Any) -> List[List[str]]:
    """Rows for one F3-B ``LocateResult`` (best first)."""
    if locate is None:
        return []
    return [[item.path, str(item.line), text(item.symbol),
             text(item.kind), str(item.score), text(item.why)]
            for item in getattr(locate, "candidates", ()) or ()]


def location_note(locate: Any) -> str:
    """One line about a locate result: how many, and how complete."""
    if locate is None:
        return "本次没有进行定位（没有分析任何文件）。"
    candidates = getattr(locate, "candidates", ()) or ()
    keywords = getattr(locate, "keywords", ()) or ()
    complete = getattr(locate, "complete", True)
    if not candidates:
        note = ("本地没有定位到候选位置。"
                + (f"尝试过的关键词：{', '.join(keywords)}。" if keywords
                   else "问题中没有可用的标识符。"))
        note += (" 定位不完整，\"没有找到\"不代表项目中不存在。"
                 if not complete else
                 " 本次只分析了给出的文件，结论仅限这些文件。")
        return note
    note = f"共 {len(candidates)} 个候选位置，按本地证据可信度排序。"
    if not complete:
        reasons = getattr(locate, "incomplete_reasons", ()) or ()
        note += (" 注意：定位不完整" +
                 (f"（{', '.join(str(item) for item in reasons)}）"
                  if reasons else "") + "，可能还有未列出的位置。")
    return note


def graph_rows(graph: Any) -> List[List[str]]:
    """Rows of the resolved import graph (``path → target``)."""
    if graph is None:
        return []
    return [[edge.path, str(edge.line), edge.target,
             ", ".join(edge.imported) or EMPTY]
            for edge in getattr(graph, "edges", ()) or ()]


def unresolved_rows(graph: Any) -> List[List[str]]:
    """Imports whose module is not a file of the analysis range."""
    if graph is None:
        return []
    return [[path, str(line), module]
            for path, line, module in getattr(graph, "unresolved", ()) or ()]


def reference_rows(index: Any, texts: Any = None,
                   *, limit: int = 500) -> List[List[str]]:
    """Every symbol and where it is used inside the analysis range.

    Built from what F3-A recorded: each recorded use of a name is a
    mention, and a name with no use at all is listed once as ``仅定义``.
    ``texts`` (path → source) adds the source line of a mention when the
    caller has it; ``limit`` bounds the table.
    """
    if index is None:
        return []
    lines_by_path = texts if isinstance(texts, dict) else {}
    uses: Dict[str, List[Tuple[str, int]]] = {}
    for summary in getattr(index, "files", ()) or ():
        for line, name in getattr(summary, "uses", ()) or ():
            uses.setdefault(name, []).append((summary.path, int(line)))
    rows: List[List[str]] = []
    for summary in getattr(index, "files", ()) or ():
        for symbol in getattr(summary, "symbols", ()) or ():
            mentions: List[Tuple[str, int]] = []
            for path, line in uses.get(symbol.name, ()):
                if path == symbol.path and line == symbol.line:
                    continue
                if (path, line) not in mentions:
                    mentions.append((path, line))
            if not mentions:
                rows.append(["—", symbol.path, str(symbol.line),
                             symbol.qualname, symbol.kind, "仅定义"])
            for path, line in mentions:
                source = lines_by_path.get(path)
                snippet = ""
                if isinstance(source, str):
                    parts = source.replace("\r\n", "\n").replace(
                        "\r", "\n").split("\n")
                    if 1 <= line <= len(parts):
                        snippet = parts[line - 1].strip()[:120]
                rows.append([snippet or "—", path, str(line),
                             symbol.qualname, symbol.kind, "使用"])
            if len(rows) >= limit:
                return rows
    return rows


def reference_note(index: Any, graph: Any) -> str:
    """One line above the references table."""
    if index is None:
        return "没有引用数据：本次没有分析任何文件。"
    files = len(getattr(index, "files", ()) or ())
    edges = len(getattr(graph, "edges", ()) or ()) if graph else 0
    unresolved = len(getattr(graph, "unresolved", ()) or ()) if graph else 0
    note = (f"引用关系仅统计本次分析的 {files} 个文件；"
            f"解析出 {edges} 条项目内导入"
            + (f"，{unresolved} 条导入指向本次范围之外" if unresolved else "")
            + "。定义与使用来自本地结构分析；未能解析的引用不会出现在这里。")
    if getattr(index, "truncated", False):
        note += (f" 结构索引不完整（{text(index.truncated_reason)}），"
                 "引用可能缺失。")
    return note


def risk_label(risk: Any) -> str:
    raw = str(risk or "").strip()
    if not raw:
        return EMPTY
    # A known grade is shown in Chinese; an unknown one verbatim, the same
    # rule every other label follows (``evidence_label``, ``change_kind``).
    return RISK_LABELS.get(raw, raw)


def change_kind_label(kind: Any) -> str:
    raw = str(kind or "").strip()
    if not raw:
        return EMPTY
    return CHANGE_KIND_LABELS.get(raw, raw)


def impact_rows(impact: Any) -> List[Tuple[str, str]]:
    """Label/value rows for one F3-B ``ImpactReport``."""
    if impact is None:
        return [("影响分析", "未进行（没有提供要分析的文件）")]
    files = getattr(impact, "affected_files", ()) or ()
    symbols = getattr(impact, "affected_symbols", ()) or ()
    reasons = getattr(impact, "reasons", ()) or ()
    warnings = getattr(impact, "warnings", ()) or ()
    incomplete = getattr(impact, "incomplete_reasons", ()) or ()
    return [
        ("风险等级", risk_label(getattr(impact, "risk", None))),
        ("变更点", ", ".join(str(item) for item in
                           getattr(impact, "change_points", ()) or ())
         or EMPTY),
        ("受影响文件", ", ".join(str(item) for item in files) or "无"),
        ("受影响符号", ", ".join(str(item) for item in symbols) or "无"),
        ("引用总数", text(getattr(impact, "reference_count", None))),
        ("最大扇入", text(getattr(impact, "fan_in", None))),
        ("判定依据", "；".join(str(item) for item in reasons) or EMPTY),
        ("完整性", "完整" if getattr(impact, "complete", True) else
         "不完整（" + ", ".join(str(item) for item in incomplete) + "）"),
        ("警告", "；".join(str(item) for item in warnings) or "无"),
    ]


def suggestion_rows(suggestion: Any) -> List[List[str]]:
    """Rows for the detail table of one ``Suggestion``."""
    evidence = advice_evidence_label(getattr(suggestion, "evidence", None))
    if getattr(suggestion, "mismatches", ()):
        evidence += "（已降级）"
    pairs = [
        ("变更类型", change_kind_label(
            getattr(suggestion, "change_kind", None))),
        ("问题", text(getattr(suggestion, "problem", None))),
        ("修改方案", text(getattr(suggestion, "approach", None))),
        ("目标文件", ", ".join(str(item) for item in
                           getattr(suggestion, "target_files", ()) or ())
         or EMPTY),
        ("目标符号", ", ".join(str(item) for item in
                           getattr(suggestion, "target_symbols", ()) or ())
         or EMPTY),
        ("理由", text(getattr(suggestion, "rationale", None))),
        ("风险", "；".join(str(item) for item in
                          getattr(suggestion, "risks", ()) or ()) or EMPTY),
        ("证据等级", evidence),
        ("模型置信度", text(getattr(suggestion, "confidence", None))),
        ("依据", ", ".join(str(item) for item in
                          getattr(suggestion, "basis", ()) or ()) or EMPTY),
    ]
    return [[label, value] for label, value in pairs]


def suggestion_mismatch_rows(suggestion: Any) -> List[List[str]]:
    """The citations of one suggestion local facts could not confirm."""
    return [list(mismatch_row(item)) for item in
            getattr(suggestion, "mismatches", ()) or ()]


def suggestion_title(suggestion: Any, index: int) -> str:
    """Tab title: ``1. 标题（修复）``, a neutral title when empty."""
    title = str(getattr(suggestion, "title", "") or "").strip()
    kind = change_kind_label(getattr(suggestion, "change_kind", None))
    head = f"{index}. {title}" if title else f"{index}. 修改建议"
    return f"{head}（{kind}）" if kind else head


def diff_view(snippet: Any) -> str:
    """The snippet's diff text plus its fixed display-only label."""
    try:
        rendered = snippet.rendered()
    except Exception:  # noqa: BLE001 - a broken snippet shows as empty
        rendered = ""
    body = rendered if isinstance(rendered, str) and rendered.strip() \
        else "（模型没有给出 diff 片段）"
    mismatches = getattr(snippet, "mismatches", ()) or ()
    if getattr(snippet, "verified", False):
        state = "校验：删除行与上下文行均与当前源码一致。"
    elif mismatches:
        failed = [MISMATCH_LABELS.get(str(item.kind), str(item.kind))
                  for item in mismatches]
        state = "校验：无法确认（" + "；".join(failed) + "）。"
    else:
        state = "校验：无法确认。"
    return (f"{DIFF_DISPLAY_ONLY}\n{state}\n"
            f"-- {getattr(snippet, 'path', None) or EMPTY}\n{body}")


def advice_model_rows(advice: Any) -> List[Tuple[str, str]]:
    """Model call provenance — never the prompt text."""
    info = getattr(advice, "model_info", None) or {}
    return [(label, text(info.get(key))) for label, key in (
        ("模型", "model"), ("Provider", "provider"),
        ("传输方式", "transport"), ("提示词版本", "prompt_version"),
        ("提示词字数", "prompt_chars"), ("输入 tokens", "prompt_tokens"),
        ("输出 tokens", "completion_tokens"))]


def run_info_rows(advice: Any) -> List[Tuple[str, str]]:
    """How this answer was produced: names and numbers, never text."""
    rows: List[Tuple[str, str]] = []
    for label, attribute in _RUN_INFO_FIELDS:
        value = getattr(advice, attribute, None)
        if attribute == "status":
            rows.append((label, advice_status_text(advice)))
        elif attribute == "impact_risk":
            rows.append((label, risk_label(value)))
        elif attribute == "elapsed_ms":
            rows.append((label, f"{int(value or 0)} ms"))
        elif isinstance(value, (list, tuple)):
            rows.append((label, "；".join(str(item) for item in value)
                         or "无"))
        else:
            rows.append((label, text(value)))
    facts = getattr(advice, "facts", None)
    if facts is not None:
        rows.append(("分析范围", f"{len(facts.files)} 文件 / "
                                f"{len(facts.symbols)} 定义 / "
                                f"{len(facts.citations)} 引用事实"))
        rows.append(("事实包字数", str(getattr(facts, "render_chars", 0))))
    rows.append(("写入磁盘", "否（只读展示）"))
    return rows


def analysis_error_text(error: Any) -> str:
    """Chinese label + advice + stable code for an analysis failure.

    The advisor's own codes get their own text; provider codes already
    have one in :data:`ERROR_LABELS`, and everything else falls back to
    :func:`error_text`, so the stable code is always shown verbatim.
    """
    code = str(getattr(error, "code", "") or "")
    if code in ANALYSIS_ERROR_LABELS:
        return (f"{ANALYSIS_ERROR_LABELS[code]}。"
                f"{ANALYSIS_ERROR_ADVICE.get(code, '')}"
                f"（错误码：{code}）")
    return error_text(error)


def suggestion_advice_text(suggestion: Any) -> str:
    kind = str(getattr(suggestion, "change_kind", "") or "")
    return CHANGE_KIND_ADVICE.get(kind, "")


def skipped_rows(index: Any) -> List[List[str]]:
    """Files the local pass did not analyse, with their stable codes."""
    if index is None:
        return []
    return [[item.path, item.code, text(item.detail)]
            for item in getattr(index, "skipped", ()) or ()]


def definition_rows(index: Any) -> List[List[str]]:
    """Every definition the structure pass found, in file order."""
    if index is None:
        return []
    return [[symbol.path, str(symbol.line), text(symbol.end_line),
             symbol.qualname, symbol.kind]
            for summary in getattr(index, "files", ()) or ()
            for symbol in getattr(summary, "symbols", ()) or ()]


# ----------------------------------------------------------------------
# Code changes (F4-A)
# ----------------------------------------------------------------------
#: Every stable code the change flow can report, with its Chinese label.
#: Shared read/analysis codes come from the F2 vocabulary; the plan and
#: write codes are F4-A's own. The code itself is always shown alongside.
CHANGES_CODE_LABELS: Dict[str, str] = {
    "invalid_path": "路径不合法",
    "path_outside_project": "路径不在项目内",
    "ignored_path": "路径位于被忽略的目录",
    "path_not_found": "目标文件不存在（本版本不创建文件）",
    "not_a_file": "目标不是普通文件",
    "symlink_rejected": "拒绝写入符号链接、Junction 或其他链接",
    "hardlink_rejected": "拒绝写入硬链接（文件有其他名字）",
    "file_too_large": "文件超出大小上限",
    "file_too_large_after_change": "修改后的内容超出大小上限",
    "binary_file": "目标不是 UTF-8 文本文件",
    "file_unreadable": "文件无法读取",
    "project_root_unavailable": "项目目录不可用",
    "file_changed_since_review": "文件在审查后已被修改，请重新分析",
    "write_failed": "写入失败（原文件未被改动）",
    "write_unavailable": "当前系统暂不支持安全替换文件，未执行写入（原文件未被改动）",
    "restore_failed": "原文件未能恢复到原名称；其内容仍完整保存在进程句柄中，未被删除",
    "plan_no_diff": "没有可应用的 diff",
    "plan_unverified_diff": "diff 未通过本地校验",
    "plan_unchanged": "修改后内容与原文件相同",
    "plan_bad_hunk": "diff 的 hunk 位置不合法",
    "plan_context_mismatch": "diff 的上下文行与当前源码不一致",
    "plan_not_encodable": "修改后的内容无法编码为 UTF-8",
    "plan_line_ending": "行尾格式无法确定",
    "plan_too_large": "修改后的内容超出大小上限",
    "nothing_to_undo": "本会话没有可撤销的写入",
}


def changes_code_label(code: Any) -> str:
    """The Chinese label for a change-flow code; the code when unknown."""
    key = str(code or "").strip()
    if not key:
        return "操作未完成"
    return CHANGES_CODE_LABELS.get(key, "操作未完成")


def line_ending_text(value: Any) -> str:
    """``CRLF`` / ``LF`` as shown to the user."""
    return "CRLF" if str(value or "").lower() == "crlf" else "LF"


def plan_refusal_text(refusal: Any) -> str:
    """“无法生成修改计划：…” plus the stable code."""
    label = changes_code_label(getattr(refusal, "code", ""))
    detail = str(getattr(refusal, "detail", "") or "").strip()
    suffix = f"（{detail}）" if detail else ""
    return f"无法生成修改计划：{label}{suffix}（错误码：{text(getattr(refusal, 'code', None))}）"


def apply_outcome_text(outcome: Any) -> str:
    """What the write did — success with its verification, or the refusal."""
    if outcome is None:
        return ""
    path = text(getattr(outcome, "path", None))
    if getattr(outcome, "written", False):
        verified = bool(getattr(outcome, "verified", False))
        state = "已回验，磁盘内容与计划一致" if verified \
            else "已写入，但回验发现磁盘内容与计划不一致"
        return (f"已写入 {path}（{getattr(outcome, 'written_bytes', 0)} 字节）："
                f"{state}")
    label = changes_code_label(getattr(outcome, "code", ""))
    return (f"写入被拒绝：{label}（错误码："
            f"{text(getattr(outcome, 'code', None))}）")


def undo_outcome_text(outcome: Any) -> str:
    """What the undo did."""
    if outcome is None:
        return ""
    path = text(getattr(outcome, "path", None))
    if getattr(outcome, "undone", False):
        verified = bool(getattr(outcome, "verified", False))
        state = "已回验" if verified else "回验不一致"
        return f"已撤销对 {path} 的修改：原内容已写回（{state}）"
    label = changes_code_label(getattr(outcome, "code", ""))
    return (f"撤销被拒绝：{label}（错误码："
            f"{text(getattr(outcome, 'code', None))}）")


def changes_error_text(error: Any) -> str:
    """A stable line for an unexpected failure: label plus code, no text."""
    code = getattr(error, "code", None) or type(error).__name__
    return f"{changes_code_label(code)}（错误码：{text(code)}）"


# ----------------------------------------------------------------------
# Command execution (F4-B3-01)
# ----------------------------------------------------------------------
#: Stable Chinese text for the command layer's refusal and run codes.
COMMAND_CODE_LABELS: Dict[str, str] = {
    "command_launch_unavailable":
        "本机不允许执行真实命令（无法证明能整树终止子进程）",
    "command_process_failed": "进程层失败，命令没有启动",
    "command_executable_changed": "授权后可执行文件发生了变化，已拒绝执行",
    "command_cwd_unproven": "无法证明工作目录，已拒绝执行",
    "command_git_config_unsafe": "git 配置可能调用其他程序，已拒绝执行",
    "command_plan_superseded": "该计划已被新的授权取代",
    "command_start_cancelled": "启动已取消",
    "command_busy": "已有命令正在运行",
    "command_plan_stale": "计划已过期或与显示内容不一致",
    "command_plan_already_run": "该计划已经执行过",
    "command_plan_invalid_transition": "当前状态不允许该操作",
    "command_plan_not_confirmable": "该计划不能确认",
    "command_not_allowed": "该程序不在允许清单内",
    "command_arg_not_allowed": "参数不在允许清单内",
    "command_arg_injection": "参数包含禁止的字符",
    "command_bad_args": "参数不合法",
    "command_bad_cwd": "工作目录不合法",
    "command_cwd_escape": "工作目录越出项目范围",
    "command_bad_timeout": "超时设置不合法",
    "command_bad_env": "环境变量不合法",
    "command_ai_proposal_refused": "模型提议的命令被拒绝",
    "command_ai_risk_conflict": "模型提议的风险等级冲突",
    "command_program_unknown": "未知程序",
    "command_proposal_invalid": "模型提议的格式无法解析",
    "command_executable_unknown": "找不到可执行文件",
    "command_runner_not_implemented": "执行层尚未实现",
    "command_identity_unproven": "无法证明可执行文件身份",
    "command_check_unavailable": "身份检查不可用",
}

#: The plan states as shown to a user.
COMMAND_STATE_LABELS: Dict[str, str] = {
    "draft": "草稿",
    "pending_confirm": "待确认",
    "authorized": "已授权",
    "running": "运行中",
    "finished": "已完成",
    "timeout": "已超时",
    "cancelled": "已取消",
    "failed": "失败",
    "refused": "已拒绝",
    "expired": "已过期",
}

#: The run statuses as shown for one finished run.
COMMAND_RUN_STATUS_LABELS: Dict[str, str] = {
    "done": "完成",
    "timeout": "超时",
    "cancelled": "取消",
    "failed": "失败",
}

#: The two answers of ``launch_supported`` as a display word.
COMMAND_GATE_LABELS: Dict[bool, str] = {
    True: "允许执行",
    False: "不可执行",
}


def command_code_label(code: Any) -> str:
    """Chinese text for a command code; the code itself when unknown."""
    key = str(code or "").strip()
    if not key:
        return EMPTY
    return COMMAND_CODE_LABELS.get(key, key)


def command_state_label(state: Any) -> str:
    key = str(state or "").strip()
    return COMMAND_STATE_LABELS.get(key, key or EMPTY)


def command_run_status_label(status: Any) -> str:
    key = str(status or "").strip()
    return COMMAND_RUN_STATUS_LABELS.get(key, key or EMPTY)


def command_gate_text(gate: Any) -> str:
    """One sentence: may this host run a command, and why not."""
    gate = gate if isinstance(gate, dict) else {}
    allowed = bool(gate.get("launch_supported", False))
    head = "本机允许执行真实命令。" if allowed \
        else "本机不执行真实命令，命令执行入口已禁用。"
    reason = str(gate.get("reason") or "").strip()
    if not allowed and not reason:
        reason = "宿主探测未通过。"
    return head + (f"\n原因：{reason}" if reason else "")


def command_gate_rows(gate: Any) -> List[Tuple[str, str]]:
    """The environment facts shown under the gate banner."""
    gate = gate if isinstance(gate, dict) else {}
    allowed = bool(gate.get("launch_supported", False))
    return [
        ("执行能力", COMMAND_GATE_LABELS[allowed]),
        ("构建开关（REAL_LAUNCH_ENABLED）",
         "已开启" if gate.get("build_enabled") else "已关闭"),
        ("宿主探测（host_supports_launch）",
         "通过" if gate.get("host_supports_launch") else "未通过"),
        ("身份检查器", text(gate.get("identity"))),
        ("不可执行原因", text(gate.get("reason"))),
    ]


def command_plan_title(plan: Any) -> str:
    """``program arg1 arg2`` for the plan header."""
    if plan is None:
        return EMPTY
    spec = getattr(plan, "spec", None)
    if spec is not None:
        parts = [getattr(spec, "program", "")] + list(
            getattr(spec, "argv", ()) or ())
    else:
        request = getattr(plan, "request", None)
        parts = [getattr(request, "program", "")] + list(
            getattr(request, "args", ()) or ())
    return " ".join(str(part) for part in parts if str(part).strip()) \
        or EMPTY


def command_history_row(record: Any) -> List[str]:
    """One stored run as a table row."""
    outcome = getattr(record, "outcome", None)
    status = getattr(outcome, "status", "") if outcome is not None else ""
    exit_code = getattr(outcome, "exit_code", None) \
        if outcome is not None else None
    program = getattr(record, "program", "")
    argv = getattr(record, "argv", ()) or ()
    code = getattr(outcome, "code", "") if outcome is not None else ""
    return [
        time_text(getattr(record, "finished_at", None)),
        " ".join([str(program)] + [str(item) for item in argv]).strip(),
        command_run_status_label(status),
        text(exit_code),
        command_code_label(code) if code else EMPTY,
    ]


def command_outcome_text(outcome: Any) -> str:
    """The result line after one run, built from stable fields only."""
    if outcome is None:
        return ""
    status = getattr(outcome, "status", "")
    parts = [f"运行{command_run_status_label(status)}",
             f"退出码 {text(getattr(outcome, 'exit_code', None))}",
             f"耗时 {getattr(outcome, 'elapsed_ms', 0)} ms"]
    code = str(getattr(outcome, "code", "") or "")
    if code:
        parts.append(f"错误码：{code}（{command_code_label(code)}）")
    if getattr(outcome, "stdout_truncated", False):
        parts.append("标准输出已截断")
    if getattr(outcome, "stderr_truncated", False):
        parts.append("标准错误已截断")
    return "；".join(parts)


def command_output_text(outcome: Any, limit: int = 4000) -> str:
    """The kept tails of both streams for the read-only output box."""
    if outcome is None:
        return ""
    stdout = str(getattr(outcome, "stdout_tail", "") or "")
    stderr = str(getattr(outcome, "stderr_tail", "") or "")
    blocks = []
    if stdout:
        blocks.append("标准输出：\n" + stdout)
    if stderr:
        blocks.append("标准错误：\n" + stderr)
    return "\n\n".join(blocks)[:max(0, int(limit))]


def command_error_text(error: Any) -> str:
    """A stable line for a refused start: label plus stable code, no text."""
    code = getattr(error, "code", None) or type(error).__name__
    return f"{command_code_label(code)}（错误码：{text(code)}）"


#: The three risk grades; anything unrecognised is shown as unknown.
COMMAND_RISK_LABELS: Dict[str, str] = {
    "low": "低",
    "medium": "中",
    "high": "高",
}

#: Who proposed the command as a display word.
COMMAND_ORIGIN_LABELS: Dict[str, str] = {
    "user": "用户",
    "ai": "AI 提议",
}

#: The plan actions the page offers, in the order they are shown.
COMMAND_ACTIONS: Tuple[str, ...] = ("confirm", "authorize", "refuse")

#: The plan states in which each action is allowed. Mirrors the service's
#: ``TRANSITIONS`` table (models.py, B1) — the table, not a docstring, is
#: the authority: ``authorized`` may only move to ``running``/``failed``/
#: ``expired``, so ``refuse`` is **not** offered for an authorized plan
#: (the service raises ``command_plan_invalid_transition``). The service
#: still decides; this only switches the buttons and explains why.
COMMAND_ACTION_STATES: Dict[str, Tuple[str, ...]] = {
    "confirm": ("draft",),
    "authorize": ("pending_confirm",),
    "refuse": ("draft", "pending_confirm"),
}

#: What each action does, for its button tooltip.
COMMAND_ACTION_LABELS: Dict[str, str] = {
    "confirm": "确认计划",
    "authorize": "授权执行",
    "refuse": "拒绝计划",
}


def command_risk_label(risk: Any) -> str:
    """``risk`` is a grade (``low``/``medium``/``high``) or a display word."""
    key = str(risk or "").strip()
    return COMMAND_RISK_LABELS.get(key, key or EMPTY)


def command_origin_label(origin: Any) -> str:
    """Who proposed the command: ``用户`` / ``AI 提议``."""
    key = str(origin or "").strip()
    return COMMAND_ORIGIN_LABELS.get(key, key or EMPTY)


def command_plan_state(plan: Any) -> str:
    """The plan's state as the service's stable name (``""`` when gone)."""
    return str(getattr(plan, "state", "") or "")


def command_plan_terminal(plan: Any) -> bool:
    """A terminal plan (refused/expired/finished/…) can never be acted on."""
    if plan is None:
        return True
    value = getattr(plan, "is_terminal", None)
    if isinstance(value, bool):
        return value
    return command_plan_state(plan) not in ("draft", "pending_confirm",
                                            "authorized")


def command_plan_actions(plan: Any) -> Tuple[str, ...]:
    """The actions this plan's current state allows (``()`` when terminal)."""
    if command_plan_terminal(plan):
        return ()
    state = command_plan_state(plan)
    return tuple(action for action in COMMAND_ACTIONS
                 if state in COMMAND_ACTION_STATES[action])


def command_action_refusal(action: str, plan: Any) -> str:
    """Why ``action`` is unavailable for ``plan``; ``""`` when it is fine.

    This is an explanation only: the service is asked for the real answer
    and its stable code is what the page shows on an error.
    """
    if plan is None:
        return "请先在下方选择一条命令计划。"
    state = command_plan_state(plan)
    label = command_state_label(state)
    if action not in COMMAND_ACTION_STATES:
        return f"未知操作：{action}"
    if command_plan_terminal(plan):
        return f"该计划当前状态为「{label}」，不能再执行该操作。"
    if state in COMMAND_ACTION_STATES[action]:
        return ""
    if action == "confirm" and state == "pending_confirm":
        return "该计划已确认，下一步是「授权执行」。"
    if action == "authorize" and state == "draft":
        return "草稿计划需要先「确认计划」才能授权。"
    if action == "refuse" and state == "authorized":
        return ("已授权的计划不能改判为拒绝；它只能被执行，或在新授权、"
                "项目切换时过期。")
    current = {item for item in COMMAND_ACTIONS
               if state in COMMAND_ACTION_STATES[item]}
    available = "、".join(f"「{COMMAND_ACTION_LABELS[item]}」" for item in
                          COMMAND_ACTIONS if item in current)
    return (f"「{label}」状态的计划目前可用的操作是{available or '无'}；"
            f"不能{COMMAND_ACTION_LABELS[action]}。")


# ----------------------------------------------------------------------
# The run loop (F4-B3-02-B): state and output, all read from the service
# ----------------------------------------------------------------------
#: The run's in-flight phases, as the current-run line names them.
COMMAND_RUN_PHASE_WAITING = "等待启动"
COMMAND_RUN_PHASE_RUNNING = "运行中"


def command_run_phase(starting_seconds: Any) -> str:
    """``等待启动`` until the service has reserved the run, then the time."""
    if starting_seconds is None:
        return COMMAND_RUN_PHASE_WAITING
    try:
        seconds = float(starting_seconds)
    except (TypeError, ValueError):
        return COMMAND_RUN_PHASE_RUNNING
    return f"{COMMAND_RUN_PHASE_RUNNING} {max(0.0, seconds):.1f} s"


def command_timeout_of(plan: Any) -> Optional[int]:
    """The plan's own timeout (the service enforces it), or ``None``."""
    spec = getattr(plan, "spec", None) if plan is not None else None
    value = getattr(spec, "timeout_seconds", None) if spec is not None else None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def command_run_line(plan: Any, starting_seconds: Any,
                     *, timeout_seconds: Optional[int] = None) -> str:
    """One line for the current run, built from service reads only.

    ``starting_seconds`` is ``None`` before the reservation; after the run
    ends the plan shows its own state instead of a phase.
    """
    if plan is None:
        return command_run_phase(starting_seconds) if starting_seconds \
            is not None else ""
    title = command_plan_title(plan)
    state = command_plan_state(plan)
    if state in ("draft", "pending_confirm", "authorized"):
        head = command_run_phase(starting_seconds)
    elif state == "running":
        head = command_run_phase(
            starting_seconds if starting_seconds is not None else 0.0)
    else:
        head = f"状态：{command_state_label(state)}"
    limit = timeout_seconds if timeout_seconds is not None \
        else command_timeout_of(plan)
    parts = [head, title]
    if limit is not None:
        parts.append(f"超时上限 {limit} s")
    return " · ".join(part for part in parts if part)


def command_output_pending(starting_seconds: Any) -> str:
    """The output box while a run is in flight: honest about the timing.

    The B2 launcher keeps only each stream's tail and hands it over when
    the run ends, so live text cannot be shown; the box says so and the
    page reports the elapsed time instead.
    """
    return ("输出在运行结束后显示（服务保留每条输出流的末尾 4 KiB）。\n"
            + command_run_phase(starting_seconds))


def command_output_view(outcome: Any) -> str:
    """The output box after one run: both tails, or an honest empty note."""
    body = command_output_text(outcome)
    if not body.strip():
        body = "（没有输出）"
    notes = []
    if getattr(outcome, "stdout_truncated", False) \
            or getattr(outcome, "stderr_truncated", False):
        notes.append("输出已截断：只保留本轮输出的末尾部分。")
    return "\n\n".join([body] + notes)


#: What the hint adds after a run, by the service's status word.
_COMMAND_RUN_NEXT: Dict[str, str] = {
    "done": "本轮已结束。",
    "timeout": "运行超过超时上限，进程组已被强制结束。",
    "cancelled": "本轮已按取消请求结束。",
    "failed": "本轮异常结束，详情见输出与错误码。",
}


def command_run_hint(outcome: Any) -> str:
    """The hint after one run ends: the outcome line plus what it means."""
    if outcome is None:
        return ""
    status = str(getattr(outcome, "status", "") or "")
    next_text = _COMMAND_RUN_NEXT.get(status, "")
    line = command_outcome_text(outcome)
    return f"{line}。{next_text}" if next_text else line


def command_run_error_text(error: Any) -> str:
    """A refused start: the stable code plus what did (not) happen."""
    code = str(getattr(error, "code", "") or "")
    head = command_error_text(error)
    if code == "command_busy":
        tail = "已有命令正在运行，请等它结束后再试。"
    elif code == "command_launch_unavailable":
        tail = "本机不执行真实命令；命令没有启动，计划状态未改变。"
    else:
        tail = "命令没有启动，计划状态未改变。"
    return f"{head}。{tail}"


def command_plan_description(plan: Any) -> str:
    """The page's headline for one plan: state, risk, origin and its note.

    Built from stable fields only — the request's ``reason`` (what the
    command is for) and, when the plan carries one, its refusal code.
    """
    if plan is None:
        return "尚未选择命令计划"
    request = getattr(plan, "request", None)
    report = getattr(plan, "report", None)
    risk = getattr(report, "risk", None) or getattr(plan, "risk", None)
    parts = [
        f"状态：{command_state_label(command_plan_state(plan))}",
        f"风险：{command_risk_label(risk)}",
        f"来源：{command_origin_label(getattr(request, 'origin', None))}",
        f"工作目录：{text(getattr(request, 'cwd', None))}",
    ]
    reason = str(getattr(request, "reason", "") or "").strip()
    parts.append(f"说明：{reason}" if reason else "说明：（无）")
    code = str(getattr(plan, "code", "") or "").strip()
    if code:
        parts.append(f"结果：{command_code_label(code)}")
    return "\n".join(parts)


def command_plan_row(plan: Any) -> List[str]:
    """One plan as a table row (``risk`` lives on the plan's report)."""
    request = getattr(plan, "request", None)
    report = getattr(plan, "report", None)
    return [
        command_plan_title(plan),
        command_state_label(getattr(plan, "state", "")),
        command_risk_label(getattr(report, "risk", None)
                           or getattr(plan, "risk", None)),
        text(getattr(request, "cwd", None)),
        command_origin_label(getattr(request, "origin", None)),
        command_plan_note(plan),
    ]


def command_plan_note(plan: Any) -> str:
    """The 说明 column: why a plan was refused, else what it is for.

    A refused (terminal) plan leads with the service's refusal reason —
    what the user needs to see — and never the request's own reason.
    """
    if command_plan_terminal(plan):
        code = str(getattr(plan, "code", "") or "").strip()
        if code:
            return command_code_label(code)
    request = getattr(plan, "request", None)
    reason = str(getattr(request, "reason", "") or "").strip()
    if reason:
        return reason
    code = str(getattr(plan, "code", "") or "").strip()
    return command_code_label(code) if code else EMPTY


def simple_rows_widget(pairs: Any) -> Any:
    """A small read-only two-column table for label/value facts.

    The table is exactly as tall as its rows: the height follows the rows
    actually shown, so it is re-applied on every :meth:`set_values` — a
    widget built with no rows still grows when its page fills it in, and
    one built with rows shrinks when the page hands it fewer.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QAbstractItemView, QHeaderView,
                                   QTableWidget, QTableWidgetItem)
    rows = list(pairs or ())
    table = QTableWidget(0, 2)
    table.setHorizontalHeaderLabels(["字段", "值"])
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    horizontal = table.horizontalHeader()
    horizontal.setSectionResizeMode(0, QHeaderView.ResizeToContents)
    horizontal.setSectionResizeMode(1, QHeaderView.Stretch)

    def _fit_height() -> None:
        header = table.horizontalHeader().height()
        sections = sum(table.rowHeight(row)
                       for row in range(table.rowCount()))
        height = header + sections + 2 * table.frameWidth() + 2
        table.setMinimumHeight(height)
        table.setMaximumHeight(height)

    def set_values(values: Any) -> None:
        # Rebuild from the labels handed to :func:`set_values` — a widget
        # built with no rows must still fill in when its page refreshes.
        # ``setRowCount(n)`` fills from an empty table; ``insertRow`` before
        # an index past the last row inserts nothing.
        try:
            labels = list(values)
        except TypeError:
            labels = [label for label, _value in rows]
        table.setRowCount(0)
        table.setRowCount(len(labels))
        source = values if isinstance(values, dict) else {}
        for row, label in enumerate(labels):
            table.setItem(row, 0, QTableWidgetItem(str(label)))
            table.setItem(row, 1, QTableWidgetItem(text(source.get(label, ""))))
        _fit_height()

    set_values({label: value for label, value in rows})
    # A plain function attribute: the page calls it to refresh the values.
    table.set_values = set_values          # type: ignore[attr-defined]
    return table
