"""O19-8.1 S2: scraper politeness layer."""
import multiprocessing
import threading
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest import mock

import pytest

from apps.scraper import politeness


class FakeResponse:
    def __init__(self, status_code=200, headers=None):
        self.status_code = status_code
        self.headers = headers or {}


@pytest.fixture
def clock(monkeypatch, settings, tmp_path):
    settings.SCRAPER_MIN_INTERVAL_SECONDS = 1.0
    settings.SCRAPER_SLOT_DIR = str(tmp_path / "slots")
    state = {"now": 100.0, "slept": []}

    def now():
        return state["now"]

    def sleep(seconds):
        state["slept"].append(round(seconds, 3))
        state["now"] += seconds

    monkeypatch.setattr(politeness, "_now", now)
    monkeypatch.setattr(politeness, "_sleep", sleep)
    politeness.reset()
    yield state
    politeness.reset()


def test_adds_user_agent_and_timeout(clock, settings):
    settings.SCRAPER_USER_AGENT = "TestBot/1"
    fn = mock.Mock(return_value=FakeResponse())
    politeness.call(fn, "https://boards-api.greenhouse.io/v1/boards/x/jobs")
    _, kwargs = fn.call_args
    assert kwargs["headers"]["User-Agent"] == "TestBot/1"
    assert kwargs["timeout"] == politeness.DEFAULT_TIMEOUT


def test_keeps_caller_headers_and_timeout(clock):
    fn = mock.Mock(return_value=FakeResponse())
    politeness.call(fn, "https://a.example.com/x", headers={"user-agent": "Own", "Accept": "application/json"}, timeout=5)
    _, kwargs = fn.call_args
    assert kwargs["headers"] == {"user-agent": "Own", "Accept": "application/json"}
    assert kwargs["timeout"] == 5


def test_same_host_waits_other_host_does_not(clock):
    fn = mock.Mock(return_value=FakeResponse())
    politeness.call(fn, "https://a.example.com/1")
    politeness.call(fn, "https://a.example.com/2")
    politeness.call(fn, "https://b.example.com/1")
    assert clock["slept"] == [1.0]


def test_no_wait_after_the_gap(clock):
    fn = mock.Mock(return_value=FakeResponse())
    politeness.call(fn, "https://a.example.com/1")
    clock["now"] += 5
    politeness.call(fn, "https://a.example.com/2")
    assert clock["slept"] == []


def test_retries_429_with_retry_after_then_succeeds(clock):
    fn = mock.Mock(side_effect=[FakeResponse(429, {"Retry-After": "7"}), FakeResponse(200)])
    resp = politeness.call(fn, "https://a.example.com/1")
    assert resp.status_code == 200
    assert fn.call_count == 2
    assert 7.0 in clock["slept"]


def test_retry_after_is_capped_and_retries_are_bounded(clock):
    fn = mock.Mock(return_value=FakeResponse(503, {"Retry-After": "3600"}))
    resp = politeness.call(fn, "https://a.example.com/1")
    assert resp.status_code == 503
    assert fn.call_count == politeness.MAX_RETRIES + 1
    assert max(clock["slept"]) == politeness.RETRY_AFTER_CAP


@pytest.mark.parametrize("code", [200, 404, 500])
def test_other_statuses_are_not_retried(clock, code):
    fn = mock.Mock(return_value=FakeResponse(code))
    assert politeness.call(fn, "https://a.example.com/1").status_code == code
    assert fn.call_count == 1


def test_errors_reach_the_caller(clock):
    fn = mock.Mock(side_effect=TimeoutError("slow"))
    with pytest.raises(TimeoutError):
        politeness.call(fn, "https://a.example.com/1")


def test_connector_sends_bot_user_agent(clock, settings):
    settings.SCRAPER_USER_AGENT = "TestBot/2"
    from apps.scraper.ats import greenhouse
    fake = FakeResponse(200)
    fake.json = lambda: {"jobs": []}
    fake.raise_for_status = lambda: None
    with mock.patch("apps.scraper.ats.greenhouse.requests.get", return_value=fake) as get:
        greenhouse.fetch_greenhouse_jobs("acme")
    _, kwargs = get.call_args
    assert kwargs["headers"]["User-Agent"] == "TestBot/2"


def test_parallel_threads_get_unique_slots_at_least_a_gap_apart(clock, monkeypatch):
    monkeypatch.setattr(politeness, "_now", lambda: 100.0)  # all threads see the same instant
    results = []
    barrier = threading.Barrier(12)

    def worker():
        barrier.wait()
        results.append(politeness._reserve_slot("a.example.com"))

    threads = [threading.Thread(target=worker) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    slots = sorted(results)
    assert len(slots) == 12 and len(set(slots)) == 12
    assert all(b - a >= 1.0 - 1e-9 for a, b in zip(slots, slots[1:]))


def test_second_process_sees_the_first_reservation(clock, monkeypatch):
    monkeypatch.setattr(politeness, "_now", lambda: 100.0)
    first = politeness._reserve_slot("a.example.com")
    politeness._last_call.clear()  # a new process has no memory, only the lock file
    assert politeness._reserve_slot("a.example.com") == first + 1.0


def _child_reserve(queue):
    queue.put(politeness._reserve_slot("a.example.com"))


@pytest.mark.skipif("fork" not in multiprocessing.get_all_start_methods(), reason="needs fork")
def test_separate_processes_get_unique_slots_a_gap_apart(clock, monkeypatch, settings):
    settings.SCRAPER_MIN_INTERVAL_SECONDS = 0.05
    monkeypatch.setattr(politeness, "_now", lambda: 100.0)  # same instant in every process
    ctx = multiprocessing.get_context("fork")
    queue = ctx.Queue()
    procs = [ctx.Process(target=_child_reserve, args=(queue,)) for _ in range(4)]
    for p in procs:
        p.start()
    slots = sorted(queue.get(timeout=20) for _ in procs)
    for p in procs:
        p.join(timeout=20)
    assert len(set(slots)) == 4
    assert all(b - a >= 0.05 - 1e-9 for a, b in zip(slots, slots[1:]))


def test_symlinked_slot_dir_falls_back_with_one_warning(clock, settings, tmp_path, caplog):
    target = tmp_path / "real"
    target.mkdir(mode=0o700)
    link = tmp_path / "link"
    link.symlink_to(target)
    settings.SCRAPER_SLOT_DIR = str(link)
    fn = mock.Mock(return_value=FakeResponse())
    # The "apps" logger has propagate=False (settings LOGGING), so caplog's root
    # handler never sees it; attach the capture handler to the logger itself.
    politeness.logger.addHandler(caplog.handler)
    try:
        with caplog.at_level("WARNING", logger=politeness.logger.name):
            politeness.call(fn, "https://a.example.com/1")
            politeness.call(fn, "https://a.example.com/2")
    finally:
        politeness.logger.removeHandler(caplog.handler)
    assert clock["slept"] == [1.0]  # per-process gap still applies
    assert list(target.iterdir()) == []
    assert len([r for r in caplog.records if "scraper_slot_dir_unusable" in r.getMessage()]) == 1


def test_open_slot_dir_falls_back(clock, settings, tmp_path):
    open_dir = tmp_path / "open"
    open_dir.mkdir()
    open_dir.chmod(0o777)
    settings.SCRAPER_SLOT_DIR = str(open_dir)
    assert politeness._reserve_shared("a.example.com", 1.0, 100.0) is None


def test_stale_future_slot_does_not_cause_a_long_sleep(clock):
    politeness._reserve_slot("a.example.com")
    path = politeness._slot_path("a.example.com")
    with open(path, "w") as fh:
        fh.write(repr(clock["now"] + 3000))
    politeness._last_call.clear()
    politeness.call(mock.Mock(return_value=FakeResponse()), "https://a.example.com/1")
    assert clock["slept"] == []


def test_http_date_retry_after(clock):
    when = datetime.now(timezone.utc) + timedelta(seconds=10)
    fn = mock.Mock(side_effect=[FakeResponse(429, {"Retry-After": format_datetime(when, usegmt=True)}), FakeResponse(200)])
    assert politeness.call(fn, "https://a.example.com/1").status_code == 200
    assert any(7.0 < s <= 10.0 for s in clock["slept"])


def test_past_http_date_uses_the_gap(clock):
    fn = mock.Mock(side_effect=[FakeResponse(429, {"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}), FakeResponse(200)])
    assert politeness.call(fn, "https://a.example.com/1").status_code == 200
    assert clock["slept"] == [1.0]


@pytest.mark.parametrize("raw", ["nan", "inf", "-5", "soon", ""])
def test_bad_retry_after_uses_the_gap(clock, raw):
    fn = mock.Mock(side_effect=[FakeResponse(429, {"Retry-After": raw}), FakeResponse(200)])
    assert politeness.call(fn, "https://a.example.com/1").status_code == 200
    assert clock["slept"] == [1.0]
