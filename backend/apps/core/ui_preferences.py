"""P01: staff console preferences saved on the server, one row per staff user.

Language, theme (light, dark or system) and whether the sidebar is collapsed. Loaded when the console starts, so the
choice follows the person to any device. Behind the switch `admin_ui_preferences` (default OFF); when it is off the
console keeps using this browser's own storage.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models

FLAG = "admin_ui_preferences"
LANGUAGES = ("en", "ar")
THEMES = ("light", "dark", "night", "system")


class StaffUiPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ui_preference")
    language = models.CharField(max_length=2, default="en")
    theme = models.CharField(max_length=6, default="system")
    sidebar_collapsed = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_staff_ui_preference"

    def __str__(self):
        return f"ui preference of user {self.user_id}"


def as_dict(p: StaffUiPreference | None) -> dict:
    if p is None:
        return {"language": None, "theme": None, "sidebar_collapsed": None}
    return {"language": p.language, "theme": p.theme, "sidebar_collapsed": p.sidebar_collapsed}


def clean(body: dict) -> dict:
    """Only the keys sent are changed. Returns the cleaned partial values; raises ValueError(field) on bad input."""
    out: dict = {}
    if "language" in body:
        if body["language"] not in LANGUAGES:
            raise ValueError("language")
        out["language"] = body["language"]
    if "theme" in body:
        if body["theme"] not in THEMES:
            raise ValueError("theme")
        out["theme"] = body["theme"]
    if "sidebar_collapsed" in body:
        if not isinstance(body["sidebar_collapsed"], bool):
            raise ValueError("sidebar_collapsed")
        out["sidebar_collapsed"] = body["sidebar_collapsed"]
    return out
