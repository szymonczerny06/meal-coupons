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
