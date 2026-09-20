# Breaking Change Manifest (BCM) Protocol

The Breaking Change Manifest is a provider-agnostic, machine-readable format for describing
a single breaking or deprecating change to an API. It is the only artifact a provider adapter
needs to produce; every downstream stage (usage finder, fix generator, PR creator) consumes
only this schema, not anything provider-specific.

## Schema

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes | Stable, globally unique identifier, e.g. `stripe-charge-to-paymentintent`. |
| `provider` | string | yes | The API provider this change belongs to, e.g. `stripe`. |
| `title` | string | yes | Short human-readable summary. |
| `description` | string | yes | Full explanation of what changed and why. |
| `severity` | `breaking` \| `deprecation` \| `advisory` | yes | How urgently this needs fixing. |
| `effective_date` | date (`YYYY-MM-DD`) | yes | When the change took/takes effect. |
| `change_type` | `removed` \| `renamed` \| `param_required` \| `param_removed` \| `type_changed` | yes | Category of change. |
| `affected_symbols` | list of strings (min 1) | yes | Fully-qualified dotted symbols affected, e.g. `stripe.Charge.create`. |
| `migration_guidance` | string | yes | Human-readable instructions for migrating. |
| `migration_example` | string or null | no | Before/after code snippet. |
| `detection_hints` | list of strings | no | Extra patterns that may help a scanner locate usages beyond `affected_symbols`. |

## Example

```yaml
id: stripe-charge-to-paymentintent
provider: stripe
title: "Charges API is legacy; migrate to PaymentIntents"
description: >
  stripe.Charge.create() is Stripe's legacy charge-creation API...
severity: deprecation
effective_date: 2019-03-01
change_type: renamed
affected_symbols:
  - stripe.Charge.create
migration_guidance: >
  Replace stripe.Charge.create(...) with stripe.PaymentIntent.create(...)...
```

## Producing a manifest for a new provider

1. Create `src/sma/providers/<provider>/changes/*.yaml`, one file per breaking change,
   each conforming to the schema above.
2. Implement `ProviderAdapter.load_changes()` for that provider (see
   `src/sma/providers/stripe/adapter.py` for the reference implementation) — for most
   providers this is identical to the Stripe adapter and only the `changes/` directory
   contents differ.
3. Register the adapter in `PROVIDERS` in `src/sma/cli.py`.

No other part of the pipeline (scanner, fix generator, PR creator) needs to change.
