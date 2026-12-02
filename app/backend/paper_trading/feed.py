"""Live market data feed — Kraken's public candles, no API key required.

The bot trades XBT/GBP on Kraken, so it decides on Kraken's own bars
(2026-10-30, KRAKEN.md). Measured before the Kraken channel started: EMA20/100
on Kraken XBT/GBP agrees with the Binance-derived series on 99.6% of days
(docs/KRAKEN_VENUE_RESULTS_2026-10-30.md, M3).

The Binance klines feed went with the Binance channels (2026-12); it is in the
tree at tag ``binance-final``. Historical Binance data for research is a
separate path (``backtesting.data``, ``scripts/``) and is not read here.
"""

from __future__ import annotations

import pandas as pd
import requests

_OHLCV = ["open", "high", "low", "close", "volume"]

_KRAKEN_BASE = "https://api.kraken.com/0/public/OHLC"
# Strategy timeframe -> Kraken interval in minutes.
_KRAKEN_INTERVAL = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440}
#: Kraken keeps only the most recent 720 candles per interval.
KRAKEN_MAX_BARS = 720


def fetch_kraken_ohlc(
    pair: str = "XBTGBP",
    timeframe: str = "1d",
    limit: int = 500,
    include_open_bar: bool = False,
    timeout: float = 10.0,
) -> pd.DataFrame:
    """Recent Kraken candles, normalised like ``backtesting.data``.

    ``limit`` counts bars *including* the open one, so ``limit=400`` yields 399
    closed bars — the convention the bot's truncated-history guard is written
    against. Kraken returns at most 720 candles whatever is asked; the last one
    is the still-forming bar, dropped by default so the strategy only ever sees
    *closed* bars, matching the backtest, where every bar is complete.
    """
    if timeframe not in _KRAKEN_INTERVAL:
        raise ValueError(f"Unsupported timeframe {timeframe!r}")
    resp = requests.get(
        _KRAKEN_BASE,
        params={"pair": pair, "interval": _KRAKEN_INTERVAL[timeframe]},
        timeout=timeout,
    )
    resp.raise_for_status()
    body = resp.json()
    if body.get("error"):
        raise RuntimeError(f"Kraken OHLC error: {body['error']}")
    result = body.get("result") or {}
    rows = next((v for k, v in result.items() if k != "last"), None)
    if not rows:
        raise RuntimeError("Kraken returned no candles")

    df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close",
                                     "vwap", "volume", "count"])
    idx = pd.to_datetime(df["time"].astype(int), unit="s", utc=True)
    df = df.set_index(idx)[_OHLCV].astype(float)
    df.index.name = "time"

    if not include_open_bar:
        df = df.iloc[:-1]
        return df.iloc[-(limit - 1):] if limit > 1 else df.iloc[0:0]
    return df.iloc[-limit:]


def fetch_bars(source: str, symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
    """Closed bars from the named venue's public feed."""
    if source == "kraken":
        return fetch_kraken_ohlc(symbol, timeframe, limit=limit)
    raise ValueError(f"Unknown feed source {source!r}")
