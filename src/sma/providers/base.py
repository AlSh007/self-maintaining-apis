from __future__ import annotations

from abc import ABC, abstractmethod

from sma.protocol.schema import BreakingChange


class ProviderAdapter(ABC):
    name: str

    @abstractmethod
    def load_changes(self) -> list[BreakingChange]:
        ...
