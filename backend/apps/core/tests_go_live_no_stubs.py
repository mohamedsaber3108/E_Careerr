"""Spec 10 task 3: no stubs on production paths.

Backend: AST scan of ``backend/apps/**`` (tests and migrations excluded) for ``raise NotImplementedError``
outside abstract methods, TODO/FIXME/"coming soon", and mock classes or mock imports.
Frontend: text scan of ``frontend/src`` (tests excluded) for "coming soon", TODO and similar strings.

The gate tests are xfail(strict=False) until the owner flips them at go-live. The current hit list is in
docs/go-live/STUB_SCAN.md. The scanner self-tests below are real tests.
"""
import ast

import pytest

from apps.core import go_live

pytestmark = pytest.mark.skipif(not go_live.repo_files_available(), reason="repo docs/frontend tree not in this image")


def _render(hits):
    return [h.render() for h in hits]


def test_scanner_flags_not_implemented_but_not_abstract_methods():
    src = (
        "from abc import abstractmethod\n"
        "class A:\n"
        "    @abstractmethod\n"
        "    def f(self):\n"
        "        raise NotImplementedError\n"
        "    def g(self):\n"
        "        raise NotImplementedError('later')\n"
    )
    tree = ast.parse(src)
    abstract = go_live._abstract_method_ranges(tree)
    flagged = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Raise) and go_live._raises_not_implemented(n) and n.lineno not in abstract]
    assert flagged == [7]


def test_scanner_skips_tests_and_migrations():
    names = {p.name for p in go_live.backend_production_files()}
    assert "tests_go_live_no_stubs.py" not in names
    assert not any("migrations" in p.parts for p in go_live.backend_production_files())
    assert not any("tests" in p.parts for p in go_live.backend_production_files())


@pytest.mark.xfail(strict=False, reason="Go-live gate: owner switches to strict at the gate (spec 10 task 3)")
def test_no_stubs_in_backend_production_code():
    hits = go_live.scan_backend_stubs()
    assert not hits, _render(hits)


@pytest.mark.xfail(strict=False, reason="Go-live gate: owner switches to strict at the gate (spec 10 task 3)")
def test_no_stubs_in_frontend_production_code():
    hits = go_live.scan_frontend_stubs()
    assert not hits, _render(hits)


def test_mock_payment_provider_refuses_to_run_in_production(settings, monkeypatch):
    """With DEBUG off and no opt-in, the mock provider raises and the startup check blocks the opt-in switch."""
    from django.core.exceptions import ImproperlyConfigured

    from apps.core import startup_checks
    from apps.payments.providers.base import ProviderError, get_provider

    settings.DEBUG = False
    monkeypatch.delenv("ALEXBANK_ALLOW_MOCK", raising=False)
    with pytest.raises(ProviderError):
        get_provider("alexbank_mock")

    monkeypatch.setenv("ALEXBANK_ALLOW_MOCK", "1")
    with pytest.raises(ProviderError):
        get_provider("alexbank_mock")
    with pytest.raises(ImproperlyConfigured):
        startup_checks.assert_no_mock_providers_in_production()
