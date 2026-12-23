# Legacy analytics models (JobView, JobClick, SearchLog) have been removed.
# Event tracking uses apps.events.models.EventLog.
# Spec 08 task 4: saved segments and saved reports (migration 0003).
from django.conf import settings
from django.db import models


class Segment(models.Model):
    """A saved audience definition. See apps/analytics/segments.py for the format."""

    name = models.CharField(max_length=120, unique=True)
    description = models.CharField(max_length=300, blank=True)
    definition = models.JSONField(default=dict)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name="+")
    REFRESH = [("none", "Not scheduled"), ("daily", "Daily"), ("weekly", "Weekly")]
    refresh_schedule = models.CharField(max_length=8, choices=REFRESH, default="none", blank=True)
    last_refreshed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "analytics_segment"
        ordering = ["name"]

    def __str__(self):
        return self.name


class SegmentSnapshot(models.Model):
    """Membership history (spec 10.4): the exact audience size each time a segment was refreshed."""

    segment = models.ForeignKey(Segment, on_delete=models.CASCADE, related_name="snapshots")
    count = models.PositiveIntegerField()
    taken_at = models.DateTimeField(auto_now_add=True)
    trigger = models.CharField(max_length=10, default="manual")  # manual | scheduled
    taken_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+")

    class Meta:
        db_table = "analytics_segmentsnapshot"
        ordering = ["-taken_at"]


class WinbackDraft(models.Model):
    """A win-back message for one lapsed group (spec 08 task 5). The AI writes it; it stays a draft until
    staff approve it in the approvals queue. `approval_id` points at core.ApprovalRequest."""

    KINDS = [("inactive_candidates", "Inactive candidates"), ("abandoned_cv", "Abandoned CVs"),
             ("lapsed_payers", "Lapsed payers"), ("failed_renewals", "Failed renewals")]
    STATUSES = [("draft", "Draft"), ("pending", "Waiting for approval"), ("approved", "Approved"),
                ("done", "All sent")]

    kind = models.CharField(max_length=24, choices=KINDS)
    subject_en = models.CharField(max_length=200)
    body_en = models.TextField()
    subject_ar = models.CharField(max_length=200)
    body_ar = models.TextField()
    status = models.CharField(max_length=10, choices=STATUSES, default="draft")
    approval_id = models.IntegerField(null=True, blank=True)
    ai_model = models.CharField(max_length=120, blank=True)
    holdout_share = models.FloatField(default=0.0)  # snapshot of the setting at approval time
    audience_size = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "analytics_winbackdraft"
        ordering = ["-created_at"]


class WinbackTarget(models.Model):
    """One user chosen for a draft: either to be messaged (`send`) or kept out as the comparison (`holdout`)."""

    GROUPS = [("send", "Send"), ("holdout", "Holdout")]
    STATUSES = [("selected", "Selected"), ("claimed", "Claimed"), ("sent", "Sent"), ("failed", "Failed"),
                ("skipped", "Skipped")]

    draft = models.ForeignKey(WinbackDraft, on_delete=models.CASCADE, related_name="targets")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    group = models.CharField(max_length=8, choices=GROUPS)
    status = models.CharField(max_length=10, choices=STATUSES, default="selected")
    reason = models.CharField(max_length=40, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "analytics_winbacktarget"
        constraints = [models.UniqueConstraint(fields=["draft", "user"], name="winback_one_row_per_user")]
        indexes = [models.Index(fields=["user", "status", "sent_at"], name="winback_cap_lookup")]


class SavedReport(models.Model):
    """A report definition: which dashboards, which window, and optional scheduled email to staff."""

    SCHEDULES = [("none", "None"), ("weekly", "Weekly"), ("monthly", "Monthly")]

    name = models.CharField(max_length=120, unique=True)
    dashboards = models.JSONField(default=list)  # subset of dictionary.DASHBOARDS
    days = models.PositiveSmallIntegerField(default=30)
    segment = models.ForeignKey(Segment, null=True, blank=True, on_delete=models.SET_NULL, related_name="reports")
    schedule = models.CharField(max_length=10, choices=SCHEDULES, default="none")
    recipients = models.JSONField(default=list)  # staff user ids; re-checked for reports.view at send time
    enabled = models.BooleanField(default=True)
    FORMATS = [("csv", "CSV"), ("xlsx", "Excel (XLSX)"), ("both", "CSV and Excel")]
    formats = models.CharField(max_length=5, choices=FORMATS, default="csv")
    last_sent_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=200, blank=True)
    # Report-builder choices (spec 10.6): {"dataset", "columns", "group_by", "metric", "chart"}. Empty = dashboard report.
    spec = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "analytics_savedreport"
        ordering = ["name"]

    def __str__(self):
        return self.name


class ReportRun(models.Model):
    """One generation of a built report. The file is made by the governed export (core.ExportJob), so its status,
    approval, expiry and download audit are the export's."""

    report = models.ForeignKey(SavedReport, null=True, blank=True, on_delete=models.SET_NULL, related_name="runs")
    title = models.CharField(max_length=160)
    spec = models.JSONField(default=dict)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    export_job = models.ForeignKey("core.ExportJob", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "analytics_reportrun"
        ordering = ["-created_at"]



class DailyPick(models.Model):
    """One recommended job for one user on one day (spec 08 task 3). `reasons` is shown with the job."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="daily_picks")
    day = models.DateField(db_index=True)
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="+")
    score = models.FloatField(default=0)
    reasons = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-day", "-score"]
        constraints = [models.UniqueConstraint(fields=["user", "day", "job"], name="analytics_dailypick_once")]


class MonthlyReport(models.Model):
    """One person's monthly self-development report (FT-18), built from Career data only.

    `data` is the report as it was built, so next month's report can say what changed (the talent score keeps
    no history of its own). One row per user and period end."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="monthly_reports")
    period_start = models.DateField()
    period_end = models.DateField(db_index=True)
    data = models.JSONField(default=dict)
    emailed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period_end"]
        constraints = [models.UniqueConstraint(fields=["user", "period_end"], name="analytics_monthlyreport_once")]


class DailyPlanItem(models.Model):
    """One line of a user's plan for one day (spec 14 E2): a job, why, and which of the user's CVs to send.

    The plan is at most 3 lines. The CV is a suggestion only; the user applies by hand. When the CV is deleted
    later, `resume` becomes null and the line shows no CV suggestion."""

    CV_BASIS_SKILLS = "skills"   # the CV lists skills the job asks for
    CV_BASIS_LATEST = "latest"   # no CV lists them; the most recently edited CV is suggested
    CV_BASIS_NONE = ""           # the user has no CV yet

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="daily_plan_items")
    day = models.DateField(db_index=True)
    position = models.PositiveSmallIntegerField()
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="+")
    score = models.FloatField(default=0)
    reasons = models.JSONField(default=list)
    resume = models.ForeignKey("resume.Resume", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cv_basis = models.CharField(max_length=10, blank=True, default="")
    cv_skills = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-day", "position"]
        constraints = [
            models.UniqueConstraint(fields=["user", "day", "job"], name="analytics_dailyplan_job_once"),
            models.UniqueConstraint(fields=["user", "day", "position"], name="analytics_dailyplan_position_once"),
        ]
