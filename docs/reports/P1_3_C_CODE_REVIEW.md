# P1.3-C 代码复核报告

复核日期：2026-11-05
复核对象：P1.3-C 工作区改动（相对基线 `931b78f618cd89a7246e97b6e06fc81a64bda722`）
复核方式：只读。本轮未修改任何代码，未执行任何 Git 写操作，未切换分支，未改动暂存区。
复核时基线：`pytest -q` → 86 passed。

被复核文件：

- `app/ai/provider_manager.py`
- `app/ai/ai_service.py`
- `tests/test_provider_manager.py`

## 结论摘要

| 编号 | 等级 | 问题 | 位置 | 建议 |
| --- | --- | --- | --- | --- |
| R1 | 低 | "Settings 对象被替换"不会自动生效，需手动重新赋值 `_settings` 并 `refresh` | `provider_manager.py:77-97`、`AIService.__init__` | 保持现状，在文档中写明；如需支持替换，应新增显式 `update_settings()` |
| R2 | 低 | `reset_instance` 语义从"释放实例"变为"释放实例+状态+错误"，与 P1.3-B 同名方法行为不完全一致 | `provider_manager.py:183-185` | 可接受；P1.3-B 实现本就清三项，见下文实测 |
| R3 | 低 | `check_connection` 在 `get_instance` 抛出时（未配置/初始化失败）不更新状态、仍抛异常 | `provider_manager.py:189` | 符合现状与既有测试，无需修改；属设计边界 |
| R4 | 信息 | `check_connection` 对 `test_connection` 返回非 dict 时用 `"connection_failed"`，异常时用 `"connection_check_failed"`，两种分类并存 | `provider_manager.py:194-207` | 现状合理（区分"返回失败"与"抛异常"），不要求统一 |
| R5 | 信息 | `AIService` 的对象身份检查会使"内容相同但对象不同"的调用抛 `ValueError` | `ai_service.py:22-30` | 现状符合 C3 要求；属不兼容变更，需在变更日志注明 |
| R6 | 低 | 测试对 `service._settings` / `manager._settings` 有私有成员断言 | `test_provider_manager.py:708,724,729` | 建议后续给 `AIService` 加 `settings` 只读 property |
| R7 | 低 | 新增测试全部基于 `FakeProvider`，DeepSeek 的异常路径未用真实 Provider 类覆盖 | `tests/test_provider_manager.py` P1.3-C 段 | 建议补一条用 `DeepSeekProvider` 子类抛异常的测试（本轮已用探针人工验证） |

其余复核项通过，详见第 2 节。

---

## 1. 完整 Diff

### 1.1 `app/ai/provider_manager.py`

```diff
diff --git a/app/ai/provider_manager.py b/app/ai/provider_manager.py
index 5678312..80c9ac4 100644
--- a/app/ai/provider_manager.py
+++ b/app/ai/provider_manager.py
@@ -85,6 +85,16 @@ class ProviderManager:
         self._states: Dict[str, ProviderState] = {}
         self._last_errors: Dict[str, str] = {}
 
+    @property
+    def settings(self) -> Settings:
+        """The settings object this manager resolves provider config from.
+
+        Read-only: callers pass ``settings`` at construction time. Replace the
+        object by building a new manager, or change a value on this object and
+        call :meth:`refresh` for the affected provider.
+        """
+        return self._settings
+
     # ------------------------------------------------------------------
     # Registration
     # ------------------------------------------------------------------
@@ -97,17 +107,13 @@ class ProviderManager:
             raise ProviderError(f"provider {provider_id!r} is already registered")
         self._registrations[provider_id] = registration
         # Re-registration invalidates any cached instance and state.
-        self._instances.pop(provider_id, None)
-        self._states.pop(provider_id, None)
-        self._last_errors.pop(provider_id, None)
+        self._forget(provider_id)
 
     def unregister(self, provider_id: str) -> None:
         if provider_id not in self._registrations:
             raise ProviderError(f"provider {provider_id!r} is not registered")
         self._registrations.pop(provider_id, None)
-        self._instances.pop(provider_id, None)
-        self._states.pop(provider_id, None)
-        self._last_errors.pop(provider_id, None)
+        self._forget(provider_id)
 
     def is_registered(self, provider_id: str) -> bool:
         return provider_id in self._registrations
@@ -149,29 +155,47 @@ class ProviderManager:
         self._last_errors.pop(provider_id, None)
         return instance
 
-    def peek_state(self, provider_id: str) -> ProviderState:
-        registration = self._require_registration(provider_id)
-        cached = self._states.get(provider_id)
-        if cached is not None:
-            return cached
-        # Nothing evaluated yet: derive the state from configuration alone.
-        # This performs no instantiation and no network activity.
-        return self._resolve_config(registration)["state"]
-
     def get_state(self, provider_id: str) -> ProviderState:
         """Return the current state without creating an instance or networking."""
-        return self.peek_state(provider_id)
+        return self._derive_state(provider_id)
 
-    def reset_instance(self, provider_id: str) -> None:
+    def has_instance(self, provider_id: str) -> bool:
+        """Whether an instance for ``provider_id`` is already cached.
+
+        Reads the cache only: never constructs a provider and never touches
+        the network.
+        """
         self._require_registration(provider_id)
-        self._instances.pop(provider_id, None)
-        self._states.pop(provider_id, None)
-        self._last_errors.pop(provider_id, None)
+        return provider_id in self._instances
+
+    def refresh(self, provider_id: str) -> None:
+        """Drop the cached instance, state and last error for one provider.
+
+        Call this after the provider's configuration changed (an API key in
+        the environment, a value on ``settings``) to make the next use resolve
+        the new configuration. Affects only ``provider_id``. Performs no
+        instantiation and no network activity; the state falls back to what
+        the current configuration implies until the provider is used again.
+        """
+        self._require_registration(provider_id)
+        self._forget(provider_id)
+
+    def reset_instance(self, provider_id: str) -> None:
+        """Alias of :meth:`refresh`, kept for the P1.3-B public API."""
+        self.refresh(provider_id)
 
     def check_connection(self, provider_id: str) -> Dict[str, Any]:
         """Explicitly probe the provider. The only method that uses the network."""
         instance = self.get_instance(provider_id)
-        result = instance.test_connection()
+        try:
+            result = instance.test_connection()
+        except Exception:
+            # A provider is expected to return a result dict, but one that
+            # raises must not break the state machine or leak exception text.
+            logger.warning("Provider %s connection check failed", provider_id)
+            self._states[provider_id] = ProviderState.CONNECTION_FAILED
+            self._last_errors[provider_id] = "connection_check_failed"
+            return {"ok": False, "error": "connection_check_failed"}
         ok = bool(result.get("ok")) if isinstance(result, dict) else False
         self._states[provider_id] = (
             ProviderState.AVAILABLE if ok else ProviderState.CONNECTION_FAILED
@@ -213,6 +237,23 @@ class ProviderManager:
             raise ProviderError(f"provider {provider_id!r} is not registered")
         return registration
 
+    def _forget(self, provider_id: str) -> None:
+        """Drop every cached instance, state and error for one provider."""
+        self._instances.pop(provider_id, None)
+        self._states.pop(provider_id, None)
+        self._last_errors.pop(provider_id, None)
+
+    def _derive_state(self, provider_id: str) -> ProviderState:
+        """Return the cached state, or derive the initial state from config.
+
+        Deriving performs no instantiation and no network activity.
+        """
+        registration = self._require_registration(provider_id)
+        cached = self._states.get(provider_id)
+        if cached is not None:
+            return cached
+        return self._resolve_config(registration)["state"]
+
     def _env(self, name: str) -> str | None:
         source = self._environ if self._environ is not None else os.environ
         return source.get(name)
```

### 1.2 `app/ai/ai_service.py`

```diff
diff --git a/app/ai/ai_service.py b/app/ai/ai_service.py
index 2e5a505..7575f40 100644
--- a/app/ai/ai_service.py
+++ b/app/ai/ai_service.py
@@ -19,9 +19,19 @@ class AIService:
 
     def __init__(self, manager: ProviderManager | None = None,
                  settings: Settings | None = None):
-        self._settings = settings if settings is not None else get_settings()
-        self._manager = manager if manager is not None else ProviderManager(
-            settings=self._settings)
+        if manager is not None:
+            if settings is not None and settings is not manager.settings:
+                # A service and its manager must agree on settings, otherwise
+                # the default model can point at a provider the manager never
+                # resolves its config from.
+                raise ValueError(
+                    "settings must match manager.settings; construct the "
+                    "manager with this settings object instead")
+            self._manager = manager
+            self._settings = manager.settings
+        else:
+            self._settings = settings if settings is not None else get_settings()
+            self._manager = ProviderManager(settings=self._settings)
 
     @property
     def manager(self) -> ProviderManager:
@@ -59,8 +69,12 @@ class AIService:
         result = provider.chat(model=model_id, prompt=prompt,
                                max_tokens=max_tokens, temperature=temperature)
         if isinstance(result, dict):
-            result.setdefault("provider", provider_id)
-            result.setdefault("model", model_id)
+            # Merge into a new dict: never mutate the provider's object. A
+            # value the provider set wins, as setdefault would have done.
+            merged = {**result}
+            merged.setdefault("provider", provider_id)
+            merged.setdefault("model", model_id)
+            return merged
         return result
 
     def check_provider(self, provider_id: str) -> Dict[str, Any]:
```

### 1.3 `tests/test_provider_manager.py`

```diff
diff --git a/tests/test_provider_manager.py b/tests/test_provider_manager.py
index 0b68720..ebb347c 100644
--- a/tests/test_provider_manager.py
+++ b/tests/test_provider_manager.py
@@ -266,7 +266,7 @@ def test_state_query_does_not_create_instance():
     # Configured providers report a config-derived state before first use...
     assert manager.get_state("fake") == ProviderState.AVAILABLE
     # ...but querying never materialises an instance.
-    assert "fake" not in manager._instances
+    assert manager.has_instance("fake") is False
 
 
 def test_state_before_use_reflects_configuration():
@@ -329,6 +329,51 @@ def test_check_connection_recovers_after_failure():
     assert manager.last_error("fake") is None
 
 
+def test_check_connection_exception_sets_connection_failed():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    instance = manager.get_instance("fake")
+
+    def boom():
+        raise RuntimeError("secret-detail /sk-LIVE-key-should-not-leak")
+
+    instance.test_connection = boom
+    result = manager.check_connection("fake")
+    assert result == {"ok": False, "error": "connection_check_failed"}
+    assert manager.get_state("fake") == ProviderState.CONNECTION_FAILED
+    assert manager.last_error("fake") == "connection_check_failed"
+
+
+def test_check_connection_exception_text_does_not_leak(caplog):
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    instance = manager.get_instance("fake")
+
+    def boom():
+        raise RuntimeError("secret-detail /sk-LIVE-key-should-not-leak")
+
+    instance.test_connection = boom
+    with caplog.at_level("DEBUG"):
+        result = manager.check_connection("fake")
+    leaked = " ".join([str(result), " ".join(caplog.messages)])
+    assert "sk-LIVE" not in leaked
+    assert "secret-detail" not in leaked
+
+
+def test_check_connection_recovers_after_exception():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    instance = manager.get_instance("fake")
+    instance.test_connection = lambda: (_ for _ in ()).throw(RuntimeError("x"))
+    manager.check_connection("fake")
+    assert manager.get_state("fake") == ProviderState.CONNECTION_FAILED
+    del instance.test_connection
+    instance.connection_result = {"ok": True}
+    manager.check_connection("fake")
+    assert manager.get_state("fake") == ProviderState.AVAILABLE
+    assert manager.last_error("fake") is None
+
+
 # ----------------------------------------------------------------------
 # 9. Provider and model association
 # ----------------------------------------------------------------------
@@ -508,7 +553,7 @@ def test_ai_service_check_provider_delegates():
 
 
 def test_ai_service_register_default_providers():
-    service = AIService(manager=_manager({}), settings=_settings())
+    service = AIService(manager=_manager({}))
     service.register_default_providers()
     registration = service.manager.get_registration("deepseek")
     assert registration is not None
@@ -523,3 +568,205 @@ def test_ai_service_construction_is_offline():
         service.provider_state("deepseek")
         assert get.call_count == 0
         assert post.call_count == 0
+
+
+# ----------------------------------------------------------------------
+# P1.3-C: C2/C4 refresh
+# ----------------------------------------------------------------------
+def test_refresh_recreates_with_new_configuration():
+    settings = _settings()
+    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings)
+    manager.register(_fake_registration(base_url_setting="deepseek_base_url"))
+    first = manager.get_instance("fake")
+    assert first.base_url == "https://api.deepseek.com"
+
+    settings.deepseek_base_url = "https://changed.example"
+    assert manager.get_instance("fake") is first  # stale until refreshed
+    manager.refresh("fake")
+    assert manager.get_instance("fake") is not first
+    assert manager.get_instance("fake").base_url == "https://changed.example"
+    assert manager.get_state("fake") == ProviderState.AVAILABLE
+
+
+def test_refresh_redetects_removed_api_key():
+    environ = {"FAKE_API_KEY": "k"}
+    manager = _manager(environ)
+    manager.register(_fake_registration())
+    manager.get_instance("fake")
+    assert manager.get_state("fake") == ProviderState.AVAILABLE
+
+    del environ["FAKE_API_KEY"]
+    assert manager.get_state("fake") == ProviderState.AVAILABLE  # cached
+    manager.refresh("fake")
+    assert manager.get_state("fake") == ProviderState.NOT_CONFIGURED
+    assert manager.has_instance("fake") is False
+
+
+def test_refresh_affects_only_target_provider():
+    manager = _manager({"FAKE_API_KEY": "k", "OTHER_API_KEY": "k2"})
+    manager.register(_fake_registration())
+    manager.register(ProviderRegistration(
+        provider_id="other", provider_class=FakeProvider,
+        display_name="Other", api_key_env="OTHER_API_KEY"))
+    fake = manager.get_instance("fake")
+    other = manager.get_instance("other")
+    manager.refresh("fake")
+    assert manager.get_instance("fake") is not fake
+    assert manager.get_instance("other") is other
+    assert manager.get_state("other") == ProviderState.AVAILABLE
+
+
+def test_refresh_requires_registration_and_stays_offline():
+    manager = _manager()
+    with pytest.raises(ProviderError, match="not registered"):
+        manager.refresh("missing")
+    with pytest.raises(ProviderError, match="not registered"):
+        manager.has_instance("missing")
+    with patch.object(deepseek_provider.requests, "get") as get, \
+            patch.object(deepseek_provider.requests, "post") as post:
+        manager.register(_fake_registration())
+        manager.refresh("fake")
+        manager.has_instance("fake")
+        assert get.call_count == 0
+        assert post.call_count == 0
+
+
+def test_refresh_clears_error_state():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    instance = manager.get_instance("fake")
+    instance.connection_result = {"ok": False, "error": "timeout"}
+    manager.check_connection("fake")
+    assert manager.last_error("fake") == "timeout"
+    manager.refresh("fake")
+    assert manager.last_error("fake") is None
+    assert manager.get_state("fake") == ProviderState.AVAILABLE
+
+
+def test_reset_instance_remains_available_alias():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    first = manager.get_instance("fake")
+    manager.reset_instance("fake")
+    assert manager.has_instance("fake") is False
+    assert manager.get_instance("fake") is not first
+
+
+# ----------------------------------------------------------------------
+# P1.3-C: L1/L2/L3 internals
+# ----------------------------------------------------------------------
+def test_has_instance_tracks_cache_only():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    assert manager.has_instance("fake") is False
+    manager.get_instance("fake")
+    assert manager.has_instance("fake") is True
+    manager.unregister("fake")
+    with pytest.raises(ProviderError, match="not registered"):
+        manager.has_instance("fake")
+
+
+def test_state_derivation_does_not_create_instance():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    assert manager.get_state("fake") == ProviderState.AVAILABLE
+    assert manager.has_instance("fake") is False
+    assert not hasattr(manager, "peek_state")  # L2: folded into _derive_state
+
+
+def test_overwrite_false_does_not_clear_existing_registration():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    first = manager.get_instance("fake")
+    with pytest.raises(ProviderError, match="already registered"):
+        manager.register(_fake_registration())
+    assert manager.get_instance("fake") is first
+    assert manager.get_state("fake") == ProviderState.AVAILABLE
+
+
+def test_unregister_clears_all_caches():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    manager.register(_fake_registration())
+    manager.get_instance("fake")
+    manager.unregister("fake")
+    assert not manager.is_registered("fake")
+    with pytest.raises(ProviderError, match="not registered"):
+        manager.get_state("fake")
+    with pytest.raises(ProviderError, match="not registered"):
+        manager.last_error("fake")
+
+
+# ----------------------------------------------------------------------
+# P1.3-C: C3 settings source
+# ----------------------------------------------------------------------
+def test_ai_service_defaults_to_manager_settings():
+    settings = _settings(default_model="fake-1")
+    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
+    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings, registry=registry)
+    manager.register(_fake_registration())
+    service = AIService(manager=manager)
+    assert service._settings is settings  # same source, no silent copy
+
+    result = service.chat("ping")
+    assert result["model"] == "fake-1"
+
+
+def test_ai_service_rejects_conflicting_settings():
+    manager = _manager({"FAKE_API_KEY": "k"})
+    with pytest.raises(ValueError, match="manager.settings"):
+        AIService(manager=manager, settings=_settings(default_model="other"))
+
+
+def test_ai_service_accepts_matching_settings_object():
+    settings = _settings(default_model="fake-1")
+    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings)
+    service = AIService(manager=manager, settings=settings)
+    assert service._settings is settings
+
+
+def test_provider_manager_settings_property_is_read_only():
+    manager = _manager()
+    assert manager.settings is manager._settings
+    with pytest.raises(AttributeError):
+        manager.settings = _settings()
+
+
+# ----------------------------------------------------------------------
+# P1.3-C: AIService dict safety
+# ----------------------------------------------------------------------
+class SharedDictProvider(FakeProvider):
+    shared_result = {"success": True, "text": "shared"}
+
+    def chat(self, model, prompt, max_tokens=64, temperature=None):
+        self.chat_calls.append((model, prompt, max_tokens, temperature))
+        return self.shared_result
+
+
+def test_ai_service_chat_does_not_mutate_provider_dict():
+    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
+    settings = _settings(default_model="fake-1")
+    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings, registry=registry)
+    manager.register(ProviderRegistration(
+        provider_id="fake", provider_class=SharedDictProvider,
+        display_name="Fake", api_key_env="FAKE_API_KEY"))
+    service = AIService(manager=manager)
+
+    result = service.chat("ping")
+    assert result is not SharedDictProvider.shared_result
+    assert SharedDictProvider.shared_result == {"success": True, "text": "shared"}
+    assert result["provider"] == "fake"
+    assert result["model"] == "fake-1"
+
+
+def test_ai_service_chat_keeps_provider_set_fields():
+    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
+    settings = _settings(default_model="fake-1")
+    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings, registry=registry)
+    manager.register(ProviderRegistration(
+        provider_id="fake", provider_class=FakeProvider,
+        display_name="Fake", api_key_env="FAKE_API_KEY"))
+    service = AIService(manager=manager)
+
+    result = service.chat("ping")
+    assert result["provider"] == "fake"  # provider's own value wins
+    assert result["text"] == "echo:ping"
```

---

## 2. 重点复核

所有结论均有实测支撑（`python -c` 探针，使用真实类与真实 `DeepSeekProvider` 子类，未联网，
未读取真实 Key）。

### 2.1 refresh 是否真正使用最新配置 / Settings 对象替换 —— 通过（附 R1）

**结论**：`_resolve_config` 在 `get_instance` 中**每次现读** `self._settings` 与
`self._env()`，没有把配置值快照到 manager 上；`refresh` 清除实例后，下一次
`get_instance` 一定走重新解析。因此"同一 `Settings` 对象上修改字段"与
"替换 `manager._settings` 为新对象"两种情况都能被 `refresh` 正确拾取。

实测：

```text
1. before: https://a.example
1. after object replace + refresh: https://b.example
```

**R1（低）**：`settings` 是只读 property，公开 API 没有替换入口。若上层希望
"换一个 Settings 对象"，必须写 `manager._settings = ...`（私有）后 `refresh`。
这是刻意保持的简单设计（任务书禁止自动失效机制），但**公开 API 无法表达
"替换设置对象"**。建议：保持现状，并在 `settings` property 文档中补一句
"要更换对象需新建 manager；仅支持在当前对象上改值后 refresh"，或后续新增
`update_settings(settings)`（会清理所有 provider 缓存）。本轮不改。

### 2.2 reset_instance 兼容旧接口 —— 通过（附 R2）

**签名**：`reset_instance(self, provider_id: str) -> None` 未变。
**异常**：未注册时仍抛同样的 `ProviderError("provider 'x' is not registered")`，实测一致。
**行为**：P1.3-B 的 `reset_instance` 实现本身就是清三项缓存（`_instances` /
`_states` / `_last_errors`），与现在的 `refresh` 完全一致，**行为没有变化**。
实测：

```text
3. reset_instance unregistered -> ProviderError provider 'ghost' is not registered
```

**R2（低）**：语义上的风险只在调用方把 `reset_instance` 理解为"只释放实例"时出现
——但 P1.3-B 实现已同时清状态与错误，故不构成行为回归。建议后续修订期统一为
`refresh` 一个名字。

### 2.3 refresh 处理未注册 Provider —— 通过

`refresh` 先 `_require_registration`，与 `get_instance` / `get_state` / `list_models`
使用同一异常与同一条消息；未注册时**不会**触碰任何缓存、不会产生副作用键（`_forget`
不会被调用）。`has_instance` 同样。实测见 2.2 第 3 行，以及
`test_refresh_requires_registration_and_stays_offline`。

### 2.4 check_connection 异常范围与状态一致性 —— 通过（附 R3、R4）

- **异常范围**：`try` 只包住 `instance.test_connection()` 一行，`get_instance`
  在其外。范围没有过大。
- **状态一致性**：异常路径与返回 `{"ok": False}` 路径都置 `CONNECTION_FAILED`，
  且都必须清/记 `_last_errors`，两者都满足。恢复路径（异常 → 成功）实测转为
  `AVAILABLE` 且错误被清。
- **不泄露**：实测用真实 `DeepSeekProvider` 子类抛 `RuntimeError("sk-LIVE-abcdef")`，
  日志仅一条 `WARNING 'Provider d connection check failed'`，无 `exc_info`，
  返回 dict 与状态均无敏感文本。

**R3（低，设计边界）**：`get_instance` 抛出（未配置 / 初始化失败）时
`check_connection` 仍上抛 `ProviderError`，且状态不会被本方法覆盖——此时状态已由
`get_instance` 设置为 `not_configured` / `initialization_failed`，是合理的。
实测：

```text
4. check_connection when not configured -> ProviderError provider 'p' is not usable: not_configured
```

**R4（信息）**：`test_connection()` 返回非 dict 时，走原逻辑
`ok=False` → `"connection_failed"`；抛异常时 → `"connection_check_failed"`。两个
分类并存是有意区分，实测：

```text
4b. non-dict result -> oops | state: connection_failed | err: connection_failed
```

返回的原始值 `"oops"` 会原样返回给调用方——这是 P1.3-B 行为，未改。
建议后续在 docstring 注明"返回值即 provider 原样结果或标准化失败 dict"。

### 2.5 AIService 对象身份检查对正常调用的影响 —— 通过（附 R5）

- 不传 manager：不受影响，与 P1.3-B 完全一致。
- 传 manager、不传 settings：`_settings = manager.settings`，不受影响。
- 传 manager、传**同一对象** settings：通过（`test_ai_service_accepts_matching_settings_object`）。
- 传 manager、传**不同对象** settings：抛 `ValueError`。

**R5（信息，不兼容变更）**：P1.3-B 中"内容相同但对象不同"是被接受的。新增约束下
会抛错，任何外部调用点按旧写法调用都会失败。仓库内调用点已核查：`app/`、`scripts/`
下除测试外没有 `AIService(` 构造（GUI 尚未接入），因此**当前无实际破坏面**。
若第三方代码如此调用，属于调用方应当修正的使用错误，错误信息已直接给出修法。
建议在 `CHANGELOG` 注明该不兼容点。本轮不改。

### 2.6 AIService 返回 dict 的字段优先级与不可变性 —— 通过

- `{**result}` 复制后再 `setdefault`，与旧语义一致：Provider 已设置的字段优先。
  实测 Provider 返回 `{"provider": "custom", "model": "custom-model"}` 时，
  `chat()` 返回保持 `custom`：

```text
6. override result: {'success': True, 'provider': 'custom', 'model': 'custom-model'}
```

- 原对象不被修改：`test_ai_service_chat_does_not_mutate_provider_dict` 用类级共享 dict
  断言其值不变且返回值是不同对象。
- 非 dict 结果原样返回（行为不变）。

### 2.7 _forget 是否完整清理 —— 通过

`_forget` 清理 `_instances` / `_states` / `_last_errors` 三项，即 manager 上全部
按 provider 维度的缓存。`_registrations` 是注册表本身，不属于"缓存"（`unregister`
在调用 `_forget` 前先单独删除）。实测 `INITIALIZATION_FAILED` 之后 `refresh`：

```text
7. before refresh: initialization_failed initialization_failed
7. after refresh: available | err: None | has_instance: False
7. caches: {} {} {}
```

三个调用方（`register(overwrite=True)`、`unregister`、`refresh/reset_instance`）共用
同一实现，无遗漏。

### 2.8 新循环依赖 / 网络调用 —— 通过

- 导入链：`import app.ai` 后加载 `app.ai.provider_manager`、`app.ai.ai_service`、
  `app.ai.base_provider`、`app.ai.model_registry`、`app.core.*`。`ai_service` 仍只
  在类方法内延迟导入 `provider_manager.ProviderRegistration`（原有），无循环。
- `provider_manager.py` 源文件中不出现 `requests` / `deepseek_provider`。
- 新增方法 `settings` / `has_instance` / `refresh` / `reset_instance` 全部无联网路径。
  `test_refresh_requires_registration_and_stays_offline` 用 requests mock 断言零调用。

### 2.9 测试是否只验证 Mock 行为 —— 基本通过（附 R6、R7）

- 被验证的**业务逻辑**是 manager 自己的缓存/状态机逻辑，`FakeProvider` 在这里是
  测试替身而非被验证对象，验证的不是 Mock 调用次数，而是可观察状态
  （实例身份、`get_state()`、`last_error()`、`has_instance()`），这是正确做法。
- `test_ai_service_chat_keeps_provider_set_fields` 实际断言的是 `FakeProvider`
  自带的 `provider` 值，未构造"Provider 覆盖 model 字段"的场景——覆盖能力已由 R4/2.6
  探针人工验证，但**没有测试锁定**。
- **R6（低）**：4 处断言 `service._settings` / `manager._settings` 私有成员。建议给
  `AIService` 增加 `settings` 只读 property 后在测试中替换。
- **R7（低）**：DeepSeek 真实类路径（`test_connection` 抛异常）本轮用探针验证，未落成
  测试。建议补 `class RaisingProvider(DeepSeekProvider)` 的一条用例，使"真实 Provider
  抛异常 → 状态机闭环"进入回归集。

---

## 3. 测试与状态

```text
.venv\Scripts\python.exe -m pytest -q
86 passed in 1.77s
```

```text
git diff --check
(仅 CRLF 换行提示，非错误)
exit 0
```

```text
git status --short --branch
## feature/p1.3-provider-manager
 M app/ai/ai_service.py
 M app/ai/provider_manager.py
 M tests/test_provider_manager.py
?? docs/reports/P1_3_B_CODE_REVIEW.md
?? docs/reports/P1_3_C_REPORT.md
?? docs/tasks/
```

暂存区为空（`git diff --cached` 无输出），未创建 stash（`git stash list` 为空）。

```text
分支：feature/p1.3-provider-manager
HEAD：931b78f618cd89a7246e97b6e06fc81a64bda722
```

## 4. 本轮做了什么

- 只读展示 3 个文件的完整 diff。
- 用 `python -c` 探针验证 9 个复核点，包含真实 `DeepSeekProvider` 子类。
- 未修改任何文件、未执行任何 Git 写操作；本报告为唯一新增文件。

## 5. 建议（供后续决定，本轮不执行）

| 优先级 | 建议 | 涉及 |
| --- | --- | --- |
| 中 | 补一条用 `DeepSeekProvider` 子类抛异常的回归测试（R7） | 测试 |
| 低 | `AIService.settings` 只读 property，去掉测试对私有成员的断言（R6） | `ai_service.py` |
| 低 | 补一条"Provider 覆盖 model 字段"的测试（2.6） | 测试 |
| 低 | 文档注明 `AIService(manager=..., settings=<不同对象>)` 现在会抛 `ValueError`（R5） | `CHANGELOG` |
| 低 | 文档注明"替换 settings 对象需新建 manager"（R1） | `provider_manager.py` docstring |
