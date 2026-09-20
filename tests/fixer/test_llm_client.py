from __future__ import annotations

import sma.fixer.llm_client as llm_client_module
from sma.fixer.llm_client import AnthropicClient


class _FakeTextBlock:
    type = "text"

    def __init__(self, text: str) -> None:
        self.text = text


class _FakeResponse:
    def __init__(self, text: str) -> None:
        self.content = [_FakeTextBlock(text)]


class _FakeMessages:
    def __init__(self, text: str) -> None:
        self._text = text
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeResponse(self._text)


class _FakeAnthropic:
    def __init__(self, api_key=None) -> None:
        self.api_key = api_key
        self.messages = _FakeMessages("fake diff output")


def test_complete_returns_concatenated_text(monkeypatch):
    monkeypatch.setattr(llm_client_module.anthropic, "Anthropic", _FakeAnthropic)

    client = AnthropicClient(api_key="test-key")
    result = client.complete("some prompt")

    assert result == "fake diff output"
