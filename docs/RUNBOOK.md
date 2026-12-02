# RUNBOOK — co robić, gdy coś pójdzie nie tak

> **Dla kogo:** dla siebie za pół roku, o trzeciej w nocy, po e-mailu z alarmem.
> Każda sekcja to: **objaw → co to znaczy → co zrobić**, z komendami do wklejenia.
>
> **Zasada nadrzędna:** nic w tym systemie nie wymaga natychmiastowej reakcji
> *poza* jednym przypadkiem — pozycja otwarta na giełdzie, której bot nie potrafi
> zamknąć. **Dziś ten przypadek nie istnieje:** jedyny kanał to paper na Krakenie
> (`tradepulse-paper-kraken`), który nie wysyła zleceń i nie trzyma kluczy. Wróci
> z Lambdą pilota (plan, pozycja 9). Do tego czasu wszystko może poczekać do rana.
> Pośpiech przy pieniądzach psuje więcej, niż naprawia.
>
> Stan na **2026-12-02**. Kanały Binance są zamknięte — patrz §14.

---

## 0. Pierwsze 60 sekund — jeden przebieg diagnostyczny

```bash
cd /Applications/TradePuls
export AWS_PROFILE=management-admin AWS_DEFAULT_REGION=eu-west-2
# token wygasł → aws sso login --sso-session postra

# 1. Czy Lambdy żyją
for f in tradepulse-paper-kraken tradepulse-site-status; do
  printf "%-28s " $f
  aws lambda get-function-configuration --function-name $f --region eu-west-2 \
    --query '[State,LastModified,CodeSha256]' --output text
done

# 2. Które alarmy są zapalone (są cztery: tradepulse-paper-kraken-
#    errors, -no-invocation, -dlq, -killswitch)
aws cloudwatch describe-alarms --region eu-west-2 --state-value ALARM \
  --query 'MetricAlarms[].[AlarmName,StateReason]' --output text

# 3. Co bot myśli, że ma
curl -s https://tradepulseai.co.uk/api/state | python3 -m json.tool | head -40

# 4. Stan bezpiecznika prosto z księgi (pk XBTGBP_1d), tylko odczyt
PAPER_STATE_BACKEND=dynamodb \
  .venv/bin/python -m app.backend.paper_trading.run killswitch --symbol XBTGBP --timeframe 1d
```

Klucz partycji to `<symbol>_<timeframe>`. `XBTGBP` i `1d` są domyślne w `run.py`,
ale podawaj je jawnie: w tabeli leżą też wiersze zamkniętych kanałów Binance.

Kanał paper nie ma konta na giełdzie, więc **księga w DynamoDB jest jedynym
źródłem prawdy**. Rozjazd księgi z kontem (połowa dawnych scenariuszy) wróci
dopiero z pilotem — §2, §3 i §6.

---

## 1. 🔴 „KILL SWITCH" — bramka bezpieczeństwa zadziałała

**Objaw:** alarm `tradepulse-paper-kraken-killswitch`, albo e-mail z dead-man
switcha o niepowodzeniu, albo `"killswitch": {"halted": true}` w `/api/state`.

**Co to znaczy:** jeden z progów pękł — T1 obsunięcie konta >25% od szczytu, T3
strata >15% w jednym barze — albo ocena bezpiecznika sama rzuciła wyjątkiem
(`T0_EVALUATION_FAILED`, fail-closed). T2 (rozjazd egzekucji >10% kapitału
startowego) na kanale paper nie jest liczony, bo nie ma filli z giełdy.

Bezpiecznik działa w środku kroku: cel pozycji zostaje ustawiony na 0, więc
księga **zamyka pozycję zwykłym wpisem w logu decyzji** i kanał przestaje
handlować. Lambda dalej uruchamia się co dzień, zapisuje decyzję z celem 0
i pinguje dead-man na `/fail`, dopóki człowiek nie uzbroi kanału ponownie. Linia
`KILL SWITCH:` w logu (i alarm) pojawia się tylko przy pierwszym zatrzymaniu.
To jest zachowanie zamierzone, nie awaria.

**Co zrobić — bez pośpiechu:**

```bash
# 1. Dlaczego (halt_reason, halt_detail, halted_at, peak_equity)
PAPER_STATE_BACKEND=dynamodb AWS_PROFILE=management-admin AWS_DEFAULT_REGION=eu-west-2 \
  .venv/bin/python -m app.backend.paper_trading.run killswitch --symbol XBTGBP --timeframe 1d

# 2. Czy pozycja jest zamknięta: "position_label": "FLAT", "qty": 0
curl -s https://tradepulseai.co.uk/api/state | python3 -m json.tool | head -40
```

3. **Zrozum przyczynę, zanim wrócisz.** T1/T3 oznaczają, że rynek zrobił coś poza
   kopertą, na którą projektowaliśmy (T1 to limit spadku całego konta z
   pre-rejestracji pilota). T3 i T0 traktuj najpierw jak podejrzenie błędu: zła
   świeca z Krakena albo wyjątek w kodzie.
4. **Re-arm jest świadomą decyzją człowieka.** Nie ma auto-rearmu i nie ma timera —
   celowo:

```bash
PAPER_STATE_BACKEND=dynamodb AWS_PROFILE=management-admin AWS_DEFAULT_REGION=eu-west-2 \
  .venv/bin/python -m app.backend.paper_trading.run rearm --symbol XBTGBP --timeframe 1d \
    --confirm --note "powód, dla którego to jest bezpieczne — trafia do audytu"
```

Szczyt equity resetuje się do bieżącego, inaczej T1 odpaliłby natychmiast znowu.
Do logu decyzji trafia wpis `rearm#<czas>` z powodem. Od następnego przebiegu
(00:10 UTC) bot znów idzie za sygnałem.

`rearm` i `killswitch` działają na księdze w DynamoDB. `step` jej odmawia: żywą
księgę prowadzi wyłącznie Lambda, bo tylko ona ma przed księgą bezpiecznik
i limity pozycji. Nie uruchamiaj `rearm` w okolicach 00:10 UTC (§4).

Zatrzymanie liczy się w ocenie: bramka A czyta metrykę `KillSwitchHalts`
w kryterium infrastruktury.

---

## 2. 🔴 Księga jest za kontem — dopiero z pilotem

Kanał paper nie wysyła zleceń, więc ten scenariusz **nie może dziś wystąpić**.
Procedura uzgadniania księgi z kontem Krakena przyjdzie z Lambdą pilota (plan,
pozycja 9). W kodzie executora jest już reguła R11: przebieg, który zastaje na
koncie mniej BTC niż w księdze albo otwarte zlecenia, których księga nie zna,
kończy się `ExecutorHalt` i nie wysyła nic
(`docs/KRAKEN_EXECUTOR_PREREGISTRATION_2026-11-14.md`).

Zasada, która zostaje: nie „odblokowuj" kanału przez skasowanie stanu. To zamienia
problem widoczny w problem niewidoczny.

---

## 3. 🟠 Nie wiadomo, czy zlecenie weszło — dopiero z pilotem

Jak §2: na kanale paper nie ma zleceń. W executorze Krakena odpowiada temu
`OrderOutcomeUnknown`: zlecenie o niejasnym losie jest **wyszukiwane po
identyfikatorze klienta, nigdy wysyłane ponownie** (R4, R5), a następny przebieg
je rozstrzyga. Procedura operacyjna przyjdzie z Lambdą pilota (plan, pozycja 9).

**Nie składaj zlecenia ręcznie „za bota"** — złamałbyś idempotencję, na której
stoi cała ochrona przed duplikatem.

---

## 4. 🟠 `ConcurrentStateWrite` — dwóch piszących do księgi

**Objaw:** `... was written by another run since this one read it`.

**Co to znaczy:** ktoś (najpewniej Ty, `run rearm` z `PAPER_STATE_BACKEND=dynamodb`)
zapisał stan w tym samym czasie co Lambda. Zapis warunkowy odrzucił ten drugi
zamiast po cichu nadpisać. **Nic nie zostało utracone** — to jest sukces mechanizmu,
nie awaria.

**Co zrobić:** jeśli odrzucona została Lambda, alarm `-errors` zadzwoni, a Lambda
ponowi przebieg sama (2 ponowienia w ciągu godziny) i przeczyta świeży stan.
Jeśli odrzucony został Twój `rearm`, uruchom go jeszcze raz.

---

## 5. 🟠 Bot nie działa / brak wywołań

**Objaw:** alarm `tradepulse-paper-kraken-no-invocation` (25 godzin bez wywołania),
albo cisza z dead-man switcha (patrz §8).

**Diagnoza:**

```bash
aws scheduler list-schedules --region eu-west-2 --query 'Schedules[].[Name,State]' --output text
# oczekiwane: tradepulse-paper-kraken-daily  ENABLED   (cron(10 0 * * ? *), 00:10 UTC)
aws logs tail /aws/lambda/tradepulse-paper-kraken --since 26h --region eu-west-2
```

**Najczęstsze przyczyny:** harmonogram `DISABLED` (ktoś go wyłączył), Lambda
przekracza limit czasu (60 s), wyczerpana zarezerwowana współbieżność (jest 1 —
jeśli poprzednie wywołanie wisi, następne dostaje throttle).

**Ryzyko:** bot przetwarza tylko **ostatni zamknięty bar**. Dzień bez przebiegu
zostaje dziurą w logu decyzji, czyli FAIL kompletności w bramce A i złamany
warunek P1. Jeśli przyczyna jest usunięta tego samego dnia UTC, uruchom przebieg
ręcznie — krok jest idempotentny, drugi raz na tym samym barze odpowie
`bar already processed`:

```bash
aws lambda invoke --function-name tradepulse-paper-kraken --region eu-west-2 \
  /dev/stdout
```

---

## 6. 🟠 Liczby na stronie ≠ księga

**Objaw:** equity w panelu na stronie różni się od `equity` w logu decyzji.

**Uwaga na fałszywy alarm:** strona wycenia pozycję po **cenie na żywo**
(`cash + qty × cena`), a log decyzji po zamknięciu ostatniego baru. Przy otwartej
pozycji te liczby muszą się różnić. Przy FLAT obie równają się gotówce w księdze.

Saldo konta Kraken (kilka funtów po testach executora, `KRAKEN.md`) **nie ma
związku** z księgą paper £200. Porównanie księgi z kontem zacznie mieć sens
dopiero z pilotem (§2).

---

## 7. 🔴 Klucz API wyciekł

Jedyny klucz giełdy to klucz Krakena `tradepulse-bot` (saldo, zlecenia otwarte
i zamknięte, składanie, anulowanie; **bez wypłat i wpłat** — `KRAKEN.md`). Dziś
nie czyta go żadna Lambda: kanał paper nie ma do niego dostępu, używa go tylko
`scripts/kraken_executor_test.py`.

1. **Skasuj klucz w panelu Krakena.** Najpierw to, potem wszystko inne.
2. Wygeneruj nowy z tymi samymi uprawnieniami (nic ponad nie — executor
   zatrzymuje się na kluczu, który może więcej, reguła R1) i wgraj do SSM
   (nigdy do repo, nigdy do Terraforma):

```bash
aws ssm put-parameter --name /tradepulse/kraken/key    --type SecureString --overwrite --value '...'
aws ssm put-parameter --name /tradepulse/kraken/secret --type SecureString --overwrite --value '...'
```

3. Redeploy nie jest potrzebny: nic wdrożonego nie trzyma klucza. Nowy klucz
   sprawdza `scripts/kraken_executor_test.py t0` (bez pieniędzy: uprawnienia,
   odmowa wypłat, zlecenia tylko w `validate`).
4. Sprawdź, czy klucz nie wszedł do gita: `gitleaks detect --no-banner`.
   Jeśli wszedł, **przepisz gałąź** — CI skanuje cały zakres PR-a, więc zredagowanie
   go późniejszym commitem niczego nie czyści.

Procedura dla klucza używanego przez Lambdę pilota przyjdzie razem z nią (plan,
pozycja 9).

---

## 8. 🟡 Dead-man switch zapiszczał (cisza z bota)

**Objaw:** e-mail z healthchecks.io, że nie było pingu, albo że przyszedł ping
`/fail`.

**Co to znaczy:**

- **Brak pingu:** bot nie **dokończył** żadnego runu w oknie. Ping idzie dopiero
  po zapisaniu księgi, logu decyzji i stanu bezpiecznika, więc brak pingu przy
  działającej Lambdzie oznacza, że runy **padają**, a nie że są pomijane.
- **Ping `/fail`:** kanał jest zatrzymany przez kill switch i zgłasza to przy
  każdym przebiegu, dopóki go nie uzbroisz (§1).

Jest to jedyny sygnał, który przetrwa zniknięcie konta albo regionu AWS — wszystkie
pozostałe alarmy siedzą w tym samym koncie, którego dotyczą. Jeśli przyszedł ten
e-mail, a konsola AWS jest niedostępna, **to jest ta awaria, dla której go
zakładaliśmy**.

**Ustawienia checku (healthchecks.io), żeby nie piszczał bez powodu:**

| Check | Period | Grace | Zapiszczy po |
|---|---|---|---|
| `tradepulse-paper-kraken` (ping raz dziennie, po przebiegu 00:10 UTC) | 1 dzień | 2h | ~26h ciszy = jeden pominięty run dobowy |

Alarm `no-invocation` w CloudWatch i tak łapie zatrzymany harmonogram po 25h —
dead-man dokłada wyłącznie przypadek, w którym nie działa sam AWS, więc nie musi
być szybki, musi być **na zewnątrz**.

Adres pingu leży w SSM `/tradepulse/healthcheck/paper-kraken`. Brak parametru nie
zatrzymuje bota (w logu `dead-man URL unavailable`). `dead-man ping REJECTED
(HTTP …)` w logu oznacza zły adres w SSM — ping wtedy **nie** liczy się jako
wysłany.

---

## 9. 🟡 Wiadomość w DLQ

**Objaw:** alarm `tradepulse-paper-kraken-dlq`.

**Co to znaczy:** do tej samej kolejki trafiają dwa przypadki. Albo scheduler
wyczerpał 3 próby dostarczenia zdarzenia, albo przebieg rzucił wyjątkiem także po
2 ponowieniach Lambdy. W obu ten dzień **nie** ma decyzji w logu.

```bash
Q=$(aws sqs get-queue-url --queue-name tradepulse-paper-kraken-scheduler-dlq \
      --region eu-west-2 --output text)
aws sqs receive-message --region eu-west-2 --queue-url "$Q" \
  --attribute-names All --message-attribute-names All
```

Po naprawie przyczyny **nie odtwarzaj zdarzeń z DLQ**. Jeśli to wciąż ten sam
dzień UTC, uruchom przebieg ręcznie (komenda w §5). Następnego dnia bot przetworzy
już nowy bar, a pominięty zostanie dziurą w logu — zapisz ją w `plan.md`, bo
łamie P1. Log decyzji leczy sam tylko jeden przypadek: decyzję zapisaną w stanie,
której dopisanie do logu się nie udało (`_heal_decision_log`).

Alarm gaśnie dopiero, gdy kolejka jest pusta (wiadomości leżą 14 dni). Po
przeczytaniu i zanotowaniu treści:

```bash
aws sqs purge-queue --region eu-west-2 --queue-url "$Q"
```

---

## 10. 🟡 Giełda leży w chwili przebiegu

**Co robi bot:** czyta publiczne świece Krakena. Gdy API nie odpowiada albo zwraca
skróconą historię, przebieg **pada zamiast decydować na niepełnych danych**
(`refusing to trade on truncated history`), alarm `-errors` dzwoni, Lambda ponawia
dwa razy w ciągu godziny, a potem zdarzenie ląduje w DLQ (§9).

**Co robić:** sprawdź `https://status.kraken.com` i poczekaj. Jeśli Kraken wróci
tego samego dnia UTC, uruchom przebieg ręcznie (§5).

---

## 11. 🟢 Strona nie działa

Strona jest **czysto prezentacyjna** — jej awaria nie dotyka bota w żaden sposób.

```bash
curl -sI https://tradepulseai.co.uk | head -3
curl -s  https://tradepulseai.co.uk/api/state | head -c 200
./scripts/deploy_site.sh      # Z KORZENIA REPO, nie z web/
```

`/api/state` obsługuje Lambda `tradepulse-site-status` (tylko odczyt DynamoDB).
Wykres i cenę na żywo przeglądarka bierze prosto z Krakena
(`api.kraken.com`, `wss://ws.kraken.com`), więc pusty wykres przy działającym
`/api/state` to najpewniej Kraken albo CSP.

`infra-site/` to **osobny root Terraforma** — `apply` tam fizycznie nie może
dotknąć bota.

---

## 12. Czego NIGDY nie robić

- **Nie prowadź żywej księgi z CLI.** `run step` odmawia
  `PAPER_STATE_BACKEND=dynamodb` celowo: bez bezpiecznika i limitów pozycji
  przehandlowałby księgę obok nich. Ręczny przebieg to `aws lambda invoke` (§5).
- **Nie zmieniaj parametrów kanału** (`FEE_RATE`, `EXPOSURE`, `REBALANCE_BAND`,
  `MIN_REBALANCE` w `kraken_paper_handler.py`). Są pre-rejestrowane; zmiana to
  nowa pre-rejestracja, nie poprawka.
- **Nie zmieniaj `gate.py`** przed oceną. Progi są pre-rejestrowane; zaostrzenie
  wolno zapowiedzieć przed danymi (`docs/GATE_B_PREREGISTRATION_2026-09-05.md`),
  poluzowanie nigdy. B5/B6/B7 + `PROVISIONAL_PASS` są w kodzie od 2026-09-16.
  Bramki kanału Kraken: `gate --source dynamodb --pk XBTGBP_1d` (z `--fidelity`
  dla bramki A).
- **Nie kasuj stanu w DynamoDB**, żeby „odblokować" bota. Stan JEST księgą.
  Dotyczy to też wierszy zamkniętych kanałów Binance (§14) — to zapis historii.
- **Nie handluj ręcznie na koncie Krakena w imieniu bota.** Od pilota księga
  zobaczy to jako rozjazd i zatrzyma kanał (§2).
- **Nie ufaj księdze przy rozjeździe** (od pilota). Giełda jest źródłem prawdy dla
  tego, co posiadasz; księga jest źródłem prawdy dla tego, co zamierzaliśmy.

---

## 13. Gdzie co jest

| Co | Gdzie |
|---|---|
| Stan, log decyzji, fille, odrzucenia | DynamoDB `tradepulse_paper_bot` (ochrona przed usunięciem włączona). Żywy `pk` = `XBTGBP_1d`; `XBTGBP_exectest` = test executora; `BTCUSDT_1d` / `BTCUSDT_4h` / `SHADOW_BTCUSDT_1d` = tylko historia (§14) |
| Lambdy | `tradepulse-paper-kraken` (bot, 00:10 UTC), `tradepulse-site-status` (`/api/state`) |
| Harmonogram, DLQ | `tradepulse-paper-kraken-daily`, `tradepulse-paper-kraken-scheduler-dlq` |
| Alarmy | `tradepulse-paper-kraken-{errors,no-invocation,dlq,killswitch}` → SNS `tradepulse-paper-bot-alerts` (nazwa historyczna) |
| Klucze | SSM `/tradepulse/kraken/{key,secret}` (SecureString) |
| Ping dead-man | SSM `/tradepulse/healthcheck/paper-kraken` (opcjonalne) |
| Logi | CloudWatch `/aws/lambda/tradepulse-paper-kraken` (retencja 30 dni), `/aws/lambda/tradepulse-site-status` (7 dni) |
| Infra bota | `infra-serverless/` (`main.tf`: tabela, SNS; `kraken_paper.tf`; `dns.tf`) |
| Infra strony | `infra-site/` (osobny root) |
| Mapa Krakena, warunek pilota | `KRAKEN.md`, `docs/KRAKEN_PILOT_PREREGISTRATION_2026-10-30.md` |
| Plan i status | `plan.md` → sekcja `⏯ WZNOWIENIE` |
| Archiwum | `~/TradePulse_safety/` — **nie kasować** |

---

## 14. Kanały Binance (zamknięte 2026-12-02)

Bot 1d paper (`tradepulse-paper-bot` ze stroną statusu), kanał 4h na demo Binance
(`tradepulse-venue-4h`) i heartbeat (`tradepulse-shadow-bot`) zostały usunięte
2026-12-02 razem z harmonogramami, alarmami, kluczami demo w SSM i kodem. Procedur
dla nich (ręczne zamknięcie pozycji przez executor demo, rotacja kluczy demo,
saldo bazowe 0,05 BTC) nie da się już wykonać i nie ma ich w tym dokumencie.

| Co | Gdzie |
|---|---|
| Ostatni odczyt bramek i wynik końcowy | `docs/BINANCE_CLOSING_REPORT_2026-12-02.md` |
| Kod kanałów | tag `binance-final` (`git checkout binance-final`) |
| Kopia wierszy DynamoDB i eksport filli demo | `~/TradePulse_safety/binance_closing_20261202/` |
| Wiersze w tabeli | `BTCUSDT_1d`, `BTCUSDT_4h`, `SHADOW_BTCUSDT_1d` — zostają jako historia |
| Mapa i decyzje | `BINANCE.md` |
