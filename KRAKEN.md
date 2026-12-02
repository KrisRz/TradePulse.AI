# Kraken — mapa i decyzje

> Jedno miejsce na wszystko, co dotyczy Krakena: konta, pieniądze, klucze, co
> z niego korzysta, co postanowiliśmy. Nowa decyzja albo zmiana stanu = nowy wpis
> w „Decyzje” i poprawka mapy w tym samym commicie.
>
> Stan na **2026-12-02**. Para do Krakena: [`BINANCE.md`](BINANCE.md) (Binance
> wygaszony 2026-12-02; Kraken jest jedyną giełdą i jedynym kanałem bota).

## W skrócie

**Kraken to giełda bota, także na prawdziwe pieniądze.** Kolejność:
1. **Paper na cenach Krakena** (XBT/GBP 1d, £200 wirtualne). Zegar ruszył
   2026-10-30.
2. **Pilot** (£200 prawdziwe), gdy paper spełni P1–P4. Ocena 2026-12-02: P1 PASS,
   P2 PASS, **P3 FAIL** (£194,32 < £200) → pilot nie startuje; następna ocena
   2026-12-25 (`docs/PILOT_EVAL_2026-12-02.md`).
3. **Zwiększanie kapitału** wyłącznie po bramce B.

## Konta

| Konto | Stan | Kto | Pieniądze | Klucze API |
|---|---|---|---|---|
| **Kraken live** (kraken.com) | **otwarte i zweryfikowane 2026-10-30**: paszport, rezydencja podatkowa UK z TIN, oświadczenie „not a US person”, profil FCA „Restricted Investor”, test wiedzy o ryzyku 8/8. Panel pokazuje rynek BTC/GBP. Obowiązuje 24 h „cooling off” przed pierwszym zakupem krypto (wymóg UK). | user | **£9,51 / 0 BTC** (2026-11-15, po teście executora i pomiarze post-only; wpłata testowa £10). Pilot: ~£200 przelewem Faster Payments z banku w UK (darmowy, min. £1) | **jeden** klucz `tradepulse-bot` od 2026-11-14: saldo + zlecenia, **bez wypłat**, w SSM `/tradepulse/kraken/{key,secret}` |
| Sandbox spot | **nie istnieje** | — | — | — |

Paper **nie potrzebuje konta**: ceny Krakena są publiczne. Konto i klucz są
potrzebne dopiero do pilota (warunek P4).

## Rynek i koszty (sprawdzone 2026-10-30)

- Para: **XBT/GBP** (API: `XXBTZGBP`, `online`). `ordermin` 0,00006 BTC,
  `costmin` £0,43, krok ceny 0,1.
- Opłaty, najniższy próg: **0,40% maker / 0,80% taker**. Pilot liczy 0,80% (zlecenia
  rynkowe).
- Książka XBT/GBP: spread 0,02–0,96 bps, kupno £100 kosztuje 0,002% ponad cenę
  środkową.
- Regulacje: licencja MiCA (Central Bank of Ireland) i rejestracja FCA (Payward Ltd,
  FRN 928768). Legalny dla rezydenta UK.
- Ceny dzienne: publiczne `OHLC` (`interval=1440`), maksymalnie 720 ostatnich barów.
  Ostatni bar jest otwarty, odrzucamy go.

## Jak bot handluje

- Strategia bez zmian: EMA20/100 long-only, stop F7 10%, decyzja raz dziennie po
  zamknięciu baru UTC.
- **Połowa konta (`w = 0,5`) z pasmem 0,15:** przy wejściu inwestuje 50%. Gdy udział
  BTC wyjdzie poza 35–65%, wraca do 50% (~0,6 razy w roku, koszt ~0,07% rocznie).
- **Kill-switch konta:** equity ≤ 75% szczytu → zamknięcie pozycji, stop, alarm,
  ręczne uzbrojenie.
- ⚠️ **Gotówkowa połowa nie jest nietykalna:** po spadku BTC korekta dokupuje
  z gotówki do 50%. W długim spadku zatrzymuje to dopiero kill-switch konta.

## Co w AWS korzysta z Krakena

Od 2026-12-02 to cała produkcja bota: 2 Lambdy (`tradepulse-paper-kraken`
i `tradepulse-site-status` dla strony), 1 harmonogram, 4 alarmy, 48 zasobów
Terraforma w dwóch rootach. Kanały Binance usunięte
(`docs/BINANCE_CLOSING_REPORT_2026-12-02.md`).

| Zasób | Stan |
|---|---|
| Lambda `tradepulse-paper-kraken` (XBT/GBP 1d, paper £200) | ✅ **działa od 2026-10-30** (Terraform `-target`, 17 zasobów). Handler `kraken_paper_handler.handler`, `CodeSha256` `gDrD0yUv…Y4oGqDo=` (deploy 2026-10-30 16:02 UTC z ponowieniami i DLQ; sprawdzone w AWS 2026-11-14). Usunięcie kodu Binance 2026-12-02 nie było wdrażane na tę Lambdę; nowa paczka pójdzie z Lambdą pilota |
| Harmonogram `tradepulse-paper-kraken-daily` | ✅ `cron(10 0 * * ? *)`: 00:10 UTC (00:10 GMT, 01:10 BST) |
| Alarmy | ✅ `-errors`, `-no-invocation`, `-dlq`, `-killswitch` (metric filter `KILL SWITCH:` → `TradePulse/paper-kraken/KillSwitchHalts`) |
| DynamoDB `tradepulse_paper_bot`, pk `XBTGBP_1d` | ✅ pierwsza decyzja: bar 2026-10-29, LONG po £58 128,8, equity £199,18 |
| Dead-man ping | ✅ **działa od 2026-10-30**: check `tradepulse-paper-kraken` w healthchecks.io (okres 1 dzień, grace 2 h, alert mailem), URL w SSM `/tradepulse/healthcheck/paper-kraken` (SecureString). Ping sprawdzony: „Last Ping: now”. |
| Executor Krakena (`kraken_api.py`, `kraken_executor.py`) | ✅ 2026-11-14: test T0–T8 na prawdziwych zleceniach **PASS 9/9** (`docs/KRAKEN_EXECUTOR_RESULTS_2026-11-14.md`). Jeszcze nie wpięty w Lambdę (plan, pozycja 9) |
| DynamoDB pk `XBTGBP_exectest` | księga i 5 filli testu executora (prawdziwe zlecenia, do eksportu HMRC) |
| SSM: klucz API | ✅ 2026-11-14: `/tradepulse/kraken/{key,secret}` (SecureString), klucz `tradepulse-bot`: saldo, zlecenia otwarte i zamknięte, składanie, anulowanie; bez wypłat i wpłat (sprawdzone przez API) |

## Decyzje

| Data | Decyzja | Dlaczego | Dokument |
|---|---|---|---|
| 2026-09-16 | Kraken oceniony jako zapas: tylko 1d (4h nie przeżywa opłat) | Opłaty 0,40/0,80% | pamięć `kraken-venue-assessment` |
| 2026-10-30 | Pilot na prawdziwych pieniądzach **przed** bramką B, ~£200 | User chce zacząć zarabiać, bez ryzykowania tysięcy na niesprawdzonym | `docs/KRAKEN_PILOT_PREREGISTRATION_2026-10-30.md` |
| 2026-10-30 | Limit spadku 25% liczony na **całym koncie**, `w = 0,5` | Limit dotyczy pieniędzy usera, a gotówka obok bota nie spada | jw. |
| 2026-10-30 | **Kraken = giełda bota** | Pomiar pre-rejestrowany: PASS 4/4 (zysk wobec trzymania BTC przy 0,80%, limit konta, zgodność danych 99,6%, koszt kupna) | `docs/KRAKEN_VENUE_RESULTS_2026-10-30.md` |
| 2026-10-30 | Para **XBT/GBP** | Pieniądze usera są w GBP, bez przewalutowania; strategia w GBP przechodzi 4/4 | jw. |
| 2026-10-30 | Najpierw **paper na Krakenie**; pilot dopiero po: P1 ≥ 28 dni bez błędów, P2 bramka A PASS, P3 saldo paper > startowe, P4 konto + wpłata + klucz | Warunek usera: paper ma pokazać zarobek przed prawdziwymi pieniędzmi | `docs/KRAKEN_PILOT_PREREGISTRATION_2026-10-30.md` |
| 2026-10-30 | Trzymanie połowy konta **z korektą (pasmo 0,15)**, nie tylko przy wejściu | Sama połowa przy wejściu: spadek do −40,7%, limit trzyma w 49% okien 2-letnich; z korektą −26,7% i 78% | `docs/KRAKEN_SIZING_RESULTS_2026-10-30.md` |
| 2026-10-30 | Konto Kraken otwarte i zweryfikowane, **bez wpłaty i bez klucza** do czasu P1–P3 | Pieniądze nie leżą na giełdzie, zanim paper pokaże wynik | ten plik |
| 2026-10-30 | **Start papieru na Krakenie** (zegar P1–P3) | Kod i infrastruktura gotowe, bramka A dzień 0 PASS | ten plik |
| 2026-10-30 | Zlecenia rynkowe (taker 0,80%), post-only (0,40%) później | Backtest i projekt liczą 0,80%; post-only dokłada ryzyko braku wykonania | `docs/KRAKEN_PILOT_PREREGISTRATION_2026-10-30.md` |
| 2026-11-14 | **Test executora minimalnymi prawdziwymi zleceniami (~£5), niezależnie od P3**; P3 dla pilota bez zmian | Kraken nie ma sandboxa, a P3 zależy od rynku, nie od jakości executora (16. dnia papieru: £194,32, bot poza rynkiem) | `plan.md` „STAN BOTA 2026-11-14” |
| 2026-11-14 | **Post-only 0,40%** z przejściem na taker po terminie jako osobny kandydat po executorze | Jedyny znaleziony mechanizm obniżki kosztu o połowę | jw. |
| 2026-11-14 | Zasady executora R1–R13, stop awaryjny **20%** na giełdzie, test T0–T8 z wpłatą **£20** i budżetem straty £3 | Stop 20% zadziałałby przed F7 raz na 15 transakcji 2017–2026 (12%: 4 razy) | `docs/KRAKEN_EXECUTOR_PREREGISTRATION_2026-11-14.md` |
| 2026-11-15 | **Post-only przyjęty** dla wejść, korekt i wyjść na sygnał (termin 15 min, potem market); wyjścia wymuszone zawsze market | Pomiar 20 prawdziwych zleceń: maker 85%, 0,536% na stronę vs 0,80%, 4/4 kryteria | `docs/POSTONLY_RESULTS_2026-11-15.md` |
| 2026-12-02 | **Kanały Binance usunięte**; Kraken jedynym kanałem, strona pokazuje paper Kraken | Decyzja z 2026-11-17 (awaria demo API Binance), potwierdzona 2026-12-02; bot 1d na Binance nie różnił się od papieru Kraken w żadnym z 34 wspólnych dni | `docs/BINANCE_CLOSING_REPORT_2026-12-02.md` |

## Do zrobienia (po kolei)

- [x] Księga z częściową pozycją i korektą 50/50 (2026-10-30): `PaperPortfolio(exposure, rebalance_band, min_rebalance)`, reguła w `backtesting/sizing.py`. Golden master nietknięty, 16 nowych testów, mutacje 8/8, replay prawdziwej księgi: R2 PASS (93% / 77%).
- [x] Ceny Krakena w bocie (`feed.fetch_kraken_ohlc`) i w bramce A (2026-10-30). ⚠️ Kraken trzyma 720 świec, więc bramka A działa do ~315. dnia kanału. Przed tym trzeba archiwizować bary (do zrobienia przed ~2027-09).
- [x] Lambda paper Kraken + harmonogram + alarmy (2026-10-30). **Zegar wystartował 2026-10-30** (pierwsza decyzja, bar 2026-10-29). Bramka A dzień 0: PASS 6/6.
- [x] User: konto Kraken + KYC (2026-10-30). Wpłata i klucz dopiero przed pilotem (P4).
- [x] Executor Krakena + test T0–T8 minimalnymi prawdziwymi zleceniami (2026-11-14, PASS 9/9).
- [x] Kandydat post-only: PRZYJĘTY 2026-11-15 (wpięcie w Lambdę pilota przy pozycji 9).
- [ ] Ocena P1–P4 co 28 dni → pilot. **2026-12-02** (ocena z 2026-11-27, policzona z opóźnieniem): P1 PASS, P2 PASS, **P3 FAIL** (equity paper £194,32 < £200), P4 częściowo → pilot nie startuje (`docs/PILOT_EVAL_2026-12-02.md`). Następna: **2026-12-25**.
- [ ] Lambda pilota (plan, pozycja 9): kod papieru + executor z post-only, wdrożona wyłączona.
