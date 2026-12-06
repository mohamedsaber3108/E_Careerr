"""Spec 07 task 12: Arabic labels for the catalogue features (seed and the blank-only data step)."""
import importlib

import pytest
import yaml
from django.apps import apps as django_apps
from django.core.management import call_command

from apps.payments.catalogue_labels import LABELS_AR
from apps.payments.management.commands.seed_pricing_catalog import DEFAULT_FILE
from apps.payments.models import Feature

pytestmark = pytest.mark.django_db


def _catalogue_keys():
    return [f["key"] for f in yaml.safe_load(DEFAULT_FILE.read_text(encoding="utf-8"))["features"]]


def test_every_catalogue_feature_has_an_arabic_label():
    assert set(_catalogue_keys()) == set(LABELS_AR)
    assert all(v.strip() and any("\u0600" <= c <= "\u06ff" for c in v) for v in LABELS_AR.values())


def test_seed_writes_arabic_labels():
    call_command("seed_pricing_catalog", verbosity=0)
    assert not Feature.objects.filter(label_ar="").exists()
    assert Feature.objects.get(key="cv_tailor").label_ar == LABELS_AR["cv_tailor"]


def test_seed_fills_blank_but_never_overwrites_an_admin_label():
    call_command("seed_pricing_catalog", verbosity=0)
    Feature.objects.filter(key="cv_tailor").update(label_ar="نص المشرف")
    Feature.objects.filter(key="job_alerts").update(label_ar="")
    call_command("seed_pricing_catalog", verbosity=0)
    assert Feature.objects.get(key="cv_tailor").label_ar == "نص المشرف"
    assert Feature.objects.get(key="job_alerts").label_ar == LABELS_AR["job_alerts"]
    call_command("seed_pricing_catalog", "--force", verbosity=0)
    assert Feature.objects.get(key="cv_tailor").label_ar == "نص المشرف"


def test_data_step_fills_blank_labels_only():
    migration = importlib.import_module("apps.payments.migrations.0006_feature_arabic_labels")
    call_command("seed_pricing_catalog", verbosity=0)
    Feature.objects.filter(key="seats").update(label_ar="")
    Feature.objects.filter(key="analytics").update(label_ar="تحليلات المشرف")
    migration.fill_blank_arabic_labels(django_apps, None)
    assert Feature.objects.get(key="seats").label_ar == LABELS_AR["seats"]
    assert Feature.objects.get(key="analytics").label_ar == "تحليلات المشرف"
