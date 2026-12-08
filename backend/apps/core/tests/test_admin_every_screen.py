"""Every admin screen opens for every admin role.

For each built-in role (ROLE_BUNDLES), a staff user with no role and a non-staff user, and for each model in
admin.site._registry: changelist, changelist ?q=test, each simple list filter, add form, change form of one row and
the export form (GET). A role that holds the model's code gets 200; a role without it gets 403 or a redirect; nothing
ever answers 500. The same for every custom admin page (EXTRA_VIEWS and other non-model URLs under admin:).

Rows: model_bakery is not installed, so `_build` makes one row per model from the field types. Models it cannot build
are listed by `test_unbuilt_models_are_listed` (written to UNBUILT_FILE) and their change form is not opened.
"""
import datetime
import decimal
import importlib
import os
import uuid

import pytest
from django.contrib import admin
from django.contrib.admin.utils import quote
from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.test import Client, override_settings
from django.urls import NoReverseMatch, URLPattern, URLResolver, get_resolver, reverse

from apps.core import admin_upgrade, rbac
from apps.core.models import AdminRoleAssignment

importlib.import_module("config.urls")  # upgrade_admin_site() runs when the URLs load

User = get_user_model()
UNBUILT_FILE = os.environ.get("ADMIN_SMOKE_UNBUILT_FILE", "/tmp/ecareer-admin-smoke-unbuilt.txt")
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"
# The full matrix (every built-in role x every screen, about 4,000 cases) takes hours on CI's Postgres, so CI runs a
# representative set: full access, a narrow role in each area family, a staff user with no role and a non-staff user.
# Set ADMIN_FULL_MATRIX=1 to run every role (done locally before each release).
_ALL_ROLES = list(rbac.ROLE_BUNDLES) + ["_no_role_staff", "_non_staff"]
_CI_ROLES = ["super_admin", "job_moderator", "finance_operator", "_no_role_staff", "_non_staff"]
ROLES = _ALL_ROLES if os.environ.get("ADMIN_FULL_MATRIX") == "1" else [r for r in _CI_ROLES if r in _ALL_ROLES]
MODELS = sorted(admin.site._registry, key=lambda m: m._meta.label)
LABELS = [m._meta.label for m in MODELS]
DENIED = (302, 403)
_n = [0]
_PERMS: dict = {}


# ── Fixtures: one row per model ───────────────────────────────────────────────
def _value(f, depth):
    _n[0] += 1
    n = _n[0]
    if f.choices:
        return next(iter(f.flatchoices))[0]
    if isinstance(f, models.ForeignKey):
        return _row(f.related_model, depth + 1)
    it = f.get_internal_type()
    if it in ("BooleanField", "NullBooleanField"):
        return True
    if it in ("IntegerField", "BigIntegerField", "SmallIntegerField", "PositiveIntegerField",
              "PositiveSmallIntegerField", "PositiveBigIntegerField"):
        return 1
    if it in ("FloatField",):
        return 1.5
    if it == "DecimalField":
        return decimal.Decimal("1.00")
    if it == "DateTimeField":
        return datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    if it == "DateField":
        return datetime.date(2026, 1, 1)
    if it == "TimeField":
        return datetime.time(12, 0)
    if it == "DurationField":
        return datetime.timedelta(seconds=1)
    if it == "UUIDField":
        return uuid.uuid4()
    if it == "JSONField":
        return {}
    if it == "EmailField":
        return f"smoke{n}@example.test"
    if it == "URLField":
        return f"https://example.test/{n}"
    if it == "SlugField":
        return f"smoke-{n}"
    if it in ("GenericIPAddressField", "IPAddressField"):
        return "10.0.0.1"
    if it in ("FileField", "ImageField", "FilePathField"):
        return f"smoke/{n}.txt"
    if it == "BinaryField":
        return b"x"
    text = f"smoke{n}"
    ml = getattr(f, "max_length", None)
    return text[:ml] if ml else text


# Values the generic builder cannot guess: allauth shows the provider's account name in __str__ and needs a real one.
OVERRIDES = {"socialaccount.SocialAccount": {"provider": "google", "uid": "smoke-uid"}}


def _row(model, depth=0):
    """Existing row or a new one made from the required fields. Raises when it cannot be built."""
    existing = model._default_manager.first()
    if existing is not None:
        return existing
    if depth > 4:
        raise RuntimeError("relation chain too deep")
    values = {}
    for f in model._meta.concrete_fields:
        if f.primary_key and (f.auto_created or f.has_default() or isinstance(f, models.AutoField)):
            continue
        if getattr(f, "auto_now", False) or getattr(f, "auto_now_add", False):
            continue
        if f.has_default() or f.null or f.blank and not f.primary_key:
            if not (f.unique and not f.has_default()):
                continue
        values[f.name] = _value(f, depth)
    values.update(OVERRIDES.get(model._meta.label, {}))
    with transaction.atomic():
        return model._default_manager.create(**values)


@pytest.fixture(scope="module")
def world(django_db_setup, django_db_blocker):
    """Users per role and one row per model, in one transaction that is rolled back when the module ends."""
    with django_db_blocker.unblock():
        ctx = transaction.atomic()
        ctx.__enter__()
        try:
            # Gated admin consoles (spec 01 req 1.2) are switched on here so every screen can be opened.
            from apps.core.models import FeatureFlag

            for key in ("cms_console", "analytics_console", "security_console", "admin_saved_views"):
                FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": True})
            users = {}
            for role in ROLES:
                u = User.objects.create_user(email=f"smoke-{role}@example.test".replace("_", "-"),
                                             password="Str0ng-pass-123!", role="candidate")
                u.is_staff = role != "_non_staff"
                u.is_superuser = role == "super_admin"
                u.save(update_fields=["is_staff", "is_superuser"])
                if role in rbac.ROLE_BUNDLES:
                    AdminRoleAssignment.objects.create(user=u, role=role)
                users[role] = u
            rows, unbuilt = {}, {}
            for model in MODELS:
                try:
                    rows[model._meta.label] = _row(model).pk
                except Exception as exc:  # a model that needs data this builder cannot make
                    unbuilt[model._meta.label] = f"{type(exc).__name__}: {str(exc)[:150]}"
            with open(UNBUILT_FILE, "w") as fh:
                fh.write(f"built {len(rows)} of {len(MODELS)} models\n")
                fh.writelines(f"{k}  {v}\n" for k, v in sorted(unbuilt.items()))
            yield {"users": users, "rows": rows, "unbuilt": unbuilt}
        finally:
            transaction.set_rollback(True)
            ctx.__exit__(None, None, None)


@pytest.fixture(autouse=True)
def _settings(world, monkeypatch):
    # Roles are fixed for the whole module, and the sidebar asks for them once per model on every page (about 190
    # lookups per request). Remember them per user so the run takes minutes, not hours; the answers are unchanged.
    real, seen = rbac.user_permissions, _PERMS

    def cached(user):
        key = getattr(user, "pk", None)
        if key not in seen:
            seen[key] = real(user)
        return seen[key]

    monkeypatch.setattr(rbac, "user_permissions", cached)
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC):
        yield


def _client(world, role):
    c = Client(raise_request_exception=False)
    c.force_login(world["users"][role])
    return c


def _holds(world, role, code):
    """The role holds the code AND may open the admin site at all (rbac.admin_site_has_permission: the Django admin is
    the only admin, so any staff user with at least one admin permission gets past the sign-in gate)."""
    if role not in rbac.ROLE_BUNDLES:
        return False
    perms = rbac.user_permissions(world["users"][role])
    if code == "*":  # pages for any staff user with at least one admin permission (own theme, own jobs)
        return bool(perms)
    return code in perms and bool(perms)


def _app_overrides(ma, method):
    """True when the app's own admin class (not Django, Unfold, import-export or the role mixin) defines the check."""
    for cls in type(ma).__mro__:
        mod = cls.__module__
        if method in vars(cls) and not mod.startswith(("django.", "unfold.", "import_export.")) \
                and cls is not admin_upgrade.UpgradeMixin:
            return True
    return False


def _check(client, url, allowed, bad, app_may_refuse=False):
    r = client.get(url)
    ok = r.status_code == 200 if allowed else r.status_code in DENIED
    if allowed and app_may_refuse and r.status_code in DENIED:
        ok = True  # the app's own has_*_permission refuses even a role that holds the code
    if not ok:
        bad.append(f"{url} -> {r.status_code}, expected {'200' if allowed else '403/302'}")
    return r


def _filter_urls(model, ma, request_user_client, base):
    """Query strings for each simple list_filter entry."""
    out = []
    for entry in ma.list_filter or ():
        name = entry[0] if isinstance(entry, (list, tuple)) else entry
        if isinstance(name, str):
            try:
                f = model._meta.get_field(name.split("__")[0]) if "__" not in name else None
            except Exception:
                f = None
            if f is None:
                continue
            if f.choices:
                out.append(f"{name}__exact={next(iter(f.flatchoices))[0]}")
            elif isinstance(f, models.BooleanField):
                out.append(f"{name}__exact=1")
            elif isinstance(f, models.ForeignKey):
                rel = f.related_model._default_manager.first()
                if rel is not None:
                    out.append(f"{name}__id__exact={rel.pk}")
            elif isinstance(f, (models.DateField, models.DateTimeField)):
                out.append(f"{name}__gte=2000-01-01")
            continue
        pn = getattr(name, "parameter_name", None)
        if pn:
            out.append(f"{pn}=1")
    return [f"{base}?{q}" for q in out]


# ── Model screens ─────────────────────────────────────────────────────────────
@pytest.mark.django_db
@pytest.mark.parametrize("label", LABELS)
@pytest.mark.parametrize("role", ROLES)
def test_model_screens(world, role, label):
    model = next(m for m in MODELS if m._meta.label == label)
    ma = admin.site._registry[model]
    app, name = model._meta.app_label, model._meta.model_name
    view_code, manage_code = admin_upgrade.codes_for(model)
    staff = role != "_non_staff"
    view = staff and (_holds(world, role, view_code) or _holds(world, role, manage_code))
    add = staff and not admin_upgrade.is_immutable(model) and _holds(world, role, manage_code)
    export = view and _holds(world, role, "exports.run")
    c = _client(world, role)
    bad = []
    base = reverse(f"admin:{app}_{name}_changelist")
    refuse = _app_overrides(ma, "has_view_permission")
    _check(c, base, view, bad, refuse)
    _check(c, base + "?q=test", view, bad, refuse)
    if view:
        for u in _filter_urls(model, ma, c, base):
            _check(c, u, True, bad, refuse)
    _check(c, reverse(f"admin:{app}_{name}_add"), add, bad, _app_overrides(ma, "has_add_permission"))
    pk = world["rows"].get(label)
    if pk is not None:
        _check(c, reverse(f"admin:{app}_{name}_change", args=[quote(pk)]), view, bad, refuse)
    try:
        export_url = reverse(f"admin:{app}_{name}_export")
    except NoReverseMatch:
        export_url = None
    if export_url:
        _check(c, export_url, export, bad, refuse)
    assert not bad, f"{role} {label}:\n" + "\n".join(bad)


def test_unbuilt_models_are_listed(world):
    assert len(world["rows"]) > len(MODELS) // 2, f"too few models built, see {UNBUILT_FILE}"


# ── Custom pages ──────────────────────────────────────────────────────────────
def _admin_resolver():
    return get_resolver().namespace_dict["admin"][1]


def _named_urls(resolver, prefix=""):
    for p in resolver.url_patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from _named_urls(p, route)
        elif isinstance(p, URLPattern) and p.name and "<" not in route and "(" not in route:
            yield p.name, route


_STANDARD = {"index", "login", "logout", "password_change", "password_change_done", "autocomplete", "jsi18n",
             "app_list", "view_on_site"}
_MODEL_PREFIXES = tuple(f"{m._meta.app_label}_{m._meta.model_name}_" for m in MODELS)
EXTRA = {n: perm for _r, _v, n, perm in admin_upgrade.EXTRA_VIEWS}
CUSTOM_NAMES = sorted({n for n, _r in _named_urls(_admin_resolver())
                       if n not in _STANDARD and not n.startswith(_MODEL_PREFIXES)} | set(EXTRA))


# POST-or-query endpoints: saving a list view needs a form, revealing a masked value needs the row.
_NEEDS_INPUT = {"saved_view_save", "usam_pii_reveal"}


@pytest.mark.django_db
@pytest.mark.parametrize("name", CUSTOM_NAMES)
@pytest.mark.parametrize("role", ROLES)
def test_custom_page(world, role, name):
    try:
        url = reverse(f"admin:{name}")
    except NoReverseMatch:
        pytest.skip("page needs URL arguments")
    c = _client(world, role)
    r = c.get(url)
    assert r.status_code != 500, f"{role} {url} -> 500"
    if name in _NEEDS_INPUT:  # a bare GET has nothing to act on; their own tests cover the real calls
        return
    code = EXTRA.get(name)
    if code is None:
        if role == "super_admin":
            assert r.status_code in (200, 302), f"{role} {url} -> {r.status_code}"
        return
    if role != "_non_staff" and _holds(world, role, code):
        # 405: a POST-only endpoint (the shell copilot) opened for a role that holds its code
        assert r.status_code in (200, 405), f"{role} {url} -> {r.status_code}, expected 200"
    else:
        assert r.status_code in DENIED, f"{role} {url} -> {r.status_code}, expected 403/302"


# ── Entry points ──────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_admin_redirects_anonymous_to_login():
    r = Client().get("/admin/")
    assert r.status_code == 302 and "/admin/login/" in r["Location"]


@pytest.mark.django_db
def test_admin_login_page_opens_for_anonymous():
    assert Client().get("/admin/login/").status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["/admin/console", "/admin/console/", "/admin/console/users"])
def test_old_console_urls_redirect_to_admin(path):
    r = Client().get(path)
    assert r.status_code == 302 and r["Location"] == "/admin/"
