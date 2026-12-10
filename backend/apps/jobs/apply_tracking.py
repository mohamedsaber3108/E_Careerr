"""Spec 06 task 6: every Apply click of a signed-in user is stored, and two hours later the app asks
"Did you finish applying?" once. The answer creates (or not) the user's application record.

The platform never submits for the user, so this question is the only way to learn the outcome.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.jobs.models import ApplyClick, Job

logger = logging.getLogger(__name__)

FOLLOWUP_SECONDS = 2 * 60 * 60
CHANNELS = {c[0] for c in ApplyClick.CHANNEL_CHOICES}


def record_click(user, job: Job, channel: str = "external") -> ApplyClick | None:
    """Store one click and queue the follow-up. A repeat click on the same job inside two hours reuses the row."""
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    channel = channel if channel in CHANNELS else "external"
    since = timezone.now() - timedelta(seconds=FOLLOWUP_SECONDS)
    recent = ApplyClick.objects.filter(user=user, job=job, clicked_at__gte=since).first()
    if recent is not None:
        return recent
    click = ApplyClick.objects.create(user=user, job=job, channel=channel)
    try:
        from apps.jobs.tasks import send_apply_followup

        send_apply_followup.apply_async(args=[click.pk], countdown=FOLLOWUP_SECONDS)
    except Exception as exc:  # the broker being down must not break Apply
        logger.warning("apply follow-up not queued for click %s: %s", click.pk, type(exc).__name__)
    return click


def _already_applied(click: ApplyClick) -> bool:
    from apps.employers.models import JobApplication

    return JobApplication.objects.filter(user=click.user, job=click.job).exists()


def send_followup(click_id: int) -> bool:
    """Create the in-app question once. Returns True when a notification was created."""
    click = ApplyClick.objects.select_related("job", "user").filter(pk=click_id).first()
    if click is None or click.followup_sent_at or click.outcome or _already_applied(click):
        return False
    from apps.notifications.service import create_and_deliver_notification

    base = str(getattr(settings, "FRONTEND_URL", "")).rstrip("/")
    notification = create_and_deliver_notification(
        user=click.user,
        notification_type="application_update",
        title="Did you finish applying? / هل أكملت التقديم؟",
        message=(
            f"You opened the application for {click.job.title}. Tell us if you sent it, so we can track it for you.\n"
            f"فتحت صفحة التقديم لوظيفة {click.job.title}. أخبرنا إن كنت قد أرسلته لنتابعه معك."
        ),
        related_id=str(click.pk),
        related_type="apply_click",
        related_url=f"{base}/app/jobs/{click.job.slug}?followup={click.pk}",
        priority="low",
    )
    if notification is None:
        return False
    ApplyClick.objects.filter(pk=click.pk).update(followup_sent_at=timezone.now())
    return True


def answer_followup(user, click_id: int, finished: bool) -> dict | None:
    """Save the user's answer. 'Yes' records the application (once) through the existing quick-apply service."""
    click = ApplyClick.objects.select_related("job").filter(pk=click_id, user=user).first()
    if click is None:
        return None
    click.outcome = "finished" if finished else "not_finished"
    click.save(update_fields=["outcome"])
    result = {"outcome": click.outcome, "application_recorded": False}
    if finished:
        from apps.employers.quick_apply_service import quick_apply_service

        rec = quick_apply_service.record_application(user, click.job, method=f"apply_click_{click.channel}")
        result["application_recorded"] = bool(rec["created"])
        if rec.get("platform_posted"):  # no applicant row for platform jobs; the candidate's own card moves
            from apps.jobs.tracker import mark_applied

            mark_applied(user, click.job)
    return result


CONFIRM_WINDOW = timedelta(hours=48)
CONFIRMED_BY = "extension"


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    try:
        return (urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return ""


# Last path segments that name a step of the apply flow, not the job. Dropped before two paths are compared.
_STEP_SEGMENTS = {"apply", "application", "thanks", "thank-you", "thankyou", "confirmation", "success",
                  "submitted", "applicationsubmitted"}


def _job_segments(path: str) -> list[str]:
    """Lower-case path segments with query/fragment gone and trailing apply-flow step names removed."""
    raw = (path or "").split("?")[0].split("#")[0]
    segs = [s for s in raw.lower().split("/") if s]
    while segs and segs[-1] in _STEP_SEGMENTS:
        segs.pop()
    return segs


def _same_posting(job_url: str, host: str, page_path: str) -> bool:
    """True when the job's employer URL is on `host` and its path and the page path lead the same way.

    One path must be a prefix of the other and they must share at least two segments (organisation and job),
    so a different job on the same ATS board never matches.
    """
    from urllib.parse import urlsplit

    if _host(job_url) != host:
        return False
    try:
        job_segs = _job_segments(urlsplit(job_url).path)
    except ValueError:
        return False
    page_segs = _job_segments(page_path)
    n = min(len(job_segs), len(page_segs))
    return n >= 2 and job_segs[:n] == page_segs[:n]


AMBIGUOUS = {"ambiguous": True}


def confirm_click(user, host: str, path: str = "", click_id: int | None = None) -> dict | None:
    """The extension saw the ATS confirmation page at `host` + `path`: mark the user's matching Apply click as confirmed.

    Only the page host and path are used, never form contents. The click must belong to the user, be recent (48 h)
    and point at the same host and the same leading path segments as the job's verified employer URL. Safe to repeat.
    Returns None when no click matches, AMBIGUOUS when clicks on more than one job match (nothing is confirmed and
    they stay in the pending "Did you apply?" list); otherwise
    {"click_id", "job_slug", "confirmed", "already", "application_recorded"}.
    """
    from apps.employers.models import JobApplication
    from apps.employers.quick_apply_service import is_platform_posted, quick_apply_service

    host = (host or "").lower().strip()
    if not host or not (path or "").strip():
        return None
    qs = ApplyClick.objects.select_related("job").filter(
        user=user, clicked_at__gte=timezone.now() - CONFIRM_WINDOW)
    if click_id is not None:
        qs = qs.filter(pk=click_id)
    matches = [c for c in qs.order_by("-clicked_at")[:20] if _same_posting(c.job.direct_apply_url, host, path)]
    if not matches:
        return None
    if len({c.job_id for c in matches}) > 1:
        return AMBIGUOUS
    click = matches[0]
    if is_platform_posted(click.job):
        from apps.jobs.tracker import mark_applied

        already = click.outcome == "finished"
        mark_applied(user, click.job)
        ApplyClick.objects.filter(pk=click.pk).update(outcome="finished")
        return {"click_id": click.pk, "job_slug": click.job.slug, "confirmed": True, "already": already,
                "application_recorded": False}
    app = JobApplication.objects.filter(user=user, job=click.job).first()
    already = bool(app and (app.custom_form_responses or {}).get("confirmed_by") == CONFIRMED_BY)
    created = False
    if not already:
        rec = quick_apply_service.record_application(user, click.job, method=f"apply_click_{click.channel}")
        created = bool(rec["created"])
        app = JobApplication.objects.get(pk=rec["application_id"])
        responses = dict(app.custom_form_responses or {})
        responses.update({"confirmed_by": CONFIRMED_BY, "source": CONFIRMED_BY, "confirmed_at": timezone.now().isoformat()})
        app.custom_form_responses = responses
        app.save(update_fields=["custom_form_responses"])
        ApplyClick.objects.filter(pk=click.pk).update(outcome="finished")
    return {"click_id": click.pk, "job_slug": click.job.slug, "confirmed": True, "already": already,
            "application_recorded": created}


PENDING_DAYS = 30


def pending_clicks(user, limit: int = 20) -> list[ApplyClick]:
    """Apply clicks the user has not answered and that have no application yet ("Did you apply?").

    One row per job (the newest click). Clicks the user answered, and jobs that already have an application
    (including one the extension confirmed), are left out.
    """
    since = timezone.now() - timedelta(days=PENDING_DAYS)
    rows = (ApplyClick.objects.select_related("job", "job__company")
            .filter(user=user, outcome="", clicked_at__gte=since)
            .exclude(job__applications__user=user)
            .order_by("-clicked_at"))
    seen, out = set(), []
    for click in rows:
        if click.job_id in seen:
            continue
        seen.add(click.job_id)
        out.append(click)
        if len(out) >= limit:
            break
    return out
