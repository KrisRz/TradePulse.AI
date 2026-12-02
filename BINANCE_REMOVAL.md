# Usunięcie Binance — plan wykonania

> **Stan: WYKONANE 2026-12-02** (planowane na 2026-11-18, sesja się wtedy nie odbyła).
> Etapy 0–5 zamknięte z dowodem poza Terraformem; etap 6 (dokumenty, review, PR)
> zamyka PR tej sesji. Otwarte zostaje jedno: klucz demo w panelu Binance (K).
> Odstępstwa od planu i rzeczy znalezione po drodze: sekcja „Wykonanie” na końcu.
> **Co:** usuwamy wszystko, co mamy na Binance: kanał 4h, shadow i bota 1d (M5).
> **Dlaczego:** `BINANCE.md` → „Decyzje” (odejście 2026-10-30) + analiza z 2026-11-17 niżej.
> Mapa zasobów: [`BINANCE.md`](BINANCE.md). Giełda bota: [`KRAKEN.md`](KRAKEN.md).
> Pozycja 12 w `plan.md` „🧭 PLAN OD 2026-11-14”.
>
> Etap zamyka **dowód spoza Terraforma**, nie deklaracja. Etapy idą po kolei.
> **K** = robi Krzysztof, reszta po stronie bota/kodu.

## Dlaczego teraz (pomiar 2026-11-17)

- **Demo API Binance leży.** `demo-api.binance.com` odpowiada `502 Bad Gateway`
  (`/api/v3/time`, `/api/v3/ping`); `api.binance.com` i `testnet.binance.vision` 200.
  Lambda `tradepulse-venue-4h` padła o 08:10, 12:10 i 16:10 UTC → trzy maile
  `ALARM: tradepulse-venue-4h-errors`. Ostatni udany przebieg 04:10 UTC.
- **Warunek wygaszenia jest spełniony od 2026-10-30:** paper Kraken działa
  (`tradepulse-paper-kraken`: 22 wywołania, 0 błędów).
- **Nic nie wisi:** księga 4h FLAT ($225,48, `qty 0`), bot 1d FLAT od 2026-11-11
  ($9 579,99 z $10 000).
- **Bot 1d nie daje nowej informacji:** na 19 wspólnych dniach z paper Kraken pozycja
  różni się w **0** dniach, wyjście tego samego dnia (11 XI). Bramka B pilota liczy
  365 dni od startu Krakena, nie od okna M5, więc M5 niczego nie odblokowuje.
- **Kraken nie zależy od Binance:** env Lambdy bez odwołań do Binance, kod Krakena
  importuje tylko `execution` (stałe BUY/SELL), `deadman`, `killswitch`, `run`.

**Jedyna strata nieodwracalna:** ciągłość zegara M5 (od 2026-07-16, 125 decyzji).
Zapis zostaje w DynamoDB, ale przerwanego zegara nie wznowimy.

## Co zostaje (nie ruszamy)

| Co | Dlaczego |
|---|---|
| DynamoDB `tradepulse_paper_bot`, wiersze `BTCUSDT_1d`, `BTCUSDT_4h`, `SHADOW_BTCUSDT_1d` | historia, koszt ~0; tabela jest wspólna z Krakenem |
| SNS `tradepulse-paper-bot-alerts` + subskrypcja e-mail | używa jej 5 alarmów Krakena; zmiana nazwy = nowe potwierdzenie maila, zero zysku |
| `var.pandas_layer_arn`, `var.aws_region`, `var.alert_email` | używa ich Kraken |
| Strefa Route53, domena, strona (`infra-site/`) | strona zostaje, zmienia się jej treść (etap 5) |
| `app/backend/backtesting/*` (pobieranie historii z Binance) | źródło danych do badań strategii, nie kanał handlu |
| `app/backend/paper_trading/execution.py`, `deadman.py`, `killswitch.py`, `run.py`, `feed.py::fetch_kraken_ohlc` | używa ich Kraken |

## Etap 0 — kontrola na start (tylko odczyt)

- [x] `main` aktualny, gałąź sesji `session/binance-removal-20261117` (już istnieje,
      z tym plikiem). Tag `binance-final` na commicie sprzed usuwania = punkt powrotu.
- [x] `delete_branch_on_merge` w repo = `true`.
- [x] Kraken zdrowy: ostatnia decyzja `XBTGBP_1d` z dzisiejszego baru, 0 błędów,
      4 alarmy Krakena `OK`.
- [x] Księgi **FLAT u źródła**: `BTCUSDT_4h` `qty = 0`, `BTCUSDT_1d` pozycja 0.
      ⚠️ Jeśli demo API wróciło w nocy i kanał 4h kupił: najpierw zamknąć do FLAT
      (`docs/RUNBOOK.md`), dopiero potem etap 2.
- [x] Stan demo API (`curl https://demo-api.binance.com/api/v3/time`) zapisany w raporcie.
- [x] `terraform state list` w `infra-serverless/` zapisany do scratchpada
      (lista „przed”); liczba zasobów porównana z listą w etapie 4.
- [x] Kolejki DLQ puste (`aws sqs get-queue-attributes … ApproximateNumberOfMessages`)
      dla `tradepulse-{paper-bot,shadow-bot,venue-4h}-scheduler-dlq`.

**Zamyka:** wszystkie odczyty zapisane w raporcie z etapu 1.

## Etap 1 — raport zamknięcia (zanim cokolwiek zniknie)

Logi Lambd mają retencję 30 dni i znikną razem z log groupami, więc odczyt najpierw.

- [x] Ostatnia ocena bramek kanałów Binance (`gate.py`, tylko odczyt):
      `--pk BTCUSDT_1d` (A, B) i `--pk BTCUSDT_4h` (A, B, C; C stoi na 10/20).
      ⚠️ Bramka A czyta ceny z `api.binance.com` (działa). Jeśli odczyt kanału 4h
      wymaga demo API, a ono dalej leży: zapisać to wprost i policzyć z DynamoDB.
- [x] Wynik końcowy obu ksiąg wobec samego trzymania BTC, liczba transakcji, maxDD,
      liczba wywołań i błędów z metryk CloudWatch za całe okno.
- [x] Zgodność 1d Binance vs paper Kraken dzień po dniu (2026-11-17: 19/19).
- [x] Eksport fillów demo (`scripts/hmrc_export.py`) do pliku poza repo, jako archiwum.
      Demo to wirtualne pieniądze, bez skutku podatkowego.
- [x] `CodeSha256` trzech Lambd w dniu zamknięcia.

**Zamyka:** `docs/BINANCE_CLOSING_REPORT_2026-12-02.md` w commicie.

## Etap 2 — wyłączenie harmonogramów (odwracalne, alarmy cichną)

- [x] `tradepulse-venue-4h-schedule` → `DISABLED`
- [x] `tradepulse-shadow-bot-daily` → `DISABLED`
- [x] `tradepulse-paper-bot-daily` → `DISABLED`

`aws scheduler update-schedule … --state DISABLED` (wymaga pełnej definicji
harmonogramu: pobrać `get-schedule`, odesłać z nowym stanem). Zmiana poza
Terraformem na kilka godzin, do etapu 4.

⚠️ Alarmy `*-no-invocation` zapalą się po wyłączeniu (venue po ~4–5 h, pozostałe
po ~25 h). To oczekiwane; znikają w etapie 4. Jeśli etap 4 nie wejdzie tego samego
dnia: wyłączyć im akcje (`aws cloudwatch disable-alarm-actions`).

**Zamyka:** `aws scheduler list-schedules` → trzy `DISABLED`, `tradepulse-paper-kraken-daily`
`ENABLED`; brak nowych wywołań w metrykach po najbliższym terminie.
**Powrót:** `--state ENABLED`.

## Etap 3 — kod i Terraform w repo (bez apply)

### 3a. Terraform `infra-serverless/`

- [x] **Najpierw przenieść to, czego używa Kraken, a co leży w `shadow.tf`:**
      `data "aws_caller_identity" "current"` i `variable "healthcheck_param_prefix"`
      → do `main.tf`. Bez tego usunięcie `shadow.tf` psuje `kraken_paper.tf`.
- [x] Usunąć `venue_4h.tf` (17 zasobów) i `shadow.tf` (15 zasobów) w całości
      (Lambdy, role i polityki IAM, log groupy, harmonogramy, DLQ, alarmy,
      filtr metryki kill-switcha, zmienne `binance_base_url`, `*_credentials_path`,
      `shadow_notional`, `venue_4h_*`).
- [x] Z `main.tf` usunąć bota 1d i jego status (20 zasobów): `aws_lambda_function.paper_bot`
      (z blokadą `ignore_changes`), `aws_lambda_function.status` + URL + permission,
      role `lambda_exec`, `scheduler`, `status_exec` z politykami, log groupy,
      `aws_sqs_queue.scheduler_dlq`, `aws_scheduler_schedule.daily_step`, 3 alarmy,
      `var.lambda_zip_path`, outputy. **Zostają:** tabela, SNS + subskrypcja, zmienne wspólne.
- [x] `dns.tf`: `bot.tradepulseai.co.uk` wskazuje na URL Lambdy statusu 1d, więc
      znika razem z nią: dystrybucja CloudFront `bot`, certyfikat + walidacja,
      rekordy, cache policy (6 zasobów). **Zostają:** strefa i domena.
      *Decyzja przy tym kroku (rekomendacja: usunąć):* strona ma własne `/api/state`,
      osobna „plain status page” dla wygaszonego bota nie ma czytelnika.
- [x] `terraform validate` + `terraform plan -target=<każdy usuwany adres>`:
      **tylko `destroy`**, 0 `add`, 0 `change`, żadnego adresu `kraken_*`,
      `aws_dynamodb_table`, `aws_sns_topic`, `aws_route53_zone`, domeny.
      Liczby 17/15/20/6 pochodzą z `grep` 2026-11-17: zweryfikować z `state list`.

### 3b. Kod aplikacji

- [x] Usunąć: `paper_trading/binance_demo.py`, `venue_handler.py`, `shadow_handler.py`,
      `shadow.py` i ich testy (`test_binance_demo.py`, `test_venue_handler.py`,
      `test_shadow.py`); skrypty `demo_roundtrip.py`, `backfill_venue_fill_20260806.py`.
- [x] `scripts/build_lambda_package.sh`: zostaje tylko `--kraken-paper`
      (i wariant pilota, gdy powstanie); `test_lambda_package.py` pod to.
- [x] `run.py` (`source="binance"` jako domyślne), `feed.py::fetch_klines`,
      `gate.py` (`CHANNELS` z `BTCUSDT_1d`/`BTCUSDT_4h`, domyślne `--pk`):
      domyślnym kanałem staje się Kraken. *Decyzja przy tym kroku (rekomendacja):*
      definicje kanałów Binance w `gate.py` usunąć, a raport z etapu 1 jest ostatnim
      odczytem; ponowna ocena z archiwum = `git checkout binance-final`.
- [x] `execution.py`, `portfolio.py`, `deadman.py`, `reporting/hmrc.py`,
      `test_execution_safety.py`, `test_portfolio_quantity.py`, `test_deadman.py`,
      `test_kraken_channel.py`: sprawdzić każde trafienie `grep -i binance`,
      usunąć ścieżki martwe po zniknięciu executora demo, zostawić wspólne.
- [x] Pełny zestaw testów zielony; `grep -ri binance app/backend/paper_trading`
      zwraca tylko to, co świadomie zostaje (z powodem w raporcie).

### 3c. Workflowy

- [x] `.github/workflows/infra-deploy.yml` odwołuje się do `secrets.BINANCE_API_KEY/SECRET`
      (martwy stos `infra/`): usunąć odwołania albo cały workflow, jeśli nic poza
      martwym stosem nie robi.

**Zamyka:** commit(y) na gałęzi sesji, testy zielone, plan Terraforma tylko `destroy`.

## Etap 4 — usunięcie zasobów w AWS (nieodwracalne)

- [x] **K: „wyjdź z auto mode”**, potem `terraform apply` zapisanego planu
      (`-target` na każdy usuwany adres, plan z etapu 3a). Usunąć `tfplan` po apply.
- [x] SSM (poza Terraformem, ręcznie): `/tradepulse/demo/key`, `/tradepulse/demo/secret`,
      `/tradepulse/healthcheck/venue-4h`, `/tradepulse/healthcheck/shadow`.
- [x] Sekrety GitHuba `BINANCE_API_KEY`, `BINANCE_API_SECRET` → `gh secret delete`.
- [ ] **K:** w panelu Binance Demo Trading skasować klucz API bota. Na healthchecks.io
      nie ma nic do skasowania (checki tych kanałów nigdy nie powstały).

**Zamyka — sprawdzenie poza Terraformem:**

| Odczyt | Oczekiwane |
|---|---|
| `aws lambda list-functions` (`tradepulse*`) | `tradepulse-paper-kraken`, `tradepulse-site-status` |
| `aws scheduler list-schedules` | tylko `tradepulse-paper-kraken-daily`, `ENABLED` |
| `aws cloudwatch describe-alarms --alarm-name-prefix tradepulse` | 4 alarmy `tradepulse-paper-kraken-*`, wszystkie `OK` |
| `aws sqs list-queues --queue-name-prefix tradepulse` | tylko `tradepulse-paper-kraken-scheduler-dlq` |
| `aws ssm describe-parameters` (`/tradepulse`) | `kraken/{key,secret}`, `healthcheck/paper-kraken` |
| `aws logs describe-log-groups` | bez `paper-bot`, `paper-bot-status`, `shadow-bot`, `venue-4h` |
| `aws dynamodb describe-table` + `get-item` na `BTCUSDT_1d`, `BTCUSDT_4h` | tabela `ACTIVE`, ochrona przed usunięciem włączona, wiersze są |
| `dig bot.tradepulseai.co.uk` | brak rekordu (jeśli decyzja „usunąć”) |
| `gh secret list` | bez `BINANCE_*` |
| następny przebieg Krakena (00:10 UTC) | decyzja w DynamoDB, 0 błędów, ping dead-mana |

## Etap 5 — strona tradepulseai.co.uk

Dziś strona pokazuje **wyłącznie** Binance i ani słowa o Krakenie (`grep -ci kraken`
w `web/index.html`, `web/js/main.js`, `infra-site/lambda/venue_status.py` = 0).
Po etapie 4 mówiłaby nieprawdę, więc to część tej pozycji, nie „wygląd strony”.

- [x] `infra-site/lambda/venue_status.py`: czyta `BTCUSDT_4h`, `BTCUSDT_1d`,
      `SHADOW_BTCUSDT_1d` → ma czytać `XBTGBP_1d` (paper Kraken); kanały Binance
      najwyżej jako zamknięta historia z datą końca.
- [x] `web/js/chart.js`: wykres i cena na żywo z `api.binance.com` / `wss://stream.binance.com`
      (`BTCUSDT · 4H · binance`) → ceny Krakena XBT/GBP 1d (REST `api.kraken.com`,
      WebSocket `wss://ws.kraken.com/v2`).
- [x] `web/index.html`: teksty o kanałach demo, `preconnect` do Binance i do `bot.`,
      przycisk „Plain status page ↗”.
- [x] `infra-site/main.tf`: CSP `connect_src` (dziś `bot.…`, `api.binance.com`,
      `wss://stream.binance.com`) → adresy Krakena. Apply z `-target`, po „wyjdź z auto mode”.
- [x] `scripts/deploy_site.sh` z katalogu repo.

**Zamyka:** strona otwarta w przeglądarce: cena na żywo działa, konsola bez błędów CSP,
`/api/state` zwraca stan Krakena, `grep -i binance` w `web/` zwraca tylko historię.

## Etap 6 — dokumenty, przegląd, PR

- [x] `BINANCE.md`: stan „wygaszone 2026-11-18”, lista „Wygaszanie” odhaczona,
      wpis w „Decyzje”, mapa zasobów zastąpiona tym, co zostało (historia w DynamoDB).
- [x] `plan.md`: pozycja 12 zamknięta z dowodem; bloki o hashach M5 i blokadzie
      `ignore_changes` oznaczone jako historia.
- [x] `KRAKEN.md`, `docs/RUNBOOK.md` (12 trafień), `README.md` (7 trafień): usunąć
      procedury i opisy kanałów Binance.
- [x] Pamięć projektu: `aws-infra-state`, `terraform-m5-redeploy-guard`,
      `executor-layer-and-testnet-track`, `operational-safety-net`, `m5-paper-clock`,
      `master-plan`, indeks `MEMORY.md`.
- [x] Jedno przejście Codexa (`codex review --base main` w czystym worktree),
      znaleziska sprawdzone, prawdziwe naprawione z testem.
- [x] **Jeden PR** na koniec sesji, merge jako admin przy zielonych checkach,
      `git fetch --prune`, gałąź lokalna usunięta.

**Zamyka:** PR zmergowany, pozycja 12 w `plan.md` przekreślona.

## Powrót, gdyby coś poszło źle

| Po etapie | Jak wrócić |
|---|---|
| 2 | włączyć harmonogramy (`--state ENABLED`) |
| 3 | nic nie wdrożono; `git revert` / porzucić commity |
| 4 | `git checkout binance-final` → build zipów → `terraform apply -target`; nowe klucze demo w SSM. Wraca infrastruktura, **nie wraca ciągłość zegara M5** |
| 5 | `infra-site` ma wersjonowany bucket: poprzednia wersja strony jednym `aws s3 cp` |

## Poza zakresem

- Konto **Binance live** (K., poza botem): brak kluczy API i pieniędzy bota; gdy
  Binance wznowi wypłaty, zostawić puste (`BINANCE.md`).
- Martwy stos `infra/` (App Runner) i stary kod `app/backend/{core,api,services,brain,ml}`
  z odwołaniami do Binance: kwarantanna, osobna pozycja, nie ta sesja.
- Provider AWS 6.x i runtime `python3.14` (pozycja 13): po tej pozycji łatwiejsze,
  bo znika zamrożona Lambda M5.

## Wykonanie 2026-12-02

- **Etap 0:** księgi FLAT, DLQ puste, 83 adresy w stanie, demo API odpowiadało 200
  (awaria z 17.11 trwała jeden dzień).
- **Etap 1:** `docs/BINANCE_CLOSING_REPORT_2026-12-02.md`, archiwum w
  `~/TradePulse_safety/binance_closing_20261202/`, tag `binance-final`.
- **Etap 2:** trzy harmonogramy `DISABLED`, potem usunięte w etapie 4 tego samego dnia.
- **Etap 3a/4:** plan z `-target` na 58 adresów: 0 add, 0 change, 58 destroy; apply
  wykonany. Liczby z planu (17/15/20/6) dały razem 58. Po apply stan ma 24 adresy:
  Kraken (18), tabela, SNS + subskrypcja, strefa, domena, `data.aws_caller_identity`.
  Sprawdzone poza Terraformem: 2 Lambdy, 1 harmonogram, 4 alarmy `OK`, 1 DLQ, 3 role,
  3 parametry SSM, tabela `ACTIVE` z ochroną i wierszami, `bot.tradepulseai.co.uk`
  bez rekordu, 0 sekretów w GitHubie.
- **Etap 3b:** kod kanałów usunięty; test 532 dni `kraken_paper_handler.run_step`
  przed i po daje identyczny stan. Zestaw: 622 → 500 testów (139 usuniętych razem
  z modułami, 17 nowych).
- **Etap 5:** strona czyta `XBTGBP_1d`, wykres dzienny i cena na żywo z Krakena,
  CSP `connect-src 'self' https://api.kraken.com wss://ws.kraken.com`; sprawdzone
  w przeglądarce (cena na żywo, 400 barów, 2 znaczniki, konsola bez błędów).

**Odstępstwa i znaleziska:**
- Kanały Binance w `gate.py` usunięte, ale maszyneria bramki C i replay filli zostały:
  użyje ich pilot na Krakenie.
- `run.py step` odmawia teraz żywej księgi w DynamoDB (bez kill-switcha i F7
  ominąłby zabezpieczenia); dopisany test.
- Lambda `tradepulse-paper-kraken` działa dalej na paczce z 2026-10-30
  (`gDrD0yUv…`). Usunięcie kodu Binance jej nie dotknęło i nie było wdrażane;
  nowa paczka pójdzie z Lambdą pilota (pozycja 9).
- W stanie Terraforma zostały stare **outputy** (`status_url`, `shadow_function_name`
  itd.): apply z `-target` ich nie czyści. Bez wpływu na zasoby; znikną przy
  pierwszym apply bez celu, którego nie robimy, albo przy podbiciu providera
  (pozycja 13).
- `scripts/hmrc_export.py` ma dalej domyślne `--pk BTCUSDT_4h --quote USDT`;
  zmiana domyślnych razem z pk pilota (pozycja 9).
- Workflowy `backend-deploy.yml` i `frontend-deploy.yml` celują w martwy stos
  `infra/` (tylko ręczne): poza zakresem, razem z kwarantanną starego kodu.
