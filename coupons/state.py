"""Liczenie stanu kuponow z logu operacji.

Stan NIE jest nigdzie zapisywany na sztywno - zawsze liczymy go od nowa ze
zbioru operacji. Dzieki temu dwa wezly z tym samym zbiorem operacji maja
zawsze ten sam stan (niezaleznie od kolejnosci w jakiej dostaly operacje).

Konflikty (dwie operacje z tym samym prev) rozstrzygamy deterministycznie:
wygrywa operacja z mniejszym op_id (hash). Druga zostaje "osierocona".
"""
from collections import defaultdict

from .ops import ISSUE, REDEEM, REGISTER, TRANSFER

ACTIVE = "ACTIVE"
REDEEMED = "REDEEMED"


def build_users(ops):
    """name -> pubkey oraz pubkey -> name (pierwsza rejestracja wg op_id wygrywa)."""
    by_name = {}
    by_pub = {}
    regs = sorted((o for o in ops if o["body"]["type"] == REGISTER), key=lambda o: o["op_id"])
    for op in regs:
        name = op["body"]["name"]
        pub = op["body"]["from"]
        if name in by_name or pub in by_pub:
            continue
        by_name[name] = pub
        by_pub[pub] = name
    return by_name, by_pub


def build_state(ops, issuer_pub):
    """Zwraca dict asset_id -> {owner, status, head, meal, price, chain:[op,...]}."""
    issues = defaultdict(list)
    children = defaultdict(list)  # prev op_id -> [ops]

    for op in ops:
        body = op["body"]
        t = body["type"]
        if t == ISSUE:
            if body["from"] == issuer_pub:
                issues[body["asset"]].append(op)
        elif t in (TRANSFER, REDEEM):
            children[body["prev"]].append(op)

    assets = {}
    for asset_id, candidates in issues.items():
        first = min(candidates, key=lambda o: o["op_id"])
        chain = [first]
        owner = first["body"]["to"]
        status = ACTIVE
        head = first

        while status == ACTIVE:
            nxt = [
                o for o in children.get(head["op_id"], [])
                if o["body"]["asset"] == asset_id and o["body"]["from"] == owner
            ]
            if not nxt:
                break
            winner = min(nxt, key=lambda o: o["op_id"])
            chain.append(winner)
            if winner["body"]["type"] == TRANSFER:
                owner = winner["body"]["to"]
            else:
                status = REDEEMED
            head = winner

        assets[asset_id] = {
            "asset": asset_id,
            "owner": owner,
            "status": status,
            "head": head["op_id"],
            "meal": first["body"].get("meal"),
            "price": first["body"].get("price"),
            "chain": chain,
        }
    return assets
