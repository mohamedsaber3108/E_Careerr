"""Guard: no new direct outbound HTTP call in scraper, verification or intelligence code.

Third-party fetches must go through `apps.core.safe_fetch` (SSRF guard on every hop) and, for connectors,
`apps.scraper.politeness.call` (per-host spacing, honest User-Agent). A file that makes a direct call
must be on the allowlist below with the reason it is acceptable. Comments and string literals are ignored.
Same idea as the single-AI-gateway guard: adding a call means adding a reviewed line here.
"""
import io
import re
import tokenize
from pathlib import Path

APPS = Path(__file__).resolve().parents[1]
SCAN = ("scraper", "verification", "intelligence")
CALL = re.compile(
    r"\b(requests\.(get|post|put|patch|delete|head|request|Session)|httpx\.(get|post|put|patch|delete|head|request|"
    r"stream|Client|AsyncClient)|urllib\.request|urlopen\(|aiohttp|socket\.create_connection|\.goto\(|"
    r"\bStealthyFetcher\b|\bFetcher\s*\(|\bFetcher\.(get|fetch))"
    r"|^\s*(import|from)\s+(requests|httpx|aiohttp|urllib\.request)\b",
    re.M)

# file (relative to apps/) -> why a direct call is acceptable there
ALLOW = {
    "scraper/change_detection.py": "talks to our own changedetection.io service (admin-configured base URL), not a third party",
    "scraper/management/commands/import_companies.py": "one fixed public URL, called through politeness.call",
    "scraper/extraction_runners/scrapling_runner.py": "out-of-process runner with its own ssrf_guard and URL validation",
    "intelligence/adaptive_scraper.py": "Scrapling fetchers, always after _guard() (ssrf_guard + politeness)",
    "intelligence/gateway/providers.py": "the single AI gateway; its URLs are admin-configured provider endpoints",
    "intelligence/tool_registry.py": "one fixed first-party URL (edu.usamif.com)",
    "verification/stages/domain_verifier.py": "TLS check; the address is validated by safe_fetch._resolve_and_validate first",
}
ATS_DIR = "scraper/ats/"  # every connector calls through politeness.call(requests.<verb>, ...)


def _is_test(path: Path) -> bool:
    return path.name.startswith(("test_", "tests_")) or "tests" in path.parts or path.name == "conftest.py"


def _code_only(source: str) -> str:
    """Source with comments and string literals blanked out (line structure kept)."""
    lines = source.splitlines()
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return source
    for t in toks:
        if t.type not in (tokenize.COMMENT, tokenize.STRING):
            continue
        (sr, sc), (er, ec) = t.start, t.end
        for r in range(sr, er + 1):
            line = lines[r - 1]
            a = sc if r == sr else 0
            b = ec if r == er else len(line)
            lines[r - 1] = line[:a] + " " * (b - a) + line[b:]
    return "\n".join(lines)


def _hits() -> dict:
    found = {}
    for d in SCAN:
        for path in sorted((APPS / d).rglob("*.py")):
            if _is_test(path):
                continue
            code = _code_only(path.read_text(encoding="utf-8"))
            lines = [(i, ln.strip()) for i, ln in enumerate(code.splitlines(), 1) if CALL.search(ln)]
            if lines:
                found[path.relative_to(APPS).as_posix()] = lines
    return found


def test_no_direct_outbound_call_outside_the_allowlist():
    unexpected = {}
    for rel, lines in _hits().items():
        if rel in ALLOW:
            continue
        if rel.startswith(ATS_DIR):
            continue
        unexpected[rel] = lines
    assert not unexpected, (
        "Direct outbound HTTP call outside the helper modules. Use apps.core.safe_fetch.safe_fetch "
        "(SSRF guard) and apps.scraper.politeness, or add the file to ALLOW with a reason:\n"
        + "\n".join(f"  {rel}:{i}: {ln}" for rel, ls in unexpected.items() for i, ln in ls))


def test_allowlist_has_no_stale_entries():
    hits = _hits()
    stale = [rel for rel in ALLOW if rel not in hits]
    assert not stale, f"Allowlisted files with no direct call any more (remove them): {stale}"


def test_every_ats_connector_goes_through_politeness():
    bad = []
    for rel, lines in _hits().items():
        if not rel.startswith(ATS_DIR):
            continue
        text = (APPS / rel).read_text(encoding="utf-8")
        if "politeness.call(" not in text:
            bad.append(rel)
        for i, ln in lines:
            if ln.startswith(("import ", "from ")):
                continue  # the import itself is not a call
            window = "\n".join(text.splitlines()[max(i - 3, 0):i + 1])
            if "politeness.call" not in window:
                bad.append(f"{rel}:{i}")
    assert not bad, f"ATS connector calls that skip politeness.call: {bad}"


def test_guard_detects_a_new_call(tmp_path):
    code = _code_only('"""requests.get in a docstring"""\n# requests.get in a comment\nx = 1\n')
    assert not CALL.search(code)
    assert CALL.search(_code_only("import requests\nr = requests.get(url)\n"))
    assert CALL.search(_code_only("import httpx\nhttpx.Client()\n"))
    assert CALL.search(_code_only("    import requests as http_requests\n"))
