"""Behaviour signals + `why` in recommendations [08-tracking 3]."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.career.models import CareerUserSkill
from apps.employers.models import JobApplication
from apps.jobs.models import Company, Job, Source
from apps.search.recommendation_engine import RecommendationEngine
from apps.search import reco_signals
from apps.skills.models import Skill
from apps.users.models import RecommendationFeedback, SavedJob

pytestmark = pytest.mark.django_db


def _user(email="beh@example.test"):
    user = get_user_model().objects.create_user(email=email, password=None, role="jobseeker")
    CareerUserSkill.objects.create(user=user, skill=Skill.objects.get_or_create(name="Python")[0], proficiency="advanced")
    return user


_n = [0]


def _job(arrangement="onsite", state="active", title="Python developer"):
    _n[0] += 1
    n = _n[0]
    company = Company.objects.create(name=f"Co{n}", slug=f"co-beh-{n}", industry="technology", is_active=True)
    source, _ = Source.objects.get_or_create(name="S beh", slug="s-beh", defaults={"url": "https://s.example.com"})
    return Job.objects.create(
        title=title, slug=f"beh-{n}", company=company, source=source, location="Cairo",
        location_type="onsite", work_arrangement=arrangement, industry="technology",
        experience_level="mid", description="Python and Django",
        source_url=f"https://acme.example.com/jobs/beh-{n}", posted_at=datetime.date.today(),
        status="active", quality_state=state,
    )


def _recs(user, n=20):
    return {r["job_id"]: r for r in RecommendationEngine(user)._get_fallback_recommendations(n)}


def _setup():
    user = _user()
    for _ in range(2):
        SavedJob.objects.create(user=user, job=_job("remote"))
    return user, _job("remote"), _job("onsite")


def test_saved_remote_jobs_boost_remote_when_flag_on(settings):
    user, remote, onsite = _setup()
    settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = False
    off = _recs(user)
    settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = True
    on = _recs(user)
    r, o = str(remote.uuid), str(onsite.uuid)
    assert on[r]["score"] > off[r]["score"]
    assert on[r]["score"] / off[r]["score"] > on[o]["score"] / off[o]["score"]


def test_flag_off_leaves_scores_unchanged(settings):
    user, remote, onsite = _setup()
    settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = False
    p = reco_signals.BehaviourProfile.load(user)
    assert p.weights == {}
    assert all(p.multiplier(j) == 1.0 for j in Job.objects.all())
    assert _recs(user) == _recs(user)


def test_boost_is_bounded(settings):
    user, *_ = _setup()
    settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = False
    off = _recs(user)
    settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = True
    on = _recs(user)
    assert on
    for jid, rec in on.items():
        assert off[jid]["score"] * 0.9 - 0.002 <= rec["score"] <= off[jid]["score"] * 1.1 + 0.002


def test_applied_and_not_visible_jobs_excluded(settings):
    settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = True
    user = _user()
    applied, hidden, ok = _job(), _job(state="expired"), _job()
    JobApplication.objects.create(user=user, job=applied)
    recs = _recs(user)
    assert str(applied.uuid) not in recs
    assert str(hidden.uuid) not in recs
    assert str(ok.uuid) in recs


def test_dismissed_jobs_lower_similar_ones(settings):
    settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = True
    user = _user()
    for _ in range(2):
        RecommendationFeedback.objects.create(user=user, job=_job("remote"), signal="not_interested")
    p = reco_signals.BehaviourProfile.load(user)
    assert p.multiplier(_job("remote")) < 1.0


def test_why_has_at_most_three_reasons_with_codes(settings):
    user, *_ = _setup()
    for flag in (False, True):
        settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = flag
        for rec in _recs(user).values():
            assert 1 <= len(rec["why"]) <= 3
            assert all(w["code"] and w["text"] for w in rec["why"])
            # Arabic text for every reason, and it is not the English copy.
            assert all(w.get("text_ar") and w["text_ar"] != w["text"] for w in rec["why"])
            assert "match_reasons" in rec and "explanation" in rec


def test_query_count_bounded(settings):
    user = _user()
    for _ in range(2):
        SavedJob.objects.create(user=user, job=_job("remote"))
    for _ in range(5):
        _job("remote")
    counts = {}
    for flag in (False, True):
        settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = flag
        with CaptureQueriesContext(connection) as ctx:
            _recs(user)
        counts[flag] = len(ctx)
    assert counts[True] - counts[False] <= 6


def test_model_path_drops_hidden_and_applied_and_adds_why(settings):
    settings.RECO_BEHAVIOUR_SIGNALS_ENABLED = True
    user = _user()
    ok, hidden, applied = _job(), _job(state="expired"), _job()
    JobApplication.objects.create(user=user, job=applied)
    items = [{"job_id": str(j.uuid), "score": 1.0, "match_factors": {}} for j in (ok, hidden, applied)]
    out = reco_signals.finalize_model_path(user, items, None)
    assert [i["job_id"] for i in out] == [str(ok.uuid)]
    assert 1 <= len(out[0]["why"]) <= 3
