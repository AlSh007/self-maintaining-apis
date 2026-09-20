from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class BreakingChange(BaseModel):
    id: str
    provider: str
    title: str
    description: str
    severity: Literal["breaking", "deprecation", "advisory"]
    effective_date: date
    change_type: Literal[
        "removed", "renamed", "param_required", "param_removed", "type_changed"
    ]
    affected_symbols: list[str] = Field(min_length=1)
    migration_guidance: str
    migration_example: str | None = None
    detection_hints: list[str] = Field(default_factory=list)
