# TradePulse.AI

> An autonomous Bitcoin trading system that runs itself on AWS, decides once a
> day, and writes down what it did. Its order path has been exercised against a
> real exchange before any capital depends on it. Every proposed improvement is
> pre-registered, measured out-of-sample, and usually rejected.

**Live:** [tradepulseai.co.uk](https://tradepulseai.co.uk) — the public page,
reading the bot's real state from `/api/state`.

**Status:** paper only. One channel runs: a paper book on Kraken's XBT/GBP
daily candles, started **2026-10-30**. The only real money that has touched an
exchange is a test deposit of about £10, used for minimum-size orders that
proved the Kraken executor (2026-11-14/15). A real-money pilot of about £200
starts only when the paper channel meets a start condition written down in
advance (P1–P4, `docs/KRAKEN_PILOT_PREREGISTRATION_2026-10-30.md`). Last
evaluated **2026-12-02**: P1 pass, P2 pass, P3 fail — the paper book stands at
£194.32 against the £200 it started with — so no pilot; next evaluation
**2026-12-25** (`docs/PILOT_EVAL_2026-12-02.md`).

The Binance channels this project ran from July 2026 (a daily paper bot, a 4h
bot on the Binance demo venue and a daily probe) were closed and removed on
**2026-12-02**. Their final numbers are in
`docs/BINANCE_CLOSING_REPORT_2026-12-02.md`; their code is at git tag
`binance-final`.

---

## What is actually running

Two functions on AWS Lambda: one bot and one read-only status endpoint.

| Function | Schedule | What it does |
|---|---|---|
| `tradepulse-paper-kraken` | daily 00:10 UTC | The bot that is meant to trade real money on Kraken, run first on paper. Decides on Kraken's public XBT/GBP daily candles and keeps a virtual book of £200: half the account in BTC when long, pulled back to half when the share leaves a 0.15 band, charged Kraken's 0.80% taker fee. Position-risk limits and an account kill switch at 25% drawdown sit in front of the book. Sends no orders and holds no keys. |
| `tradepulse-site-status` | on request | Read-only state for the public page, served at `tradepulseai.co.uk/api/state`. |

Built and tested, but **not deployed**: the Kraken executor (`kraken_api.py`,
`kraken_executor.py`). It passed 9 of 9 pre-registered checks with real
minimum-size orders on 2026-11-14, and post-only orders were accepted on
2026-11-15 after measuring 0.536% a side against the 0.80% taker fee. It gets
its own Lambda with the pilot.

The strategy itself is deliberately boring: **EMA 20 against EMA 100,
long-only**. Fast above slow means hold; fast below means stand aside.

## Architecture

```mermaid
flowchart LR
    EB[EventBridge<br/>1 daily schedule] --> L[Lambda paper bot]
    K[Kraken<br/>public candles] --> L
    L --> D[(DynamoDB<br/>single table<br/>decision log)]
    L --> CW[CloudWatch<br/>4 alarms → SNS]
    L -->|heartbeat| HC[Dead-man check<br/>outside AWS]
    D --> ST[Lambda status]
    ST --> CF[CloudFront] --> W[tradepulseai.co.uk]
    L -. same signal + cost code .- BT[Backtest engine]
    X[Kraken executor<br/>tested, not deployed] -. arrives with the pilot .- L
```

**One rule above all: the signal and cost model are shared between backtest and
live** (`app/backend/backtesting/costs.py`, the strategy classes), so the live
bot cannot silently drift from what was validated. A `--fidelity` gate asserts
this against production on every check.

No servers, no containers, no scheduler to babysit. Everything is Terraform
across two independent roots: 48 resources, 2 Lambdas, 4 alarms.

## The public site

`web/` is a dependency-light static page (vanilla JS + TradingView
lightweight-charts, self-hosted fonts, no framework) on S3 + CloudFront. It
shows daily XBT/GBP candles from Kraken's public API with the live price over
Kraken's websocket, overlays the bot's own EMAs, and marks the bars where the
paper book entered and exited — read live from `/api/state`. The Binance 4h
demo channel appears only as a closed, dated record: its 10 fills, 2026-08-06
to 2026-10-22.

Deploy with `./scripts/deploy_site.sh` **from the repo root**.

## The validated edge — honest version

Walk-forward, out-of-sample, BTCUSDT daily history, realistic costs:

| Config | Result |
|---|---|
| Naive long/short (EMA, RSI, regime) | ❌ loses to buy & hold in every regime |
| Short timeframes (15m) | ❌ destroyed by fees |
| Mean reversion, 1h | ❌ Sharpe −1.3 to −3.8, −100% return |
| **Long-only EMA trend-following (1d)** | ✅ **OOS Sharpe 0.96–1.16 vs buy & hold 0.81–1.00**, in every fold layout (the live parameters in one continuous run; stitching folds read 1.00–1.14) |

It improves *risk-adjusted* return and cuts drawdown. It does **not** beat buy &
hold on absolute return. The parameters were never chosen by the walk-forward
optimiser: on daily bars no combination trades often enough to be admissible in
a training window, so the case for 20/100 rests on it sitting mid-plateau of 42
fixed configurations, not on a selection (`docs/M4_EDGE_VALIDATION.md`). Cost robustness is better than we first thought: at
0.5% per side Sharpe is still 0.96, because the strategy trades roughly twice a
year — the old note that "the edge dies above 0.3% fees" came from a
short-timeframe variant and was retired on 2026-07-28
(`docs/ANALIZA_KALIBRACJI_2026-07-28.md`).

A solid, honest foundation. Not a money printer.

## Execution: where theory meets the exchange

A backtest assumes a fill price; a venue gives you one. The system measures the
gap on every fill instead of trusting the assumption.

That was first done on the Binance demo venue, by a 4h channel that ran from
2026-08-06 to 2026-12-02. **Its first fill: assumed slippage 2.0 bps, actual
4.4 bps — 2.2× the assumption.** That was one observation; the execution gate
(Gate C) needed twenty fills before the number meant anything, and the channel
closed at 10 of 20, so the gate was never decided
(`docs/BINANCE_CLOSING_REPORT_2026-12-02.md`).

The measurement continues where the money will be. On Kraken there is no spot
sandbox, so the executor was tested with real minimum-size orders: 9 of 9
checks passed (`docs/KRAKEN_EXECUTOR_RESULTS_2026-11-14.md`), and post-only
orders cost 0.536% a side against the 0.80% taker fee
(`docs/POSTONLY_RESULTS_2026-11-15.md`).

Supporting machinery, all in `app/backend/paper_trading/`:

- `execution.py` — the seam where an intent to trade becomes a fill
- `kraken_api.py` + `kraken_executor.py` — signing, order placement, an
  emergency stop resting on the exchange, and start-of-run reconciliation
  against the account (not deployed yet)
- durable **append-only fill log** in DynamoDB: order id, requested vs filled
  quantity, assumed vs actual price, fee actually charged
- `killswitch.py` — tracks peak equity, halts at 25% drawdown from the peak or
  a 15% loss in one bar, and never re-arms itself
- `position_risk.py` — per-trade stop and daily loss limit, thresholds
  pre-registered from measurement rather than chosen to look good
- **idempotent order path** — the client order id is derived from the decision,
  not the moment of sending, and the venue is asked for that id *before* anything
  is sent. The lesson was learned on the Binance demo venue, which accepts a
  reused id once the earlier order has filled, so the exchange is not the
  guard. The Kraken executor is built the same way: the id is a hash of the
  channel, the kind of order and the decision; a write whose answer is unclear
  is looked up by that id, never resent; and a run that dies half-way is
  finished by the next one instead of being repeated
- `deadman.py` — a heartbeat to a service outside AWS, because every other alarm
  here lives in the account it is watching and cannot report that account's own
  disappearance

## What was tested and rejected

Twelve upgrades, each with real literature behind it, each pre-registered and
each rejected out-of-sample. Keeping the list is cheaper than relearning it.

| Candidate | Why it died |
|---|---|
| Volatility targeting | Cuts drawdown as promised, but Sharpe falls at every target level in the 2022+ regime and turnover doubles |
| EMA speed ensemble | Passed the screen, failed the honest harness: 3 of 4 pre-specified checks rejected it |
| Regime filter ×3 | All three cut Sharpe; the one that improved drawdown cost ~0.05 Sharpe |
| Mean reversion ×4 | Sharpe 0.29–0.57 on daily vs ~1.0 for plain EMA; catastrophic on 1h |
| 4-hour timeframe | More bars, not more independent information — no faster proof |
| Short leg | Loses money net of costs |
| Maker-only orders | Worth nothing on Binance at this size and cadence. On Kraken, where the taker fee is 0.80%, the question was measured again with real orders and post-only was accepted |
| Meta-labeler | Zero discrimination (ρ = −0.01); 0 of 128 events actually attenuated — the "filter" was a flat 1.3× leverage in disguise |
| Trailing stop | The first candidate whose *premise* held — winners do peak ~40 pp above where they exit — and it fell anyway: the two horizons share one usable band value where three were required, and the apparent gain rests on a single trade |
| Hysteresis band (4h) | Short-lived trades really are 40% of the losses, yet no band width beat the plain cross in more than 1 of 4 layouts at the 0.1% fee: fewer whipsaws, paid for with later entries and exits |
| Same rule on a coin basket | The drawdown got deeper, not shallower: −78.8% on eight coins and −59.2% on six, against −49.7% for BTC alone, and deeper in every half of both universes |
| Volatility-scaled sizing with a band | 0 of 4 variants beat half the account with a 0.15 band: none made the drawdown shallower, and each rebalanced 3–10 times as often at 0.80% a trade |

Write-ups are in `docs/`. The signal running today is the one from day one —
not stubbornness, just the only candidate that has not yet failed a test. What
did change is how much of the account it holds: half, with a rebalance band,
measured and accepted on 2026-10-30 (`docs/KRAKEN_SIZING_RESULTS_2026-10-30.md`).

## On the ML "brain"

Earlier versions of this repo centred on a six-layer ML ensemble. A deep audit
on 2026-07-17 (`docs/ANALIZA_6_WARSTW_2026-07-17.md`) found circular labels,
leaky splits and unit bugs across those layers, and concluded: **retrain
nothing.** Those engines are now quarantined — the five condemned classes refuse
to start without `ENTERPRISE_ENGINES=on`, and nothing in the live path imports
them.

The one honest way ML returns is a single meta-labeler over the EMA signal. That
was implemented exactly as pre-registered and **rejected on the evidence** (see
the table above). It stays rejected until there are roughly twice as many
labelled events, or genuinely new features.

## Repository layout

```
app/backend/
  paper_trading/    the live system: the Kraken paper bot, the Kraken
                    executor, fill log, killswitch, position risk, gates
  backtesting/      indicators, strategies, event-driven engine (next-bar-open,
                    fees + slippage), metrics, walk-forward
  core/quarantine.py  the guard that keeps the retired ML engines off
scripts/research/   pre-registered studies; every rejection above has one
docs/               the write-ups those studies produced
infra-serverless/   Terraform: paper bot, DynamoDB, alarms, DNS zone
infra-site/         Terraform: S3 + CloudFront + status API
web/                the public site
```

Two directories are **legacy and not part of the live system**: `infra/`
(an older App Runner stack) and `app/frontend/` (an Astro app from the
pre-serverless era). They are kept for reference only.

`infra-site/` is a separate Terraform root **on purpose**: an `apply` there
physically cannot plan a change against the bot.

## Quickstart

```bash
# Historical data is not committed — regenerate what you need.
# Use bulk_download; download.py has a partial-bar trap. Then verify it.
python -m app.backend.backtesting.bulk_download --symbol BTCUSDT --interval 1d \
    --start 2017-08 --end 2026-07-16 --out data/ml/historical/BTCUSDT_1d.csv
python -m app.backend.backtesting.integrity 'data/ml/historical/*.csv' --strict

# Backtest, then prove it out-of-sample
python -m app.backend.backtesting.run --data data/ml/historical/BTCUSDT_1d.csv --timeframe 1d
python -m app.backend.backtesting.walkforward --data 'data/ml/historical/*.csv' --timeframe 1d

# Run the bare strategy once on a local state file (Kraken XBT/GBP, 1d).
# The deployed Lambda adds the kill switch and position risk on top, and is
# the only thing that steps the live book: `step` refuses the DynamoDB backend.
python -m app.backend.paper_trading.run step

# Check the gates against production (default channel: XBTGBP_1d)
python -m app.backend.paper_trading.gate --source dynamodb              # Gate B
python -m app.backend.paper_trading.gate --source dynamodb --fidelity   # Gate A: backtest == live
# Gate C (execution cost) needs real fills; the only fill log so far is the
# closed Binance 4h channel's, kept as a record:
python -m app.backend.paper_trading.gate --source dynamodb --cost-fidelity --pk BTCUSDT_4h
```

## Tests

```bash
pytest app/backend/tests/test_backtesting.py \
       app/backend/tests/test_paper_trading.py -q
```

`test_paper_trading.py` contains the **equivalence test**: the paper book must
match the backtest engine to 1e-6. That is the proof that backtest = live. If it
fails, stop — it is the most important test in the repo.

Four GitHub Actions workflows: `tests.yml` and `security-scan.yml` run the
tests and secret scanning on pushes and pull requests; the other two are
manual-only deploys of the legacy stack.

## Cost

About **$1.35/month, all in**: $0.50 for the Route 53 hosted zone and $0.75 for
the domain. Lambda, CloudFront, CloudWatch and DynamoDB all round to $0.00 —
checked against the actual bill, not the price list. That number is the reason
the design looks the way it does.

## Security

Real credentials are never committed; the Kraken key lives in SSM, without
withdrawal permission. See
[`SECURITY.md`](SECURITY.md) for the rotation checklist and current posture.
Historical data stays out of git (regenerate it); training code is tracked.
`gitleaks` runs in CI over the whole PR range.

## Roadmap

- [x] Backtesting framework + rule-based strategies
- [x] Walk-forward validation → found the trend-following edge
- [x] Paper bot with a verified backtest = live guarantee
- [x] Serverless deployment (Lambda + EventBridge + DynamoDB)
- [x] Execution layer on a demo venue: real fills, durable log, killswitch, position risk
- [x] Execution safety: idempotent orders, fail-closed reconciliation, conditional
      state writes, an alarm on the killswitch firing, a dead-man switch, and a
      runbook (`docs/RUNBOOK.md`)
- [x] Public site on `tradepulseai.co.uk`
- [x] Kraken chosen as the venue; paper channel on Kraken XBT/GBP daily bars
      running since 2026-10-30
- [x] Kraken executor tested with real minimum-size orders (2026-11-14, 9/9);
      post-only orders accepted (2026-11-15)
- [x] Binance channels closed and removed (2026-12-02). Final read: the daily
      paper bot −4.20% against buy & hold −8.03% over 140 days; the 4h demo
      channel +12.74% against −7.58%, 5 round trips. Gate B on the daily
      channel ended `INCONCLUSIVE_EXTEND`; Gate C stopped at 10 of 20 fills
- [ ] Pilot Lambda: the paper bot's code plus the executor, deployed disabled
- [ ] **Pilot start condition P1–P4** — evaluated every 28 days. 2026-12-02:
      P1 and P2 pass, P3 fails (paper equity £194.32 < £200); next 2026-12-25
- [ ] **Gate B** on the Kraken channel — the horizon is 12–18 months; it alone
      decides whether capital grows beyond the pilot
- [ ] **Gate C** — 20 observed fills on Kraken before execution quality can be judged
