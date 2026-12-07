"""Standalone tests for the tier-4 and tier-5 runners. No Django, no ScrapeGraphAI, no Browser Use, no network:
the library step is replaced by a fake and the parent by an in-memory broker."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import agentic_runner  # noqa: E402
import ai_extraction_runner  # noqa: E402
import ai_runner_common  # noqa: E402


class FakeBroker:
    def __init__(self):
        self.calls = []

    def llm(self, system, prompt, max_tokens=512):
        self.calls.append((system, prompt))
        return '{"apply_url": "https://acme.example.com/apply/1"}'


def test_parse_apply_url_variants():
    p = ai_runner_common.parse_apply_url
    assert p('{"apply_url": "https://a.example.com/x"}') == "https://a.example.com/x"
    assert p('Sure:\n```json\n{"apply_url": "https://a.example.com/x"}\n```') == "https://a.example.com/x"
    assert p({"content": {"apply_url": "https://a.example.com/x"}}) == "https://a.example.com/x"
    assert p('{"apply_url": null}') is None
    assert p("no json here") is None and p(None) is None


def test_tier4_document_has_only_text_and_escaped_links():
    doc = ai_extraction_runner.build_document({
        "title": "Eng <b>", "page_text": "hello", "links": [{"href": 'https://a.example.com/?q="x"', "text": "<script>"}]})
    assert "<script>" not in doc and "&lt;script&gt;" in doc and "&quot;x&quot;" in doc


def test_tier4_run_uses_the_injected_extractor():
    seen = {}

    def fake(document, question, broker):
        seen["doc"] = document
        return broker.llm("s", "p")

    out = ai_extraction_runner.run({"url": "https://acme.example.com/j", "title": "Eng", "links": []}, FakeBroker(), fake)
    assert out["apply_url"] == "https://acme.example.com/apply/1" and "<h1>Eng</h1>" in seen["doc"]


def test_tier4_without_the_library_reports_it_instead_of_crashing():
    try:
        ai_extraction_runner._scrapegraph_extract("<html/>", "q", FakeBroker())
    except RuntimeError as exc:
        assert "not installed" in str(exc)


def _agent(urls, final):
    return lambda request, broker: {"urls": urls, "final": final}


def test_agentic_browser_uses_the_bot_user_agent_and_refuses_none():
    kw = agentic_runner.profile_kwargs({"url": "https://acme.example.com/j/1", "user_agent": "E-CareerBot/1.0"})
    assert kw["user_agent"] == "E-CareerBot/1.0" and kw["allowed_domains"] == ["acme.example.com", "*.acme.example.com"]
    with __import__("pytest").raises(RuntimeError):
        agentic_runner.profile_kwargs({"url": "https://acme.example.com/j/1"})


def test_agentic_accepts_a_clean_run():
    req = {"url": "https://acme.example.com/jobs/1", "robots_txt": "User-agent: *\nDisallow: /private", "user_agent": "Bot"}
    apply_url = "https://acme.example.com/apply/1"
    out = agentic_runner.run(req, FakeBroker(), _agent([req["url"], apply_url], json.dumps({"apply_url": apply_url})))
    assert out["apply_url"] == apply_url and out["evidence"]["seen_urls"] == [req["url"], apply_url]


def test_agentic_discards_a_run_that_left_the_site():
    req = {"url": "https://acme.example.com/jobs/1"}
    out = agentic_runner.run(req, FakeBroker(), _agent([req["url"], "https://evil.example.net/"], '{"apply_url": "https://evil.example.net/"}'))
    assert out["apply_url"] is None and "left the vacancy site" in out["evidence"]["error"]


def test_agentic_discards_a_run_that_robots_txt_disallows():
    req = {"url": "https://acme.example.com/jobs/1", "robots_txt": "User-agent: *\nDisallow: /private", "user_agent": "Bot"}
    out = agentic_runner.run(req, FakeBroker(), _agent([req["url"], "https://acme.example.com/private/x"], '{"apply_url": "https://acme.example.com/private/x"}'))
    assert out["apply_url"] is None and out["evidence"]["robots_violations"]


def test_serve_blocks_a_private_url_before_running_anything(monkeypatch):
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"url": "http://169.254.169.254/x"}) + "\n"))
    monkeypatch.setattr(sys, "__stdout__", out)
    called = []
    assert ai_runner_common.serve(lambda r, b: called.append(1)) == 1
    assert not called and json.loads(out.getvalue())["result"]["evidence"]["ssrf_blocked"] is True


def test_broker_round_trip():
    out = io.StringIO()
    broker = ai_runner_common.Broker(inp=io.StringIO(json.dumps({"llm_result": {"id": 1, "content": "hi"}}) + "\n"), out=out)
    assert broker.llm("sys", "prompt") == "hi"
    assert json.loads(out.getvalue())["llm"]["prompt"] == "prompt"
