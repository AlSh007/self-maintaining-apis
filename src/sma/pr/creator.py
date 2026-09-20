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


def _is_working_tree_dirty(repo_path: Path) -> bool:
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_path,
        check=True,
        capture_output=True,
        text=True,
    )
    return bool(result.stdout.strip())


def _current_branch(repo_path: Path) -> str:
    """The ref to return to afterwards: a branch name, or a SHA if detached."""
    result = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=repo_path,
        check=True,
        capture_output=True,
        text=True,
    )
    name = result.stdout.strip()
    if name != "HEAD":
        return name
    detached = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_path,
        check=True,
        capture_output=True,
        text=True,
    )
    return detached.stdout.strip()


def _restore_branch(repo_path: Path, branch: str) -> None:
    """Best-effort return to `branch`; never mask the error that got us here."""
    try:
        _run(["git", "checkout", branch], repo_path)
    except subprocess.CalledProcessError:
        pass


def _touched_paths(fixed: list[FixResult]) -> list[str]:
    seen: dict[str, None] = {}
    for fix in fixed:
        seen.setdefault(fix.match.file_path, None)
    return list(seen)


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

    try:
        dirty = _is_working_tree_dirty(repo_path)
    except subprocess.CalledProcessError as exc:
        raise PRCreationError(f"Git operation failed: {exc.stderr}") from exc
    if dirty:
        raise PRCreationError(
            "Working tree is not clean; commit or stash your changes before "
            "running --open-pr"
        )

    try:
        original_branch = _current_branch(repo_path)
    except subprocess.CalledProcessError as exc:
        raise PRCreationError(f"Git operation failed: {exc.stderr}") from exc

    try:
        _run(["git", "checkout", "-b", branch_name], repo_path)
        for fix in fixed:
            assert fix.diff is not None
            _apply(repo_path, fix.diff)
        _run(["git", "add", "--", *_touched_paths(fixed)], repo_path)
        _run(["git", "commit", "-m", _commit_message(fixed)], repo_path)
        _run(["git", "push", "-u", "origin", branch_name], repo_path)
    except subprocess.CalledProcessError as exc:
        _restore_branch(repo_path, original_branch)
        raise PRCreationError(f"Git operation failed: {exc.stderr}") from exc

    # The branch is pushed; leave the user's repo on the branch we found it on
    # before talking to GitHub.
    try:
        _run(["git", "checkout", original_branch], repo_path)
    except subprocess.CalledProcessError as exc:
        raise PRCreationError(f"Git operation failed: {exc.stderr}") from exc

    try:
        client = github_client or Github(github_token)
        repo = client.get_repo(repo_full_name)
        pr = repo.create_pull(
            title=_pr_title(fixed),
            body=_pr_body(fixed, fixes),
            head=branch_name,
            base=repo.default_branch,
        )
        return pr.html_url
    except Exception as exc:  # noqa: BLE001 - surface as a clean CLI error
        raise PRCreationError(
            f"Branch '{branch_name}' was pushed, but opening the GitHub pull "
            f"request failed: {exc}"
        ) from exc
