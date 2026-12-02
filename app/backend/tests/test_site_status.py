"""Tests for the public status API behind `tradepulseai.co.uk/api/state`.

The page marks the bot's equity to the live price in the browser, as
``cash + qty * price``. That only tells the truth if the parts the endpoint
publishes are the parts the bot's own book uses, so the tests below tie the
endpoint's output to ``PaperPortfolio.equity`` rather than to a copy of its
arithmetic. (An earlier version of this endpoint served the banked ``realized``
figure as "equity" and understated an open position by 2.5%.)

The module under test lives in ``infra-site/lambda``, a separate Terraform root
with no package of its own, so it is loaded by path rather than imported.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib

import pytest

from app.backend.paper_trading.portfolio import PaperPortfolio

_SRC = pathlib.Path(__file__).resolve().parents[3] / "infra-site" / "lambda" / "venue_status.py"
_spec = importlib.util.spec_from_file_location("venue_status", _SRC)
venue_status = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(venue_status)


# The Kraken paper book as recorded on 2026-12-02: flat after one closed trade.
FLAT = {
    "side": 0, "cash": 194.3224568281604, "qty": 0, "realized": 194.3224568281604,
    "initial_capital": 200, "exposure": 0.5, "rebalance_band": 0.15, "fee_rate": 0.008,
    "last_price": 45784, "entry_fill": 58140.42576,
    "entry_time": "2026-10-29 00:00:00+00:00",
    "trades": [{
        "entry_price": 58140.42576, "entry_time": "2026-10-29 00:00:00+00:00",
        "exit_price": 55727.55226, "exit_time": "2026-11-11 00:00:00+00:00",
        "exit_reason": "signal", "net_return": -0.02838771585919797, "side": 1,
    }],
    "rebalances": [],
}

# The same book while its position was open: half the account in bitcoin.
OPEN_LONG = {
    "side": 1, "cash": 99.6, "qty": 0.0017131, "realized": 200.0,
    "entry_equity": 199.2, "entry_fill": 58140.42576, "last_price": 58128.8,
    "initial_capital": 200, "exposure": 0.5, "rebalance_band": 0.15, "fee_rate": 0.008,
    "entry_time": "2026-10-29 00:00:00+00:00", "trades": [], "rebalances": [],
}


def _item(portfolio: dict, pk: str = venue_status.BOT_PK) -> dict:
    return {
        "pk": pk, "sk": "state",
        "updated_at": "2026-12-02T00:10:23.257853+00:00",
        "state": {"portfolio": portfolio, "symbol": "XBTGBP", "timeframe": "1d",
                  "last_bar": "2026-12-01 00:00:00+00:00"},
    }


class FakeTable:
    """Stands in for the DynamoDB table: prepared state items and query rows."""

    def __init__(self, states: dict, rows: dict | None = None):
        self._states = states
        self._rows = rows or {}
        self.queries = []

    def get_item(self, Key):  # noqa: N803 - boto3 spells it this way
        item = self._states.get(Key["pk"])
        return {"Item": item} if item else {}

    def query(self, **kwargs):
        self.queries.append(kwargs)
        return {"Items": self._rows.get(len(self.queries), [])}


@pytest.mark.parametrize("mark", [40000.0, 58128.8, 75000.0])
def test_published_parts_reproduce_the_bots_own_equity(mark):
    """cash + qty * price in the browser must equal what the book itself says."""
    out = venue_status._bot(_item(OPEN_LONG))
    book = PaperPortfolio.from_dict(dict(OPEN_LONG))

    assert out["cash"] + out["qty"] * mark == pytest.approx(book.equity(mark))
    assert out["position_label"] == "LONG"


def test_flat_book_is_all_cash_and_equals_the_bots_equity():
    out = venue_status._bot(_item(FLAT))
    book = PaperPortfolio.from_dict(dict(FLAT))

    assert out["qty"] == 0
    assert out["cash"] == pytest.approx(book.equity())
    assert out["position_label"] == "FLAT"
    assert out["closed_trades"] == 1


def test_marking_inputs_are_published_for_the_page():
    """The page re-marks to a live price, so it needs the parts, not just a total."""
    out = venue_status._bot(_item(OPEN_LONG))

    for field in ("cash", "qty", "initial_capital", "last_price", "entry_fill", "position"):
        assert out[field] is not None, f"{field} missing - page cannot re-mark"


def test_trades_list_closed_round_trips_and_the_open_entry():
    closed = venue_status._trades(_item(FLAT))
    assert [(t["time"][:10], t["side"]) for t in closed] == [("2026-10-29", 1), ("2026-11-11", -1)]

    still_open = venue_status._trades(_item(OPEN_LONG))
    assert [(t["time"][:10], t["side"]) for t in still_open] == [("2026-10-29", 1)]


def test_missing_or_half_written_state_does_not_take_the_endpoint_down(monkeypatch):
    """No state at all, and a book with no parts, must still answer 200."""
    for states in ({}, {venue_status.BOT_PK: _item({"side": 1})}):
        monkeypatch.setattr(venue_status, "_table", lambda states=states: FakeTable(states))
        response = venue_status.handler({}, None)

        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert set(body) == {"bot", "trades", "decisions", "history", "archive"}
        assert body["decisions"] == []


def test_handler_serves_the_live_channel_and_the_closed_one_separately(monkeypatch):
    """The live panel reads Kraken; Binance fills appear only under ``archive``."""
    fill = {"order_id": "75886761021", "time": "2026-10-22 12:00:00+00:00", "side": -1,
            "qty": 0.00276, "actual_price": 81730.01, "assumed_price": 81665.35,
            "slippage_assumed": 0.0002, "slippage_actual": -0.00059}
    decision = {"bar": "2026-12-01 00:00:00+00:00", "price": 45784, "position": 0,
                "equity": 194.32, "action": None}
    archived_book = {"side": 0, "cash": 225.48, "qty": 0, "initial_capital": 200,
                     "trades": [{}] * 5}
    table = FakeTable(
        {venue_status.BOT_PK: _item(FLAT),
         venue_status.ARCHIVE_VENUE_PK: _item(archived_book, venue_status.ARCHIVE_VENUE_PK)},
        rows={1: [decision], 2: [decision], 3: [fill]},
    )
    monkeypatch.setattr(venue_status, "_table", lambda: table)

    body = json.loads(venue_status.handler({}, None)["body"])

    assert body["bot"]["symbol"] == "XBTGBP"
    assert body["decisions"] == [{"bar": decision["bar"], "price": 45784, "action": "HOLD",
                                  "position": 0, "equity": 194.32}]
    assert body["history"] == [{"bar": decision["bar"], "price": 45784, "equity": 194.32,
                                "position": 0}]
    assert body["archive"]["closed_on"] == "2026-12-02"
    assert body["archive"]["final_equity"] == 225.48
    assert body["archive"]["closed_trades"] == 5
    assert body["archive"]["gate"] == {"collected": 1, "required": 20}
    assert body["archive"]["fills"][0]["order_id"] == "75886761021"


def test_archive_reads_every_page_of_the_fill_log():
    """The page summarises the whole closed record, so no page may be dropped."""

    class PagedTable:
        def __init__(self):
            self.calls = []

        def query(self, **kwargs):
            self.calls.append(dict(kwargs))
            if "ExclusiveStartKey" not in kwargs:
                return {"Items": [{"order_id": str(i)} for i in range(20)],
                        "LastEvaluatedKey": {"pk": "x", "sk": "y"}}
            return {"Items": [{"order_id": str(i)} for i in range(20, 25)]}

    table = PagedTable()
    fills = venue_status._archive_fills(table)

    assert [f["order_id"] for f in fills] == [str(i) for i in range(25)]
    assert len(table.calls) == 2
    assert all("Limit" not in call for call in table.calls)
