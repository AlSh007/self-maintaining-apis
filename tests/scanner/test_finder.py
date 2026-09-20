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
    # Exactly three: the demo repo's post-migration
    # `stripe.Customer.create(email=email)` must not add a fourth.
    assert len(matches) == 3
    customer_match = next(
        m for m in matches if m.breaking_change_id == "stripe-sources-to-paymentmethods"
    )
    assert "source=token" in customer_match.snippet
    charge_match = next(
        m for m in matches if m.breaking_change_id == "stripe-charge-to-paymentintent"
    )
    assert charge_match.file_path == "app.py"
    assert "stripe.Charge.create" in charge_match.snippet


def test_kwarg_detection_hint_filters_out_calls_without_that_kwarg(tmp_path: Path):
    """`source=` is a required kwarg hint for stripe-sources-to-paymentmethods."""
    (tmp_path / "customers.py").write_text(
        "import stripe\n"
        "\n"
        "\n"
        "def migrated(email):\n"
        "    return stripe.Customer.create(email=email)\n"
        "\n"
        "\n"
        "def legacy(email, token):\n"
        "    return stripe.Customer.create(email=email, source=token)\n"
    )
    changes = StripeAdapter().load_changes()
    matches = find_usages(tmp_path, changes)

    assert [m.breaking_change_id for m in matches] == [
        "stripe-sources-to-paymentmethods"
    ]
    assert "source=token" in matches[0].snippet
    assert matches[0].line_start == 9


def test_symbol_fragment_hints_do_not_constrain_matching(tmp_path: Path):
    """Hints like `Charge.create`/`list_sources` add no kwarg requirement."""
    (tmp_path / "charges.py").write_text(
        "import stripe\n"
        "\n"
        "\n"
        "def go(amount):\n"
        "    stripe.Charge.create(amount)\n"
        "    stripe.Customer.list_sources('cus_1')\n"
    )
    changes = StripeAdapter().load_changes()
    matches = find_usages(tmp_path, changes)

    assert sorted(m.breaking_change_id for m in matches) == sorted(
        [
            "stripe-charge-to-paymentintent",
            "stripe-list-sources-to-list-paymentmethods",
        ]
    )


def test_find_usages_returns_empty_when_no_matches(tmp_path: Path):
    (tmp_path / "clean.py").write_text("x = 1\n")
    changes = StripeAdapter().load_changes()
    matches = find_usages(tmp_path, changes)
    assert matches == []
