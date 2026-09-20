# Self-Maintaining APIs — Design Spec

Date: 2026-09-20
Status: Approved

## Background

YC's Fall 2026 Requests for Startups includes "Self-Maintaining APIs" (submitted by
Harsha Gaddipati): API providers ship breaking changes and rely on changelogs/notifications
that developers routinely miss. Since agentic coding tools have proven developers will grant
external tools codebase access, the proposal is that providers should stop just *announcing*
changes and instead *apply* them — an agent scans customer codebases for affected usages and
opens a PR with the fix, either as a per-vendor agent or a neutral cross-vendor service
("Dependabot for API changes").

## Goal

Build a working MVP that proves the core loop end-to-end for one provider (Stripe), with an
architecture that lets additional providers (OpenAI, Anthropic) be added later without
reworking the pipeline. Produce a convincing demo: a real, well-documented breaking change,
scanned against a real codebase, resulting in a real opened PR with a correct fix.

This is being built to validate the idea and support a possible pitch (YC application or
investor conversation) — prioritize a clean, demoable core loop over
auth/billing/multi-tenancy/productionization.

## Non-goals (for this MVP)

- Automated scraping/parsing of provider changelogs. Breaking-change data is hand-curated for
  the MVP; automatic detection is a later problem.
- Multi-tenant hosted service, dashboard, or GitHub App installation flow. Delivery is a CLI
  tool run against a local repo.
- Support for languages other than Python.
- OpenAI/Anthropic provider adapters (explicitly deferred to Phase 4, tracked here so the
  architecture accounts for them, not built now).

## Architecture

Linear pipeline, each stage a separate, independently testable module:

```
Breaking Change Manifest (protocol, YAML/JSON)
        |
        v
Provider Adapter (stripe/, later openai/, anthropic/)
        |
        v
Usage Finder  --------->  Fix Generator (LLM)  --------->  PR Creator
   (AST scan)              (Claude + validated diff)        (GitHub API)
```

A CLI orchestrates the pipeline.

### 1. Protocol — Breaking Change Manifest (BCM)

The provider-agnostic contract. A Pydantic model (with corresponding JSON Schema) describing
one breaking change:

```python
class BreakingChange(BaseModel):
    id: str                      # stable id, e.g. "stripe-2024-04-charge-deprecation"
    provider: str                # "stripe"
    title: str
    description: str             # human-readable explanation
    severity: Literal["breaking", "deprecation", "advisory"]
    effective_date: date
    change_type: Literal["removed", "renamed", "param_required", "param_removed", "type_changed"]
    affected_symbols: list[str]  # e.g. ["stripe.Charge.create"]
    migration_guidance: str      # human-readable migration steps
    migration_example: str | None  # before/after code snippet
    detection_hints: list[str] = []  # optional extra symbol/pattern hints for the scanner
```

This is the only artifact a new provider adapter must produce, and the piece worth documenting
as a standalone spec (`docs/protocol-spec.md`) independent of whether other companies ever
adopt it.

### 2. Provider adapter (Stripe for MVP)

`ProviderAdapter` interface: `load_changes() -> list[BreakingChange]`.

`providers/stripe/` implements it by loading hand-curated YAML files from
`providers/stripe/changes/*.yaml`, one file per breaking change, validated against the BCM
schema at load time. 2-3 real, well-documented historical Stripe Python-SDK breaking changes
will be curated during implementation (candidates: the `Charge` → `PaymentIntent` migration,
a deprecated/renamed parameter such as `source` → `payment_method`, and an API-version-bump
behavior change). Exact entries are pinned during Phase 0 implementation, not in this spec.

Later, `providers/openai/` and `providers/anthropic/` implement the same interface with their
own curated YAML — no changes to scanner, fixer, PR creator, or CLI required.

### 3. Usage finder

Given a target repo path and a list of `BreakingChange`s, walks the repo's Python files using
the `ast` module, finds imports of the provider SDK (e.g. `import stripe`), and matches
`affected_symbols` (and `detection_hints`) against attribute/call expressions. Produces:

```python
class UsageMatch(BaseModel):
    breaking_change_id: str
    file_path: str
    line_start: int
    line_end: int
    snippet: str
```

### 4. Fix generator

For each `UsageMatch`, builds a prompt combining the matched `BreakingChange`'s description +
migration guidance/example with the matched code and surrounding context (containing function
or a fixed line window), and calls Claude to produce a unified diff.

The returned diff is validated by attempting `git apply --check` against the target repo
before acceptance. If it fails to apply cleanly, the match is marked `needs_manual_review`
and surfaced in the CLI/PR summary rather than silently dropped or forced.

### 5. PR creator

Using PyGithub: creates a branch, applies all accepted patches as one or more commits, pushes,
and opens a PR. The PR description names the breaking change(s) fixed, links the migration
guidance, and lists any `needs_manual_review` matches that were found but not auto-fixed.

### 6. CLI

```
sma scan <repo_path> --provider stripe [--dry-run | --open-pr]
```

`--dry-run` (default) prints the matches and proposed diffs without touching git/GitHub.
`--open-pr` runs the full pipeline including branch/commit/push/PR creation. `--provider` is
required and validated against registered adapters.

## Demo target

A small sample Python repo (`tests/fixtures/demo_repo/`), built as part of this project,
containing a toy Flask/FastAPI app that deliberately uses the exact Stripe API patterns the
curated BCM entries target. This is what `sma scan` runs against in the demo, and what the
integration test asserts against.

## Testing

- **BCM schema**: unit tests validating well-formed and malformed YAML entries.
- **Usage finder**: unit tests against small fixture snippets and the full demo repo, asserting
  exact `UsageMatch` locations.
- **Fix generator**: unit tests with the LLM call mocked to return a fixed, known-good diff
  (deterministic — no live model calls in the test suite), plus a unit test for the
  `needs_manual_review` path when the diff fails to apply.
- **PR creator**: unit tests with the GitHub API mocked (no live network calls in the suite).
- **End-to-end**: one integration test running the CLI in `--dry-run` mode against the demo
  repo, asserting the expected matches and diffs are produced.
- Live PR creation against a real scratch GitHub repo is verified manually, not in automated
  tests (requires a live GitHub token).

## Error handling

- No affected usages found → CLI exits cleanly with a "no matches" message, no PR attempted.
- LLM-generated diff doesn't apply → match reported as `needs_manual_review`, pipeline
  continues for other matches.
- `--open-pr` without a valid `GITHUB_TOKEN`/insufficient repo permissions → clear CLI error
  before any git operations are attempted.
- Malformed BCM YAML in a provider's `changes/` directory → fails fast at adapter load time
  with the offending file path and validation error.

## Repo layout

```
self-maintaining-apis/
  README.md
  pyproject.toml
  src/sma/
    protocol/          # BreakingChange Pydantic model + JSON Schema export
    providers/
      base.py          # ProviderAdapter interface
      stripe/
        changes/*.yaml
        adapter.py
    scanner/            # AST-based usage finder
    fixer/              # LLM-driven fix generation + diff validation
    pr/                 # GitHub PR creation
    cli.py              # CLI entrypoint (click or typer)
  tests/
    fixtures/demo_repo/ # sample Stripe-using Python project for scanning
    ...
  docs/
    protocol-spec.md    # standalone documentation of the Breaking Change Manifest schema
```

## Roadmap

- **Phase 0**: protocol (BCM schema) + curated Stripe change entries (2-3) + demo repo fixture.
- **Phase 1**: usage finder (AST scanner) against the demo repo.
- **Phase 2**: fix generator (LLM call + diff validation).
- **Phase 3**: PR creator + CLI wiring (`--dry-run` / `--open-pr`).
- **Phase 4** (later, out of scope for this spec): OpenAI and Anthropic provider adapters
  reusing the existing pipeline unchanged.
