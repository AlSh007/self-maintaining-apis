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
    try:
        diff = llm_client.complete(prompt)
    except Exception as exc:  # noqa: BLE001 - degrade instead of aborting the batch
        return FixResult(
            match=match,
            status="needs_manual_review",
            reason=f"LLM request failed: {exc}",
        )
    ok, stderr = _apply_check(repo_path, diff)
    if ok:
        return FixResult(match=match, status="fixed", diff=diff)
    return FixResult(match=match, status="needs_manual_review", reason=stderr)
