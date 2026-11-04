from app.ai.model_registry import ModelRegistry
from app.ai.base_provider import BaseProvider


def test_model_registry():
    mr = ModelRegistry()
    models = mr.list_models()
    ids = [m.model_id for m in models]
    assert "deepseek-flash" in ids
    assert "deepseek-v4-pro" in ids


def test_base_provider_interface():
    class Dummy(BaseProvider):
        def test_connection(self):
            return {"ok": True}

        def chat(self, model, prompt, max_tokens=64):
            return {"ok": True, "response": "ok"}

    d = Dummy()
    assert d.test_connection()["ok"]
