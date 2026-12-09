"""Niezalezna weryfikacja stanu kuponu (R10).

Ten program NIE ufa stanowi wyliczonemu przez wezel. Bierze surowy, podpisany
log operacji (z dowolnego wezla albo z pliku) i sam:
  1. sprawdza czy op_id == sha256(body) kazdej operacji,
  2. sprawdza podpis Ed25519 kazdej operacji,
  3. sprawdza ciaglosc lancucha (prev) i uprawnienia (podpisuje tylko wlasciciel),
  4. odtwarza wlasciciela i status kuponu.

Celowo nie importuje nic z coupons/ ani node/ - wlasna implementacja.

Uzycie:
    python verify.py A3                       # log z wezla C
    python verify.py A3 --node http://localhost:8002
    python verify.py --dump log.json          # zapisz log do pliku
    python verify.py A3 --file log.json       # weryfikacja offline z pliku
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from urllib.request import urlopen

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def sha256_of(body):
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sig_ok(pub_hex, msg, sig_hex):
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub_hex)).verify(
            bytes.fromhex(sig_hex), msg.encode("utf-8"))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def read_issuer():
    env = Path(".env")
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("ISSUER_PUBKEY="):
                return line.split("=", 1)[1].strip()
    sys.exit("Brak ISSUER_PUBKEY (plik .env) - podaj --issuer")


def load_log(args):
    if args.file:
        return json.loads(Path(args.file).read_text())
    with urlopen(args.node.rstrip("/") + "/ops", timeout=5) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asset", nargs="?", help="uuid albo etykieta z wallets/labels.json")
    ap.add_argument("--node", default="http://localhost:8003")
    ap.add_argument("--file")
    ap.add_argument("--issuer")
    ap.add_argument("--dump")
    args = ap.parse_args()

    log = load_log(args)
    src = args.file or args.node
    print(f"Zrodlo logu: {src}  ({len(log)} operacji)")

    if args.dump:
        Path(args.dump).write_text(json.dumps(log, indent=2))
        print(f"Zapisano log do {args.dump}")
        if not args.asset:
            return

    if not args.asset:
        ap.error("podaj kupon")
    asset = args.asset
    labels = Path("wallets/labels.json")
    if labels.exists():
        asset = json.loads(labels.read_text()).get(asset, asset)
    issuer = args.issuer or read_issuer()

    # 1+2. integralnosc i podpisy
    good = []
    for op in log:
        b = op["body"]
        if sha256_of(b) != op["op_id"]:
            print(f"  ! odrzucam {op['op_id'][:12]} - hash nie zgadza sie z trescia")
        elif not op.get("sig") or not sig_ok(b["from"], op["op_id"], op["sig"]):
            print(f"  ! odrzucam {op['op_id'][:12]} - zly podpis")
        else:
            good.append(op)
    print(f"Poprawnie podpisanych operacji: {len(good)}/{len(log)}")

    names = {}
    for op in sorted(good, key=lambda o: o["op_id"]):
        if op["body"]["type"] == "REGISTER" and op["body"]["from"] not in names:
            if op["body"]["name"] not in names.values():
                names[op["body"]["from"]] = op["body"]["name"]

    # 3+4. odtworzenie lancucha kuponu
    issues = [o for o in good if o["body"]["type"] == "ISSUE"
              and o["body"]["asset"] == asset and o["body"]["from"] == issuer]
    if not issues:
        sys.exit(f"Brak poprawnego ISSUE dla kuponu {asset} podpisanego przez stolowke")
    head = min(issues, key=lambda o: o["op_id"])
    owner, status = head["body"]["to"], "ACTIVE"
    chain = [head]
    while status == "ACTIVE":
        nxt = [o for o in good if o["body"].get("prev") == head["op_id"]
               and o["body"]["asset"] == asset and o["body"]["from"] == owner
               and o["body"]["type"] in ("TRANSFER", "REDEEM")]
        if not nxt:
            break
        head = min(nxt, key=lambda o: o["op_id"])
        chain.append(head)
        if head["body"]["type"] == "TRANSFER":
            owner = head["body"]["to"]
        else:
            status = "REDEEMED"

    print("\nZweryfikowany lancuch operacji:")
    for i, op in enumerate(chain, 1):
        b = op["body"]
        frm = names.get(b["from"], "stolowka") if b["type"] != "ISSUE" else "-"
        to = names.get(b["to"], "-") if b.get("to") else "-"
        print(f"  {i}. {b['type']:9s} {frm:8s} -> {to:8s} op_id={op['op_id'][:16]}... podpis OK")

    print(f"\nWYNIK: kupon {asset}")
    print(f"  wlasciciel = {names.get(owner, owner)}")
    print(f"  status     = {status}")


if __name__ == "__main__":
    main()
