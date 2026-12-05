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
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "analytics_segment"
        ordering = ["name"]

    def __str__(self):
        return self.name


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
    last_sent_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "analytics_savedreport"
        ordering = ["name"]

    def __str__(self):
        return self.name
