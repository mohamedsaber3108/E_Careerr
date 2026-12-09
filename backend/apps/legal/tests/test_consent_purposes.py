"""SHC-15: every consent name used in code or stored data resolves to the catalogue."""
import re
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.utils import translation

from apps.legal.consent_purposes import ALIASES, CONSENT_PURPOSES, purpose_for
from apps.legal.models import ConsentPurpose, CookieCategory


def test_every_cookie_category_and_consent_category_is_in_catalogue():
    for key, _label in CookieCategory.Key.choices:
        assert purpose_for(key) in CONSENT_PURPOSES, key
    for key, _label in ConsentPurpose.Category.choices:
        if key != "other":
            assert purpose_for(key) in CONSENT_PURPOSES, key


def test_seeded_purpose_keys_and_marketing_channels_resolve():
    src = (Path(settings.BASE_DIR) / "apps/legal/management/commands/seed_legal.py").read_text()
    block = src.split("def _seed_consent_purposes")[1].split("def _seed_cookie_categories")[0]
    keys = re.findall(r'\(\s*"([a-z_]+)",\s*ConsentPurpose\.Category', block)
    assert keys
    for key in keys:
        assert purpose_for(key) in CONSENT_PURPOSES, key
    assert purpose_for("email") == "marketing_email" and purpose_for("sms") == "marketing_sms"
    assert purpose_for("nope") is None


def test_taxonomy_purposes_are_in_catalogue():
    from apps.analytics.taxonomy import EVENTS
    for spec in EVENTS.values():
        assert purpose_for(spec.purpose) in CONSENT_PURPOSES


def test_aliases_target_catalogue_and_labels_are_arabic():
    assert set(ALIASES.values()) <= set(CONSENT_PURPOSES)
    with translation.override("ar"):
        for p in CONSENT_PURPOSES.values():
            assert str(p.label) != "" and p.read_by
            for text in (p.label, p.legal_basis):
                assert re.search(r"[\u0600-\u06FF]", str(text)), f"{p.id}: {text!r} has no Arabic"


def test_management_command_lists_every_purpose():
    out = StringIO()
    call_command("consent_purposes", stdout=out)
    for pid in CONSENT_PURPOSES:
        assert pid + ":" in out.getvalue()
