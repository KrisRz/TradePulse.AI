# Raport zamknięcia kanałów Binance — 2026-12-02

> Ostatni odczyt przed usunięciem (pozycja 12, `BINANCE_REMOVAL.md` etap 1).
> Sesja planowana na 2026-11-18 odbyła się 2026-12-02; decyzja K. potwierdzona
> 2026-12-02 („usuwaj Binance”), mimo że demo API znów działa.
> Tylko odczyt: `gate.py` z DynamoDB, metryki CloudWatch, `hmrc_export.py`.
> Punkt powrotu w gicie: tag `binance-final`.

## Wynik końcowy

| Kanał | Okno | Bot | Buy & hold (z kosztami) | maxDD bot / B&H | Transakcje |
|---|---|---|---|---|---|
| 1d M5 paper, $10k (`BTCUSDT_1d`) | 2026-07-15 → 2026-12-01, 140 barów | **−4,20%** ($9 579,99) | −8,03% | −14,80% / −31,94% | 1 (2026-08-22 → 2026-11-11) |
| 4h demo, $200 (`BTCUSDT_4h`) | 2026-08-06 → 2026-12-02, 705 barów | **+12,74%** ($225,48) | −7,58% | −10,10% / −34,56% | 5, PF 3,04, 10 filli |
| shadow (`SHADOW_BTCUSDT_1d`) | 2026-08-06 → 2026-12-02 | 119 dziennych prób zleceń | — | — | — |

Obie księgi FLAT u źródła (`qty 0`, pozycja 0) w chwili odczytu.

## Bramki, ostatni odczyt

| Bramka | 1d M5 | 4h demo |
|---|---|---|
| **A** — wierność wykonania | **PASS 6/6** (140 barów, 0 błędów) | **FAIL**: 3 brakujące bary i 3 alarmy z 2026-11-17 (awaria `demo-api.binance.com`, 502); sygnał, ceny i księga 705/705 zgodne |
| **B** — rentowność | `INCONCLUSIVE_EXTEND` (1 transakcja) | `FAIL` tylko na `fee_drag` (znany, nieinterpretowalny odczyt: prowizje BNB poza equity); maxDD, PF i net P&L PASS |
| **C** — wierność kosztów | — | `COLLECTING` 10/20, nie do rozstrzygnięcia |

B5 i B7 niespełnione na obu kanałach, B6 (Sharpe ≥ buy & hold) spełnione na obu.

## Zgodność 1d Binance vs paper Kraken

34 wspólne dni (2026-10-29 → 2026-12-01): pozycja różni się w **0** dniach,
wyjście tego samego dnia (2026-11-11). Bot 1d na Binance nie daje informacji,
której nie daje kanał Kraken.

## Infrastruktura w całym oknie (metryki CloudWatch 2026-07-01 → 2026-12-02)

| Lambda | Wywołania | Błędy | `CodeSha256` w dniu zamknięcia |
|---|---|---|---|
| `tradepulse-paper-bot` | 141 | 0 | `r8LuxnoJgluluwOEuPP6tk5nRDrhpjNq4emap/stNq0=` |
| `tradepulse-paper-bot-status` | 10 037 | 1 | `r8LuxnoJgluluwOEuPP6tk5nRDrhpjNq4emap/stNq0=` |
| `tradepulse-shadow-bot` | 127 | 1 | `4iIaTjkWqkNoNHaBgWQgI8vQRySiK57ThVuG/U/lojU=` |
| `tradepulse-venue-4h` | 713 | 3 | `VEyzVhC4bFcjXYhRmtPH1kZc4GFXso2wWN9Wr9yBHwE=` |

Kolejki DLQ trzech kanałów: 0 wiadomości. Stan Terraforma przed usunięciem:
83 zasoby w `infra-serverless/`.

## Co zostaje po kanałach

- DynamoDB `tradepulse_paper_bot` (ochrona przed usunięciem włączona): wiersze
  `BTCUSDT_1d` (140 decyzji), `BTCUSDT_4h` (705 decyzji, 10 filli, 0 odrzuceń),
  `SHADOW_BTCUSDT_1d` (119 decyzji).
- Archiwum poza repo, `~/TradePulse_safety/binance_closing_20261202/`: kopia tych
  wierszy (`dynamodb_binance_rows.json`) i eksport filli demo
  (`demo_4h_fills_disposals.csv`: 10 filli, 5 zbyć, +26,17 USDT). Demo to wirtualne
  pieniądze, bez skutku podatkowego.
- Kod kanałów: `git checkout binance-final`.

## Czego kanały nauczyły (do planu, nie do powtórki)

- Wykonanie odtwarza backtest co do centa na obu interwałach; poślizg na demo
  mieścił się w założeniu 0,02%.
- 4h wygrał z trzymaniem BTC w tym oknie, ale przy opłacie 0,10%. Na Krakenie koszt
  to 0,536% na stronę, więc o 4h rozstrzygnie kandydat #13, nie ten wynik.
- Jedyna strata nieodwracalna: ciągłość zegara M5 (140 dni). Bramka B pilota liczy
  się od startu kanału Kraken.

## Surowe wyjście `gate.py`

```
=== M5 GATE A — EXECUTION FIDELITY — as of 2026-12-02 (day 139 of window) ===
  [PASS] log_completeness: 140 records covering 2026-07-15 → 2026-12-01, 140 bars expected
  [PASS] signal_parity: 140 targets reproduce exactly (window 399 bars)
  [PASS] price_parity: 140 prices match the exchange close exactly
  [PASS] no_lookahead: 140 records processed strictly after their bar closed
  [PASS] accounting_parity: 140 bars replay to the recorded book (±$0.01, 1 closed trades, modelled)
  [PASS] infrastructure: 139 day(s) with >=1 invocation, DLQ empty, no alarm fired, 0 function errors (alarm history only from 2026-11-02 17:35:23.390159+00:00 — CloudWatch keeps 30 days; errors and halts are read from metrics over the whole window)
VERDICT: PASS — live execution reproduces the backtest exactly
NOTE: Gate A does not unlock real money — only Gate B (profitability) opens M6.
=== M5 GATE REPORT — as of 2026-12-02 (day 139 of window, 1d bars) ===
bars: 140  equity: $9,579.99  net P&L: $-420.01  maxDD: -14.80%
sharpe(ann): -0.28
round trips: 1  days in market: 81  PF: 0.000  fee drag: n/a
PSR(>0): 0.433  DSR(N=30, bar to clear 1.14 ann.): 0.194  MinTRL: inf bars
sharpe(ann) 95% CI: [-3.48, 2.93]
buy&hold (with costs): return -8.03% vs strategy -4.20%  sharpe -0.35  maxDD -31.94%
longest drawdown: 71 bars (current 71)  effective observations: 1 trade(s)
  tightened B5 psr_vs_zero>=0.95: NOT met
  tightened B6 sharpe>=buy&hold: met
  tightened B7 window_days>=365: NOT met
VERDICT: INCONCLUSIVE_EXTEND — activity rule not met (round_trips 1 < 2 or days_in_market 81 < 10) — no evidence either way; keep papering, re-evaluate in 28 days
=== M5 GATE A — EXECUTION FIDELITY — as of 2026-12-02 (day 118 of window) ===
  [FAIL] log_completeness: 3 missing bar(s)
         - 2026-11-17 04:00:00+00:00
         - 2026-11-17 08:00:00+00:00
         - 2026-11-17 12:00:00+00:00
  [PASS] signal_parity: 705 targets reproduce exactly (window 399 bars)
  [PASS] price_parity: 705 prices match the exchange close exactly
  [PASS] no_lookahead: 705 records processed strictly after their bar closed
  [PASS] accounting_parity: 705 bars replay to the recorded book (±$0.01, 5 closed trades, recorded fills)
  [FAIL] infrastructure: 3 alarm transition(s) into ALARM; 3 function error(s)
         - tradepulse-venue-4h-errors @ 2026-11-17 16:11:44.315000+00:00
         - tradepulse-venue-4h-errors @ 2026-11-17 12:11:44.315000+00:00
         - tradepulse-venue-4h-errors @ 2026-11-17 08:11:44.313000+00:00
VERDICT: FAIL — execution is not faithful: log_completeness, infrastructure
NOTE: Gate A does not unlock real money — only Gate B (profitability) opens M6.
=== M5 GATE REPORT — as of 2026-12-02 (day 118 of window, 4h bars) ===
bars: 705  equity: $225.48  net P&L: $25.48  maxDD: -10.10%
sharpe(ann): 1.61
round trips: 5  days in market: 51  PF: 3.039  fee drag: n/a
PSR(>0): 0.833  DSR(N=30, bar to clear 1.14 ann.): 0.612  MinTRL: 2033 bars (1329 more needed)
sharpe(ann) 95% CI: [-1.65, 4.86]
buy&hold (with costs): return -7.58% vs strategy +12.74%  sharpe -0.39  maxDD -34.56%
longest drawdown: 536 bars (current 536)  effective observations: 5 trade(s)
note: fees are booked outside equity (fees_external) on this quantity-backed book — fee drag is not interpretable and net figures exclude the commission
skipped: tracking_error<10% (M5.3 input not supplied)
  gate max_drawdown<=25%: PASS
  gate profit_factor>=1.3: PASS
  gate net_pnl>0: PASS
  gate fee_drag<20%: FAIL
  tightened B5 psr_vs_zero>=0.95: NOT met
  tightened B6 sharpe>=buy&hold: met
  tightened B7 window_days>=365: NOT met
VERDICT: FAIL — failed: fee_drag<20%
```
