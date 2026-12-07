"""The new connectors are registered everywhere a platform must be known."""
import pytest

from apps.scraper import orchestrator, source_proposal as sp, tasks
from apps.scraper.strategy_router import STRUCTURED_ATS
from apps.verification.stages.ats_fingerprint import ATSFingerprintStage

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("platform", ["comeet", "jobscore", "gem", "polymer"])
def test_platform_is_routed_dispatched_and_in_orchestrator(platform):
    assert platform in STRUCTURED_ATS
    assert callable(getattr(getattr(tasks, platform), f"fetch_{platform}_jobs"))
    assert callable(getattr(getattr(orchestrator, platform), f"fetch_{platform}_jobs"))


def test_fingerprint_patterns():
    stage = ATSFingerprintStage()
    assert stage.run("https://careers.jobscore.com/careers/acme").platform == "jobscore"
    assert stage.run("https://www.comeet.com/jobs/acme/12.345").platform == "comeet"


def test_wizard_detects_jobscore_and_builds_board_url():
    platform, slug, _conf = sp.match_board("https://careers.jobscore.com/careers/acme-corp/jobs/x")
    assert (platform, slug) == ("jobscore", "acme-corp")
    assert sp.SLUG_RULES["jobscore"][1].format(slug=slug) == "https://careers.jobscore.com/careers/acme-corp"


def test_dispatch_calls_the_connector(monkeypatch):
    monkeypatch.setattr(tasks.jobscore, "fetch_jobscore_jobs", lambda s: [{"title": s}])
    assert tasks._dispatch_structured_ats("jobscore", "acme") == [{"title": "acme"}]
