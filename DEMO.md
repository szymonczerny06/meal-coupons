# Scenariusz prezentacji (T1–T14)

Wszystkie komendy uruchamiamy w katalogu projektu. Wynik każdej operacji CLI
wypisuje jako `>>> SUCCESS` (zielone) albo `>>> REJECTED (powód)` (czerwone).

## 0. Przed zajęciami (w domu)

```bash
pip install -r requirements.txt
docker compose build           # zbudowany obraz = szybki start na zajęciach
python -m pytest               # 11 testów musi przejść
```

## 1. Na zajęciach, przed oceną (~2 min)

```bash
python cli.py reset            # czysty stan: kasuje volumy węzłów i wallets/
python cli.py init             # nowy klucz stołówki + .env
docker compose up -d           # 3 węzły
python cli.py nodes            # A, B, C = UP, peers = connected

python cli.py create-user alice
python cli.py create-user bob
python cli.py create-user charlie
python cli.py users
```

Mówimy: *„Mamy 3 niezależne węzły w kontenerach, każdy ma swój volume
z bazą sqlite. Każdy użytkownik ma własną parę kluczy Ed25519 w folderze
wallets/ po stronie klienta."*

Etykiety A1–A5 są zapisywane w `wallets/labels.json` (etykieta → uuid), CLI
wypisuje uuid przy każdym `issue`.

---

## Poziom 3,0

**T1 – utworzenie**
```bash
python cli.py issue --to alice --meal "Obiad dnia" --price 18.50 --label A1
python cli.py show A1
```
Oczekiwane: SUCCESS, owner = alice, status = ACTIVE, widoczny uuid.

**T2 – odczyt właściciela**
```bash
python cli.py owner A1
```
→ `Wlasciciel: alice`

**T3 – transfer**
```bash
python cli.py transfer A1 --from alice --to bob
python cli.py show A1
```
→ SUCCESS, owner = bob, ACTIVE.

**T4 – transfer przez nie-właściciela**
```bash
python cli.py transfer A1 --from charlie --to charlie
python cli.py show A1
```
→ `REJECTED (signer is not the current owner)`, owner dalej bob.

**T5 – wykorzystanie**
```bash
python cli.py redeem A1 --by bob
python cli.py show A1
```
→ SUCCESS, owner = bob, status = REDEEMED.

**T6 – ponowne REDEEM i transfer**
```bash
python cli.py redeem A1 --by bob
python cli.py show A1
python cli.py transfer A1 --from bob --to charlie
python cli.py show A1
```
→ oba `REJECTED (asset is REDEEMED ...)`, bob + REDEEMED.

## Poziom 3,5

**T7 – autoryzacja kryptograficzna**
```bash
python cli.py issue --to alice --label A2
```
Pokazać klucz Alice: plik `wallets/alice.json` (otworzyć w edytorze). Mówimy:
*„Klucz prywatny jest tylko u klienta. Węzeł zna tylko klucz publiczny
z rejestracji. Do węzła idzie operacja + podpis."*

Pokazać weryfikację podpisu w kodzie: `coupons/ops.py` → `check_op()`
(sprawdza `op_id == sha256(body)` i podpis Ed25519 kluczem `body["from"]`)
oraz `node/main.py` → `validate()` (czy podpisujący jest aktualnym właścicielem).

```bash
python cli.py transfer A2 --from alice --to bob --no-sign          # REJECTED (missing signature)
python cli.py show A2                                              # alice
python cli.py transfer A2 --from alice --to bob --sign-as charlie  # REJECTED (invalid signature)
python cli.py show A2                                              # alice
python cli.py transfer A2 --from alice --to bob --save ops/t7.json # SUCCESS
python cli.py show A2                                              # bob
```
Plik `ops/t7.json` = dokładna treść operacji i podpis (można go pokazać).

**T8 – replay**
```bash
python cli.py submit ops/t7.json
python cli.py submit ops/t7.json --node c     # na innym węźle też
python cli.py show A2
```
→ `REJECTED (duplicate operation ... replay rejected)`, A2 dalej u boba.
Mówimy: *„op_id to hash treści, więc ta sama operacja ma ten sam op_id.
A nawet gdyby węzeł jej nie znał, to jej `prev` wskazuje na stary stan."*

## Poziom 4,0

**T9 – historia**
```bash
python cli.py issue --to alice --label A3
python cli.py transfer A3 --from alice --to bob
python cli.py transfer A3 --from bob --to charlie
python cli.py redeem A3 --by charlie
python cli.py history A3          # -v pokazuje pełny JSON z podpisami
```
→ 4 wpisy w kolejności ISSUE, TRANSFER, TRANSFER, REDEEM; każdy ma typ, kupon,
od, do, op_id. Końcowo charlie + REDEEMED (`python cli.py show A3`).

**T10 – niezależna weryfikacja**

Zapisać stan z aplikacji (`show A3` → charlie, REDEEMED). „Zamknąć frontend" =
nie używamy już `cli.py`.
```bash
python verify.py A3                              # log z węzła C
python verify.py --dump log.json                 # albo: zapis logu do pliku...
python verify.py A3 --file log.json              # ...i weryfikacja offline
```
Mówimy: *„verify.py to osobny program, nie importuje kodu węzła. Pobiera
surowy log podpisanych operacji, sam liczy hashe, sprawdza każdy podpis
Ed25519 i sam odtwarza łańcuch kuponu. Nie ufa stanowi z węzła i nie czyta
żadnej tabeli stanu, bo takiej nie ma – jest tylko log operacji."*

## Poziom 4,5

**T11 – replikacja**
```bash
python cli.py issue --to alice --label A4
python cli.py transfer A4 --from alice --to bob --node a
python cli.py show A4 --node b
python cli.py show A4 --node c
```
→ B i C: bob, ACTIVE. Pokazać, że każdy węzeł ma swój volume:
`docker volume ls` (node_a_data, node_b_data, node_c_data).

**T12 – awaria węzła**
```bash
python cli.py node stop a
python cli.py nodes                                 # A DOWN
python cli.py transfer A4 --from bob --to charlie --node b
python cli.py show A4 --node c                      # charlie, ACTIVE
python cli.py node start a
# odczekać ~5 s
python cli.py show A4 --all                         # A, B, C: charlie
```
Mówimy: *„Węzeł A po starcie sam pobiera brakujące operacje od B i C
(pull co 2 s), nikt nie ruszał danych ręcznie."*

## Poziom 5,0

**T13 – konfliktujące operacje**
```bash
python cli.py issue --to alice --label A5
python cli.py transfer A5 --from alice --to bob     --dry-run --save ops/t13_1.json
python cli.py transfer A5 --from alice --to charlie --dry-run --save ops/t13_2.json
python cli.py race ops/t13_1.json@a ops/t13_2.json@b
# odczekać ~3 s
python cli.py show A5 --all
python cli.py op-status ops/t13_1.json ops/t13_2.json
```
Obie operacje są podpisane przez Alice i mają ten sam `prev` (stan po ISSUE).
Możliwe wyniki `race`:
* jeden węzeł zdążył dostać drugą operację → ona dostaje
  `REJECTED (operation is based on an old state (conflict))`,
* oba węzły przyjęły „swoją" → po synchronizacji wygrywa ta z mniejszym
  `op_id`.

W obu przypadkach `show --all` pokazuje tego samego właściciela na A, B, C,
a `op-status` pokazuje jedną operację `CANONICAL`, a drugą `ORPHANED`
(albo `UNKNOWN`, jeśli została od razu odrzucona).

Reguła (`coupons/state.py`): przy kilku operacjach z tym samym `prev` wygrywa
najmniejszy hash. Każdy węzeł liczy to samo, nikt nie wybiera ręcznie.

**T14 – partycja i zbieżność**

A5 jest już przekazany w T13, więc do T14 robimy nowy kupon (A6, spójny stan):
```bash
python cli.py issue --to alice --label A6
python cli.py show A6 --all                         # wszędzie alice
python cli.py net partition a                       # A | B,C
python cli.py nodes                                 # A: peers unreachable
python cli.py transfer A6 --from alice --to bob     --node a --save ops/t14_1.json
python cli.py transfer A6 --from alice --to charlie --node b --save ops/t14_2.json
python cli.py show A6 --all                         # A: bob, B i C: charlie (chwilowo różne widoki)
python cli.py net heal a
# odczekać ~5 s
python cli.py show A6 --all                         # wszędzie ten sam właściciel
python cli.py op-status ops/t14_1.json ops/t14_2.json
```
Mówimy: *„W czasie partycji system wybiera dostępność – obie części przyjmują
operacje. Po przywróceniu sieci węzły wymieniają logi i ta sama deterministyczna
reguła wybiera jedną operację. Nie ma trwałego split-brain."*

Partycja to odłączenie kontenera od sieci `coupons_internal` (`docker network
disconnect`). CLI dalej widzi węzeł A przez porty z sieci `coupons_public`.

---

## Co robi nasz kod (pytanie z wymagań)

Cała replikacja, synchronizacja i rozstrzyganie konfliktów jest nasza (ścieżka A),
nie używamy publicznego blockchaina:

| wymaganie | gdzie |
|---|---|
| R1–R6 | `node/main.py` `validate()`, `coupons/state.py` |
| R7 podpisy | `coupons/crypto.py`, `coupons/ops.py` `check_op()`, klucze w `wallets/` |
| R8 replay | `op_id = sha256(body)` + pole `prev` |
| R9 historia | `GET /assets/{id}/history` |
| R10 | `verify.py` |
| R11–R12 | `node/sync.py` (push + pull), osobne volumy w `docker-compose.yml` |
| R13–R14 | fork choice w `coupons/state.py` (najmniejszy `op_id` wygrywa) |

## Jak coś pójdzie nie tak

* `ISSUER_PUBKEY` brak → nie było `python cli.py init` przed `docker compose up`.
* Kupon z innego `init` nie jest widoczny → po `init` trzeba zrobić `docker
  compose up -d --force-recreate`, żeby węzły dostały nowy klucz stołówki.
* Węzeł nie wstaje po `net heal` → `docker compose restart node_a`.
* Port zajęty → zmienić porty w `docker-compose.yml` i `COUPONS_NODES`
  (np. `set COUPONS_NODES=a=http://localhost:9001,b=...`).

---

# Wersja z panelem (łatwiej do pokazania)

Po `docker compose up -d` uruchom w osobnym oknie PowerShella:
```powershell
py ui.py
```
i otwórz http://localhost:8080. Panel to klient działający u Ciebie (tak jak
CLI): klucze czyta z `wallets/`, podpisuje lokalnie, do węzłów wysyła tylko
podpisane operacje.

Na górze są statusy węzłów A/B/C z przyciskami **stop / start / odetnij /
połącz**. Tabela po prawej pokazuje stan każdego kuponu **osobno na każdym
węźle** (żółty wiersz = węzły się różnią). Kliknięcie wiersza pokazuje historię.
Każda operacja trafia do „Wyniki operacji” jako SUCCESS / REJECTED.

| test | co kliknąć |
|---|---|
| start | Użytkownicy → dodaj `alice`, `bob`, `charlie` |
| T1, T2 | Wydaj kupon: dla alice, etykieta A1 → tabela: owner alice, ACTIVE |
| T3 | Przekaż: A1, od alice, do bob |
| T4 | Przekaż: A1, od charlie, do charlie → REJECTED |
| T5 | Operacja REDEEM, A1, od bob |
| T6 | REDEEM A1 od bob jeszcze raz, potem TRANSFER A1 bob → charlie → oba REJECTED |
| T7 | Wydaj A2 dla alice. Pokaż plik `wallets/alice.json`. TRANSFER A2 alice → bob z „bez podpisu” → REJECTED; z „kluczem innego usera” + charlie → REJECTED; normalnie z „Zapisz jako” `t7` → SUCCESS |
| T8 | Zapisane operacje → `t7.json` → wyślij (na A, potem np. na C) → REJECTED |
| T9 | Wydaj A3 → alice→bob → bob→charlie → REDEEM przez charlie, klik w wiersz A3 = historia |
| T10 | **zamknij panel** (Ctrl+C w oknie ui.py) i w terminalu: `py verify.py A3` |
| T11 | Wydaj A4, przekaż alice → bob przez węzeł A → w tabeli kolumny B i C: bob |
| T12 | węzeł A → **stop**, przekaż A4 bob → charlie przez węzeł **B**, A → **start**, po ~5 s kolumna A = charlie |
| T13 | Wydaj A5. Dwa razy „Przekaż” z zaznaczonym „tylko przygotuj”: alice → bob, zapisz `t13_1`; alice → charlie, zapisz `t13_2`. W „Zapisane operacje” zaznacz obie, wybierz węzły A i B, **Wyślij zaznaczone jednocześnie**. Potem przycisk **status** przy każdej: jedna CANONICAL, druga ORPHANED/UNKNOWN |
| T14 | Wydaj A6. Węzeł A → **odetnij**. Przekaż A6 alice → bob przez węzeł A, potem alice → charlie przez węzeł B → wiersz żółty (A: bob, B/C: charlie). Węzeł A → **połącz**, po ~5 s wiersz wszędzie taki sam |

Uwaga do T13: kupon w formularzu jest pobierany z wybranego węzła, więc obie
operacje przygotuj, zanim cokolwiek wyślesz.
