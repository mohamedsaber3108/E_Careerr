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


@pytest.mark.parametrize("ref", [
    "refs/../../secret", "/etc/hostname", "refs//x", "HEAD", "refs/heads/x.lock", "refs/heads/a b",
])
def test_unsafe_refs_are_refused(tmp_path, ref):
    g = tmp_path / ".git"
    g.mkdir()
    (tmp_path / "secret").write_text(SHA + "\n")
    (g / "HEAD").write_text(f"ref: {ref}\n")
    assert version.read_git_sha(tmp_path) is None


def test_loose_ref_through_commondir(tmp_path):
    common = tmp_path / "main.git"
    (common / "refs" / "heads").mkdir(parents=True)
    (common / "refs" / "heads" / "feature").write_text(SHA + "\n")
    wt = common / "worktrees" / "w1"
    wt.mkdir(parents=True)
    (wt / "HEAD").write_text("ref: refs/heads/feature\n")
    (wt / "commondir").write_text("../..\n")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").write_text(f"gitdir: {wt}\n")
    assert version.read_git_sha(repo) == SHA


def test_unreadable_head_gives_none(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text(SHA)
    real = type(tmp_path).read_text

    def boom(self, *a, **k):
        if self.name == "HEAD":
            raise ValueError("weird")
        return real(self, *a, **k)

    monkeypatch.setattr(type(tmp_path), "read_text", boom)
    assert version.read_git_sha(tmp_path) is None


def test_bad_env_is_logged(settings, monkeypatch):
    from unittest import mock
    settings.GIT_SHA = "nope"
    monkeypatch.setattr(version, "read_git_sha", lambda repo: SHA)
    with mock.patch.object(version.logger, "warning") as warn:
        assert version.deployed_git_sha() == SHA[:12]
    assert "git_sha_env_ignored" in warn.call_args[0][0]
