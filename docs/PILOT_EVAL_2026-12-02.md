# Ocena warunku startu pilota P1–P4 — 2026-12-02 (dzień 34 papieru Kraken)

> Ocena z cyklu 28 dni miała wypaść **2026-11-27** i się nie odbyła (sesji nie
> było). Policzona dziś obecnym `gate.py`, tylko odczyt. Warunek i jego brzmienie:
> `docs/KRAKEN_PILOT_PREREGISTRATION_2026-10-30.md` → „WARUNEK STARTU PILOTA”.
> Progi bez zmian.

## Werdykt: pilot NIE startuje (P3 niespełnione)

| Warunek | Wynik | Dowód |
|---|---|---|
| **P1** — ≥ 28 dni papieru, 0 błędów funkcji | **PASS** | dzień 34; `tradepulse-paper-kraken`: 37 wywołań, 0 błędów (metryki CloudWatch 2026-10-30 → 2026-12-02); 33 dni z wywołaniem, DLQ pusta, 0 haltów |
| **P2** — bramka A na kanale Kraken paper | **PASS 6/6** | 34 bary 2026-10-29 → 2026-12-01: sygnał, cena i księga odtwarzają się dokładnie |
| **P3** — equity paper po opłatach > startowe | **FAIL** | £194,32 wobec £200,00 (−2,84%); brakuje £5,68. Pozycja zamknięta, więc nie ma nic do wyceny po bieżącej cenie |
| **P4** — konto, wpłata, klucz bez wypłat | częściowo | konto zweryfikowane i klucz `tradepulse-bot` w SSM są od 2026-11-14; wpłata do ~£200 jest krokiem po P1–P3. Salda konta dziś nie czytano |

Następna ocena: **2026-12-25**, potem 2027-01-22.

## Liczby (kanał `XBTGBP_1d`, £200, `w = 0,5`, pasmo 0,15, koszt 0,80%)

| | Bot | Buy & hold (z kosztami) |
|---|---|---|
| Wynik | **−2,84%** (£194,32) | **−22,52%** |
| maxDD | −3,76% | −24,64% |
| Transakcje | 1 zamknięta (wejście bar 2026-10-29 po £58 128,8, wyjście 2026-11-11), 13 dni w rynku | — |

Bot jest w gotówce od 2026-11-11. Od wyjścia BTC spadł o kolejne ~18%
(zamknięcie Krakena 2026-11-11: £55 738,7 → 2026-12-01: £45 784,0).

## Co wynika z P3 (odczyt, nie zmiana reguły)

- W gotówce equity się nie zmienia, więc P3 może przejść dopiero po nowym wejściu
  i odrobieniu £5,68, czyli ~2,9% konta. Przy połowie konta w BTC i opłacie wejścia
  to ruch BTC o około +6,7% ponad cenę wejścia.
- Sygnał 2026-12-01 (zamknięcia Krakena): EMA20 = £48 043, EMA100 = £54 370,
  EMA20 jest 11,6% pod EMA100.
- Opis historii samej reguły EMA20/100 na danych 1d Binance 2017-09 → 2026-07-15
  (bez F7, tylko do orientacji, n małe): na 14 przerw w pozycji mediana trwała
  80 dni; w 9 przerwach, w których EMA20 zeszła ≥ 11% pod EMA100, mediana to
  111 dni (zakres 51–279). Obecna przerwa trwa 21 dni.
- Wniosek: ocena 2026-12-25 najpewniej też skończy się na P3. To zgodne z zapisem
  z pre-rejestracji: P3 jest warunkiem komfortu i ochroną przed startem w złym
  momencie, nie dowodem przewagi.

## Bramka B na kanale Kraken (poglądowo, okno 34 dni)

`INCONCLUSIVE_EXTEND`: reguła aktywności niespełniona (1 transakcja < 2).
B5 niespełnione, B6 spełnione (Sharpe ≥ buy & hold), B7 niespełnione (34 < 365 dni).

## Zdrowie produkcji 2026-12-02

- 14/14 alarmów `OK`, 4/4 harmonogramy `ENABLED`.
- Wywołania / błędy od 2026-10-30: `paper-kraken` 37 / 0, `paper-bot` 34 / 0,
  `shadow-bot` 34 / 0, `venue-4h` 203 / 3.
- Trzy błędy `venue-4h` to awaria `demo-api.binance.com` z 2026-11-17 (502).
  Dziś demo API odpowiada 200 i kanał 4h zapisuje decyzje (ostatnia 16:10 UTC).
- Kanały Binance bez zmian od 2026-11-15: 1d M5 $9 579,99 (−4,20%, FLAT od
  2026-11-11), 4h demo $225,48 (+12,74%, FLAT, bramka C 10/20).

## Surowe wyjście

```
=== M5 GATE A — EXECUTION FIDELITY — as of 2026-12-02 (day 33 of window) ===
  [PASS] log_completeness: 34 records covering 2026-10-29 → 2026-12-01, 34 bars expected
  [PASS] signal_parity: 34 targets reproduce exactly (window 399 bars)
  [PASS] price_parity: 34 prices match the exchange close exactly
  [PASS] no_lookahead: 34 records processed strictly after their bar closed
  [PASS] accounting_parity: 34 bars replay to the recorded book (±$0.01, 1 closed trades, modelled)
  [PASS] infrastructure: 33 day(s) with >=1 invocation, DLQ empty, no alarm fired, 0 function errors, 0 kill-switch halts (alarm history only from 2026-11-02 17:17:22.487488+00:00 — CloudWatch keeps 30 days; errors and halts are read from metrics over the whole window)
VERDICT: PASS — live execution reproduces the backtest exactly

=== M5 GATE REPORT — as of 2026-12-02 (day 34 of window, 1d bars) ===
bars: 34  equity: $194.32  net P&L: $-5.68  maxDD: -3.76%
sharpe(ann): -2.15
round trips: 1  days in market: 13  PF: 0.000  fee drag: n/a
PSR(>0): 0.245  DSR(N=30, bar to clear 1.14 ann.): 0.146  MinTRL: inf bars
sharpe(ann) 95% CI: [-8.27, 3.97]
buy&hold (with costs): return -22.52% vs strategy -2.84%  sharpe -6.24  maxDD -24.64%
longest drawdown: 27 bars (current 27)  effective observations: 1 trade(s)
  tightened B5 psr_vs_zero>=0.95: NOT met
  tightened B6 sharpe>=buy&hold: met
  tightened B7 window_days>=365: NOT met
VERDICT: INCONCLUSIVE_EXTEND — activity rule not met (round_trips 1 < 2 or days_in_market 13 < 10)
```

Kwoty w raporcie `gate.py` mają znak `$`, ale kanał `XBTGBP_1d` liczy w GBP.

Komendy: `.venv/bin/python -m app.backend.paper_trading.gate --source dynamodb
--pk XBTGBP_1d` (z `--fidelity` dla bramki A), profil AWS `management-admin`.
