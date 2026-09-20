from __future__ import annotations

import pytest
from pydantic import ValidationError

from sma.protocol.schema import BreakingChange


def _valid_kwargs() -> dict:
    return dict(
        id="stripe-charge-to-paymentintent",
        provider="stripe",
        title="Charges API is legacy; migrate to PaymentIntents",
        description="stripe.Charge.create() is legacy.",
        severity="deprecation",
        effective_date="2019-03-01",
        change_type="renamed",
        affected_symbols=["stripe.Charge.create"],
        migration_guidance="Use PaymentIntent.create instead.",
    )


def test_valid_breaking_change_parses():
    change = BreakingChange(**_valid_kwargs())
    assert change.id == "stripe-charge-to-paymentintent"
    assert change.migration_example is None
    assert change.detection_hints == []


def test_missing_required_field_raises():
    kwargs = _valid_kwargs()
    del kwargs["migration_guidance"]
    with pytest.raises(ValidationError):
        BreakingChange(**kwargs)


def test_empty_affected_symbols_raises():
    kwargs = _valid_kwargs()
    kwargs["affected_symbols"] = []
    with pytest.raises(ValidationError):
        BreakingChange(**kwargs)


def test_invalid_severity_raises():
    kwargs = _valid_kwargs()
    kwargs["severity"] = "catastrophic"
    with pytest.raises(ValidationError):
        BreakingChange(**kwargs)
