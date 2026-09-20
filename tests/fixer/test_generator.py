from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from sma.fixer.generator import generate_fix
from sma.protocol.schema import BreakingChange
from sma.scanner.finder import UsageMatch

BEFORE = """import stripe

stripe.api_key = "sk_test_123"


def charge_customer(token, amount):
    charge = stripe.Charge.create(
        amount=amount,
        currency="usd",
        source=token,
    )
    return charge
"""

AFTER = """import stripe

stripe.api_key = "sk_test_123"


def charge_customer(token, amount, payment_method_id):
    intent = stripe.PaymentIntent.create(
        amount=amount,
        currency="usd",
        payment_method=payment_method_id,
        confirm=True,
    )
    return intent
"""


def _run(cmd: list[str], cwd: Path) -> None:
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    _run(["git", "init"], tmp_path)
    _run(["git", "config", "user.email", "test@example.com"], tmp_path)
    _run(["git", "config", "user.name", "Test"], tmp_path)
    (tmp_path / "app.py").write_text(BEFORE)
    _run(["git", "add", "app.py"], tmp_path)
    _run(["git", "commit", "-m", "init"], tmp_path)
    return tmp_path


def _capture_upgrade_diff(repo: Path) -> str:
    (repo / "app.py").write_text(AFTER)
    result = subprocess.run(
        ["git", "diff", "--", "app.py"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    _run(["git", "checkout", "--", "app.py"], repo)
    return result.stdout


class _StubLLMClient:
    def __init__(self, response: str) -> None:
        self._response = response

    def complete(self, prompt: str) -> str:
        return self._response


class _FailingLLMClient:
    def complete(self, prompt: str) -> str:
        raise RuntimeError("simulated API failure")


def _match_and_change() -> tuple[UsageMatch, BreakingChange]:
    change = BreakingChange(
        id="stripe-charge-to-paymentintent",
        provider="stripe",
        title="Charges API is legacy; migrate to PaymentIntents",
        description="stripe.Charge.create() is legacy; use PaymentIntents instead.",
        severity="deprecation",
        effective_date="2019-03-01",
        change_type="renamed",
        affected_symbols=["stripe.Charge.create"],
        migration_guidance="Replace Charge.create with PaymentIntent.create.",
        migration_example="# see docs",
    )
    match = UsageMatch(
        breaking_change_id=change.id,
        file_path="app.py",
        line_start=6,
        line_end=10,
        snippet=(
            "    charge = stripe.Charge.create(\n"
            "        amount=amount,\n"
            '        currency="usd",\n'
            "        source=token,\n"
            "    )"
        ),
    )
    return match, change


def test_generate_fix_accepts_valid_diff(git_repo: Path):
    diff = _capture_upgrade_diff(git_repo)
    match, change = _match_and_change()
    result = generate_fix(git_repo, match, change, _StubLLMClient(diff))
    assert result.status == "fixed"
    assert result.diff == diff


def test_generate_fix_rejects_invalid_diff(git_repo: Path):
    match, change = _match_and_change()
    result = generate_fix(git_repo, match, change, _StubLLMClient("not a real diff"))
    assert result.status == "needs_manual_review"
    assert result.reason


def test_generate_fix_degrades_when_llm_call_raises(git_repo: Path):
    """An LLM/API error must not abort the whole --open-pr batch."""
    match, change = _match_and_change()
    result = generate_fix(git_repo, match, change, _FailingLLMClient())
    assert result.status == "needs_manual_review"
    assert result.diff is None
    assert result.reason is not None
    assert "LLM request failed" in result.reason
    assert "simulated API failure" in result.reason
