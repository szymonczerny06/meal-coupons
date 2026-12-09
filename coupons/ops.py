"""Operacje na kuponach.

Kazda operacja to:
    {"op_id": sha256(body), "body": {...}, "sig": podpis(op_id) kluczem body["from"]}

body["prev"] wskazuje na op_id poprzedniej operacji na tym samym kuponie,
dzieki temu kazdy kupon ma swoj "lancuch" operacji, a stary podpis nie pasuje
do nowego stanu (ochrona przed replay).
"""
import time

from . import crypto

ISSUE = "ISSUE"
TRANSFER = "TRANSFER"
REDEEM = "REDEEM"
REGISTER = "REGISTER"

OP_TYPES = (ISSUE, TRANSFER, REDEEM, REGISTER)


def _now():
    return round(time.time(), 3)


def make_register(name, pubkey):
    return {"type": REGISTER, "name": name, "from": pubkey, "ts": _now()}


def make_issue(asset_id, issuer_pub, to_pub, meal, price=None):
    return {
        "type": ISSUE,
        "asset": asset_id,
        "prev": None,
        "from": issuer_pub,
        "to": to_pub,
        "meal": meal,
        "price": price,
        "ts": _now(),
    }


def make_transfer(asset_id, prev_op_id, from_pub, to_pub):
    return {
        "type": TRANSFER,
        "asset": asset_id,
        "prev": prev_op_id,
        "from": from_pub,
        "to": to_pub,
        "ts": _now(),
    }


def make_redeem(asset_id, prev_op_id, owner_pub):
    return {
        "type": REDEEM,
        "asset": asset_id,
        "prev": prev_op_id,
        "from": owner_pub,
        "to": None,
        "ts": _now(),
    }


def finalize(body, priv_hex=None):
    """Liczy op_id i (opcjonalnie) podpisuje. Bez klucza -> sig = None."""
    op_id = crypto.hash_body(body)
    sig = crypto.sign(priv_hex, op_id) if priv_hex else None
    return {"op_id": op_id, "body": body, "sig": sig}


def check_op(op):
    """Sprawdza integralnosc i podpis. Zwraca (ok, powod)."""
    if not isinstance(op, dict) or "body" not in op or "op_id" not in op:
        return False, "malformed operation"
    body = op["body"]
    if body.get("type") not in OP_TYPES:
        return False, "unknown operation type"
    if crypto.hash_body(body) != op["op_id"]:
        return False, "op_id does not match body (tampered?)"
    if not op.get("sig"):
        return False, "missing signature"
    if not body.get("from"):
        return False, "missing signer"
    if not crypto.verify(body["from"], op["op_id"], op["sig"]):
        return False, "invalid signature"
    return True, "ok"
