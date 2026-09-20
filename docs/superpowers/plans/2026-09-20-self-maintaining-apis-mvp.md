# Self-Maintaining APIs MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a CLI tool that scans a Python codebase for usages of deprecated/breaking Stripe API patterns, generates fixes via an LLM, and can open a real GitHub PR with those fixes — proving the "self-maintaining API" loop end-to-end for one provider.

**Architecture:** A linear pipeline of independently testable modules — a provider-agnostic Breaking Change Manifest (BCM) protocol, a Stripe provider adapter that loads hand-curated BCM entries, an AST-based usage finder, an LLM-driven fix generator with diff validation, and a GitHub PR creator — orchestrated by a CLI with `--dry-run` (default) and `--open-pr` modes.

**Tech Stack:** Python 3.11+, pydantic (BCM schema), PyYAML (curated change files), click (CLI), anthropic SDK (fix generation), PyGithub (PR creation), pytest (tests).

**Spec:** `docs/superpowers/specs/2026-09-20-self-maintaining-apis-design.md`

## Global Constraints

- Single provider (Stripe) for this MVP; OpenAI/Anthropic provider adapters are explicitly out of scope for this plan (spec Phase 4).
- Delivery is a CLI run against a local repo — no hosted service, dashboard, or GitHub App.
- Breaking-change data is hand-curated YAML validated against the BCM schema — no changelog scraping.
- `--dry-run` is the default CLI mode; `--open-pr` is the only mode that performs real git/GitHub operations.
- No live network calls (LLM or GitHub API) in the automated test suite — mock/stub both.
- A generated diff must pass `git apply --check` before being treated as `fixed`; on failure it is reported as `needs_manual_review`, never forced or silently dropped.
- Target codebase language is Python only.

---

## Task 1: Project scaffolding + Breaking Change Manifest (BCM) protocol schema

**Files:**
- Create: `pyproject.toml`
- Create: `src/sma/__init__.py`
- Create: `src/sma/protocol/__init__.py`
- Create: `src/sma/protocol/schema.py`
- Create: `src/sma/providers/__init__.py`
- Create: `src/sma/providers/stripe/__init__.py`
- Create: `src/sma/providers/stripe/changes/` (empty dir for now, populated in Task 2)
- Create: `src/sma/scanner/__init__.py`
- Create: `src/sma/fixer/__init__.py`
- Create: `src/sma/pr/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/protocol/__init__.py`
- Test: `tests/protocol/test_schema.py`

**Interfaces:**
- Produces: `sma.protocol.schema.BreakingChange` — a pydantic `BaseModel` with fields `id: str`, `provider: str`, `title: str`, `description: str`, `severity: Literal["breaking", "deprecation", "advisory"]`, `effective_date: date`, `change_type: Literal["removed", "renamed", "param_required", "param_removed", "type_changed"]`, `affected_symbols: list[str]` (min length 1), `migration_guidance: str`, `migration_example: str | None = None`, `detection_hints: list[str] = []`.

- [ ] **Step 1: Create project scaffolding**

Create `pyproject.toml`:

```toml
[project]
name = "sma"
version = "0.1.0"
description = "Self-Maintaining APIs: detect provider breaking changes and open fix PRs automatically."
requires-python = ">=3.11"
dependencies = [
    "pydantic>=2.6",
    "pyyaml>=6.0",
    "click>=8.1",
    "PyGithub>=2.3",
    "anthropic>=0.34",
]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[project.scripts]
sma = "sma.cli:main"

[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]
```

Create the directory skeleton and empty `__init__.py` files:

```bash
mkdir -p src/sma/protocol src/sma/providers/stripe/changes src/sma/scanner src/sma/fixer src/sma/pr
mkdir -p tests/protocol
touch src/sma/__init__.py src/sma/protocol/__init__.py src/sma/providers/__init__.py \
      src/sma/providers/stripe/__init__.py src/sma/scanner/__init__.py \
      src/sma/fixer/__init__.py src/sma/pr/__init__.py \
      tests/__init__.py tests/protocol/__init__.py
```

- [ ] **Step 2: Create a virtual environment and install the package**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Add `.venv/` and `__pycache__/` to a new `.gitignore`:

```bash
cat > .gitignore <<'EOF'
.venv/
__pycache__/
*.pyc
.pytest_cache/
*.egg-info/
EOF
```

- [ ] **Step 3: Write the failing test**

Create `tests/protocol/test_schema.py`:

```python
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
```

- [ ] **Step 4: Run the test to verify it fails**

Run: `pytest tests/protocol/test_schema.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sma.protocol.schema'`

- [ ] **Step 5: Implement the schema**

Create `src/sma/protocol/schema.py`:

```python
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class BreakingChange(BaseModel):
    id: str
    provider: str
    title: str
    description: str
    severity: Literal["breaking", "deprecation", "advisory"]
    effective_date: date
    change_type: Literal[
        "removed", "renamed", "param_required", "param_removed", "type_changed"
    ]
    affected_symbols: list[str] = Field(min_length=1)
    migration_guidance: str
    migration_example: str | None = None
    detection_hints: list[str] = Field(default_factory=list)
```

- [ ] **Step 6: Run the test to verify it passes**

Run: `pytest tests/protocol/test_schema.py -v`
Expected: PASS (4 tests)

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml .gitignore src tests
git commit -m "feat: add project scaffolding and BCM protocol schema"
```

---

## Task 2: Provider adapter base + Stripe adapter with curated breaking changes

**Files:**
- Create: `src/sma/providers/base.py`
- Create: `src/sma/providers/stripe/adapter.py`
- Create: `src/sma/providers/stripe/changes/charge-to-paymentintent.yaml`
- Create: `src/sma/providers/stripe/changes/sources-to-paymentmethods.yaml`
- Create: `src/sma/providers/stripe/changes/list-sources-to-list-paymentmethods.yaml`
- Create: `tests/providers/__init__.py`
- Create: `tests/providers/stripe/__init__.py`
- Test: `tests/providers/stripe/test_adapter.py`

**Interfaces:**
- Consumes: `sma.protocol.schema.BreakingChange` (Task 1).
- Produces: `sma.providers.base.ProviderAdapter` (ABC with abstract `load_changes(self) -> list[BreakingChange]`); `sma.providers.stripe.adapter.StripeAdapter(changes_dir: Path = <default>)` with `name = "stripe"` and `load_changes() -> list[BreakingChange]`.

- [ ] **Step 1: Write the failing test**

```bash
mkdir -p tests/providers/stripe
touch tests/providers/__init__.py tests/providers/stripe/__init__.py
```

Create `tests/providers/stripe/test_adapter.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest tests/providers/stripe/test_adapter.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sma.providers.stripe.adapter'`

- [ ] **Step 3: Implement the provider adapter base and Stripe adapter**

Create `src/sma/providers/base.py`:

```python
from __future__ import annotations

from abc import ABC, abstractmethod

from sma.protocol.schema import BreakingChange


class ProviderAdapter(ABC):
    name: str

    @abstractmethod
    def load_changes(self) -> list[BreakingChange]:
        ...
```

Create `src/sma/providers/stripe/adapter.py`:

```python
from __future__ import annotations

from pathlib import Path

import yaml

from sma.protocol.schema import BreakingChange
from sma.providers.base import ProviderAdapter

DEFAULT_CHANGES_DIR = Path(__file__).parent / "changes"


class StripeAdapter(ProviderAdapter):
    name = "stripe"

    def __init__(self, changes_dir: Path = DEFAULT_CHANGES_DIR) -> None:
        self._changes_dir = changes_dir

    def load_changes(self) -> list[BreakingChange]:
        changes: list[BreakingChange] = []
        for path in sorted(self._changes_dir.glob("*.yaml")):
            data = yaml.safe_load(path.read_text())
            try:
                changes.append(BreakingChange(**data))
            except Exception as exc:
                raise ValueError(
                    f"Invalid breaking change manifest at {path}: {exc}"
                ) from exc
        return changes
```

- [ ] **Step 4: Add the three curated Stripe breaking change entries**

Create `src/sma/providers/stripe/changes/charge-to-paymentintent.yaml`:

```yaml
id: stripe-charge-to-paymentintent
provider: stripe
title: "Charges API is legacy; migrate to PaymentIntents"
description: >
  stripe.Charge.create() is Stripe's legacy charge-creation API. New
  integrations should use the PaymentIntents API, which supports SCA/3DS
  and is required for many payment methods. Charge remains callable but
  is deprecated for new integrations.
severity: deprecation
effective_date: 2019-03-01
change_type: renamed
affected_symbols:
  - stripe.Charge.create
migration_guidance: >
  Replace stripe.Charge.create(amount=..., currency=..., source=...) with
  stripe.PaymentIntent.create(amount=..., currency=..., payment_method=...,
  confirm=True). The `source` parameter (a token or card id) should be
  replaced with a PaymentMethod id.
migration_example: |
  # Before
  charge = stripe.Charge.create(
      amount=2000,
      currency="usd",
      source=token,
      description="Order #1234",
  )

  # After
  intent = stripe.PaymentIntent.create(
      amount=2000,
      currency="usd",
      payment_method=payment_method_id,
      confirm=True,
      description="Order #1234",
  )
detection_hints:
  - Charge.create
```

Create `src/sma/providers/stripe/changes/sources-to-paymentmethods.yaml`:

```yaml
id: stripe-sources-to-paymentmethods
provider: stripe
title: "Attaching a card via `source` is deprecated; use PaymentMethods"
description: >
  Passing a `source` (token or card id) directly to stripe.Customer.create
  or stripe.Customer.modify to attach a card is part of the legacy Sources
  API. Cards should instead be attached as PaymentMethods.
severity: deprecation
effective_date: 2019-09-01
change_type: renamed
affected_symbols:
  - stripe.Customer.create
  - stripe.Customer.modify
migration_guidance: >
  Instead of passing source=token to Customer.create/modify, create the
  customer first, then attach a PaymentMethod with
  stripe.PaymentMethod.attach(payment_method_id, customer=customer.id),
  and set it as the default with stripe.Customer.modify(customer.id,
  invoice_settings={"default_payment_method": payment_method_id}).
migration_example: |
  # Before
  customer = stripe.Customer.create(
      email=email,
      source=token,
  )

  # After
  customer = stripe.Customer.create(email=email)
  stripe.PaymentMethod.attach(payment_method_id, customer=customer.id)
  stripe.Customer.modify(
      customer.id,
      invoice_settings={"default_payment_method": payment_method_id},
  )
detection_hints:
  - "source="
```

Create `src/sma/providers/stripe/changes/list-sources-to-list-paymentmethods.yaml`:

```yaml
id: stripe-list-sources-to-list-paymentmethods
provider: stripe
title: "Customer.list_sources is deprecated; use PaymentMethod.list"
description: >
  stripe.Customer.list_sources() lists legacy Sources attached to a
  customer. It only sees legacy sources, not PaymentMethods, and is
  deprecated in favor of stripe.PaymentMethod.list().
severity: deprecation
effective_date: 2019-09-01
change_type: renamed
affected_symbols:
  - stripe.Customer.list_sources
migration_guidance: >
  Replace stripe.Customer.list_sources(customer_id, object="card") with
  stripe.PaymentMethod.list(customer=customer_id, type="card").
migration_example: |
  # Before
  sources = stripe.Customer.list_sources(customer.id, object="card")

  # After
  payment_methods = stripe.PaymentMethod.list(customer=customer.id, type="card")
detection_hints:
  - list_sources
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `pytest tests/providers/stripe/test_adapter.py -v`
Expected: PASS (2 tests)

- [ ] **Step 6: Commit**

```bash
git add src/sma/providers tests/providers
git commit -m "feat: add provider adapter base and Stripe adapter with curated breaking changes"
```

---

## Task 3: AST usage finder + demo repo fixture

**Files:**
- Create: `src/sma/scanner/finder.py`
- Create: `tests/fixtures/demo_repo/app.py`
- Create: `tests/scanner/__init__.py`
- Test: `tests/scanner/test_finder.py`

**Interfaces:**
- Consumes: `sma.protocol.schema.BreakingChange` (Task 1), `sma.providers.stripe.adapter.StripeAdapter` (Task 2).
- Produces: `sma.scanner.finder.UsageMatch` (pydantic model: `breaking_change_id: str`, `file_path: str`, `line_start: int`, `line_end: int`, `snippet: str`); `sma.scanner.finder.find_usages(repo_path: Path, changes: list[BreakingChange]) -> list[UsageMatch]`.

- [ ] **Step 1: Create the demo repo fixture**

```bash
mkdir -p tests/fixtures/demo_repo tests/scanner
touch tests/scanner/__init__.py
```

Create `tests/fixtures/demo_repo/app.py`:

```python
import stripe

stripe.api_key = "sk_test_123"


def charge_customer(token, amount):
    charge = stripe.Charge.create(
        amount=amount,
        currency="usd",
        source=token,
        description="Order payment",
    )
    return charge


def create_customer_with_card(email, token):
    customer = stripe.Customer.create(
        email=email,
        source=token,
    )
    return customer


def list_customer_cards(customer_id):
    sources = stripe.Customer.list_sources(customer_id, object="card")
    return sources
```

- [ ] **Step 2: Write the failing test**

Create `tests/scanner/test_finder.py`:

```python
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
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `pytest tests/scanner/test_finder.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sma.scanner.finder'`

- [ ] **Step 4: Implement the usage finder**

Create `src/sma/scanner/finder.py`:

```python
from __future__ import annotations

import ast
from pathlib import Path

from pydantic import BaseModel

from sma.protocol.schema import BreakingChange


class UsageMatch(BaseModel):
    breaking_change_id: str
    file_path: str
    line_start: int
    line_end: int
    snippet: str


def _dotted_name(node: ast.AST) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    else:
        return None
    return ".".join(reversed(parts))


class _CallVisitor(ast.NodeVisitor):
    def __init__(self, symbols: set[str]) -> None:
        self.symbols = symbols
        self.matches: list[tuple[str, ast.Call]] = []

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted_name(node.func)
        if name in self.symbols:
            self.matches.append((name, node))
        self.generic_visit(node)


def find_usages(repo_path: Path, changes: list[BreakingChange]) -> list[UsageMatch]:
    symbol_to_change: dict[str, BreakingChange] = {}
    for change in changes:
        for symbol in change.affected_symbols:
            symbol_to_change[symbol] = change

    matches: list[UsageMatch] = []
    for py_file in sorted(repo_path.rglob("*.py")):
        source = py_file.read_text()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        visitor = _CallVisitor(set(symbol_to_change))
        visitor.visit(tree)
        if not visitor.matches:
            continue
        lines = source.splitlines()
        for name, node in visitor.matches:
            change = symbol_to_change[name]
            end_line = getattr(node, "end_lineno", node.lineno)
            snippet = "\n".join(lines[node.lineno - 1 : end_line])
            matches.append(
                UsageMatch(
                    breaking_change_id=change.id,
                    file_path=str(py_file.relative_to(repo_path)),
                    line_start=node.lineno,
                    line_end=end_line,
                    snippet=snippet,
                )
            )
    return matches
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `pytest tests/scanner/test_finder.py -v`
Expected: PASS (2 tests)

- [ ] **Step 6: Commit**

```bash
git add src/sma/scanner tests/scanner tests/fixtures
git commit -m "feat: add AST-based usage finder and demo repo fixture"
```

---

## Task 4: LLM-driven fix generator

**Files:**
- Create: `src/sma/fixer/llm_client.py`
- Create: `src/sma/fixer/generator.py`
- Create: `tests/fixer/__init__.py`
- Test: `tests/fixer/test_llm_client.py`
- Test: `tests/fixer/test_generator.py`

**Interfaces:**
- Consumes: `sma.scanner.finder.UsageMatch` (Task 3), `sma.protocol.schema.BreakingChange` (Task 1).
- Produces: `sma.fixer.llm_client.LLMClient` (Protocol with `complete(self, prompt: str) -> str`); `sma.fixer.llm_client.AnthropicClient(model: str = "claude-sonnet-5", api_key: str | None = None)` implementing `LLMClient`; `sma.fixer.generator.FixResult` (pydantic model: `match: UsageMatch`, `status: Literal["fixed", "needs_manual_review"]`, `diff: str | None = None`, `reason: str | None = None`); `sma.fixer.generator.generate_fix(repo_path: Path, match: UsageMatch, change: BreakingChange, llm_client: LLMClient) -> FixResult`.

- [ ] **Step 1: Write the failing test for the LLM client**

```bash
mkdir -p tests/fixer
touch tests/fixer/__init__.py
```

Create `tests/fixer/test_llm_client.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest tests/fixer/test_llm_client.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sma.fixer.llm_client'`

- [ ] **Step 3: Implement the LLM client**

Create `src/sma/fixer/llm_client.py`:

```python
from __future__ import annotations

from typing import Protocol

import anthropic


class LLMClient(Protocol):
    def complete(self, prompt: str) -> str: ...


class AnthropicClient:
    def __init__(self, model: str = "claude-sonnet-5", api_key: str | None = None) -> None:
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def complete(self, prompt: str) -> str:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(
            block.text for block in response.content if block.type == "text"
        )
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `pytest tests/fixer/test_llm_client.py -v`
Expected: PASS (1 test)

- [ ] **Step 5: Write the failing test for the fix generator**

Create `tests/fixer/test_generator.py`:

```python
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
```

- [ ] **Step 6: Run the test to verify it fails**

Run: `pytest tests/fixer/test_generator.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sma.fixer.generator'`

- [ ] **Step 7: Implement the fix generator**

Create `src/sma/fixer/generator.py`:

```python
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from sma.fixer.llm_client import LLMClient
from sma.protocol.schema import BreakingChange
from sma.scanner.finder import UsageMatch

FIX_PROMPT_TEMPLATE = """\
You are fixing a breaking change in a codebase.

Breaking change: {title}
Description: {description}
Migration guidance: {migration_guidance}
Migration example:
{migration_example}

The following code at {file_path} (lines {line_start}-{line_end}) is affected:

{snippet}

Output ONLY a valid unified diff (git apply compatible, with `--- a/{file_path}`
and `+++ b/{file_path}` headers) that fixes this code according to the migration
guidance. Do not include any explanation, markdown fences, or extra text.
"""


class FixResult(BaseModel):
    match: UsageMatch
    status: Literal["fixed", "needs_manual_review"]
    diff: str | None = None
    reason: str | None = None


def _build_prompt(match: UsageMatch, change: BreakingChange) -> str:
    return FIX_PROMPT_TEMPLATE.format(
        title=change.title,
        description=change.description,
        migration_guidance=change.migration_guidance,
        migration_example=change.migration_example or "(none provided)",
        file_path=match.file_path,
        line_start=match.line_start,
        line_end=match.line_end,
        snippet=match.snippet,
    )


def _apply_check(repo_path: Path, diff: str) -> tuple[bool, str]:
    result = subprocess.run(
        ["git", "apply", "--check", "-"],
        input=diff,
        cwd=repo_path,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0, result.stderr


def generate_fix(
    repo_path: Path,
    match: UsageMatch,
    change: BreakingChange,
    llm_client: LLMClient,
) -> FixResult:
    prompt = _build_prompt(match, change)
    diff = llm_client.complete(prompt)
    ok, stderr = _apply_check(repo_path, diff)
    if ok:
        return FixResult(match=match, status="fixed", diff=diff)
    return FixResult(match=match, status="needs_manual_review", reason=stderr)
```

- [ ] **Step 8: Run the test to verify it passes**

Run: `pytest tests/fixer/test_generator.py -v`
Expected: PASS (2 tests)

- [ ] **Step 9: Commit**

```bash
git add src/sma/fixer tests/fixer
git commit -m "feat: add LLM-driven fix generator with diff validation"
```

---

## Task 5: GitHub PR creator

**Files:**
- Create: `src/sma/pr/creator.py`
- Create: `tests/pr/__init__.py`
- Test: `tests/pr/test_creator.py`

**Interfaces:**
- Consumes: `sma.fixer.generator.FixResult` (Task 4), `sma.scanner.finder.UsageMatch` (Task 3).
- Produces: `sma.pr.creator.PRCreationError(RuntimeError)`; `sma.pr.creator.create_pr(repo_path: Path, repo_full_name: str, github_token: str, branch_name: str, fixes: list[FixResult], github_client: Github | None = None) -> str` (returns the PR URL).

- [ ] **Step 1: Write the failing test**

```bash
mkdir -p tests/pr
touch tests/pr/__init__.py
```

Create `tests/pr/test_creator.py`:

```python
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from sma.fixer.generator import FixResult
from sma.scanner.finder import UsageMatch


def _run(cmd: list[str], cwd: Path) -> None:
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture
def repo_with_remote(tmp_path: Path) -> Path:
    bare = tmp_path / "origin.git"
    _run(["git", "init", "--bare", str(bare)], tmp_path)

    work = tmp_path / "work"
    work.mkdir()
    _run(["git", "init"], work)
    _run(["git", "config", "user.email", "test@example.com"], work)
    _run(["git", "config", "user.name", "Test"], work)
    (work / "app.py").write_text("value = 1\n")
    _run(["git", "add", "app.py"], work)
    _run(["git", "commit", "-m", "init"], work)
    _run(["git", "branch", "-M", "main"], work)
    _run(["git", "remote", "add", "origin", str(bare)], work)
    _run(["git", "push", "-u", "origin", "main"], work)
    return work


class _StubPR:
    html_url = "https://github.com/example/repo/pull/1"


class _StubRepo:
    default_branch = "main"

    def create_pull(self, title, body, head, base):
        self.title = title
        self.body = body
        self.head = head
        self.base = base
        return _StubPR()


class _StubGithub:
    def __init__(self) -> None:
        self.repo = _StubRepo()

    def get_repo(self, full_name):
        self.requested_repo = full_name
        return self.repo


def _diff_for(work: Path) -> str:
    (work / "app.py").write_text("value = 2\n")
    diff = subprocess.run(
        ["git", "diff", "--", "app.py"],
        cwd=work,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    _run(["git", "checkout", "--", "app.py"], work)
    return diff


def test_create_pr_pushes_branch_and_opens_pr(repo_with_remote: Path):
    from sma.pr.creator import create_pr

    diff = _diff_for(repo_with_remote)
    match = UsageMatch(
        breaking_change_id="stripe-charge-to-paymentintent",
        file_path="app.py",
        line_start=1,
        line_end=1,
        snippet="value = 1",
    )
    fix = FixResult(match=match, status="fixed", diff=diff)
    stub_github = _StubGithub()

    url = create_pr(
        repo_path=repo_with_remote,
        repo_full_name="example/repo",
        github_token="fake-token",
        branch_name="sma/fix-stripe",
        fixes=[fix],
        github_client=stub_github,
    )

    assert url == "https://github.com/example/repo/pull/1"
    assert stub_github.requested_repo == "example/repo"
    assert stub_github.repo.head == "sma/fix-stripe"
    assert (repo_with_remote / "app.py").read_text() == "value = 2\n"


def test_create_pr_raises_when_no_fixes(repo_with_remote: Path):
    from sma.pr.creator import PRCreationError, create_pr

    match = UsageMatch(
        breaking_change_id="x", file_path="app.py", line_start=1, line_end=1, snippet=""
    )
    fix = FixResult(match=match, status="needs_manual_review", reason="bad diff")

    with pytest.raises(PRCreationError):
        create_pr(
            repo_path=repo_with_remote,
            repo_full_name="example/repo",
            github_token="fake-token",
            branch_name="sma/fix-stripe",
            fixes=[fix],
            github_client=_StubGithub(),
        )
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest tests/pr/test_creator.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sma.pr.creator'`

- [ ] **Step 3: Implement the PR creator**

Create `src/sma/pr/creator.py`:

```python
from __future__ import annotations

import subprocess
from pathlib import Path

from github import Github

from sma.fixer.generator import FixResult


class PRCreationError(RuntimeError):
    pass


def _run(cmd: list[str], cwd: Path) -> None:
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def _apply(repo_path: Path, diff: str) -> None:
    subprocess.run(
        ["git", "apply", "-"],
        input=diff,
        cwd=repo_path,
        check=True,
        capture_output=True,
        text=True,
    )


def _commit_message(fixed: list[FixResult]) -> str:
    ids = sorted({f.match.breaking_change_id for f in fixed})
    return "fix: migrate off deprecated Stripe APIs (" + ", ".join(ids) + ")"


def _pr_title(fixed: list[FixResult]) -> str:
    return f"Fix {len(fixed)} breaking API usage(s)"


def _pr_body(fixed: list[FixResult], all_fixes: list[FixResult]) -> str:
    lines = ["## Fixed", ""]
    for f in fixed:
        lines.append(
            f"- `{f.match.file_path}:{f.match.line_start}` — {f.match.breaking_change_id}"
        )
    manual = [f for f in all_fixes if f.status == "needs_manual_review"]
    if manual:
        lines += ["", "## Needs manual review", ""]
        for f in manual:
            lines.append(
                f"- `{f.match.file_path}:{f.match.line_start}` — "
                f"{f.match.breaking_change_id}: {f.reason}"
            )
    return "\n".join(lines)


def create_pr(
    repo_path: Path,
    repo_full_name: str,
    github_token: str,
    branch_name: str,
    fixes: list[FixResult],
    github_client: Github | None = None,
) -> str:
    fixed = [f for f in fixes if f.status == "fixed"]
    if not fixed:
        raise PRCreationError("No fixes to apply; nothing to open a PR for.")

    _run(["git", "checkout", "-b", branch_name], repo_path)
    for fix in fixed:
        assert fix.diff is not None
        _apply(repo_path, fix.diff)
    _run(["git", "add", "-A"], repo_path)
    _run(["git", "commit", "-m", _commit_message(fixed)], repo_path)
    _run(["git", "push", "-u", "origin", branch_name], repo_path)

    client = github_client or Github(github_token)
    repo = client.get_repo(repo_full_name)
    pr = repo.create_pull(
        title=_pr_title(fixed),
        body=_pr_body(fixed, fixes),
        head=branch_name,
        base=repo.default_branch,
    )
    return pr.html_url
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `pytest tests/pr/test_creator.py -v`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit**

```bash
git add src/sma/pr tests/pr
git commit -m "feat: add GitHub PR creator"
```

---

## Task 6: CLI

**Files:**
- Create: `src/sma/cli.py`
- Test: `tests/test_cli_integration.py`

**Interfaces:**
- Consumes: `sma.providers.stripe.adapter.StripeAdapter` (Task 2), `sma.scanner.finder.find_usages` (Task 3), `sma.fixer.generator.generate_fix` (Task 4), `sma.fixer.llm_client.AnthropicClient` (Task 4), `sma.pr.creator.create_pr` (Task 5).
- Produces: `sma.cli.main` — a click group with a `scan` command: `sma scan REPO_PATH --provider stripe [--open-pr] [--repo-full-name OWNER/REPO] [--branch-name NAME]`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_cli_integration.py`:

```python
from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from sma.cli import main

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "demo_repo"


def test_scan_dry_run_reports_all_demo_repo_matches():
    runner = CliRunner()
    result = runner.invoke(main, ["scan", str(FIXTURE_REPO), "--provider", "stripe"])

    assert result.exit_code == 0
    assert "Charges API is legacy" in result.output
    assert "PaymentMethods" in result.output
    assert "list_sources is deprecated" in result.output


def test_scan_reports_no_matches_on_clean_repo(tmp_path: Path):
    (tmp_path / "clean.py").write_text("x = 1\n")
    runner = CliRunner()
    result = runner.invoke(main, ["scan", str(tmp_path), "--provider", "stripe"])

    assert result.exit_code == 0
    assert "No affected usages found." in result.output


def test_scan_open_pr_without_repo_full_name_errors():
    runner = CliRunner()
    result = runner.invoke(
        main, ["scan", str(FIXTURE_REPO), "--provider", "stripe", "--open-pr"]
    )

    assert result.exit_code != 0
    assert "--repo-full-name is required" in result.output
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_cli_integration.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sma.cli'`

- [ ] **Step 3: Implement the CLI**

Create `src/sma/cli.py`:

```python
from __future__ import annotations

import os
from pathlib import Path

import click

from sma.fixer.generator import generate_fix
from sma.fixer.llm_client import AnthropicClient
from sma.pr.creator import create_pr
from sma.providers.stripe.adapter import StripeAdapter
from sma.scanner.finder import find_usages

PROVIDERS = {
    "stripe": StripeAdapter,
}


@click.group()
def main() -> None:
    """Self-Maintaining APIs CLI."""


@main.command()
@click.argument(
    "repo_path", type=click.Path(exists=True, file_okay=False, path_type=Path)
)
@click.option("--provider", required=True, type=click.Choice(sorted(PROVIDERS)))
@click.option(
    "--open-pr", is_flag=True, default=False, help="Open a real PR instead of a dry run."
)
@click.option("--repo-full-name", default=None, help="owner/repo, required with --open-pr.")
@click.option("--branch-name", default="sma/fix-breaking-changes")
def scan(
    repo_path: Path,
    provider: str,
    open_pr: bool,
    repo_full_name: str | None,
    branch_name: str,
) -> None:
    """Scan REPO_PATH for usages of PROVIDER's breaking changes."""
    adapter = PROVIDERS[provider]()
    changes = adapter.load_changes()
    matches = find_usages(repo_path, changes)

    if not matches:
        click.echo("No affected usages found.")
        return

    changes_by_id = {c.id: c for c in changes}

    if open_pr:
        if not repo_full_name:
            raise click.UsageError("--repo-full-name is required with --open-pr")
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise click.UsageError(
                "GITHUB_TOKEN environment variable is required with --open-pr"
            )
        llm_client = AnthropicClient()
        results = [
            generate_fix(repo_path, m, changes_by_id[m.breaking_change_id], llm_client)
            for m in matches
        ]
        url = create_pr(repo_path, repo_full_name, token, branch_name, results)
        click.echo(f"Opened PR: {url}")
        return

    for match in matches:
        change = changes_by_id[match.breaking_change_id]
        click.echo(f"{match.file_path}:{match.line_start} — {change.title}")
        click.echo(f"  {match.snippet}")
        click.echo(f"  → {change.migration_guidance}")
        click.echo("")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_cli_integration.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Run the full test suite**

Run: `pytest -v`
Expected: PASS (all tests across all tasks)

- [ ] **Step 6: Commit**

```bash
git add src/sma/cli.py tests/test_cli_integration.py
git commit -m "feat: add CLI with dry-run and open-pr modes"
```

---

## Task 7: Documentation

**Files:**
- Create: `docs/protocol-spec.md`
- Create: `README.md`

**Interfaces:**
- Consumes: `sma.protocol.schema.BreakingChange` (Task 1) — documented as the standalone protocol.

- [ ] **Step 1: Write the protocol spec**

Create `docs/protocol-spec.md`:

```markdown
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
```

- [ ] **Step 2: Write the README**

Create `README.md`:

```markdown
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
```

- [ ] **Step 3: Verify the demo works end-to-end**

Run: `sma scan tests/fixtures/demo_repo --provider stripe`
Expected: prints all three breaking change matches with their migration guidance, exit code 0.

- [ ] **Step 4: Commit**

```bash
git add docs/protocol-spec.md README.md
git commit -m "docs: add protocol spec and README"
```
