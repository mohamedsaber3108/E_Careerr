import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase, override_settings

from apps.jobs.models import Company, Job
from apps.verification.engine import VerificationEngine
from apps.verification.stages.posting_presence import (
    CLOSED,
    PRESENT,
    UNCERTAIN,
    PostingPresenceStage,
)

FETCH = "apps.verification.stages.posting_presence.safe_fetch"


def _resp(body="", status=200):
    return SimpleNamespace(
        status_code=status, content=body.encode("utf-8"), error="", final_url="", headers={}
    )


def _page(title="Senior Python Developer", extra=""):
    return f"<html><head><title>{title} - Acme</title></head><body><h1>{title}</h1>{extra}</body></html>"


class TestPostingPresenceStage(SimpleTestCase):
    def _run(self, resp, title="Senior Python Developer"):
        with patch(FETCH, return_value=resp) as m:
            result = PostingPresenceStage().run("https://acme.example/jobs/1", title)
        return result, m

    def test_open_page_matching_title_is_present(self):
        result, m = self._run(_resp(_page()))
        self.assertEqual(result.state, PRESENT)
        self.assertGreaterEqual(result.similarity, 0.8)
        self.assertEqual(m.call_args.kwargs["method"], "GET")

    def test_english_closed_marker(self):
        result, _ = self._run(_resp(_page(extra="<p>This job is closed.</p>")))
        self.assertEqual(result.state, CLOSED)

    def test_arabic_closed_marker(self):
        result, _ = self._run(_resp(_page(extra="<p>تم إغلاق الوظيفة</p>")))
        self.assertEqual(result.state, CLOSED)

    def test_404_and_410_are_closed(self):
        for code in (404, 410):
            result, _ = self._run(_resp("", code))
            self.assertEqual(result.state, CLOSED)
            self.assertEqual(result.http_status, code)

    def test_title_mismatch_is_uncertain(self):
        result, _ = self._run(_resp(_page(title="Warehouse Operative")))
        self.assertEqual(result.state, UNCERTAIN)
        self.assertEqual(result.reason, "title_mismatch")

    def test_server_error_is_uncertain(self):
        result, _ = self._run(_resp("", 503))
        self.assertEqual(result.state, UNCERTAIN)

    def test_fetch_exception_is_uncertain(self):
        with patch(FETCH, side_effect=RuntimeError("boom")):
            result = PostingPresenceStage().run("https://acme.example/x", "Dev")
        self.assertEqual(result.state, UNCERTAIN)

    def test_never_posts(self):
        calls = []
        for resp in (_resp(_page()), _resp(_page(extra="expired")), _resp("", 404)):
            _, m = self._run(resp)
            calls.extend(c.kwargs.get("method") for c in m.call_args_list)
        self.assertTrue(calls)
        self.assertEqual(set(calls), {"GET"})


def _ns(**kw):
    return SimpleNamespace(**kw)


class TestPresenceEngineWiring(TestCase):
    def setUp(self):
        company = Company.objects.create(name="Acme", slug="acme-presence", domain="acme.example")
        self.job = Job.objects.create(
            company=company, title="Senior Python Developer", slug="presence-job-1",
            location="Remote", location_type="remote", industry="technology",
            experience_level="mid", description="d", posted_at=datetime.date.today(),
            source_url="https://acme.example/jobs/1",
            direct_apply_url="https://acme.example/jobs/1",
        )
        e = VerificationEngine()
        e.ats_stage = MagicMock(run=MagicMock(return_value=_ns(
            platform="greenhouse", confidence=1.0, pattern_matched="")))
        e.redirect_stage = MagicMock(run=MagicMock(return_value=_ns(
            final_url="https://acme.example/jobs/1", chain=[], redirect_count=0)))
        e.domain_stage = MagicMock(run=MagicMock(return_value=_ns(
            domain_trust=1.0, domain_matches_company=True, ssl_valid=True)))
        e.legitimacy_stage = MagicMock(run=MagicMock(return_value=_ns(
            score=1.0, flags=[], url_accessible=True, http_status=200)))
        e.freshness_stage = MagicMock(run=MagicMock(return_value=_ns(
            is_accessible=True, is_closed=False)))
        e.dedup_stage = MagicMock(run=MagicMock(return_value=_ns(
            is_duplicate=False, duplicate_of_id=None, content_hash="h")))
        e.presence_stage = MagicMock()
        self.engine = e

    @override_settings(VERIFICATION_POSTING_PRESENCE_ENABLED=False)
    def test_disabled_skips_stage(self):
        result = self.engine.verify_job(self.job)
        self.engine.presence_stage.run.assert_not_called()
        self.assertEqual(result.status, "verified")

    @override_settings(VERIFICATION_POSTING_PRESENCE_ENABLED=True)
    def test_enabled_closed_rejects(self):
        self.engine.presence_stage.run.return_value = _ns(state=CLOSED, reason="page_gone")
        result = self.engine.verify_job(self.job)
        self.engine.presence_stage.run.assert_called_once()
        self.assertEqual(result.status, "rejected")
        self.assertIn("posting_presence:closed", result.notes)

    @override_settings(VERIFICATION_POSTING_PRESENCE_ENABLED=True)
    def test_enabled_uncertain_does_not_reject(self):
        self.engine.presence_stage.run.return_value = _ns(state=UNCERTAIN, reason="title_mismatch")
        result = self.engine.verify_job(self.job)
        self.assertEqual(result.status, "verified")
