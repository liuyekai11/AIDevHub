"""Tests for the P1.4-B2 Git Analyzer and its service snapshot integration.

Real repositories are created with the local Git executable under
``tmp_path``; nothing about subprocess is mocked for the functional cases.
Tests that need a missing Git binary or a hung command inject a fake
executable / a raising ``subprocess.run``, because those conditions cannot be
produced with a working Git on PATH.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.projects.git_analyzer import (
    ALLOWED_SUBCOMMANDS,
    GitAnalyzer,
)


GIT = shutil.which("git")
requires_git = pytest.mark.skipif(GIT is None, reason="git is not installed")

_ENV_EXTRA = {
    "GIT_AUTHOR_NAME": "Test Author",
    "GIT_AUTHOR_EMAIL": "author@example.com",
    "GIT_COMMITTER_NAME": "Test Committer",
    "GIT_COMMITTER_EMAIL": "committer@example.com",
}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    import os

    env = dict(os.environ)
    env.update(_ENV_EXTRA)
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        [GIT, *args], cwd=str(repo), capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=env, timeout=30, shell=False,
        stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr
    return result


@pytest.fixture()
def repo(tmp_path):
    """Initialised repository with one committed file on ``main``."""
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-q", "-b", "main")
    (path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    _git(path, "add", "app.py")
    _git(path, "commit", "-q", "-m", "initial commit")
    return path


# ----------------------------------------------------------------------
# Repository identification
# ----------------------------------------------------------------------
@requires_git
def test_detects_repository(repo):
    info = GitAnalyzer().analyze(str(repo))

    assert info.is_repo is True
    assert info.git_available is True
    assert Path(info.repository_root) == repo.resolve()
    assert info.errors == []


@requires_git
def test_non_repository_directory(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    # A marker directly inside "plain" makes it look like a repository; use
    # a sibling directory that is genuinely bare of any .git.
    marker = plain / "plain"
    marker.mkdir()

    info = GitAnalyzer().analyze(str(marker))

    assert info.is_repo is False
    assert info.errors
    assert info.branch is None and info.commit_hash is None


@requires_git
def test_subdirectory_reports_repository_root(repo):
    nested = repo / "src" / "pkg"
    nested.mkdir(parents=True)

    info = GitAnalyzer().analyze(str(nested))

    assert info.is_repo is True
    assert Path(info.repository_root) == repo.resolve()


@requires_git
def test_missing_directory_is_not_fatal(tmp_path):
    info = GitAnalyzer().analyze(str(tmp_path / "absent"))
    assert info.is_repo is False
    assert info.git_available is False


@requires_git
def test_bare_repository(tmp_path):
    bare = tmp_path / "bare.git"
    subprocess.run([GIT, "init", "-q", "--bare", str(bare)], check=True,
                   capture_output=True)

    info = GitAnalyzer().analyze(str(bare))

    assert info.is_repo is False
    assert info.errors


@requires_git
def test_empty_repository_without_commits(tmp_path):
    path = tmp_path / "empty"
    path.mkdir()
    _git(path, "init", "-q", "-b", "main")

    info = GitAnalyzer().analyze(str(path))

    assert info.is_repo is True
    assert info.commit_hash is None
    assert info.recent_commits == []
    assert any("no commits" in error for error in info.errors)


# ----------------------------------------------------------------------
# Branch, HEAD, detached
# ----------------------------------------------------------------------
@requires_git
def test_branch_and_head_commit(repo):
    head = _git(repo, "rev-parse", "HEAD").stdout.strip()

    info = GitAnalyzer().analyze(str(repo))

    assert info.branch == "main"
    assert info.commit_hash == head
    assert info.is_detached is False


@requires_git
def test_detached_head(repo):
    head = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "checkout", "-q", "--detach", "HEAD")

    info = GitAnalyzer().analyze(str(repo))

    assert info.is_detached is True
    assert info.branch is None
    assert info.commit_hash == head
    assert info.upstream is None


# ----------------------------------------------------------------------
# Worktree status
# ----------------------------------------------------------------------
@requires_git
def test_clean_worktree(repo):
    info = GitAnalyzer().analyze(str(repo))
    assert info.is_dirty is False
    assert (info.modified_count, info.added_count, info.deleted_count,
            info.untracked_count) == (0, 0, 0, 0)


@requires_git
def test_modified_count(repo):
    (repo / "app.py").write_text("print('changed')\n", encoding="utf-8")

    info = GitAnalyzer().analyze(str(repo))

    assert info.modified_count == 1
    assert info.is_dirty is True


@requires_git
def test_added_count(repo):
    (repo / "new.py").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "new.py")

    info = GitAnalyzer().analyze(str(repo))

    assert info.added_count == 1
    assert info.is_dirty is True


@requires_git
def test_deleted_count(repo):
    (repo / "app.py").unlink()

    info = GitAnalyzer().analyze(str(repo))

    assert info.deleted_count == 1
    assert info.is_dirty is True


@requires_git
def test_untracked_count(repo):
    (repo / "scratch.txt").write_text("todo\n", encoding="utf-8")

    info = GitAnalyzer().analyze(str(repo))

    assert info.untracked_count == 1
    assert info.is_dirty is True


@requires_git
def test_chinese_and_spaced_file_names(repo):
    (repo / "中文 文件.txt").write_text("内容\n", encoding="utf-8")
    (repo / "with space.py").write_text("x\n", encoding="utf-8")

    info = GitAnalyzer().analyze(str(repo))

    assert info.untracked_count == 2
    assert info.is_dirty is True


@requires_git
def test_analysis_does_not_modify_repository(repo):
    (repo / "scratch.txt").write_text("todo\n", encoding="utf-8")
    before_status = _git(repo, "status", "--porcelain").stdout
    before_head = _git(repo, "rev-parse", "HEAD").stdout

    GitAnalyzer().analyze(str(repo))

    assert _git(repo, "status", "--porcelain").stdout == before_status
    assert _git(repo, "rev-parse", "HEAD").stdout == before_head


# ----------------------------------------------------------------------
# Remotes and upstream
# ----------------------------------------------------------------------
@requires_git
def test_no_origin(repo):
    info = GitAnalyzer().analyze(str(repo))
    assert info.remote_url is None


@requires_git
def test_https_remote(repo):
    _git(repo, "remote", "add", "origin",
         "https://github.com/owner/repo.git")

    info = GitAnalyzer().analyze(str(repo))

    assert info.remote_url == "https://github.com/owner/repo.git"


@requires_git
def test_ssh_remote(repo):
    _git(repo, "remote", "add", "origin", "git@github.com:owner/repo.git")

    info = GitAnalyzer().analyze(str(repo))

    assert info.remote_url == "git@github.com:owner/repo.git"


@requires_git
def test_scp_style_remote_kept(repo):
    _git(repo, "remote", "add", "origin", "gitlab.com:owner/repo.git")

    info = GitAnalyzer().analyze(str(repo))

    assert info.remote_url == "gitlab.com:owner/repo.git"


@requires_git
@pytest.mark.parametrize("raw, expected", [
    ("https://user:secret@github.com/owner/repo.git",
     "https://github.com/owner/repo.git"),
    ("https://ghp_token123@github.com/owner/repo.git",
     "https://github.com/owner/repo.git"),
    ("ssh://git@example.com/owner/repo.git",
     "ssh://***@example.com/owner/repo.git"),
])
def test_remote_credentials_are_sanitised(repo, raw, expected):
    _git(repo, "remote", "add", "origin", raw)

    info = GitAnalyzer().analyze(str(repo))

    assert info.remote_url == expected
    assert "secret" not in (info.remote_url or "")
    assert "ghp_token123" not in (info.remote_url or "")
    assert "secret" not in json.dumps(info.to_status_summary())


@requires_git
def test_no_upstream_leaves_ahead_behind_unknown(repo):
    info = GitAnalyzer().analyze(str(repo))

    assert info.upstream is None
    assert info.ahead is None
    assert info.behind is None
    assert info.to_status_summary()["ahead"] is None


@requires_git
def test_ahead_behind_with_local_upstream(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run([GIT, "init", "-q", "--bare", str(remote)], check=True,
                   capture_output=True)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    (work / "a.py").write_text("a\n", encoding="utf-8")
    _git(work, "add", "a.py")
    _git(work, "commit", "-q", "-m", "first")
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "push", "-q", "-u", "origin", "main")
    (work / "a.py").write_text("changed\n", encoding="utf-8")
    _git(work, "commit", "-q", "-am", "second")

    info = GitAnalyzer().analyze(str(work))

    assert info.upstream == "origin/main"
    assert info.ahead == 1
    assert info.behind == 0


# ----------------------------------------------------------------------
# Recent commits
# ----------------------------------------------------------------------
@requires_git
def test_recent_commits_limited_to_ten(repo):
    for index in range(12):
        (repo / "app.py").write_text(f"line {index}\n", encoding="utf-8")
        _git(repo, "commit", "-q", "-am", f"change {index}")

    info = GitAnalyzer().analyze(str(repo))

    assert len(info.recent_commits) == 10
    assert info.recent_commits[0].subject == "change 11"
    assert info.recent_commits[0].author == "Test Author"
    assert info.recent_commits[0].date
    assert len(info.recent_commits[0].commit_hash) == 40


@requires_git
def test_chinese_commit_subject(repo):
    (repo / "app.py").write_text("中文\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "修复：中文提交信息与空格 测试")

    info = GitAnalyzer().analyze(str(repo))

    assert info.recent_commits[0].subject == "修复：中文提交信息与空格 测试"


# ----------------------------------------------------------------------
# Failure modes
# ----------------------------------------------------------------------
def test_git_not_installed(tmp_path):
    path = tmp_path / "proj"
    path.mkdir()

    info = GitAnalyzer(git_executable=str(tmp_path / "no-git-here")).analyze(
        str(path))

    assert info.is_repo is False
    assert info.git_available is False
    assert any("not found" in error for error in info.errors)


def test_git_timeout_is_reported(tmp_path, monkeypatch):
    path = tmp_path / "proj"
    path.mkdir()

    def slow_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="git", timeout=kwargs.get("timeout", 1))

    monkeypatch.setattr("app.projects.git_analyzer.subprocess.run", slow_run)

    info = GitAnalyzer(timeout=0.01).analyze(str(path))

    assert info.is_repo is False
    assert any("timed out" in error for error in info.errors)


@requires_git
def test_corrupt_repository_is_reported(repo):
    head = repo / ".git" / "HEAD"
    head.write_text("this is not a git ref\n", encoding="utf-8")

    info = GitAnalyzer().analyze(str(repo))

    assert info.is_repo is False
    assert info.errors


def test_only_read_only_subcommands_are_allowed(tmp_path):
    analyzer = GitAnalyzer()
    for forbidden in ("add", "commit", "push", "pull", "fetch", "checkout",
                      "switch", "reset", "clean", "merge", "rebase", "stash",
                      "gc", "prune", "config", "clone"):
        assert forbidden not in ALLOWED_SUBCOMMANDS
        with pytest.raises(ValueError):
            analyzer._run([forbidden], tmp_path)


def test_output_and_config_injection_are_rejected(tmp_path):
    analyzer = GitAnalyzer()
    with pytest.raises(ValueError):
        analyzer._run(["log", "--output=file.txt"], tmp_path)
    with pytest.raises(ValueError):
        analyzer._run(["status", "-c", "core.pager=cat"], tmp_path)


@requires_git
def test_status_summary_is_json_serialisable(repo):
    (repo / "scratch.txt").write_text("x\n", encoding="utf-8")

    info = GitAnalyzer().analyze(str(repo))
    summary = info.to_status_summary()

    encoded = json.dumps(summary, ensure_ascii=False)
    decoded = json.loads(encoded)
    assert decoded["is_dirty"] is True
    assert decoded["untracked"] == 1
    assert "recent_commits" not in decoded
    assert "remote_url" not in decoded


# ----------------------------------------------------------------------
# Service integration
# ----------------------------------------------------------------------
@pytest.fixture()
def registered_repo(project_service, repo):
    return project_service.register_project(str(repo))


@requires_git
def test_service_creates_git_snapshot(registered_repo, context_service):
    info, snapshot = context_service.refresh_git(registered_repo.id)

    assert info.is_repo is True
    assert snapshot is not None
    assert snapshot.branch == info.branch
    assert snapshot.commit_hash == info.commit_hash
    summary = json.loads(snapshot.status_summary)
    assert summary["is_dirty"] is False
    assert summary["ahead"] is None

    listed = context_service.list_git_snapshots(registered_repo.id)
    assert [item.id for item in listed] == [snapshot.id]


@requires_git
def test_service_snapshot_sanitises_remote(registered_repo, context_service,
                                           repo):
    _git(repo, "remote", "add", "origin",
         "https://user:topsecret@github.com/owner/repo.git")

    _, snapshot = context_service.refresh_git(registered_repo.id)

    assert snapshot.remote_url == "https://github.com/owner/repo.git"
    assert "topsecret" not in snapshot.status_summary


@requires_git
def test_service_non_repo_project_creates_no_snapshot(project_service,
                                                      context_service,
                                                      project_dir):
    project = project_service.register_project(str(project_dir))

    info, snapshot = context_service.refresh_git(project.id)

    assert info.is_repo is False
    assert snapshot is None
    assert context_service.list_git_snapshots(project.id) == []


@requires_git
def test_service_keeps_ten_snapshots(registered_repo, context_service):
    for _ in range(12):
        context_service.refresh_git(registered_repo.id)

    snapshots = context_service.list_git_snapshots(registered_repo.id)
    assert len(snapshots) == 10


@requires_git
def test_service_refresh_missing_project(context_service):
    from app.core.exceptions import ProjectNotFoundError

    with pytest.raises(ProjectNotFoundError):
        context_service.refresh_git(9999)
