"""Optional tier-4 (AI extraction) and tier-5 (agentic) runners: parent side (03-scraping task 8).

Only job: find the apply URL of ONE known vacancy page (`locate_apply_url`). Nothing here discovers sources or
bulk-extracts jobs. Each tier is an out-of-process runner (extraction_runners/) behind its own switch, default OFF:

    scraper_tier4_ai          ScrapeGraphAI on the page text and links this module fetched
    scraper_tier5_agentic     Browser Use, last resort, one vacancy host only

What this module enforces, whatever the runner does:
- the switch is on, a runner command is configured, and today's per-tier quota is not used up;
- the vacancy URL passes the SSRF guard and robots.txt/politeness (compliance.fetch_allowed);
- the page is fetched with apps.core.safe_fetch (SSRF check on every hop, size cap);
- every model call the runner asks for is answered through apps.intelligence.gateway, with a call cap;
- the returned URL must be a link that really appeared on the page (tier 4) or one the browser visited (tier 5),
  must pass the SSRF guard, must not be a blocked aggregator, and must not look like a login or captcha page.
A failure of any kind returns apply_url=None with the reason; it never raises into the scraping pipeline.
"""
import json
import logging
import os
import queue
import re
import signal
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import urljoin, urlparse

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

MAX_PAGE_BYTES = 1024 * 1024
MAX_LINKS = 300
MAX_RUNNER_BYTES = 256 * 1024
# Whole path segments or host labels, never substrings ("/assets" and "/ssone" are not an SSO page).
_LOGIN_HINTS = {"login", "log-in", "signin", "sign-in", "sso", "captcha", "challenge", "auth"}


@dataclass(frozen=True)
class TierConfig:
    tier: int
    flag: str
    cmd_setting: str
    quota_setting: str
    default_quota: int
    max_llm_calls: int
    timeout: int


TIERS = {
    4: TierConfig(4, "scraper_tier4_ai", "SCRAPER_TIER4_RUNNER_CMD", "SCRAPER_TIER4_DAILY_QUOTA", 200, 3, 90),
    5: TierConfig(5, "scraper_tier5_agentic", "SCRAPER_TIER5_RUNNER_CMD", "SCRAPER_TIER5_DAILY_QUOTA", 20, 15, 240),
}


@dataclass
class ApplyUrlResult:
    apply_url: Optional[str]
    tier: int
    error: str = ""
    evidence: dict = field(default_factory=dict)


def _runner_cmd(cfg: TierConfig) -> list:
    return [c for c in (getattr(settings, cfg.cmd_setting, None) or []) if c]


def enabled(tier: int) -> bool:
    from apps.core.flags import is_enabled

    return tier in TIERS and is_enabled(TIERS[tier].flag, default=False)


def _take_quota(cfg: TierConfig) -> bool:
    """Count one run against today's quota; False when the quota is used up."""
    limit = int(getattr(settings, cfg.quota_setting, cfg.default_quota))
    key = f"scraper:ai_runner:{cfg.tier}:{timezone.now().date().isoformat()}"
    cache.add(key, 0, 86400)
    return cache.incr(key) <= limit


class _PageParser(HTMLParser):
    """Visible text and links of a page; scripts, styles and templates are dropped."""

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.text, self.links, self._skip, self._href = base, [], [], 0, None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template", "noscript"):
            self._skip += 1
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            self._href = urljoin(self.base, href.strip()) if href.strip() else None
            if self._href and self._href.startswith(("http://", "https://")) and len(self.links) < MAX_LINKS:
                self.links.append({"href": self._href, "text": ""})
            else:
                self._href = None

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template", "noscript") and self._skip:
            self._skip -= 1
        elif tag == "a":
            self._href = None

    def handle_data(self, data):
        if self._skip or not data.strip():
            return
        self.text.append(data.strip())
        if self._href and self.links:
            self.links[-1]["text"] = (self.links[-1]["text"] + " " + data.strip()).strip()[:120]


def parse_page(html: str, base: str) -> dict:
    parser = _PageParser(base)
    parser.feed(html)
    return {"page_text": " ".join(parser.text)[:20_000], "links": parser.links}


def _gateway_answer(cfg: TierConfig, call: dict) -> str:
    from apps.intelligence import gateway
    from apps.intelligence.llm_plugin import LLMRequest

    resp = gateway.generate(
        LLMRequest(prompt=str(call.get("prompt", ""))[:40_000], system_prompt=str(call.get("system", ""))[:8_000],
                   max_tokens=min(int(call.get("max_tokens") or 512), 1024), temperature=0.0,
                   operation=cfg.flag, task="fast"),
        feature=cfg.flag,
    )
    return resp.content


def _prepare_cmd(cmd: list) -> tuple:
    """For a `docker run` command: add --rm and a unique --name (unless set) so the container can be killed by
    name and never lingers. Returns (cmd, container name or None)."""
    cmd = list(cmd)
    if os.path.basename(cmd[0]) != "docker" or "run" not in cmd:
        return cmd, None
    at = cmd.index("run") + 1
    name = next((cmd[i + 1] for i, c in enumerate(cmd[:-1]) if c == "--name"), None)
    if name is None:
        name = f"usam-runner-{uuid.uuid4().hex[:12]}"
        cmd[at:at] = ["--name", name]
    if "--rm" not in cmd:
        cmd.insert(at, "--rm")
    return cmd, name


def _kill_tree(proc, container: Optional[str]) -> None:
    """Kill the runner's whole process group, and the container by name when it runs in Docker."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    if container:
        try:
            subprocess.run(["docker", "kill", container], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env={"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")}, timeout=15)
        except (OSError, subprocess.SubprocessError):
            logger.warning("ai_runner_container_kill_failed name=%s", container)
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        logger.warning("ai_runner_wait_timeout pid=%s", proc.pid)


def run_brokered(cmd: list, request: dict, answer, *, max_llm_calls: int, timeout: int) -> dict:
    """Start the runner, send the request line, answer its model calls with `answer(call) -> str`, return the
    runner's result dict. Raises RuntimeError on timeout, oversize output, too many model calls or a crash."""
    cmd, container = _prepare_cmd(cmd)
    # The runner holds no secret: PATH only (no database URL, cloud keys or secret key), and its own session so
    # the whole process tree (Chromium, helpers) can be killed together.
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                            env={"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")},
                            start_new_session=True)
    lines: "queue.Queue[Optional[str]]" = queue.Queue()

    def _pump():
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=_pump, daemon=True).start()
    deadline, calls, total = time.monotonic() + timeout, 0, 0
    try:
        proc.stdin.write(json.dumps(request) + "\n")
        proc.stdin.flush()
        while True:
            try:
                line = lines.get(timeout=max(deadline - time.monotonic(), 0.01))
            except queue.Empty:
                raise RuntimeError("runner timed out")
            if line is None:
                raise RuntimeError("runner exited without a result")
            total += len(line)
            if total > MAX_RUNNER_BYTES:
                raise RuntimeError("runner output too large")
            try:
                msg = json.loads(line)
            except ValueError:
                continue  # stray library output
            if "result" in msg:
                return msg["result"] if isinstance(msg["result"], dict) else {}
            if "llm" in msg:
                calls += 1
                if calls > max_llm_calls:
                    raise RuntimeError("runner exceeded its model call cap")
                try:
                    reply = {"llm_result": {"id": msg["llm"].get("id"), "content": answer(msg["llm"])}}
                except Exception as exc:  # noqa: BLE001 - budget, not configured, provider errors: tell the runner
                    reply = {"llm_error": type(exc).__name__}
                proc.stdin.write(json.dumps(reply) + "\n")
                proc.stdin.flush()
    finally:
        _kill_tree(proc, container)


def _related_host(a: str, b: str) -> bool:
    """Same host, or one is a subdomain of the other (careers.acme.com and acme.com)."""
    a, b = a.lower().removeprefix("www."), b.lower().removeprefix("www.")
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def _is_approved_ats_host(host: str) -> bool:
    from apps.verification.models import ApprovedATS

    host = host.lower()
    return any(host == d.lower() or host.endswith("." + d.lower())
               for d in ApprovedATS.objects.filter(is_active=True).values_list("domain", flat=True) if d)


def _acceptable_apply_url(url: str, vacancy_url: str = "") -> Optional[str]:
    """Reason the URL is rejected, or None when it is fine. The link must stay on the vacancy's site (or a
    subdomain of it) or be on an approved ATS host, so an injected off-site link is never taken."""
    from apps.scraper.pipeline.ssrf_guard import validate_url_safe
    from apps.scraper.pipeline.url_resolver import is_direct_company_url

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return "not an http(s) link"
    segments = {s for s in re.split(r"[/]+", (parsed.path or "").lower()) if s}
    labels = set((parsed.hostname or "").lower().split("."))
    if (segments | labels) & _LOGIN_HINTS:
        return "looks like a login or captcha page"
    safety = validate_url_safe(url)
    if not safety.safe:
        return f"blocked by SSRF guard: {safety.reason}"
    if not is_direct_company_url(url):
        return "not a direct company or ATS link"
    host = parsed.hostname or ""
    if not _related_host(host, urlparse(vacancy_url).hostname or "") and not _is_approved_ats_host(host):
        return "apply link is on a different site than the vacancy"
    return None


def locate_apply_url(*, vacancy_url: str, title: str = "", company: str = "", tier: int = 4,
                     answer=None, runner_cmd: Optional[list] = None) -> ApplyUrlResult:
    """Find the apply URL of the vacancy at `vacancy_url`. `answer` and `runner_cmd` are test seams."""
    cfg = TIERS.get(tier)
    if cfg is None:
        return ApplyUrlResult(None, tier, "unknown tier")
    if not enabled(tier):
        return ApplyUrlResult(None, tier, "switch_off")
    cmd = runner_cmd or _runner_cmd(cfg)
    if not cmd:
        return ApplyUrlResult(None, tier, "runner_not_configured")
    try:
        return _locate(cfg, cmd, vacancy_url, title, company, answer or (lambda call: _gateway_answer(cfg, call)))
    except Exception as exc:  # noqa: BLE001 - never raise into the scraping pipeline
        logger.warning("ai_runner_failed tier=%s error=%s", tier, type(exc).__name__)
        return ApplyUrlResult(None, tier, f"{type(exc).__name__}: {str(exc)[:200]}")


def _egress_refusal(cmd: list) -> Optional[str]:
    """Tier 5 drives a real browser whose own requests (redirects, subresources) are not SSRF-checked here, so it
    runs only in a container on the egress-restricted Docker network (private ranges and metadata blocked by the
    network policy). Returns why it must not run, or None when that network is named in the command and exists."""
    required = getattr(settings, "SCRAPER_TIER5_NETWORK", "usam-egress-only")
    if os.path.basename(cmd[0]) != "docker" or "run" not in cmd:
        return "tier5_requires_docker_egress_network"
    net = next((cmd[i + 1] for i, c in enumerate(cmd[:-1]) if c in ("--network", "--net")), None)
    if net != required:
        return "tier5_requires_docker_egress_network"
    try:
        found = subprocess.run(["docker", "network", "inspect", required], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                               timeout=15).returncode == 0
    except (OSError, subprocess.SubprocessError):
        found = False
    return None if found else "tier5_egress_network_missing"


def _locate(cfg, cmd, vacancy_url, title, company, answer) -> ApplyUrlResult:
    from apps.core.safe_fetch import safe_fetch
    from apps.scraper import compliance, politeness
    from apps.scraper.pipeline.ssrf_guard import validate_url_safe

    tier = cfg.tier
    if not validate_url_safe(vacancy_url).safe:
        return ApplyUrlResult(None, tier, "vacancy url blocked by SSRF guard")
    if not compliance.fetch_allowed(vacancy_url):
        return ApplyUrlResult(None, tier, "robots.txt does not allow this url")
    if not _take_quota(cfg):
        return ApplyUrlResult(None, tier, "daily_quota_used")

    if tier == 5:
        refusal = _egress_refusal(cmd)
        if refusal:
            return ApplyUrlResult(None, tier, refusal)

    request = {"url": vacancy_url, "title": title, "company": company}
    seen: set = set()
    if tier == 4:
        page = safe_fetch(vacancy_url, method="GET", timeout=15, allow_http=True, read_body=True,
                          max_size=MAX_PAGE_BYTES)
        if not page.is_live:
            return ApplyUrlResult(None, tier, f"page fetch failed: {page.status_code}")
        parsed = parse_page(page.content.decode("utf-8", errors="replace"), page.final_url or vacancy_url)
        request.update(parsed)
        seen = {link["href"] for link in parsed["links"]}
    else:
        request.update(max_steps=12, user_agent=politeness._user_agent(), robots_txt=_robots_text(vacancy_url))

    result = run_brokered(cmd, request, answer, max_llm_calls=cfg.max_llm_calls, timeout=cfg.timeout)
    evidence = dict(result.get("evidence") or {})
    if tier == 5:
        seen = set(evidence.get("seen_urls") or [])
    url = result.get("apply_url")
    if not url:
        return ApplyUrlResult(None, tier, str(evidence.get("error") or "no apply link found"), evidence)
    if url not in seen:
        return ApplyUrlResult(None, tier, "apply link was not on the page", evidence)
    reason = _acceptable_apply_url(url, vacancy_url)
    if reason:
        return ApplyUrlResult(None, tier, reason, evidence)
    return ApplyUrlResult(url, tier, "", evidence)


def _robots_text(url: str) -> str:
    from apps.core.safe_fetch import safe_fetch

    parts = urlparse(url)
    try:
        res = safe_fetch(f"{parts.scheme}://{parts.netloc}/robots.txt", method="GET", timeout=10, allow_http=True,
                         read_body=True, max_size=512 * 1024)
        return res.content.decode("utf-8", errors="replace") if res.status_code == 200 else ""
    except Exception:  # noqa: BLE001 - no robots text means nothing to enforce after the run
        return ""
