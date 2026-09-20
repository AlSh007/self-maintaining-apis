from __future__ import annotations

import os
from pathlib import Path

import click

from sma.fixer.generator import generate_fix
from sma.fixer.llm_client import AnthropicClient
from sma.pr.creator import PRCreationError, create_pr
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
        try:
            url = create_pr(repo_path, repo_full_name, token, branch_name, results)
        except PRCreationError as exc:
            raise click.ClickException(str(exc)) from exc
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
