from __future__ import annotations

from pathlib import Path

import pytest

from sma.providers.stripe.adapter import StripeAdapter

REAL_CHANGES_DIR = (
    Path(__file__).parents[3] / "src" / "sma" / "providers" / "stripe" / "changes"
)


def test_loads_all_curated_changes():
    adapter = StripeAdapter(changes_dir=REAL_CHANGES_DIR)
    changes = adapter.load_changes()
    ids = {c.id for c in changes}
    assert ids == {
        "stripe-charge-to-paymentintent",
        "stripe-sources-to-paymentmethods",
        "stripe-list-sources-to-list-paymentmethods",
    }


def test_raises_on_malformed_yaml(tmp_path: Path):
    changes_dir = tmp_path / "changes"
    changes_dir.mkdir()
    (changes_dir / "bad.yaml").write_text("id: only-an-id\n")

    adapter = StripeAdapter(changes_dir=changes_dir)
    with pytest.raises(ValueError, match="bad.yaml"):
        adapter.load_changes()


def test_raises_on_yaml_syntax_error(tmp_path: Path):
    changes_dir = tmp_path / "changes"
    changes_dir.mkdir()
    (changes_dir / "syntax_error.yaml").write_text("key: [unclosed\n")

    adapter = StripeAdapter(changes_dir=changes_dir)
    with pytest.raises(ValueError, match="syntax_error.yaml"):
        adapter.load_changes()
