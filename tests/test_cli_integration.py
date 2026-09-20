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


def test_scan_open_pr_turns_pr_creation_error_into_clean_cli_error(monkeypatch):
    """A PRCreationError must surface as a CLI message, not a traceback."""
    import sma.cli as cli_module
    from sma.fixer.generator import FixResult
    from sma.pr.creator import PRCreationError

    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")
    monkeypatch.setattr(cli_module, "AnthropicClient", lambda: object())
    monkeypatch.setattr(
        cli_module,
        "generate_fix",
        lambda repo_path, match, change, client: FixResult(
            match=match, status="fixed", diff="fake-diff"
        ),
    )

    def _boom(*args, **kwargs):
        raise PRCreationError("Working tree is not clean; commit or stash")

    monkeypatch.setattr(cli_module, "create_pr", _boom)

    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "scan",
            str(FIXTURE_REPO),
            "--provider",
            "stripe",
            "--open-pr",
            "--repo-full-name",
            "example/repo",
        ],
    )

    assert result.exit_code != 0
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "Error: Working tree is not clean; commit or stash" in result.output


def test_scan_open_pr_without_repo_full_name_errors():
    runner = CliRunner()
    result = runner.invoke(
        main, ["scan", str(FIXTURE_REPO), "--provider", "stripe", "--open-pr"]
    )

    assert result.exit_code != 0
    assert "--repo-full-name is required" in result.output
