"""Read-only public status for the portfolio site.

Deliberately standalone: it shares no code with `app/backend/paper_trading`.
It only ever reads DynamoDB, so it cannot affect what the bot does. Pure boto3,
no pandas layer needed.

What it serves:
  bot       — the one live channel: the paper book on Kraken XBT/GBP daily bars
  decisions — that channel's recent daily decisions
  history   — every daily decision (bar, price, equity), for the score chart
  trades    — its entries and exits, for the chart markers
  archive   — the Binance demo channels, closed on 2026-12-02. Their rows stay
              in the table; the fill log of the 4h channel is served as a dated
              record of what execution on a venue measured.

Equity is returned as its parts (cash + qty) rather than a single number, so
the page can mark it to the live price instead of the last bar's close.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key

TABLE = os.environ.get("TABLE_NAME", "tradepulse_paper_bot")
BOT_PK = "XBTGBP_1d"

# Closed channel, kept as a record (docs/BINANCE_CLOSING_REPORT_2026-12-02.md).
ARCHIVE_VENUE_PK = "BTCUSDT_4h"
ARCHIVE_CLOSED_ON = "2026-12-02"
ARCHIVE_OPENED_ON = "2026-08-06"

# The execution gate needed 20 observed fills before judging execution quality.
GATE_REQUIRED = 20

POS_LABEL = {1: "LONG", 0: "FLAT", -1: "SHORT"}


def _plain(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        f = float(obj)
        return int(f) if f.is_integer() else f
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _table():
    return boto3.resource("dynamodb").Table(TABLE)


def _state(table, pk: str) -> dict:
    item = table.get_item(Key={"pk": pk, "sk": "state"}).get("Item") or {}
    return _plain(item)


def _query(table, pk: str, prefix: str, limit: int | None, newest_first: bool = True) -> list:
    """Rows under ``pk`` whose sort key starts with ``prefix``.

    ``limit=None`` reads every page: used for the closed channel's fill log,
    which the page summarises as a whole and so must not be silently truncated.
    """
    kwargs = {
        "KeyConditionExpression": Key("pk").eq(pk) & Key("sk").begins_with(prefix),
        "ScanIndexForward": not newest_first,
    }
    if limit is not None:
        kwargs["Limit"] = limit
    items: list = []
    while True:
        res = table.query(**kwargs)
        items.extend(res.get("Items", []))
        last = res.get("LastEvaluatedKey")
        if limit is not None or not last:
            break
        kwargs["ExclusiveStartKey"] = last
    return [_plain(i) for i in items]


def _bot(item: dict) -> dict:
    st = item.get("state") or {}
    port = st.get("portfolio") or {}
    extra = st.get("extra") or {}
    kill = extra.get("killswitch") or {}
    risk = extra.get("position_risk") or {}

    side = int(port.get("side") or 0)
    return {
        "symbol": st.get("symbol"),
        "timeframe": st.get("timeframe"),
        "strategy": st.get("strategy"),
        "position": side,
        "position_label": POS_LABEL.get(side, "?"),
        # parts, so the browser can mark to the live price; flat means qty 0 and
        # cash equal to the equity the last closed trade left
        "cash": port.get("cash"),
        "qty": port.get("qty"),
        "initial_capital": port.get("initial_capital"),
        "exposure": port.get("exposure"),
        "rebalance_band": port.get("rebalance_band"),
        "fee_rate": port.get("fee_rate"),
        "last_price": port.get("last_price"),
        "entry_time": port.get("entry_time"),
        "entry_fill": port.get("entry_fill"),
        "closed_trades": len(port.get("trades") or []),
        "rebalances": len(port.get("rebalances") or []),
        "last_bar": st.get("last_bar"),
        "updated_at": item.get("updated_at"),
        "killswitch": {
            "halted": bool(kill.get("halted")),
            "halt_reason": kill.get("halt_reason"),
            "peak_equity": kill.get("peak_equity"),
            "start_equity": kill.get("start_equity"),
        },
        "risk": {
            "stop_blocked": bool(risk.get("stop_blocked")),
            "daily_blocked": bool(risk.get("daily_blocked")),
            "day_start_equity": risk.get("day_start_equity"),
        },
    }


def _trades(item: dict) -> list:
    """Entries and exits of the live channel, oldest first, for chart markers."""
    port = (item.get("state") or {}).get("portfolio") or {}
    out = []
    for t in port.get("trades") or []:
        out.append({"time": t.get("entry_time"), "side": 1, "price": t.get("entry_price")})
        out.append({"time": t.get("exit_time"), "side": -1, "price": t.get("exit_price"),
                    "reason": t.get("exit_reason")})
    if int(port.get("side") or 0) and port.get("entry_time"):
        out.append({"time": port.get("entry_time"), "side": 1, "price": port.get("entry_fill")})
    return out


def _decisions(table) -> list:
    rows = _query(table, BOT_PK, "decision#", 30)
    out = []
    for d in rows:
        action = d.get("action")
        if not action:
            label = "HOLD"
        else:
            label = "BUY" if (action.get("to") or 0) > (action.get("from") or 0) else "SELL"
        out.append({
            "bar": d.get("bar"),
            "price": d.get("price"),
            "action": label,
            "position": d.get("position"),
            "equity": d.get("equity"),
        })
    return out


def _history(table) -> list:
    """Every daily decision of the live channel, oldest first.

    The page draws the bot's equity against simply holding bitcoin from the
    same first bar, so it needs the whole series, not the recent tail.
    """
    rows = _query(table, BOT_PK, "decision#", None, newest_first=False)
    return [{"bar": d.get("bar"), "price": d.get("price"), "equity": d.get("equity"),
             "position": d.get("position")} for d in rows]


def _archive_fills(table) -> list:
    rows = _query(table, ARCHIVE_VENUE_PK, "fill#", None)
    out = []
    for f in rows:
        out.append({
            "order_id": f.get("order_id"),
            "time": f.get("time") or f.get("bar"),
            "status": f.get("status"),
            "side": f.get("side"),
            "qty": f.get("qty"),
            "actual_price": f.get("actual_price"),
            "assumed_price": f.get("assumed_price"),
            "reference_price": f.get("reference_price"),
            "slippage_assumed": f.get("slippage_assumed"),
            "slippage_actual": f.get("slippage_actual"),
            "fee_paid": f.get("fee_paid"),
            "fee_asset": f.get("fee_asset"),
        })
    return out


def _archive(table) -> dict:
    fills = _archive_fills(table)
    port = (_state(table, ARCHIVE_VENUE_PK).get("state") or {}).get("portfolio") or {}
    return {
        "venue": "Binance demo",
        "symbol": "BTCUSDT",
        "timeframe": "4h",
        "opened_on": ARCHIVE_OPENED_ON,
        "closed_on": ARCHIVE_CLOSED_ON,
        "final_equity": port.get("cash"),
        "initial_capital": port.get("initial_capital"),
        "closed_trades": len(port.get("trades") or []),
        "fills": fills,
        "gate": {"collected": len(fills), "required": GATE_REQUIRED},
    }


def handler(event, context):
    table = _table()
    item = _state(table, BOT_PK)

    body = {
        "bot": _bot(item),
        "trades": _trades(item),
        "decisions": _decisions(table),
        "history": _history(table),
        "archive": _archive(table),
    }

    return {
        "statusCode": 200,
        "headers": {
            "content-type": "application/json",
            # served same-origin through CloudFront, but harmless and useful
            "access-control-allow-origin": "*",
            "cache-control": "public, max-age=30",
        },
        "body": json.dumps(body, default=str),
    }
