"""Tests for the execution-safety fixes of 2026-09-05 (audit 2026-09-04, KROK 1).

The audit found ways a channel that places real orders could trade twice, or
trade on a book that no longer described the account, without any of it showing
up as an error. Most of those fixes lived in the Binance demo executor and its
4h handler, and their tests went with that code when the Binance channels were
closed (tag ``binance-final``). What is tested here is the part of the fix that
sits in code every channel shares:

* the book names each order after the decision it belongs to, so an executor
  can recognise a retry of the same bar (CRITICAL-2);
* one writer at a time on the state item (MEDIUM-3).

The Kraken executor's own duplicate guards are in ``test_kraken_executor.py``.
"""

from __future__ import annotations

import pytest

from app.backend.paper_trading.execution import BUY, SELL, Fill, Order
from app.backend.paper_trading.portfolio import PaperPortfolio
from app.backend.paper_trading.state_store import (
    ConcurrentStateWrite,
    DynamoDBStateStore,
)


# ----------------------------------------------- the book drives the order key --
class RecordingExecutor:
    """A venue-shaped executor that keeps every order it was handed."""

    def __init__(self):
        self.orders: list[Order] = []

    def execute(self, order: Order) -> Fill:
        self.orders.append(order)
        return Fill(price=order.reference_price, side=order.side, time=order.time,
                    qty=0.0031, fee_paid=0.0, fee_asset="GBP", base_asset="BTC",
                    order_id=str(len(self.orders)))


def test_the_book_hands_the_bar_through_as_the_order_key():
    """The whole chain has to carry it: bot -> book -> order -> venue."""
    ex = RecordingExecutor()
    book = PaperPortfolio(initial_capital=200.0)
    book.set_executor(ex)
    bar = "2026-09-05 12:00:00+00:00"
    book.reconcile(1, 64_000.0, bar)

    assert [(o.side, o.time, o.idempotency_key) for o in ex.orders] == [(BUY, bar, bar)]


def test_replaying_the_same_bar_hands_the_executor_the_same_key():
    """A retried invocation starts from the pre-trade book and decides the same
    thing. The order it produces must carry the same key as the first, or no
    executor could tell the retry from a second trade."""
    bar = "2026-09-05 12:00:00+00:00"
    before = PaperPortfolio(initial_capital=200.0).to_dict()

    keys = []
    for _attempt in range(2):
        ex = RecordingExecutor()
        book = PaperPortfolio.from_dict(before)
        book.set_executor(ex)
        book.reconcile(1, 64_000.0, bar)
        keys.append([(o.side, o.idempotency_key) for o in ex.orders])

    assert keys[0] == keys[1] == [(BUY, bar)]


def test_the_key_can_be_given_explicitly_for_a_trade_that_is_not_bar_driven():
    """A kill-switch flatten happens at the clock, so it names its own key."""
    ex = RecordingExecutor()
    book = PaperPortfolio(initial_capital=200.0)
    book.set_executor(ex)
    book.reconcile(1, 64_000.0, "2026-09-05 12:00:00+00:00")
    book.reconcile(0, 64_000.0, "2026-09-05T12:34:56",
                   order_key="halt@2026-09-05 12:00:00+00:00")

    flatten = ex.orders[-1]
    assert flatten.side == SELL
    assert flatten.time == "2026-09-05T12:34:56"
    assert flatten.idempotency_key == "halt@2026-09-05 12:00:00+00:00"


# ------------------------------------------ MEDIUM-3: one writer at a time --
class FakeTable:
    """Enough DynamoDB to exercise a conditional put."""

    def __init__(self):
        self.item = None

    def get_item(self, Key=None, ConsistentRead=False):
        return {"Item": self.item} if self.item else {}

    def put_item(self, Item=None, ConditionExpression=None,
                 ExpressionAttributeValues=None):
        from botocore.exceptions import ClientError

        current = (self.item or {}).get("state_version")
        if ConditionExpression == "attribute_not_exists(state_version)":
            ok = current is None
        else:
            ok = current == (ExpressionAttributeValues or {}).get(":expected")
        if not ok:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}},
                              "PutItem")
        self.item = Item


def a_store(table):
    store = object.__new__(DynamoDBStateStore)
    store.table = table
    store.pk = "XBTGBP_1d"
    store._state_version = None
    return store


def test_a_second_writer_cannot_overwrite_what_it_never_read():
    """Two runs, both holding the book they loaded: the loser must fail loudly."""
    table = FakeTable()
    first, second = a_store(table), a_store(table)
    first.load()
    second.load()

    first.save({"last_bar": "bar-2"})
    with pytest.raises(ConcurrentStateWrite, match="state_version"):
        second.save({"last_bar": "bar-2-from-the-other-run"})

    assert table.item["state"]["last_bar"] == "bar-2"


def test_the_same_run_may_save_more_than_once():
    """The halt path saves, trades, then saves again — that must still work."""
    table = FakeTable()
    store = a_store(table)
    store.load()
    store.save({"n": 1})
    store.save({"n": 2})

    assert table.item["state"]["n"] == 2
    assert table.item["state_version"] == 2


def test_an_unversioned_item_is_adopted_exactly_once():
    """A state item written before versioning existed has no version yet."""
    table = FakeTable()
    table.item = {"pk": "XBTGBP_1d", "sk": "state", "state": {"n": 0}}
    store, other = a_store(table), a_store(table)
    store.load()
    other.load()

    store.save({"n": 1})
    with pytest.raises(ConcurrentStateWrite):
        other.save({"n": 99})
