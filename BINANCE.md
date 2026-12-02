# Binance — mapa i decyzje

> Jedno miejsce na wszystko, co dotyczy Binance: co jest na kontach, co z niego
> korzysta, co postanowiliśmy. Nowa decyzja albo zmiana stanu = nowy wpis w
> „Decyzje” i poprawka mapy w tym samym commicie.
>
> Stan na **2026-12-02**. Para do Binance: [`KRAKEN.md`](KRAKEN.md).

## W skrócie

**Binance jest wygaszony (2026-12-02).** Bot nie ma na Binance żadnego kanału,
zasobu w AWS, klucza ani kodu handlowego. Giełdą bota jest Kraken. Z Binance
zostały tylko: historia w DynamoDB, publiczne dane historyczne do badań i jedna
rzecz po stronie usera (klucz demo do skasowania w panelu).

## Konta

| Konto | Co to jest | Pieniądze | Klucze API | Stan |
|---|---|---|---|---|
| **Binance live** (binance.com) | Prawdziwe konto usera, kraj zamieszkania **Polska** (reżim UE) | **brak** | **żadnych**, nigdy nie zakładaliśmy | Od 2026-07-01 nowe zlecenia spot zablokowane (MiCA). 2026-10-29 włamanie (~$6,3 mld wg prasy), wypłaty wznawiane etapami od 2026-11-01. Poza botem. |
| **Binance Demo Trading** (demo-api.binance.com) | Osobne środowisko z wirtualnymi pieniędzmi | wirtualne | ⬜ klucz bota **do skasowania w panelu przez usera**; z SSM usunięty 2026-12-02 | Nieużywane od 2026-12-02 |

## Co zostało

| Co | Gdzie | Po co |
|---|---|---|
| Historia kanałów | DynamoDB `tradepulse_paper_bot`, pk `BTCUSDT_1d` (140 decyzji), `BTCUSDT_4h` (705 decyzji, 10 filli), `SHADOW_BTCUSDT_1d` | zapis, koszt ~0; strona pokazuje fille 4h jako zamknięty, datowany zapis |
| Kopia poza repo | `~/TradePulse_safety/binance_closing_20261202/` | wiersze DynamoDB + eksport filli demo |
| Kod kanałów | tag gita `binance-final` | ponowna ocena z archiwum albo przywrócenie |
| Raport zamknięcia | `docs/BINANCE_CLOSING_REPORT_2026-12-02.md` | ostatni odczyt bramek i wyników |
| Dane historyczne do badań | `data/ml/historical/*USDT_*.csv`, `scripts/fetch_fresh_historical_data.py`, `app/backend/backtesting/*` | źródło danych badań strategii, nie kanał handlu |

Usunięte 2026-12-02 (sprawdzone poza Terraformem): Lambdy `tradepulse-paper-bot`,
`tradepulse-paper-bot-status`, `tradepulse-venue-4h`, `tradepulse-shadow-bot`,
ich harmonogramy, role, kolejki DLQ, log groupy i 10 alarmów; `bot.tradepulseai.co.uk`
(CloudFront, certyfikat, rekord); SSM `/tradepulse/demo/*` i
`/tradepulse/healthcheck/{venue-4h,shadow}`; sekrety GitHuba `BINANCE_API_KEY/SECRET`;
moduły `binance_demo.py`, `venue_handler.py`, `shadow.py`, `shadow_handler.py`,
`lambda_handler.py`, `status_handler.py`.

## Wyniki końcowe (2026-12-02)

- **Bot 1d (M5), $10k paper:** −4,20% wobec samego trzymania BTC −8,03%, maxDD
  −14,80% / −31,94%, 1 transakcja, 140 dni. Bramka A PASS, B `INCONCLUSIVE_EXTEND`.
- **Kanał 4h, $200 demo:** +12,74% wobec −7,58%, 5 transakcji, PF 3,04, maxDD
  −10,10% / −34,56%. Bramka C zatrzymana na 10/20 filli.
- **1d Binance vs paper Kraken:** 34/34 wspólne dni z identyczną pozycją.

## Decyzje

| Data | Decyzja | Dlaczego | Dokument |
|---|---|---|---|
| 2026-08-06 | Kanał 4h i shadow na Binance Demo | Prawdziwe zlecenia bez prawdziwych pieniędzy | `docs/` M5/E-track |
| 2026-09-16 | Zostajemy na demo, M6 i giełda odłożone | Konto live: brak rynków USDT, banner MiCA | `plan.md` |
| 2026-10-30 | Konto live z krajem Polska **nie nadaje się** do bota | MiCA: konta UE bez nowych zleceń spot od 2026-07-01; Binance bez licencji MiCA i bez zezwolenia FCA | — |
| 2026-10-30 | **Odchodzimy z Binance, prawdziwe pieniądze na Kraken** | Brak dostępu + hack 2026-10-29. Pomiar: Binance tańszy tylko o ~0,05 Sharpe'a | `docs/KRAKEN_VENUE_RESULTS_2026-10-30.md` |
| 2026-10-30 | Demo działa dalej do startu paper Kraken | Nie zostawiamy bota bez działającego kanału | ten plik |
| 2026-11-17 | Usuwamy wszystko: 4h, shadow **i bota 1d (M5)** | Demo API padło na dzień (502), paper Kraken działa, bot 1d nie daje nowej informacji | `BINANCE_REMOVAL.md` |
| 2026-12-02 | **Usunięte**, mimo że demo API wróciło | Decyzja K. potwierdzona; powody z 17.11 poza awarią stoją | `docs/BINANCE_CLOSING_REPORT_2026-12-02.md` |

## Do zrobienia (user, poza botem)

- [ ] **Skasować klucz API bota w panelu Binance Demo Trading.** W AWS już go nie ma.
- [ ] Konto live: gdy wypłaty działają, zostawić puste. Kraj zamieszkania na koncie
      powinien zgadzać się z rzeczywistym (UK). To sprawa regulaminu, niezależna od bota.

## Bezpieczeństwo po hacku 2026-10-29

- Nie klikać linków w mailach i SMS-ach „od Binance”. Ostrzeżenia czytać tylko
  w aplikacji.
- Na koncie live nie ma kluczy API. Jeśli kiedyś się pojawią, to nie nasze, usunąć.
