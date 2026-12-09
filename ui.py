"""Prosty panel webowy do demo: http://localhost:8080

To jest KLIENT (tak jak cli.py) - dziala lokalnie u uzytkownika, czyta klucze
z wallets/ i podpisuje operacje. Do wezlow wysyla tylko podpisane operacje.

    py ui.py
"""
import json
import subprocess
import threading
import uuid
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse

import cli
from coupons import crypto, ops

app = FastAPI(title="Meal coupons - panel")
OPS_DIR = Path("ops")


def safe_get(node, path):
    try:
        r = httpx.get(cli.node_url(node) + path, timeout=2)
        return r.json() if r.status_code == 200 else None
    except httpx.HTTPError:
        return None


def post_op(op, node):
    try:
        res = httpx.post(cli.node_url(node) + "/ops", json=op, timeout=5).json()
    except httpx.HTTPError as e:
        res = {"result": "FAILED", "reason": f"wezel {node.upper()} niedostepny ({e.__class__.__name__})"}
    res.setdefault("node", node.upper())
    return res


def wallets():
    if not cli.WALLET_DIR.exists():
        return []
    return sorted(p.stem for p in cli.WALLET_DIR.glob("*.json")
                  if p.stem not in ("labels", cli.ISSUER))


def find_pub(name):
    for n in cli.NODES:
        users = safe_get(n, "/users") or {}
        if name in users:
            return users[name]
    if cli.wallet_path(name).exists():
        return cli.load_wallet(name)["public_key"]
    raise ValueError(f"nieznany uzytkownik {name}")


def head_of(asset_id, node):
    a = safe_get(node, f"/assets/{asset_id}")
    if a is None:
        raise ValueError("kupon nie istnieje na tym wezle (albo wezel nie dziala)")
    return a["head"]


def sign_op(body, owner, mode, sign_as):
    if mode == "nosign":
        return ops.finalize(body)
    who = sign_as if mode == "signas" and sign_as else owner
    return ops.finalize(body, cli.load_wallet(who)["private_key"])


def save_op(op, name):
    OPS_DIR.mkdir(exist_ok=True)
    fname = (name or f"op_{op['op_id'][:8]}").replace("/", "_")
    if not fname.endswith(".json"):
        fname += ".json"
    (OPS_DIR / fname).write_text(json.dumps(op, indent=2))
    return str(OPS_DIR / fname)


def handle(fn):
    try:
        return fn()
    except (ValueError, SystemExit, KeyError) as e:
        return {"result": "FAILED", "reason": str(e)}


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "ui.html")


@app.get("/api/state")
def state():
    nodes = {}
    for n in cli.NODES:
        h = safe_get(n, "/health")
        nodes[n.upper()] = {
            "up": h is not None,
            "ops": h["ops"] if h else None,
            "peers": h["peers"] if h else {},
            "assets": {a["asset"]: a for a in (safe_get(n, "/assets") or [])},
        }
    return {
        "nodes": nodes,
        "labels": cli.load_labels(),
        "users": wallets(),
        "saved": sorted(p.name for p in OPS_DIR.glob("*.json")) if OPS_DIR.exists() else [],
    }
