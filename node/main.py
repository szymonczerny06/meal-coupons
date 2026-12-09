"""Wezel systemu kuponow. Uruchamiany 3 razy (A, B, C), kazdy z wlasna baza."""
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from coupons.ops import ISSUE, REDEEM, REGISTER, TRANSFER, check_op
from coupons.state import ACTIVE, build_state, build_users
from node.db import OpStore
from node.sync import Syncer

NODE_NAME = os.environ.get("NODE_NAME", "A")
DB_PATH = os.environ.get("DB_PATH", f"data/node_{NODE_NAME.lower()}.db")
ISSUER_PUBKEY = os.environ.get("ISSUER_PUBKEY", "")
PEERS = os.environ.get("PEERS", "").split(",")
SYNC_INTERVAL = float(os.environ.get("SYNC_INTERVAL", "2"))

store = OpStore(DB_PATH)
submit_lock = threading.Lock()
syncer = Syncer(store, PEERS, SYNC_INTERVAL, NODE_NAME)


@asynccontextmanager
async def lifespan(app):
    # on_event jest deprecated, przeniesione do lifespan
    syncer.start()
    print(f"[{NODE_NAME}] start, peers={syncer.peers}", flush=True)
    yield


app = FastAPI(title=f"Meal coupons node {NODE_NAME}", lifespan=lifespan)


def current_state():
    all_ops = store.all()
    return build_state(all_ops, ISSUER_PUBKEY), build_users(all_ops)


def rejected(reason, op_id=None):
    return {"result": "REJECTED", "reason": reason, "op_id": op_id, "node": NODE_NAME}


def validate(op):
    """Walidacja operacji od klienta wzgledem aktualnego (lokalnego) stanu."""
    ok, reason = check_op(op)
    if not ok:
        return reason
    if store.has(op["op_id"]):
        return "duplicate operation (already processed - replay rejected)"

    assets, (users_by_name, users_by_pub) = current_state()
    body = op["body"]
    t = body["type"]

    if t == REGISTER:
        if body["name"] in users_by_name:
            return "user name already taken"
        return None

    if t == ISSUE:
        if body["from"] != ISSUER_PUBKEY:
            return "only the canteen (issuer) can issue coupons"
        if body["asset"] in assets:
            return "asset with this uuid already exists"
        if body["to"] not in users_by_pub:
            return "recipient is not a registered user"
        return None

    # TRANSFER / REDEEM
    asset = assets.get(body["asset"])
    if asset is None:
        return "asset does not exist"
    if asset["status"] != ACTIVE:
        return f"asset is {asset['status']} - cannot {t.lower()}"
    if body["from"] != asset["owner"]:
        return "signer is not the current owner"
    if body["prev"] != asset["head"]:
        return "operation is based on an old state (conflict)"
    if t == TRANSFER and body["to"] not in users_by_pub:
        return "recipient is not a registered user"
    return None


@app.get("/health")
def health():
    return {"node": NODE_NAME, "ops": store.count(), "peers": syncer.status()}


@app.post("/sync/ops")
def sync_ops(ops: list[dict]):
    return {"new": syncer.accept(ops)}


@app.post("/ops")
def submit(op: dict):
    # najpierw dociagamy to co maja inne wezly - inaczej replay wyslany na inny
    # wezel zaraz po oryginale (zanim dojdzie push) przeszedlby walidacje
    syncer.pull_once(timeout=0.5)
    with submit_lock:
        reason = validate(op)
        if reason:
            return rejected(reason, op.get("op_id"))
        store.add(op)
    syncer.push(op)
    return {"result": "SUCCESS", "op_id": op["op_id"], "node": NODE_NAME}


@app.get("/ops")
def list_ops():
    """Surowy, podpisany log - uzywany przy synchronizacji i przez verify.py."""
    return store.all()


def asset_view(a, users_by_pub):
    return {
        "asset": a["asset"],
        "owner": a["owner"],
        "owner_name": users_by_pub.get(a["owner"], "?"),
        "status": a["status"],
        "meal": a["meal"],
        "price": a["price"],
        "head": a["head"],
        "node": NODE_NAME,
    }


@app.get("/assets")
def list_assets():
    assets, (_, users_by_pub) = current_state()
    return [asset_view(a, users_by_pub) for a in assets.values()]


@app.get("/assets/{asset_id}")
def get_asset(asset_id: str):
    assets, (_, users_by_pub) = current_state()
    if asset_id not in assets:
        raise HTTPException(404, "asset not found")
    return asset_view(assets[asset_id], users_by_pub)


@app.get("/assets/{asset_id}/history")
def get_history(asset_id: str):
    """Chronologiczna historia kanonicznego lancucha operacji kuponu (R9)."""
    assets, (_, users_by_pub) = current_state()
    if asset_id not in assets:
        raise HTTPException(404, "asset not found")
    history = []
    for i, op in enumerate(assets[asset_id]["chain"], start=1):
        b = op["body"]
        sender = None if b["type"] == ISSUE else b["from"]
        receiver = b["to"] if b["type"] != REDEEM else None
        history.append({
            "no": i,
            "type": b["type"],
            "asset": b["asset"],
            "from": sender,
            "from_name": users_by_pub.get(sender) if sender else None,
            "to": receiver,
            "to_name": users_by_pub.get(receiver) if receiver else None,
            "op_id": op["op_id"],
            "prev": b["prev"],
            "ts": b["ts"],
            "sig": op["sig"],
        })
    return history


@app.get("/ops/{op_id}/status")
def op_status(op_id: str):
    """CANONICAL - operacja jest w kanonicznym stanie,
    ORPHANED - wezel ja zna, ale przegrala konflikt / jest niewazna,
    UNKNOWN - wezel jeszcze jej nie widzial."""
    if not store.has(op_id):
        return {"op_id": op_id, "status": "UNKNOWN", "node": NODE_NAME}
    assets, _ = current_state()
    for a in assets.values():
        if any(o["op_id"] == op_id for o in a["chain"]):
            return {"op_id": op_id, "status": "CANONICAL", "node": NODE_NAME}
    return {"op_id": op_id, "status": "ORPHANED", "node": NODE_NAME}


@app.get("/users")
def list_users():
    _, (by_name, _) = current_state()
    return by_name
