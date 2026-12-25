"""The cache of the session provider: a fresh reply, a stale one that is refreshed in the background, a failed refresh."""
import json
import os
import sys
import threading
from pathlib import Path

import pytest

from taskgraph_app.providers import CACHE_SECONDS, STALE_SECONDS, ProviderError, ProviderRunner, Registration

FAKE = Path(__file__).resolve().parent / "fake_provider.py"
ENV = {"PATH": os.environ["PATH"]}


class Provider:
    """One registered fake provider and a runner whose clock the test moves."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.now = 100.0
        self.runner = ProviderRunner(clock=lambda: self.now)
        self.reg = Registration("p", str(folder), (sys.executable, str(FAKE), str(folder)), None)
        self.set()

    def set(self, **config):
        (self.folder / "provider.json").write_text(json.dumps(config))

    def hold(self, on=True):
        """While on, a provider run does not end."""
        (self.folder / "hold").touch() if on else (self.folder / "hold").unlink()

    def fetch(self, *ids):
        """The mark of the reply: which configuration of the provider it came from."""
        return self.runner.fetch(self.reg, list(ids or [1]), ENV)["tasks"]["1"]["mark"]

    def answer(self, mark, **more):
        self.set(sessions={"1": {"mark": mark}}, **more)

    def settle(self):
        for thread in list(self.runner.refreshing.values()):
            thread.join(timeout=20)
        assert not self.runner.refreshing

    def calls(self):
        path = self.folder / "provider-calls.jsonl"
        return len(path.read_text().splitlines()) if path.exists() else 0


@pytest.fixture
def provider(tmp_path):
    p = Provider(tmp_path)
    p.answer("first")
    assert p.fetch() == "first"
    yield p
    (tmp_path / "hold").unlink(missing_ok=True)


def test_a_fresh_reply_is_served_and_nothing_runs(provider):
    provider.answer("second")
    provider.now += CACHE_SECONDS - 0.1
    assert provider.fetch() == "first" and not provider.runner.refreshing and provider.calls() == 1


def test_a_stale_reply_is_served_at_once_and_refreshed_once(provider):
    provider.answer("second", manager={"online": True})
    provider.now += CACHE_SECONDS
    provider.hold()
    assert [provider.fetch(), provider.fetch()] == ["first", "first"]  # neither waits for the held run
    assert len(provider.runner.refreshing) == 1
    provider.hold(False)
    provider.settle()
    assert provider.fetch() == "second" and provider.calls() == 2
    assert provider.runner.manager_of("p")["online"] is True


def test_concurrent_stale_requests_start_one_run(provider):
    provider.answer("second")
    provider.now += CACHE_SECONDS
    provider.hold()
    seen = []
    threads = [threading.Thread(target=lambda: seen.append(provider.fetch())) for _ in range(8)]
    [t.start() for t in threads]
    [t.join(timeout=20) for t in threads]
    provider.hold(False)
    provider.settle()
    assert seen == ["first"] * 8 and provider.calls() == 2


def test_two_task_sets_polled_in_turn_are_each_refreshed_one_process_at_a_time(provider):
    assert provider.fetch(1, 2) == "first"
    for mark in ("second", "third"):
        provider.answer(mark, sleep=0.2)
        provider.now += CACHE_SECONDS
        provider.fetch()
        provider.fetch(1, 2)  # while the run for the first set is in progress
        assert len(provider.runner.refreshing) == 2
        provider.settle()
        assert [provider.fetch(), provider.fetch(1, 2)] == [mark, mark]
    runs = sorted((json.loads(line) for line in (provider.folder / "provider-calls.jsonl").read_text().splitlines()), key=lambda r: r["start"])
    assert len(runs) == 6 and all(later["start"] >= earlier["end"] for earlier, later in zip(runs, runs[1:]))


def test_a_late_failure_is_recorded_before_the_next_run_of_the_project_starts(provider, monkeypatch):
    provider.now += CACHE_SECONDS
    provider.set(mode="exit1")
    held = []
    record = provider.runner.record_failure

    def watched(*args):
        held.append(provider.runner.lock_for("p").locked())
        record(*args)

    monkeypatch.setattr(provider.runner, "record_failure", watched)
    provider.fetch()
    provider.settle()
    assert held == [True]


def test_a_reply_that_is_too_old_runs_in_the_request(provider):
    provider.answer("second")
    provider.now += STALE_SECONDS
    assert provider.fetch() == "second" and not provider.runner.refreshing


def test_a_failed_background_run_reaches_the_next_request_and_a_later_one_recovers(provider):
    provider.set(mode="exit1")
    provider.now += CACHE_SECONDS
    assert provider.fetch() == "first"
    provider.settle()
    with pytest.raises(ProviderError, match="provider failed: boom: the provider broke"):
        provider.fetch()
    with pytest.raises(ProviderError, match="boom"):  # the stale reply is gone: this one ran the provider
        provider.fetch()
    assert provider.calls() == 3
    provider.answer("back")
    assert provider.fetch() == "back"


def test_an_unexpected_error_in_the_background_run_is_kept_too(provider, monkeypatch, capsys):
    provider.now += CACHE_SECONDS

    def broken(*args):
        raise RuntimeError("bug")

    monkeypatch.setattr(provider.runner, "run", broken)
    assert provider.fetch() == "first"
    provider.settle()
    with pytest.raises(ProviderError, match="see the log"):
        provider.fetch()
    assert "RuntimeError" in capsys.readouterr().err
