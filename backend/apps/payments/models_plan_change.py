"""One set of changes to plans, prices and wording: draft, waiting for approval, published, undone.

`payload` holds only what changes. `snapshot` holds what stood before publishing, so the change can be undone.
"""
from django.conf import settings
from django.db import models

from apps.core.models import UUIDModel


class PlanChange(UUIDModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        WAITING = "waiting", "Waiting for approval"
        PUBLISHED = "published", "Published"
        UNDONE = "undone", "Undone"
        DISCARDED = "discarded", "Discarded"

    title = models.CharField(max_length=160)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    payload = models.JSONField(default=dict)
    snapshot = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    approval_id = models.PositiveBigIntegerField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    undone_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payments_planchange"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.status})"
