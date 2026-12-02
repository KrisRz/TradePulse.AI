# Paper-trading bot

Runs a **backtest-validated** strategy on Kraken's live XBT/GBP candles against
a virtual portfolio. It reuses the *exact* strategy signal code and cost model from the
`backtesting` package, so the live bot and the backtest cannot silently diverge
— proven by the equivalence test in `tests/test_paper_trading.py`.

Default strategy: **long-only EMA 20/100 on the daily (1d) timeframe** — the
configuration that survived walk-forward + a blind 2024/2025 holdout (see
`../backtesting/README.md`).

## How it works

```
Kraken public OHLC, XBT/GBP (closed bars only)
  → Strategy.target_positions(df).iloc[-1]     # same code as the backtest
  → PaperPortfolio.reconcile(target, price)    # same cost model as the backtest
  → state (position, equity, trades) + one decision record per bar
```

The deployed channel is the Lambda in `kraken_paper_handler.py` (state in
DynamoDB under `XBTGBP_1d`). It runs the same step with the pre-registered
parameters — Kraken taker fee, half the account in the position with a
rebalance band — and puts the account kill switch (`killswitch.py`) and
position risk (`position_risk.py`) in front of the book. `gate.py` evaluates
its record.

The channels that ran on Binance (the 1d paper bot, the 4h demo executor and
the daily shadow round-trip) were closed in December 2026. Their code is in the
tree at tag `binance-final`.

Each `step` is **idempotent per bar**: if the latest closed bar was already
processed it does nothing, so it is safe to run more often than the bar
interval.

## Usage

```bash
# Process the latest closed daily bar
python -m app.backend.paper_trading.run step

# Show portfolio status without trading
python -m app.backend.paper_trading.run status

# Custom params (e.g. hourly, different EMA)
python -m app.backend.paper_trading.run step --timeframe 1h --fast 20 --slow 100
```

Run locally like this, the CLI steps the bare strategy with the parameters on
the command line; it does not apply the deployed channel's kill switch or
position risk. State is written to `paper_state/<symbol>_<timeframe>.json`
(git-ignored).

## Running it continuously

For a 1d strategy, run `step` once a day shortly after the daily close (00:00
UTC). Example cron entry:

```cron
5 0 * * *  cd /Applications/TradePuls && PYTHONPATH=. .venv/bin/python -m app.backend.paper_trading.run step >> paper_state/bot.log 2>&1
```

## Not included yet (deliberately)

- **Real order execution by the bot.** The channel is paper only. The Kraken
  executor (`kraken_api.py`, `kraken_executor.py`) exists and is tested, but
  nothing schedules it: real orders start only after the paper channel meets
  its pre-registered criteria (see `KRAKEN.md`).
- **Intrabar stop-loss/take-profit.** The daily trend-following edge is *hurt*
  by tight stops (shown in backtests), so the default bot is signal-only.
