from __future__ import annotations

from pathlib import Path

import yaml

from sma.protocol.schema import BreakingChange
from sma.providers.base import ProviderAdapter

DEFAULT_CHANGES_DIR = Path(__file__).parent / "changes"


class StripeAdapter(ProviderAdapter):
    name = "stripe"

    def __init__(self, changes_dir: Path = DEFAULT_CHANGES_DIR) -> None:
        self._changes_dir = changes_dir

    def load_changes(self) -> list[BreakingChange]:
        changes: list[BreakingChange] = []
        for path in sorted(self._changes_dir.glob("*.yaml")):
            try:
                data = yaml.safe_load(path.read_text())
                changes.append(BreakingChange(**data))
            except Exception as exc:
                raise ValueError(
                    f"Invalid breaking change manifest at {path}: {exc}"
                ) from exc
        return changes
