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


def _current_branch(work: Path) -> str:
    return subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=work,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _show_file(work: Path, ref: str, path: str) -> str:
    return subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        cwd=work,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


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

    # _diff_for restores app.py via `git checkout --`, so the working tree is
    # clean here — create_pr requires that (see the dirty-tree test below).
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

    # The repo is left on the branch we found it on, not the fix branch.
    assert _current_branch(repo_with_remote) == "main"
    # ...and the fix lives on the pushed branch, not in the user's checkout.
    assert (repo_with_remote / "app.py").read_text() == "value = 1\n"
    assert (
        _show_file(repo_with_remote, "sma/fix-stripe", "app.py") == "value = 2\n"
    )
    assert (
        _show_file(repo_with_remote, "origin/sma/fix-stripe", "app.py")
        == "value = 2\n"
    )


def test_create_pr_refuses_to_run_on_dirty_working_tree(repo_with_remote: Path):
    """An unrelated untracked file must never be swept into the PR."""
    from sma.pr.creator import PRCreationError, create_pr

    diff = _diff_for(repo_with_remote)
    (repo_with_remote / "scratch_notes.txt").write_text("private unrelated work\n")

    match = UsageMatch(
        breaking_change_id="stripe-charge-to-paymentintent",
        file_path="app.py",
        line_start=1,
        line_end=1,
        snippet="value = 1",
    )
    fix = FixResult(match=match, status="fixed", diff=diff)

    with pytest.raises(PRCreationError) as excinfo:
        create_pr(
            repo_path=repo_with_remote,
            repo_full_name="example/repo",
            github_token="fake-token",
            branch_name="sma/fix-stripe",
            fixes=[fix],
            github_client=_StubGithub(),
        )

    assert "clean" in str(excinfo.value).lower()

    branches = subprocess.run(
        ["git", "branch"],
        cwd=repo_with_remote,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "sma/fix-stripe" not in branches
    assert branches.split() == ["*", "main"]
    # The unrelated file is still untracked and uncommitted.
    assert (repo_with_remote / "scratch_notes.txt").exists()


def test_create_pr_stages_only_fixed_files(repo_with_remote: Path):
    """Files the fixes did not touch must not be committed, even if present."""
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

    create_pr(
        repo_path=repo_with_remote,
        repo_full_name="example/repo",
        github_token="fake-token",
        branch_name="sma/fix-stripe",
        fixes=[fix],
        github_client=_StubGithub(),
    )

    committed = subprocess.run(
        ["git", "show", "--name-only", "--pretty=format:", "sma/fix-stripe"],
        cwd=repo_with_remote,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert committed == ["app.py"]


def test_create_pr_restores_a_detached_head(repo_with_remote: Path):
    """Detached HEAD must be restored to the same commit, not to the fix tip."""
    from sma.pr.creator import create_pr

    diff = _diff_for(repo_with_remote)
    head_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_with_remote,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _run(["git", "checkout", "--detach", head_sha], repo_with_remote)

    match = UsageMatch(
        breaking_change_id="stripe-charge-to-paymentintent",
        file_path="app.py",
        line_start=1,
        line_end=1,
        snippet="value = 1",
    )
    fix = FixResult(match=match, status="fixed", diff=diff)

    create_pr(
        repo_path=repo_with_remote,
        repo_full_name="example/repo",
        github_token="fake-token",
        branch_name="sma/fix-stripe",
        fixes=[fix],
        github_client=_StubGithub(),
    )

    assert _current_branch(repo_with_remote) == ""  # still detached
    now = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_with_remote,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert now == head_sha
    assert (repo_with_remote / "app.py").read_text() == "value = 1\n"


class _FailingGithub:
    """get_repo succeeds, create_pull blows up the way the real API might."""

    class _Repo:
        default_branch = "main"

        def create_pull(self, title, body, head, base):
            raise RuntimeError("simulated GitHub API failure")

    def get_repo(self, full_name):
        return self._Repo()


def test_create_pr_wraps_github_failure_after_push(repo_with_remote: Path):
    from sma.pr.creator import PRCreationError, create_pr

    diff = _diff_for(repo_with_remote)
    match = UsageMatch(
        breaking_change_id="stripe-charge-to-paymentintent",
        file_path="app.py",
        line_start=1,
        line_end=1,
        snippet="value = 1",
    )
    fix = FixResult(match=match, status="fixed", diff=diff)

    with pytest.raises(PRCreationError) as excinfo:
        create_pr(
            repo_path=repo_with_remote,
            repo_full_name="example/repo",
            github_token="fake-token",
            branch_name="sma/fix-stripe",
            fixes=[fix],
            github_client=_FailingGithub(),
        )

    message = str(excinfo.value)
    assert "simulated GitHub API failure" in message
    assert "sma/fix-stripe" in message
    # The push already happened, so the branch really is on the remote...
    assert (
        _show_file(repo_with_remote, "origin/sma/fix-stripe", "app.py")
        == "value = 2\n"
    )
    # ...and the local repo is still back on its original branch.
    assert _current_branch(repo_with_remote) == "main"


def test_create_pr_wraps_git_failure_and_restores_branch(repo_with_remote: Path):
    """A failing git step surfaces as PRCreationError, not a raw traceback."""
    from sma.pr.creator import PRCreationError, create_pr

    diff = _diff_for(repo_with_remote)
    # No remote to push to -> `git push` fails.
    _run(["git", "remote", "remove", "origin"], repo_with_remote)

    match = UsageMatch(
        breaking_change_id="stripe-charge-to-paymentintent",
        file_path="app.py",
        line_start=1,
        line_end=1,
        snippet="value = 1",
    )
    fix = FixResult(match=match, status="fixed", diff=diff)

    with pytest.raises(PRCreationError) as excinfo:
        create_pr(
            repo_path=repo_with_remote,
            repo_full_name="example/repo",
            github_token="fake-token",
            branch_name="sma/fix-stripe",
            fixes=[fix],
            github_client=_StubGithub(),
        )

    assert "Git operation failed" in str(excinfo.value)
    assert _current_branch(repo_with_remote) == "main"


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
