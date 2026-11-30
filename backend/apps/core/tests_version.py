"""SEC-21: /health/ carries the deployed short git sha."""
import pytest
from rest_framework.test import APIClient

from apps.core import version

SHA = "8e0f33bac9fcf253fb377d48e228ef0b69d7adee"


@pytest.fixture(autouse=True)
def fresh_cache():
    version.deployed_git_sha.cache_clear()
    yield
    version.deployed_git_sha.cache_clear()


def test_detached_head(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text(SHA + "\n")
    assert version.read_git_sha(tmp_path) == SHA


def test_branch_ref_loose_and_packed(tmp_path):
    g = tmp_path / ".git"
    (g / "refs" / "heads").mkdir(parents=True)
    (g / "HEAD").write_text("ref: refs/heads/development\n")
    (g / "refs" / "heads" / "development").write_text(SHA + "\n")
    assert version.read_git_sha(tmp_path) == SHA
    (g / "refs" / "heads" / "development").unlink()
    (g / "packed-refs").write_text("# pack-refs with: peeled\n" + SHA + " refs/heads/development\n")
    assert version.read_git_sha(tmp_path) == SHA


def test_worktree_gitdir_file(tmp_path):
    common = tmp_path / "main.git"
    wt = common / "worktrees" / "w1"
    wt.mkdir(parents=True)
    (wt / "HEAD").write_text("ref: refs/heads/feature\n")
    (wt / "commondir").write_text("../..\n")
    (common / "packed-refs").write_text(SHA + " refs/heads/feature\n")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").write_text(f"gitdir: {wt}\n")
    assert version.read_git_sha(repo) == SHA


def test_no_git_and_garbage(tmp_path):
    assert version.read_git_sha(tmp_path) is None
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("not a sha\n")
    assert version.read_git_sha(tmp_path) is None


def test_env_wins_and_is_shortened(settings):
    settings.GIT_SHA = SHA.upper()
    assert version.deployed_git_sha() == SHA[:12]


def test_bad_env_falls_back(settings, tmp_path, monkeypatch):
    settings.GIT_SHA = "not-a-sha; rm"
    monkeypatch.setattr(version, "read_git_sha", lambda repo: None)
    assert version.deployed_git_sha() == "unknown"


@pytest.mark.django_db
def test_health_reports_sha(settings):
    settings.GIT_SHA = SHA
    data = APIClient().get("/health/").json()["data"]
    assert data["status"] == "healthy"
    assert data["git_sha"] == SHA[:12]
