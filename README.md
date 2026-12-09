# Meal Coupons – kupony na posiłki

Projekt na przedmiot *Kryptowaluty i technologie blockchain* (PG, WETI).

Stołówka wydaje kupony na posiłki. Kupon to cyfrowe aktywo, które student może
przekazać komuś innemu albo wykorzystać (REDEEM) przy kasie. Po wykorzystaniu
kuponu nie da się go ani przekazać, ani wykorzystać drugi raz.

Kupon ma pola: `uuid`, `owner` (klucz publiczny właściciela), `status`
(`ACTIVE` / `REDEEMED`), opcjonalnie `meal` i `price`.

## Architektura – ścieżka A (własny system rozproszony)

```
            CLI (cli.py)  ── klucze prywatne w wallets/ (po stronie użytkownika)
           /     |      \
     :8001     :8002     :8003
   [węzeł A]--[węzeł B]--[węzeł C]     sieć "internal" (peer-a, peer-b, peer-c)
   node.db    node.db    node.db       każdy węzeł ma własny volume
```

* **Operacje są podpisane (Ed25519).** Klient buduje operację, liczy
  `op_id = sha256(body)` i podpisuje `op_id` swoim kluczem prywatnym. Węzeł
  dostaje tylko operację + podpis, nigdy klucz prywatny.
* **Łańcuch operacji kuponu.** Każda operacja wskazuje `prev` – `op_id`
  poprzedniej operacji na tym kuponie. Stary podpis nie pasuje do nowego stanu,
  a ponownie wysłana ta sama operacja ma ten sam `op_id`, więc jest odrzucana
  jako duplikat (ochrona przed replay).
* **Stan = funkcja zbioru operacji.** Węzły przechowują tylko log podpisanych
  operacji. Właściciel i status są liczone z logu (`coupons/state.py`).
* **Replikacja.** Po przyjęciu operacji węzeł wysyła ją do pozostałych (push),
  a co 2 s każdy węzeł pobiera log od pozostałych i dopisuje brakujące operacje
  (pull / anti-entropy). Węzeł po awarii albo po partycji sam się synchronizuje.
* **Konflikty.** Dwie poprawnie podpisane operacje z tym samym `prev` to
  konflikt. Wygrywa ta z mniejszym `op_id` (hash) – ta sama reguła na każdym
  węźle, więc po synchronizacji wszystkie węzły mają ten sam stan. Przegrana
  operacja ma status `ORPHANED`.
* W czasie partycji obie części dalej przyjmują operacje (preferujemy
  dostępność), po połączeniu stan się zbiega.
* **Niezależna weryfikacja** – `verify.py` pobiera surowy log, sam sprawdza
  hashe i podpisy i sam odtwarza stan (nie korzysta z kodu węzła).

Wydawać kupony może tylko stołówka (klucz `wallets/stolowka.json`, jej klucz
publiczny węzły dostają przez `ISSUER_PUBKEY` w `.env`).

## Wymagania

* Docker + Docker Compose (Docker Desktop na Windows/Mac)
* Python 3.10+ (dla CLI)

## Uruchomienie

```bash
pip install -r requirements.txt

python cli.py init                  # klucz stołówki + plik .env
docker compose up -d --build        # 3 węzły: localhost:8001, 8002, 8003
python cli.py nodes                 # czy wszystkie działają

python cli.py create-user alice
python cli.py create-user bob
python cli.py create-user charlie
```

Czysty stan (np. przed prezentacją):

```bash
python cli.py reset                 # docker compose down -v + usunięcie wallets/ i ops/
python cli.py init
docker compose up -d --build
```

Panel w przeglądarce (zamiast CLI):

```bash
python ui.py                        # http://localhost:8080
```

Bez Dockera (tylko do developmentu, bez testu partycji): `python run_local.py`.

## Komendy CLI

| komenda | opis |
|---|---|
| `issue --to alice --label A1` | stołówka wydaje kupon (etykieta A1 zapamiętana lokalnie) |
| `show A1 [--node b] [--all]` | stan kuponu na węźle / na wszystkich węzłach |
| `owner A1` | sam właściciel |
| `transfer A1 --from alice --to bob` | przekazanie (podpis kluczem alice) |
| `redeem A1 --by bob` | wykorzystanie kuponu |
| `history A1` | historia operacji (typ, od, do, op_id) |
| `list`, `users`, `nodes` | listy / status węzłów |
| `--no-sign`, `--sign-as charlie` | operacja bez podpisu / z cudzym podpisem |
| `--save plik.json`, `--dry-run` | zapisz podpisaną operację, nie wysyłaj |
| `submit plik.json --node c` | wyślij zapisaną operację jeszcze raz |
| `race t1.json@a t2.json@b` | wyślij kilka operacji jednocześnie do różnych węzłów |
| `op-status t1.json t2.json` | czy operacja jest CANONICAL czy ORPHANED na każdym węźle |
| `node stop a` / `node start a` | awaria węzła |
| `net partition a` / `net heal a` | odcięcie węzła A od B i C |

Niezależna weryfikacja: `python verify.py A3` (log z węzła C) albo
`python verify.py --dump log.json` i potem `python verify.py A3 --file log.json`.

## API węzła

* `POST /ops` – wysłanie podpisanej operacji → `SUCCESS` / `REJECTED` + powód
* `GET /assets`, `GET /assets/{id}`, `GET /assets/{id}/history`
* `GET /ops` – surowy podpisany log, `GET /ops/{op_id}/status`
* `GET /users`, `GET /health`, `POST /sync/ops` (między węzłami)

## Testy

```bash
python -m pytest
```

Scenariusz prezentacji T1–T14: [DEMO.md](DEMO.md).

## Struktura

```
coupons/   crypto.py, ops.py, state.py   – wspólna logika (podpisy, operacje, stan)
node/      main.py, db.py, sync.py       – węzeł (FastAPI + sqlite + replikacja)
cli.py                                   – klient (terminal)
ui.py, static/                           – klient (panel webowy, lokalnie)
verify.py                                – niezależny weryfikator
```
