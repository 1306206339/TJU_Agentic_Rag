from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseTool(ABC):
    name: str
    description: str
    risk_level: str = "low"
    mode: str = "read"
    requires_confirmation: bool = False

    def arguments_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    def selection_hint(self) -> str:
        return self.description

    def selection_examples(self) -> list[str]:
        return []

    def spec(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "risk_level": self.risk_level,
            "mode": self.mode,
            "requires_confirmation": self.requires_confirmation,
            "selection_hint": self.selection_hint(),
            "examples": self.selection_examples(),
            "arguments_schema": self.arguments_schema(),
        }

    @abstractmethod
    def run(self, **kwargs: Any) -> dict[str, Any]:
        raise NotImplementedError
