"""Klient CLI systemu kuponow na posilki.

Klucze prywatne uzytkownikow sa TYLKO tutaj, w folderze wallets/ (po stronie
uzytkownika). Do wezla idzie podpisana operacja, nigdy klucz.

Przyklady:
    python cli.py init
    python cli.py create-user alice
    python cli.py issue --to alice --meal "Obiad dnia" --label A1
    python cli.py transfer A1 --from alice --to bob
    python cli.py show A1 --all
"""
import argparse
import json
import os
import sys
from pathlib import Path

import httpx

from coupons import crypto, ops

os.system("")  # wlacza kolory ANSI w konsoli windowsa

WALLET_DIR = Path(os.environ.get("COUPONS_WALLETS", "wallets"))
ISSUER = "stolowka"
NODES = {"a": "http://localhost:8001", "b": "http://localhost:8002", "c": "http://localhost:8003"}
if os.environ.get("COUPONS_NODES"):  # np. a=http://host:8001,b=...
    NODES = dict(x.split("=", 1) for x in os.environ["COUPONS_NODES"].split(","))

GREEN, RED, YELLOW, RESET = "\033[92m", "\033[91m", "\033[93m", "\033[0m"


# ---------------- portfele ----------------

def wallet_path(name):
    return WALLET_DIR / f"{name.lower()}.json"


def load_wallet(name):
    p = wallet_path(name)
    if not p.exists():
        sys.exit(f"Brak portfela '{name}' ({p}). Utworz: python cli.py create-user {name}")
    return json.loads(p.read_text())


def save_wallet(name, priv, pub):
    WALLET_DIR.mkdir(exist_ok=True)
    data = {"name": name.lower(), "public_key": pub, "private_key": priv}
    wallet_path(name).write_text(json.dumps(data, indent=2))
    return data


# ---------------- http ----------------

def node_url(n):
    n = n.lower()
    if n not in NODES:
        sys.exit(f"Nieznany wezel '{n}', dostepne: {', '.join(NODES)}")
    return NODES[n]


def api_get(node, path):
    try:
        r = httpx.get(node_url(node) + path, timeout=5)
    except httpx.HTTPError as e:
        sys.exit(f"{RED}Wezel {node.upper()} niedostepny: {e}{RESET}")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def send_op(op, node):
    try:
        r = httpx.post(node_url(node) + "/ops", json=op, timeout=5)
        res = r.json()
    except httpx.HTTPError as e:
        res = {"result": "FAILED", "reason": f"node {node.upper()} unreachable: {e}"}
    print_result(res)
    return res


def print_result(res):
    color = GREEN if res.get("result") == "SUCCESS" else RED
    line = f"{color}>>> {res.get('result')}{RESET}"
    if res.get("reason"):
        line += f"  ({res['reason']})"
    if res.get("node"):
        line += f"  [wezel {res['node']}]"
    print(line)
    if res.get("op_id"):
        print(f"    op_id: {res['op_id']}")


# ---------------- komendy ----------------

def cmd_init(args):
    if wallet_path(ISSUER).exists():
        w = load_wallet(ISSUER)
        print("Portfel stolowki juz istnieje.")
    else:
        priv, pub = crypto.generate_keypair()
        w = save_wallet(ISSUER, priv, pub)
        print(f"Utworzono portfel wydawcy kuponow: {wallet_path(ISSUER)}")
    Path(".env").write_text(f"ISSUER_PUBKEY={w['public_key']}\n")
    print("Zapisano .env (ISSUER_PUBKEY) - teraz: docker compose up -d --build")


def cmd_create_user(args):
    name = args.name.lower()
    if wallet_path(name).exists():
        w = load_wallet(name)
        print(f"Portfel {name} juz istnieje, ponawiam rejestracje.")
    else:
        priv, pub = crypto.generate_keypair()
        w = save_wallet(name, priv, pub)
        print(f"Wygenerowano klucze: {wallet_path(name)} (klucz prywatny zostaje lokalnie)")
    op = ops.finalize(ops.make_register(name, w["public_key"]), w["private_key"])
    send_op(op, args.node)


def cmd_users(args):
    users = api_get(args.node, "/users") or {}
    for name, pub in users.items():
        print(f"  {name:10s} {pub}")


def build_parser():
    p = argparse.ArgumentParser(description="Kupony na posilki - klient")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="tworzy klucz stolowki (wydawcy) i plik .env")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("create-user", help="generuje klucze i rejestruje uzytkownika")
    s.add_argument("name")
    s.add_argument("--node", default="a")
    s.set_defaults(func=cmd_create_user)

    s = sub.add_parser("users", help="lista zarejestrowanych uzytkownikow")
    s.add_argument("--node", default="a")
    s.set_defaults(func=cmd_users)

    return p


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.func(args)
