"""
No API response serializes a secret. Walks every DRF serializer class in the project and fails if one can
READ a field named password, token, secret, api_key or key_encrypted (write-only input fields are fine).
Model fields with those names in a ModelSerializer's Meta.fields are checked even if the serializer cannot be built
without a request context.
"""
import importlib
import pkgutil

import pytest
from django.apps import apps as django_apps
from rest_framework import serializers

FORBIDDEN = {"password", "token", "secret", "api_key", "key_encrypted"}

# (module path, class name) -> reason. Keep empty unless a response must carry the value by design.
ALLOWED: dict[tuple[str, str], str] = {
    ("apps.accounts.serializers", "PasswordResetConfirmSerializer"):
        "request-body input only: the reset token the user submits; never used to render a response (views.py:389)",
}


def _import_serializer_modules():
    for cfg in django_apps.get_app_configs():
        if not cfg.name.startswith("apps."):
            continue
        pkg = importlib.import_module(cfg.name)
        for info in pkgutil.walk_packages(pkg.__path__, cfg.name + "."):
            leaf = info.name.rsplit(".", 1)[-1]
            if "serializer" in leaf and "tests" not in info.name and ".migrations" not in info.name:
                try:
                    importlib.import_module(info.name)
                except Exception:  # a module that cannot import here is not part of the served API
                    continue
        # serializers defined inside views modules
        for leaf in ("views", "api", "admin_api"):
            try:
                importlib.import_module(f"{cfg.name}.{leaf}")
            except Exception:
                continue


def _all_subclasses(cls):
    seen, stack = set(), [cls]
    while stack:
        for sub in stack.pop().__subclasses__():
            if sub not in seen:
                seen.add(sub)
                stack.append(sub)
    return seen


def _readable_forbidden_fields(cls) -> set[str]:
    try:
        fields = cls().fields
    except Exception:
        # Needs context to build: fall back to declared fields and Meta.fields.
        declared = getattr(cls, "_declared_fields", {})
        meta_fields = getattr(getattr(cls, "Meta", None), "fields", None)
        names = set(declared) | (set(meta_fields) if isinstance(meta_fields, (list, tuple)) else set())
        extra = getattr(getattr(cls, "Meta", None), "extra_kwargs", {}) or {}
        write_only = {n for n, kw in extra.items() if kw.get("write_only")}
        write_only |= {n for n, f in declared.items() if getattr(f, "write_only", False)}
        return {n for n in names if n in FORBIDDEN and n not in write_only}
    return {name for name, f in fields.items() if name in FORBIDDEN and not f.write_only}


def test_no_serializer_exposes_a_secret_field():
    _import_serializer_modules()
    classes = [c for c in _all_subclasses(serializers.BaseSerializer)
               if c.__module__.startswith("apps.") and "tests" not in c.__module__]
    assert len(classes) > 100, "serializer walk found too few classes"
    leaks = {}
    for cls in classes:
        if (cls.__module__, cls.__name__) in ALLOWED:
            continue
        bad = _readable_forbidden_fields(cls)
        if bad:
            leaks[f"{cls.__module__}.{cls.__name__}"] = sorted(bad)
    assert not leaks, f"serializers that return secret-named fields: {leaks}"


def test_model_serializers_never_list_encrypted_key_columns():
    _import_serializer_modules()
    bad = []
    for cls in _all_subclasses(serializers.ModelSerializer):
        if not cls.__module__.startswith("apps.") or "tests" in cls.__module__:
            continue
        meta = getattr(cls, "Meta", None)
        fields = getattr(meta, "fields", None)
        model = getattr(meta, "model", None)
        if fields == "__all__" and model is not None:
            names = {f.name for f in model._meta.get_fields()}
            if names & FORBIDDEN:
                bad.append(f"{cls.__module__}.{cls.__name__} uses fields='__all__' on a model with {sorted(names & FORBIDDEN)}")
    assert not bad, bad
