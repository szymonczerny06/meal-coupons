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
import shutil
import subprocess
import sys
import threading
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


# ---------------- etykiety A1..A5 ----------------

LABELS_FILE = WALLET_DIR / "labels.json"


def load_labels():
    if LABELS_FILE.exists():
        return json.loads(LABELS_FILE.read_text())
    return {}


def save_label(label, asset_id):
    labels = load_labels()
    labels[label] = asset_id
    WALLET_DIR.mkdir(exist_ok=True)
    LABELS_FILE.write_text(json.dumps(labels, indent=2))


def resolve_asset(ref):
    """Przyjmuje etykiete (A1) albo uuid."""
    return load_labels().get(ref, ref)


def label_of(asset_id):
    for k, v in load_labels().items():
        if v == asset_id:
            return k
    return ""


def pub_of(name, node):
    """Klucz publiczny odbiorcy - z wezla (rejestracja), a jak nie ma to z lokalnego portfela."""
    users = api_get(node, "/users") or {}
    if name.lower() in users:
        return users[name.lower()]
    if wallet_path(name).exists():
        return load_wallet(name)["public_key"]
    sys.exit(f"Nieznany uzytkownik {name}")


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


def print_asset(a, prefix=""):
    if a is None:
        print(f"{prefix}{RED}kupon nie istnieje{RESET}")
        return
    lbl = label_of(a["asset"])
    print(f"{prefix}[wezel {a['node']}] {lbl + ' ' if lbl else ''}uuid={a['asset']}")
    print(f"{prefix}    owner  = {a['owner_name']} ({a['owner'][:16]}...)")
    color = GREEN if a["status"] == "ACTIVE" else YELLOW
    print(f"{prefix}    status = {color}{a['status']}{RESET}")
    print(f"{prefix}    posilek = {a['meal']}" + (f", {a['price']} zl" if a.get("price") else ""))


def cmd_issue(args):
    import uuid
    issuer = load_wallet(ISSUER)
    asset_id = str(uuid.uuid4())
    body = ops.make_issue(asset_id, issuer["public_key"], pub_of(args.to, args.node), args.meal, args.price)
    op = ops.finalize(body, issuer["private_key"])
    res = send_op(op, args.node)
    if res.get("result") == "SUCCESS":
        if args.label:
            save_label(args.label, asset_id)
        print(f"    kupon: {args.label + ' = ' if args.label else ''}{asset_id}")


def _signed_op(args, body, signer_name):
    """Podpisuje operacje kluczem wlasciciela, albo wcale (--no-sign), albo cudzym (--sign-as)."""
    if args.no_sign:
        print(f"{YELLOW}! wysylam operacje BEZ podpisu{RESET}")
        return ops.finalize(body)
    who = args.sign_as or signer_name
    if who != signer_name:
        print(f"{YELLOW}! operacja w imieniu {signer_name}, ale podpisana kluczem {who}{RESET}")
    return ops.finalize(body, load_wallet(who)["private_key"])


def _maybe_save(args, op):
    if args.save:
        Path(args.save).parent.mkdir(parents=True, exist_ok=True)
        Path(args.save).write_text(json.dumps(op, indent=2))
        print(f"    zapisano operacje + podpis do {args.save}")


def _head(asset_id, node):
    a = api_get(node, f"/assets/{asset_id}")
    if a is None:
        sys.exit(f"{RED}Kupon {asset_id} nie istnieje{RESET}")
    return a["head"]


def cmd_transfer(args):
    asset_id = resolve_asset(args.asset)
    sender = load_wallet(args.from_)
    body = ops.make_transfer(asset_id, _head(asset_id, args.node), sender["public_key"],
                             pub_of(args.to, args.node))
    op = _signed_op(args, body, sender["name"])
    _maybe_save(args, op)
    if not args.dry_run:
        send_op(op, args.node)


def cmd_redeem(args):
    asset_id = resolve_asset(args.asset)
    owner = load_wallet(args.by)
    body = ops.make_redeem(asset_id, _head(asset_id, args.node), owner["public_key"])
    op = _signed_op(args, body, owner["name"])
    _maybe_save(args, op)
    if not args.dry_run:
        send_op(op, args.node)


def cmd_show(args):
    asset_id = resolve_asset(args.asset)
    nodes = NODES.keys() if args.all else [args.node]
    for n in nodes:
        try:
            print_asset(api_get(n, f"/assets/{asset_id}"))
        except SystemExit as e:  # wezel lezy - pokazujemy reszte
            print(e)


def cmd_submit(args):
    """Wysyla gotowa (zapisana wczesniej) operacje - bez ponownego podpisywania."""
    op = json.loads(Path(args.file).read_text())
    print(f"Wysylam {op['body']['type']} z pliku {args.file} (op_id {op['op_id'][:16]}...)")
    send_op(op, args.node)


def cmd_history(args):
    asset_id = resolve_asset(args.asset)
    hist = api_get(args.node, f"/assets/{asset_id}/history")
    if hist is None:
        sys.exit(f"{RED}Kupon nie istnieje{RESET}")
    print(f"Historia kuponu {label_of(asset_id)} {asset_id} (wezel {args.node.upper()}):")
    print(f"{'#':>2}  {'typ':9s} {'od':9s} {'do':9s} op_id")
    for h in hist:
        print(f"{h['no']:>2}  {h['type']:9s} {h['from_name'] or '-':9s} {h['to_name'] or '-':9s} {h['op_id']}")
    if args.verbose:
        print(json.dumps(hist, indent=2))


def cmd_list(args):
    for a in api_get(args.node, "/assets") or []:
        lbl = label_of(a["asset"])
        print(f"  {lbl:4s} {a['asset']}  {a['owner_name']:8s} {a['status']:9s} {a['meal']}")


def cmd_nodes(args):
    for n in NODES:
        try:
            h = httpx.get(node_url(n) + "/health", timeout=2).json()
            peers = ", ".join(f"{p.split('//')[1].split(':')[0]}={st}" for p, st in h["peers"].items())
            print(f"  {GREEN}wezel {n.upper()} UP{RESET}   ops={h['ops']:<4} peers: {peers}")
        except httpx.HTTPError:
            print(f"  {RED}wezel {n.upper()} DOWN{RESET}")


def cmd_op_status(args):
    """Czy zapisana operacja weszla do kanonicznego stanu (T13/T14)."""
    for file in args.files:
        op = json.loads(Path(file).read_text())
        b = op["body"]
        print(f"{file}: {b['type']} -> {(b.get('to') or '-')[:12]}... op_id={op['op_id'][:16]}...")
        for n in NODES:
            try:
                st = httpx.get(f"{node_url(n)}/ops/{op['op_id']}/status", timeout=2).json()["status"]
            except httpx.HTTPError:
                st = "node down"
            color = GREEN if st == "CANONICAL" else RED if st == "ORPHANED" else YELLOW
            print(f"    wezel {n.upper()}: {color}{st}{RESET}")


def cmd_owner(args):
    a = api_get(args.node, f"/assets/{resolve_asset(args.asset)}")
    if a is None:
        sys.exit(f"{RED}kupon nie istnieje{RESET}")
    print(f"Wlasciciel: {a['owner_name']}  (klucz publiczny {a['owner']})")


# ---------------- demo: awarie, partycje, konflikty ----------------

INTERNAL_NET = "coupons_internal"


def docker(*cmd):
    print(f"  $ docker {' '.join(cmd)}")
    return subprocess.run(["docker", *cmd]).returncode


def cmd_net(args):
    n = args.node.lower()
    container = f"coupons-node-{n}"
    if args.action == "partition":
        docker("network", "disconnect", INTERNAL_NET, container)
        others = ",".join(x.upper() for x in NODES if x != n)
        print(f"Partycja: {n.upper()} | {others}  (CLI nadal widzi wszystkie wezly)")
    else:
        docker("network", "connect", "--alias", f"peer-{n}", INTERNAL_NET, container)
        print(f"Wezel {n.upper()} ponownie polaczony z reszta, synchronizacja co ~2 s")


def cmd_node(args):
    docker("compose", args.action, f"node_{args.node.lower()}")


def cmd_race(args):
    """Wysyla kilka zapisanych operacji ROWNOCZESNIE do roznych wezlow (T13)."""
    jobs = []
    for spec in args.items:
        file, node = spec.rsplit("@", 1)
        jobs.append((file, node, json.loads(Path(file).read_text())))
    results = {}

    def go(file, node, op):
        try:
            results[file] = httpx.post(node_url(node) + "/ops", json=op, timeout=5).json()
        except httpx.HTTPError as e:
            results[file] = {"result": "FAILED", "reason": str(e)}

    threads = [threading.Thread(target=go, args=j) for j in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for file, node, _ in jobs:
        print(f"{file} -> wezel {node.upper()}:")
        print_result(results[file])


def cmd_reset(args):
    """Czysty stan do prezentacji: kasuje bazy wezlow, portfele i zapisane operacje."""
    docker("compose", "down", "-v")
    for d in (WALLET_DIR, Path("ops")):
        if d.exists():
            shutil.rmtree(d)
    print("Wyczyszczono. Dalej: python cli.py init && docker compose up -d --build")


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

    s = sub.add_parser("issue", help="stolowka wydaje kupon uzytkownikowi")
    s.add_argument("--to", required=True)
    s.add_argument("--meal", default="Obiad dnia")
    s.add_argument("--price", type=float, default=None)
    s.add_argument("--label", help="np. A1 - zapamietuje uuid pod ta nazwa")
    s.add_argument("--node", default="a")
    s.set_defaults(func=cmd_issue)

    for name, func, who in (("transfer", cmd_transfer, "from"), ("redeem", cmd_redeem, "by")):
        s = sub.add_parser(name)
        s.add_argument("asset", help="etykieta (A1) albo uuid")
        if who == "from":
            s.add_argument("--from", dest="from_", required=True)
            s.add_argument("--to", required=True)
        else:
            s.add_argument("--by", required=True)
        s.add_argument("--node", default="a")
        s.add_argument("--no-sign", action="store_true", help="wyslij bez podpisu (test T7)")
        s.add_argument("--sign-as", help="podpisz kluczem innego usera (test T7)")
        s.add_argument("--save", help="zapisz podpisana operacje do pliku (T8/T13)")
        s.add_argument("--dry-run", action="store_true", help="tylko przygotuj, nie wysylaj")
        s.set_defaults(func=func)

    s = sub.add_parser("show", help="stan kuponu")
    s.add_argument("asset")
    s.add_argument("--node", default="a")
    s.add_argument("--all", action="store_true", help="pokaz stan na wszystkich wezlach")
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("submit", help="wyslij zapisana operacje z pliku (replay / konflikt)")
    s.add_argument("file")
    s.add_argument("--node", default="a")
    s.set_defaults(func=cmd_submit)

    s = sub.add_parser("history", help="historia operacji kuponu")
    s.add_argument("asset")
    s.add_argument("--node", default="a")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_history)

    s = sub.add_parser("list", help="wszystkie kupony")
    s.add_argument("--node", default="a")
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("nodes", help="status wezlow")
    s.set_defaults(func=cmd_nodes)

    s = sub.add_parser("net", help="symulacja partycji sieci (docker)")
    s.add_argument("action", choices=["partition", "heal"])
    s.add_argument("node", choices=["a", "b", "c"])
    s.set_defaults(func=cmd_net)

    s = sub.add_parser("node", help="zatrzymaj / uruchom wezel (docker compose)")
    s.add_argument("action", choices=["stop", "start"])
    s.add_argument("node", choices=["a", "b", "c"])
    s.set_defaults(func=cmd_node)

    s = sub.add_parser("race", help="wyslij rownoczesnie operacje: plik@wezel ...")
    s.add_argument("items", nargs="+")
    s.set_defaults(func=cmd_race)

    s = sub.add_parser("reset", help="czysty stan (docker compose down -v + usuniecie portfeli)")
    s.set_defaults(func=cmd_reset)

    s = sub.add_parser("op-status", help="czy operacja z pliku jest w stanie kanonicznym")
    s.add_argument("files", nargs="+")
    s.set_defaults(func=cmd_op_status)

    s = sub.add_parser("owner", help="sam wlasciciel kuponu (T2)")
    s.add_argument("asset")
    s.add_argument("--node", default="a")
    s.set_defaults(func=cmd_owner)

    return p


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.func(args)
