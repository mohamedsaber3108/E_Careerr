"""Small fixes from audit/FINAL_GAP_AUDIT.md: brand logo in the two file-based emails that lacked it, and the
Pillow pin matching the decision record."""
from pathlib import Path

from django.template.loader import render_to_string

ROOT = Path(__file__).resolve().parents[4]
LOGO = "https://jobs.usamif.com/brand/usam-jobs-email-logo.png?v=2"


def test_weekly_digest_email_has_the_brand_logo_and_no_old_purple():
    html = render_to_string("weekly_career_digest.html", {
        "user_name": "Sara", "matching_jobs": [], "progress": {}, "skill_tip": "x", "platform_url": "https://jobs.usamif.com"})
    assert LOGO in html
    assert "#667eea" not in html and "#764ba2" not in html


def test_dead_apply_link_email_has_the_brand_logo_and_no_old_indigo():
    html = render_to_string("employer_url_dead.html", {
        "job_title": "QA", "dead_url": "https://x.test/a", "job_edit_url": "https://jobs.usamif.com/app/employer/jobs/1/edit"})
    assert LOGO in html
    assert "#4f46e5" not in html


def test_requirements_pin_pillow_as_the_decision_record_says():
    pins = (ROOT / "backend" / "requirements.txt").read_text()
    record = (ROOT / "docs" / "decisions" / "0005-security-dependency-updates.md").read_text()
    assert "Pillow==11.3.0" in pins
    assert "11.3.0 (not 12.3.0)" in record
