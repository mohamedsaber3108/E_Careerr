"""The 12 finance labels have ONE source (finance_labels.py); the Arabic catalogue and the frontend must match it."""
import json
from pathlib import Path

from django.conf import settings
from django.utils.translation import gettext, override

from apps.payments.finance_labels import FINANCE_LABELS
from apps.payments.invoices import _T

FRONTEND_I18N = Path(settings.BASE_DIR).parent / "frontend" / "src" / "i18n"


def test_there_are_twelve_arabic_labels():
    assert len(FINANCE_LABELS) == 12
    for en, ar in FINANCE_LABELS.values():
        assert en.strip() and any("\u0600" <= c <= "\u06ff" for c in ar)


def test_django_catalogue_uses_the_exact_arabic():
    with override("ar"):
        for key, (en, ar) in FINANCE_LABELS.items():
            assert gettext(en) == ar, key


def test_frontend_json_uses_the_exact_strings():
    for folder in (FRONTEND_I18N, FRONTEND_I18N.parent.parent / "public" / "locales"):
        en_json = json.loads((folder / "en.json").read_text(encoding="utf-8"))["financeLabels"]
        ar_json = json.loads((folder / "ar.json").read_text(encoding="utf-8"))["financeLabels"]
        assert set(en_json) == set(ar_json) == set(FINANCE_LABELS)
        for key, (en, ar) in FINANCE_LABELS.items():
            assert en_json[key] == en, key
            assert ar_json[key] == ar, key


def test_invoice_document_uses_the_labels():
    assert _T["ar"]["title"] == FINANCE_LABELS["invoice"][1]
    assert _T["ar"]["receipt"] == FINANCE_LABELS["receipt"][1]
    assert _T["ar"]["vat"].startswith(FINANCE_LABELS["vat"][1])
