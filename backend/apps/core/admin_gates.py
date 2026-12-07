"""Admin page gate (spec 01 requirement 1.2, steering 12).

A module shows only when its feature flag is on, the signed-in person holds its permission code and its health probe
passes. The same check runs for the page itself (`gate_page`, 404 / 403 / 503) and for the sidebar
(`module_visible`, hides the entry), so a page that cannot open never shows as a link.

Pages declare the gate once as keyword arguments and pass it to `register_admin_view(...)` and `register_page(...)`:

    GATE = dict(flag="cms_console", flag_default=False, probe=table_probe("core.CmsBlock"))

`flag_default` is what a missing FeatureFlag row means. It follows the old console registry
(frontend/src/pages/admin/moduleRegistry.ts): False for `flagOffByDefault` modules, True otherwise.

This module imports admin_upgrade at load; admin_upgrade imports it only inside functions.
"""
from __future__ import annotations

import functools
import logging

from django.apps import apps
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)


def table_probe(*models: str):
    """Health probe: every model's table answers a one-row query. `models` are "app_label.ModelName"."""

    def probe() -> bool:
        for label in models:
            list(apps.get_model(label).objects.values_list("pk")[:1])
        return True

    probe.__name__ = "probe_" + "_".join(m.split(".")[-1].lower() for m in models)
    return probe


def gated(register_admin_view, register_page, **gate):
    """The two register functions with a gate pre-filled (`flag`, `flag_default`, `probe`), so one gate covers a file."""
    return (functools.partial(register_admin_view, **gate), functools.partial(register_page, **gate))


def module_visible(request, *, flag: str | None = None, code: str | None = None, probe=None,
                   flag_default: bool = True) -> tuple[bool, str]:
    """(True, "") when the page may show: its flag is on, the user holds the code and the health probe passes.

    Otherwise (False, reason) with reason flag_off, no_permission or unhealthy. A probe is a callable returning a
    truthy value; one that raises counts as failed.
    """
    from apps.core.admin_upgrade import _role_ok

    if flag:
        from apps.core.flags import is_enabled

        if not is_enabled(flag, user=request.user, default=flag_default):
            return False, "flag_off"
    if code and not _role_ok(request, code):
        return False, "no_permission"
    if probe is not None:
        try:
            if not probe():
                return False, "unhealthy"
        except Exception:
            logger.warning("admin page probe failed", exc_info=True)
            return False, "unhealthy"
    return True, ""


def gate_page(*, flag: str | None = None, code: str | None = None, probe=None, flag_default: bool = True):
    """Decorator for an admin view: 404 when the flag is off, 403 without the code, 503 page when the probe fails."""

    def deco(view):
        @functools.wraps(view)
        def inner(request, *args, **kwargs):
            ok, reason = module_visible(request, flag=flag, code=code, probe=probe, flag_default=flag_default)
            if ok:
                return view(request, *args, **kwargs)
            if reason == "flag_off":
                raise Http404
            if reason == "no_permission":
                raise PermissionDenied
            from django.contrib import admin

            return render(request, "admin/core/shell_unavailable.html",
                          {**admin.site.each_context(request), "title": _("Page unavailable")}, status=503)

        return inner

    return deco
