"""Spec 04 task 5: CMS blocks with versions (draft -> approved -> published), AR and EN content.

A block is one editable region (page + key). Every edit is a new CmsVersion. The live version of a block is
the published version with the latest `publish_at` that is not in the future (scheduling needs no task).
Content made by AI is stored with ai_generated=True and can only go live after a human approves it.
"""
from django.conf import settings
from django.db import models

from apps.core.models import UUIDModel


class CmsBlock(UUIDModel):
    page = models.CharField(max_length=60, db_index=True)
    key = models.CharField(max_length=80)
    title = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        db_table = "core_cms_block"
        ordering = ["page", "key"]
        constraints = [models.UniqueConstraint(fields=["page", "key"], name="uniq_cms_block_page_key")]

    def __str__(self):
        return f"{self.page}/{self.key}"


class CmsVersion(models.Model):
    DRAFT, APPROVED, PUBLISHED = "draft", "approved", "published"
    IN_REVIEW, REJECTED, ARCHIVED = "in_review", "rejected", "archived"
    STATUS_CHOICES = [(DRAFT, "Draft"), (IN_REVIEW, "In review"), (APPROVED, "Approved"), (REJECTED, "Rejected"),
                      (PUBLISHED, "Published"), (ARCHIVED, "Archived")]

    block = models.ForeignKey(CmsBlock, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=DRAFT, db_index=True)
    content_en = models.JSONField(default=dict, blank=True)
    content_ar = models.JSONField(default=dict, blank=True)
    ai_generated = models.BooleanField(default=False)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)
    publish_at = models.DateTimeField(null=True, blank=True, db_index=True)
    # M7.2b: review, rejection (reason goes back to the author) and archive (restorable to the state it left)
    reject_reason = models.CharField(max_length=500, blank=True)
    rejected_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    rejected_at = models.DateTimeField(null=True, blank=True)
    archived_from = models.CharField(max_length=10, blank=True)

    class Meta:
        db_table = "core_cms_version"
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["block", "number"], name="uniq_cms_version_number")]

    def __str__(self):
        return f"{self.block} v{self.number} ({self.status})"
