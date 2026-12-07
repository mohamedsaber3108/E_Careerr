"""M4.4: one background run of heavy admin work (report run, reconciliation CSV, large segment preview).

Same idea as ExportJob: the page queues the job and shows its status, a Celery task does the work, the result file
is stored encrypted outside the media folder, and only the person who asked can download it.
"""
from django.conf import settings
from django.db import models


class AdminJob(models.Model):
    STATUS_CHOICES = [("queued", "Queued"), ("running", "Running"), ("done", "Done"), ("failed", "Failed")]

    kind = models.CharField(max_length=40, db_index=True)
    params = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="queued", db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                     related_name="admin_jobs")
    result = models.JSONField(default=dict, blank=True)  # small summary, e.g. {"count": 120345}
    file_path = models.CharField(max_length=500, blank=True)
    file_name = models.CharField(max_length=120, blank=True)
    content_type = models.CharField(max_length=100, blank=True)
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "core_admin_job"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.kind} #{self.pk} ({self.status})"
