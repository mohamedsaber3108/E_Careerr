"""
SEC-21: which code is running. The public /health/ answer carries a short
git sha so the owner can check a deploy (DEPLOY_NOW sheets compare it).

Order: settings.GIT_SHA (env, set by a build that has no .git), then the
repo .git next to backend/ (detached HEAD, a branch ref, packed-refs, or a
worktree .git file). Never raises: any error gives "unknown".

The value is cached per process: a restart is needed to see a new deploy,
and "unknown" also stays until the next restart.
"""
from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
# Only a plain branch or tag ref: refs/... with safe path parts.
REF_RE = re.compile(r"^refs/[A-Za-z0-9._/-]+$")
SHORT = 12


def _git_dir(repo: Path) -> Path | None:
    dot = repo / ".git"
    if dot.is_dir():
        return dot
    if dot.is_file():  # git worktree: "gitdir: /path"
        text = dot.read_text(encoding="utf-8", errors="ignore").strip()
        if text.startswith("gitdir:"):
            target = Path(text.split(":", 1)[1].strip())
            return target if target.is_absolute() else (repo / target)
    return None


def _safe_ref(ref: str) -> bool:
    parts = ref.split("/")
    return bool(REF_RE.match(ref)) and ".." not in parts and "" not in parts and not ref.endswith(".lock")


def _ref_sha(git_dir: Path, ref: str) -> str | None:
    if not _safe_ref(ref):
        return None
    for base in (git_dir, _common_dir(git_dir)):
        loose = base / ref
        if loose.is_file():
            value = loose.read_text(encoding="utf-8", errors="ignore").strip()
            if SHA_RE.match(value):
                return value
        packed = base / "packed-refs"
        if packed.is_file():
            for line in packed.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.strip().split(" ")
                if len(parts) == 2 and parts[1] == ref and SHA_RE.match(parts[0]):
                    return parts[0]
    return None


def _common_dir(git_dir: Path) -> Path:
    common = git_dir / "commondir"
    if common.is_file():
        target = Path(common.read_text(encoding="utf-8", errors="ignore").strip())
        return target if target.is_absolute() else (git_dir / target)
    return git_dir


def read_git_sha(repo: Path) -> str | None:
    try:
        git_dir = _git_dir(repo)
        if git_dir is None:
            return None
        head = (git_dir / "HEAD").read_text(encoding="utf-8", errors="ignore").strip()
        if SHA_RE.match(head):
            return head
        if head.startswith("ref:"):
            return _ref_sha(git_dir, head.split(":", 1)[1].strip())
    except Exception:  # any odd file or permission problem: unknown, never a crash
        logger.warning("git_sha_read_failed", exc_info=True)
        return None
    return None


@lru_cache(maxsize=1)
def deployed_git_sha() -> str:
    env = str(getattr(settings, "GIT_SHA", "") or "").strip().lower()
    if SHA_RE.match(env):
        return env[:SHORT]
    if env:
        logger.warning("git_sha_env_ignored: GIT_SHA is not a hex sha; reading .git instead")
    sha = read_git_sha(Path(settings.BASE_DIR).parent)
    return sha[:SHORT] if sha else "unknown"
