from __future__ import annotations

from pathlib import Path

from sma.providers.stripe.adapter import StripeAdapter
from sma.scanner.finder import find_usages

DEMO_REPO = Path(__file__).parents[1] / "fixtures" / "demo_repo"


def test_find_usages_matches_all_demo_repo_patterns():
    changes = StripeAdapter().load_changes()
    matches = find_usages(DEMO_REPO, changes)

    ids = sorted(m.breaking_change_id for m in matches)
    assert ids == sorted(
        [
            "stripe-charge-to-paymentintent",
            "stripe-sources-to-paymentmethods",
            "stripe-list-sources-to-list-paymentmethods",
        ]
    )
    charge_match = next(
        m for m in matches if m.breaking_change_id == "stripe-charge-to-paymentintent"
    )
    assert charge_match.file_path == "app.py"
    assert "stripe.Charge.create" in charge_match.snippet


def test_find_usages_returns_empty_when_no_matches(tmp_path: Path):
    (tmp_path / "clean.py").write_text("x = 1\n")
    changes = StripeAdapter().load_changes()
    matches = find_usages(tmp_path, changes)
    assert matches == []
