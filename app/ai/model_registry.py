"""Simple model registry for registered AI models."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class ModelInfo:
    model_id: str
    provider: str
    purpose: str
    enabled: bool = True
    level: str | None = None


class ModelRegistry:
    def __init__(self):
        self._models: Dict[str, ModelInfo] = {}
        self._init_defaults()

    def _init_defaults(self):
        self.register(ModelInfo("deepseek-flash", provider="deepseek", purpose="daily analysis", enabled=True, level="flash"))
        self.register(ModelInfo("deepseek-v4-pro", provider="deepseek", purpose="complex analysis", enabled=True, level="pro"))

    def register(self, info: ModelInfo):
        self._models[info.model_id] = info

    def get(self, model_id: str) -> ModelInfo | None:
        return self._models.get(model_id)

    def list_models(self) -> List[ModelInfo]:
        return list(self._models.values())
