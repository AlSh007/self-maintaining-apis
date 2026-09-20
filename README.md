# Self-Maintaining APIs

A CLI that scans a codebase for usages of deprecated/breaking provider API patterns,
generates fixes with an LLM, and can open a GitHub PR with those fixes — an MVP of YC's
"Self-Maintaining APIs" Request for Startups idea.

Currently supports Stripe (Python). See `docs/protocol-spec.md` for the provider-agnostic
Breaking Change Manifest format, and `docs/superpowers/specs/2026-09-20-self-maintaining-apis-design.md`
for the full design.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Usage

Dry run (default) — prints matches and migration guidance without touching git/GitHub:

```bash
sma scan path/to/your/repo --provider stripe
```

Try it against the bundled demo repo:

```bash
sma scan tests/fixtures/demo_repo --provider stripe
```

Open a real PR with generated fixes (requires `ANTHROPIC_API_KEY` and `GITHUB_TOKEN`
environment variables, and that `path/to/your/repo`'s `origin` remote points at
`--repo-full-name`):

```bash
export ANTHROPIC_API_KEY=...
export GITHUB_TOKEN=...
sma scan path/to/your/repo --provider stripe --open-pr --repo-full-name owner/repo
```

## Tests

```bash
pytest -v
```

## Roadmap

OpenAI and Anthropic SDK provider adapters are planned next, reusing this same pipeline —
see the design spec's Phase 4.
