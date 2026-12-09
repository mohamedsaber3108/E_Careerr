"""Runtime Arabic for the Django admin, without touching any model (no migrations).

Many verbose_name, help_text and choices labels are plain strings, so Django never translates them. The admin
looks each one up in the Arabic catalogue (locale/ar/LC_MESSAGES/django.po) when the page is built:

* `tr(text)`: catalogue lookup, only when the active language is not English; unknown text stays as it is.
* `install()`: wraps the few Django and Unfold helpers that print column headers, read-only labels and choice
  values, and sets lazy Arabic-aware names on each registered model's `_meta` and on each app config.
  `_meta.verbose_name*` is read by the admin only; migrations use `_meta.original_attrs`, so nothing changes there.
* `translate_form_fields(form_class)` / `translate_changelist(cl)`: form labels, help texts, choices, filter
  titles and filter choices.

The msgids for every model field, help text, choice and fieldset title are produced by
`manage.py admin_catalogue` (apps/core/management/commands/admin_catalogue.py).
"""
from __future__ import annotations

import functools

from django.apps import apps
from django.utils import translation
from django.utils.functional import Promise, lazy
from django.utils.safestring import SafeData
import logging

logger = logging.getLogger(__name__)


def is_arabic() -> bool:
    return (translation.get_language() or "en").lower().startswith("ar")


def _lookup(text: str) -> str:
    out = translation.gettext(text)
    if out != text:
        return out
    # verbose_name is lower case in the model but capitalised in labels (and the other way round in filters)
    for alt in (text[:1].upper() + text[1:], text[:1].lower() + text[1:]):
        if alt != text:
            out = translation.gettext(alt)
            if out != alt:
                return out
    return text


def tr(value):
    """Arabic text for a plain or lazy string; anything else (numbers, safe HTML, None) comes back unchanged."""
    if not is_arabic() or isinstance(value, SafeData):
        return value
    if isinstance(value, (str, Promise)):
        text = str(value)
        return _lookup(text) if text.strip() else value
    return value


tr_lazy = lazy(lambda v: tr(v) if is_arabic() else str(v), str)


def _tr_choices(choices):
    out = []
    for value, label in choices:
        if isinstance(label, (list, tuple)):  # optgroup
            out.append((tr(value), _tr_choices(label)))
        else:
            out.append((value, tr(label)))
    return out


def translate_form_fields(form_class):
    """Translate label, help_text and plain choices of a (model) form class. Returns the class."""
    if not is_arabic():
        return form_class
    from django import forms

    for field in form_class.base_fields.values():
        if field.label:
            field.label = tr(field.label)
        if field.help_text:
            field.help_text = tr(field.help_text)
        if isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelChoiceField):
            try:
                field.choices = _tr_choices(list(field.choices))
            except Exception:  # callable or lazy choices that cannot be read here stay as they are
                logger.warning("admin_i18n.translate_form_fields: suppressed error", exc_info=True)
    return form_class


def translate_fieldsets(fieldsets):
    if not is_arabic():
        return fieldsets
    return [(tr(name) if name else name, opts) for name, opts in fieldsets]


def translate_changelist(cl):
    """Filter titles and filter choices on a built ChangeList."""
    if not is_arabic():
        return cl
    for spec in getattr(cl, "filter_specs", None) or []:
        title = getattr(spec, "title", None)
        if title:
            try:
                spec.title = tr(title)
            except AttributeError:  # read-only property on the filter class
                pass
        _wrap_choices(spec)
    return cl


def _wrap_choices(spec):
    original = getattr(spec, "choices", None)
    if not callable(original) or getattr(original, "_usam_tr", False):
        return

    @functools.wraps(original)
    def choices(changelist):
        for choice in original(changelist):
            if isinstance(choice, dict) and "display" in choice:
                choice = {**choice, "display": tr(choice["display"])}
            yield choice

    choices._usam_tr = True
    spec.choices = choices


# ── Django and Unfold helpers ─────────────────────────────────────────────────
def _wrap_label_for_field(original):
    @functools.wraps(original)
    def label_for_field(*args, **kwargs):
        result = original(*args, **kwargs)
        if not is_arabic():
            return result
        if isinstance(result, tuple):
            return (tr(result[0]), *result[1:])
        return tr(result)

    label_for_field._usam_tr = True
    return label_for_field


def _wrap_display_for_field(original):
    @functools.wraps(original)
    def display_for_field(value, field, empty_value_display, *args, **kwargs):
        result = original(value, field, empty_value_display, *args, **kwargs)
        if getattr(field, "flatchoices", None) and isinstance(result, str):
            return tr(result)
        return result

    display_for_field._usam_tr = True
    return display_for_field


def _wrap_display_for_label(original):
    @functools.wraps(original)
    def display_for_label(value, empty_value_display, label, *args, **kwargs):
        if isinstance(value, (str, Promise)) and not isinstance(value, SafeData):
            value = tr(value)
        return original(value, empty_value_display, label, *args, **kwargs)

    display_for_label._usam_tr = True
    return display_for_label


def _patch(module_name: str, attr: str, wrapper):
    import importlib

    try:
        module = importlib.import_module(module_name)
    except Exception:
        return
    current = getattr(module, attr, None)
    if current is not None and not getattr(current, "_usam_tr", False):
        setattr(module, attr, wrapper(current))


def install_helpers():
    for module in ("django.contrib.admin.helpers", "django.contrib.admin.templatetags.admin_list",
                   "unfold.templatetags.unfold_list"):
        _patch(module, "label_for_field", _wrap_label_for_field)
    _patch("unfold.templatetags.unfold_list", "display_for_field", _wrap_display_for_field)
    _patch("unfold.templatetags.unfold_list", "display_for_label", _wrap_display_for_label)


def _display_name(en, ar):
    """Arabic name when the admin language is Arabic (explicit name first, then the catalogue), else English."""
    if not is_arabic():
        return en
    return ar or _lookup(en)


_lazy_name = lazy(_display_name, str)


def install_names(site):
    """Arabic-aware model and app names for breadcrumbs, titles, buttons and the sidebar."""
    from apps.core.admin_labels_ar import APP_LABELS_AR, MODEL_LABELS_AR

    for model in list(site._registry):
        meta = model._meta
        if getattr(meta, "_usam_names", False):
            continue
        with translation.override("en"):
            en_plural, en_single = str(meta.verbose_name_plural), str(meta.verbose_name)
        meta._usam_en_plural, meta._usam_en_single = en_plural, en_single
        ar_plural = MODEL_LABELS_AR.get(meta.label, "")

        # Module-level functions keep the lazy names picklable (Unfold caches search results that hold them).
        meta.verbose_name_plural = _lazy_name(en_plural, ar_plural)
        meta.verbose_name = _lazy_name(en_single, "")
        meta._usam_names = True
    for config in apps.get_app_configs():
        if getattr(config, "_usam_names", False):
            continue
        with translation.override("en"):
            en = str(config.verbose_name)
        ar = APP_LABELS_AR.get(config.label, "")

        config.verbose_name = _lazy_name(en, ar)
        config._usam_names = True


def install(site):
    install_helpers()
    install_names(site)
