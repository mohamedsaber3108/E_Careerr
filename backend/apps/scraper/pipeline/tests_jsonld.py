import json
from types import SimpleNamespace

from apps.scraper.pipeline.jsonld import extract_job_postings
from apps.scraper.strategy_router import StrategyRouter

BASE = "https://acme.example/careers/"


def page(*blocks):
    scripts = "".join(f'<script type="application/ld+json">{b}</script>' for b in blocks)
    return f"<html><head>{scripts}</head><body>x</body></html>"


def posting(**kw):
    d = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Engineer"}
    d.update(kw)
    return d


def test_single_object_full_mapping():
    p = posting(
        description="<p>Build &amp; ship</p>",
        datePosted="2026-11-01", validThrough="2026-12-31T00:00:00Z",
        employmentType=["FULL_TIME"], directApply=True,
        jobLocationType="TELECOMMUTE",
        hiringOrganization={"@type": "Organization", "name": "Acme", "sameAs": "https://acme.example"},
        jobLocation={"address": {"addressLocality": "Cairo", "addressRegion": "Cairo", "addressCountry": "EG"}},
        url="https://acme.example/jobs/1",
    )
    (job,) = extract_job_postings(page(json.dumps(p)), BASE)
    assert job["title"] == "Engineer"
    assert job["description"] == "<p>Build &amp; ship</p>"  # raw kept
    assert job["expires_at"] == "2026-12-31T00:00:00Z"
    assert job["posted_at"] == "2026-11-01"
    assert job["employment_type"] == "full_time"
    assert job["company_name"] == "Acme" and job["company_url"] == "https://acme.example"
    assert (job["city"], job["region"], job["country"]) == ("Cairo", "Cairo", "EG")
    assert job["remote_type"] == "remote"
    assert job["direct_apply"] is True
    assert job["apply_url"] == "https://acme.example/jobs/1"


def test_list_of_postings():
    blob = json.dumps([posting(title="A"), posting(title="B")])
    assert [j["title"] for j in extract_job_postings(page(blob), BASE)] == ["A", "B"]


def test_graph():
    blob = json.dumps({"@context": "https://schema.org",
                       "@graph": [{"@type": "WebSite", "name": "s"}, posting(title="G")]})
    assert [j["title"] for j in extract_job_postings(page(blob), BASE)] == ["G"]


def test_item_list_nested():
    blob = json.dumps({"@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "item": posting(title="N1")},
        {"@type": "ListItem", "position": 2, "item": posting(title="N2")},
    ]})
    assert [j["title"] for j in extract_job_postings(page(blob), BASE)] == ["N1", "N2"]


def test_malformed_skipped_valid_kept():
    html = page("{not json", json.dumps(posting(title="Ok")))
    assert [j["title"] for j in extract_job_postings(html, BASE)] == ["Ok"]


def test_no_jsonld_returns_empty():
    assert extract_job_postings("<html><body>hi</body></html>", BASE) == []
    assert extract_job_postings("", BASE) == []
    assert extract_job_postings(page(json.dumps({"@type": "Organization"})), BASE) == []


def test_salary_absent_stays_absent():
    (job,) = extract_job_postings(page(json.dumps(posting())), BASE)
    assert "salary_min" not in job and "salary_max" not in job
    assert job["direct_apply"] is False
    assert job["remote_type"] == ""


def test_salary_present_mapped():
    p = posting(baseSalary={"currency": "EGP", "value": {"minValue": 20000, "maxValue": 30000, "unitText": "MONTH"}})
    (job,) = extract_job_postings(page(json.dumps(p)), BASE)
    assert (job["salary_min"], job["salary_max"], job["salary_currency"]) == (20000, 30000, "EGP")
    assert job["salary_period"] == "month"


def test_relative_url_resolved_and_page_fallback():
    (a,) = extract_job_postings(page(json.dumps(posting(url="/jobs/42"))), BASE)
    assert a["apply_url"] == "https://acme.example/jobs/42"
    (b,) = extract_job_postings(page(json.dumps(posting())), BASE)
    assert b["apply_url"] == BASE
    c = posting(applicationContact={"url": "apply/7"})
    (c1,) = extract_job_postings(page(json.dumps(c)), BASE)
    assert c1["apply_url"] == "https://acme.example/careers/apply/7"


def test_arabic_title_and_escaped_entities():
    blob = json.dumps(posting(title="مهندس برمجيات &amp; بيانات"), ensure_ascii=False)
    (job,) = extract_job_postings(page(blob), BASE)
    assert job["title"] == "مهندس برمجيات & بيانات"


def test_router_runs_jsonld_first_and_falls_through():
    src = SimpleNamespace(slug="acme", ats_platform="", type="scraper", requires_playwright=False)
    adaptive_calls = []

    def adaptive(s):
        adaptive_calls.append(s)
        return [{"title": "heuristic"}]

    html_hit = page(json.dumps(posting(title="LD")))
    r = StrategyRouter(lambda p, s: [], adaptive_runner=adaptive,
                       page_fetcher=lambda s: (html_hit, BASE))
    jobs, _ = r.run(src)
    assert [j["title"] for j in jobs] == ["LD"] and not adaptive_calls

    r = StrategyRouter(lambda p, s: [], adaptive_runner=adaptive,
                       page_fetcher=lambda s: ("<html></html>", BASE))
    jobs, _ = r.run(src)
    assert jobs == [{"title": "heuristic"}]

    def boom(s):
        raise RuntimeError("net")

    r = StrategyRouter(lambda p, s: [], adaptive_runner=adaptive, page_fetcher=boom)
    jobs, _ = r.run(src)
    assert jobs == [{"title": "heuristic"}]
