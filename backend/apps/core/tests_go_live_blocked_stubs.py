"""Spec 10 final gate prep: the BLOCKED_STUB_REASONS allow-list and the comment-line rule of the frontend scan."""
import pytest

from apps.core import go_live

pytestmark = pytest.mark.skipif(not go_live.repo_files_available(), reason="repo docs/frontend tree not in this image")


def test_every_blocked_stub_names_an_owner_item_and_still_matches():
    assert go_live.BLOCKED_STUB_REASONS
    for key, reason in go_live.BLOCKED_STUB_REASONS.items():
        assert len(reason) > 40 and ("BLOCKED on owner" in reason or "Test-only" in reason), key
    assert go_live.unused_blocked_stubs() == []  # a fixed stub must be removed from the list


def test_blocked_hits_are_only_the_alexbank_adapter():
    hits = go_live.blocked_stub_hits()
    assert hits and {h.path for h, _ in hits} == {"backend/apps/payments/providers/alexbank_provider.py"}
    assert {h.kind for h, _ in hits} == {"not-implemented", "mock-class"}


def test_the_allow_list_does_not_hide_a_new_stub():
    """Same file, a different stub line: still a hit."""
    fake = go_live.Hit("not-implemented", "backend/apps/payments/providers/alexbank_provider.py", 999,
                       "raise NotImplementedError('new')")
    assert go_live._blocked_reason(fake) == ""
    other = go_live.Hit("not-implemented", "backend/apps/payments/views.py", 1, "raise AlexBankNotImplemented(")
    assert go_live._blocked_reason(other) == ""


def test_frontend_comment_lines_are_skipped_but_strings_are_not():
    rx = go_live._COMMENT_LINE
    assert rx.match(" * shown as coming soon")
    assert rx.match("  // TODO later")
    assert rx.match("/* TODO */")
    assert not rx.match('  {isAr ? "قريباً" : "Soon"}')
    assert not rx.match('  const label = "Coming soon"; // note')
    assert go_live.FRONTEND_MARKER.search('const label = "Coming soon";')


def test_mock_provider_cannot_be_selected_without_debug(settings, monkeypatch):
    from django.core.exceptions import ImproperlyConfigured

    from apps.core import startup_checks
    from apps.payments.providers.base import ProviderError, get_provider

    settings.DEBUG = False
    for value in (None, "1"):
        if value is None:
            monkeypatch.delenv("ALEXBANK_ALLOW_MOCK", raising=False)
        else:
            monkeypatch.setenv("ALEXBANK_ALLOW_MOCK", value)
        with pytest.raises(ProviderError):
            get_provider("alexbank_mock")
    with pytest.raises(ImproperlyConfigured):
        startup_checks.assert_no_mock_providers_in_production()
