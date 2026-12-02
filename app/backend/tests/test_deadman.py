"""Tests for the dead-man switch (audit §10 KROK 4).

The failure this guards against cannot be caught by anything inside the account:
if the region or the account goes away, no exception is thrown, no metric moves,
and every CloudWatch alarm we own stays green because it is gone too. Silence is
indistinguishable from health. So the tests here are mostly about the two
properties that make an outside-in signal trustworthy:

* the ping can never break the bot (a monitoring outage must not become a
  trading outage);
* the absence of configuration is not an error — most people running this code
  will not have a dead-man service, and the bot must trade perfectly well anyway.

Plus the one that is easy to get backwards: a HALT must ping the *failure*
endpoint. A halted channel returns 200, keeps being invoked and moves no error
metric, so the firing of the kill switch is otherwise invisible from outside.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backend.paper_trading import bot as bot_module
from app.backend.paper_trading import deadman
from app.backend.paper_trading import kraken_paper_handler as kph
from app.backend.tests.test_paper_bot import MemoryStore


class Recorder:
    """A requests-like object that records what it was asked to fetch."""

    def __init__(self, explode=False):
        self.calls = []
        self.explode = explode

    def get(self, url, timeout=None):
        self.calls.append((url, timeout))
        if self.explode:
            raise ConnectionError("the monitoring service is down")
        return object()


# ------------------------------------------------------------------ the ping --
def test_no_url_means_the_feature_is_simply_off():
    rec = Recorder()
    assert deadman.ping("", session=rec) is False
    assert deadman.ping(None, session=rec) is False
    assert rec.calls == []


def test_a_healthy_run_pings_the_plain_url():
    rec = Recorder()
    assert deadman.ping("https://hc.example/abc", session=rec) is True
    assert rec.calls[0][0] == "https://hc.example/abc"


def test_a_halt_pings_the_failure_endpoint():
    """The kill switch firing is invisible from outside AWS unless it is said."""
    rec = Recorder()
    deadman.ping("https://hc.example/abc", failed=True, session=rec)
    assert rec.calls[0][0] == "https://hc.example/abc/fail"


def test_a_trailing_slash_does_not_produce_a_double_slash():
    rec = Recorder()
    deadman.ping("https://hc.example/abc/", failed=True, session=rec)
    assert rec.calls[0][0] == "https://hc.example/abc/fail"


def test_a_dead_monitoring_service_cannot_break_the_bot():
    """The whole point: this call is not allowed to propagate anything."""
    rec = Recorder(explode=True)
    assert deadman.ping("https://hc.example/abc", session=rec) is False


class _Answer:
    def __init__(self, status_code):
        self.status_code = status_code


class Answering:
    """A service that answers — with whatever status it is given."""

    def __init__(self, status_code):
        self.status_code = status_code
        self.calls = []

    def get(self, url, timeout=None):
        self.calls.append(url)
        return _Answer(self.status_code)


def test_a_rejected_ping_is_not_reported_as_sent(caplog):
    """2026-10-30: the two Binance channels of the time had pinged a
    placeholder URL for two months.

    healthchecks.io answered HTTP 400 every time and the bot logged "sent (ok)".
    """
    with caplog.at_level("INFO"):
        assert deadman.ping("https://hc-ping.com/...", session=Answering(400)) is False
    assert "REJECTED (HTTP 400)" in caplog.text
    assert "sent (ok)" not in caplog.text
    assert "hc-ping.com" not in caplog.text, "the ping URL is a secret; never log it"


def test_an_accepted_ping_still_counts():
    assert deadman.ping("https://hc-ping.com/x", session=Answering(200)) is True


def test_the_ping_is_bounded_in_time():
    """An unbounded request inside a run that holds a position is not monitoring."""
    rec = Recorder()
    deadman.ping("https://hc.example/abc", session=rec)
    assert rec.calls[0][1] == deadman.PING_TIMEOUT


# ------------------------------------------------------- optional SSM lookup --
class FakeSSM:
    def __init__(self, available):
        self.available = available
        self.asked = []

    def get_parameter(self, Name=None, WithDecryption=None):
        self.asked.append((Name, WithDecryption))
        if Name not in self.available:
            raise KeyError(f"ParameterNotFound: {Name}")
        return {"Parameter": {"Name": Name, "Value": self.available[Name]}}


@pytest.fixture
def patched_boto(monkeypatch):
    holder = {}

    class FakeBoto3:
        @staticmethod
        def client(_name):
            return holder["ssm"]

    import sys
    monkeypatch.setitem(sys.modules, "boto3", FakeBoto3)
    return holder


def test_the_channel_runs_without_any_healthcheck_configured(patched_boto):
    ssm = FakeSSM({})
    patched_boto["ssm"] = ssm

    assert kph._healthcheck_url("") is None
    assert ssm.asked == []                   # nothing configured, nothing asked


def test_a_missing_healthcheck_parameter_is_not_an_error(patched_boto, caplog):
    """Configuration that does not exist must not stop the bot from trading."""
    ssm = FakeSSM({})
    patched_boto["ssm"] = ssm

    with caplog.at_level("WARNING"):
        assert kph._healthcheck_url("/hc/paper-kraken") is None
    assert ssm.asked == [("/hc/paper-kraken", True)]
    assert "dead-man URL unavailable" in caplog.text


def test_the_healthcheck_url_is_read_decrypted_from_its_parameter(patched_boto):
    ssm = FakeSSM({"/hc/paper-kraken": "https://hc/x"})
    patched_boto["ssm"] = ssm

    assert kph._healthcheck_url("/hc/paper-kraken") == "https://hc/x"
    assert ssm.asked == [("/hc/paper-kraken", True)]


# ------------------------------------------------------------- in the handler --
LOOKBACK = 400      # BotConfig's default, which the channel runs on


def _bars(n: int) -> pd.DataFrame:
    """A steadily rising market: the strategy is long once it has its history."""
    close = np.linspace(100.0, 200.0, n)
    idx = pd.date_range("2025-01-01", periods=n, freq="1D", tz="UTC")
    return pd.DataFrame({"open": close, "high": close * 1.002, "low": close * 0.998,
                         "close": close, "volume": 1.0}, index=idx)


def _run(monkeypatch, store, bars, pings):
    """Drive ``kraken_paper_handler.handler`` as the Lambda would."""
    monkeypatch.setenv("PAPER_CAPITAL", "200")
    monkeypatch.setenv("HEALTHCHECK_PARAM", "/hc/paper-kraken")
    monkeypatch.setattr(bot_module, "make_state_store", lambda *a, **k: store)
    feed = bars if callable(bars) else (lambda *a, **k: bars.iloc[-(LOOKBACK - 1):].copy())
    monkeypatch.setattr(bot_module, "fetch_kraken_ohlc", feed)
    monkeypatch.setattr(kph, "_healthcheck_url", lambda param: "https://hc/x")
    monkeypatch.setattr(kph.deadman, "ping",
                        lambda url, failed=False, **kw: pings.append((url, failed)))
    return kph.handler({}, None)


def test_a_completed_run_reports_itself_alive(monkeypatch):
    pings = []
    result = _run(monkeypatch, MemoryStore(), _bars(LOOKBACK), pings)

    assert result["status"] in ("traded", "held")
    assert pings == [("https://hc/x", False)]


def test_a_halt_reports_a_failure_not_a_heartbeat(monkeypatch):
    """Get this backwards and a halted bot looks healthy to the outside world."""
    store, bars = MemoryStore(), _bars(LOOKBACK + 1)
    _run(monkeypatch, store, bars.iloc[:-1], [])
    # A peak far above the £200 book trips T1 on the next bar.
    store.state["extra"]["killswitch"].update(start_equity=1000.0, peak_equity=1000.0)

    pings = []
    result = _run(monkeypatch, store, bars, pings)

    assert result["status"] == "HALTED"
    assert pings == [("https://hc/x", True)]

    # ... and it keeps saying so on every run until a person re-arms it, even
    # one that finds no new bar to process.
    pings.clear()
    again = _run(monkeypatch, store, bars, pings)
    assert again["status"] == "skipped"
    assert pings == [("https://hc/x", True)]


def test_a_run_that_never_finished_reports_nothing(monkeypatch):
    """Silence is the signal. A run that dies must NOT have pinged on the way in."""
    pings = []

    def explode(*a, **k):
        raise RuntimeError("feed is down")

    with pytest.raises(RuntimeError, match="feed is down"):
        _run(monkeypatch, MemoryStore(), explode, pings)

    assert pings == []
