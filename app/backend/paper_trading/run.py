"""CLI for the paper-trading bot.

The bot decides on Kraken's public candles (XBT/GBP by default). The deployed
channel is ``kraken_paper_handler``, which builds its bot through
:func:`build_bot` with the pre-registered parameters and puts the kill switch
and position risk in front of the book; ``step`` here runs the bare strategy on
a local state file with the parameters given on the command line.

Examples
--------
    # Process the latest closed daily bar (run this once a day, e.g. via cron)
    python -m app.backend.paper_trading.run step

    # Show current portfolio status without trading
    python -m app.backend.paper_trading.run status

    # Inspect / clear a kill-switch halt
    python -m app.backend.paper_trading.run killswitch
    python -m app.backend.paper_trading.run rearm --confirm --note "why it is safe"
"""

from __future__ import annotations

import argparse
import json
import os
import logging

from ..backtesting.strategies import EmaCrossover
from .bot import BotConfig, PaperBot


def build_bot(symbol: str = "XBTGBP", timeframe: str = "1d",
              fast: int = 20, slow: int = 100, fee: float = 0.001,
              slippage: float = 0.0002, capital: float = 10_000.0,
              state: str | None = None, source: str = "kraken",
              exposure: float = 1.0, rebalance_band: float | None = None,
              min_rebalance: float = 0.0) -> PaperBot:
    # Default = the walk-forward-validated edge: long-only EMA trend-following.
    strategy = EmaCrossover(fast=fast, slow=slow, allow_short=False)
    config = BotConfig(
        symbol=symbol,
        timeframe=timeframe,
        fee_rate=fee,
        slippage=slippage,
        initial_capital=capital,
        state_path=state or f"paper_state/{symbol}_{timeframe}.json",
        source=source,
        exposure=exposure,
        rebalance_band=rebalance_band,
        min_rebalance=min_rebalance,
    )
    return PaperBot(strategy, config)


def _killswitch_command(bot, args) -> dict:
    """Inspect or clear a halt.

    Re-arming is deliberately awkward: it needs an explicit ``--confirm`` and a
    written reason, and it leaves an audit record. Coming back after a halt is a
    person's decision taken while looking at the data — never a timer, never a
    retry, never a default.
    """
    from .killswitch import KILLSWITCH_KEY, KillSwitchState, rearm

    state = KillSwitchState.from_dict(bot.extra.get(KILLSWITCH_KEY))
    if args.command == "killswitch":
        return {"command": "killswitch", **state.as_dict()}

    if not args.confirm:
        return {"error": "re-arming needs --confirm and --note",
                "current": state.as_dict()}
    try:
        equity = bot.portfolio.equity()
        state, record = rearm(state, equity=equity, note=args.note)
    except ValueError as exc:
        return {"error": str(exc), "current": state.as_dict()}

    bot.extra[KILLSWITCH_KEY] = state.as_dict()
    bot._save()
    bot.store.append_decision({"bar": f"rearm#{record['at']}", **record})
    return {"command": "rearm", "record": record, "state": state.as_dict()}


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="Paper-trading bot (backtest-validated strategy).")
    p.add_argument("command", choices=["step", "status", "rearm", "killswitch"])
    p.add_argument("--symbol", default="XBTGBP", help="Kraken pair")
    p.add_argument("--timeframe", default="1d")
    p.add_argument("--fast", type=int, default=20)
    p.add_argument("--slow", type=int, default=100)
    p.add_argument("--fee", type=float, default=0.001)
    p.add_argument("--slippage", type=float, default=0.0002)
    p.add_argument("--capital", type=float, default=10_000.0)
    p.add_argument("--state", default=None, help="Path to state JSON")
    p.add_argument("--confirm", action="store_true",
                   help="rearm: required, so a halt is never cleared by accident")
    p.add_argument("--note", default="",
                   help="rearm: why it is safe to resume (goes in the audit record)")
    args = p.parse_args(argv)

    # The shared DynamoDB book is stepped by the Lambda handler only: it wraps
    # the step in the account kill switch and the position-risk rules, and this
    # command does not. Stepping the live book from here would trade past both.
    if args.command == "step" and os.environ.get("PAPER_STATE_BACKEND", "local").lower() == "dynamodb":
        p.error("step refuses PAPER_STATE_BACKEND=dynamodb: the live book is stepped "
                "only by kraken_paper_handler (kill switch + position risk). "
                "Use a local --state file, or invoke the Lambda.")

    bot = build_bot(symbol=args.symbol, timeframe=args.timeframe,
                    fast=args.fast, slow=args.slow, fee=args.fee,
                    slippage=args.slippage, capital=args.capital,
                    state=args.state)

    if args.command in ("rearm", "killswitch"):
        result = _killswitch_command(bot, args)
    else:
        result = bot.step() if args.command == "step" else bot.status()
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
