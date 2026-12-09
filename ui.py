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
from fastapi.staticfiles import StaticFiles

import cli
from coupons import crypto, ops

app = FastAPI(title="Meal coupons - panel")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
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


# ---------------- akcje ----------------

@app.post("/api/user")
def create_user(req: dict):
    def go():
        name = req["name"].strip().lower()
        if not name:
            raise ValueError("podaj nazwe")
        if cli.wallet_path(name).exists():
            w = cli.load_wallet(name)
        else:
            priv, pub = crypto.generate_keypair()
            w = cli.save_wallet(name, priv, pub)
        op = ops.finalize(ops.make_register(name, w["public_key"]), w["private_key"])
        return post_op(op, req.get("node", "a"))
    return handle(go)


@app.post("/api/issue")
def issue(req: dict):
    def go():
        issuer = cli.load_wallet(cli.ISSUER)
        asset_id = str(uuid.uuid4())
        price = float(req["price"]) if req.get("price") else None
        body = ops.make_issue(asset_id, issuer["public_key"], find_pub(req["to"]),
                              req.get("meal") or "Obiad dnia", price)
        res = post_op(ops.finalize(body, issuer["private_key"]), req.get("node", "a"))
        if res["result"] == "SUCCESS" and req.get("label"):
            cli.save_label(req["label"], asset_id)
        res["asset"] = asset_id
        return res
    return handle(go)


@app.post("/api/transfer")
def transfer(req: dict):
    """req: asset, from, to, node, mode (normal|nosign|signas), sign_as, save, dry_run"""
    def go():
        node = req.get("node", "a")
        asset_id = cli.resolve_asset(req["asset"])
        sender = req["from"]
        if req.get("type") == "REDEEM":
            body = ops.make_redeem(asset_id, head_of(asset_id, node), find_pub(sender))
        else:
            body = ops.make_transfer(asset_id, head_of(asset_id, node), find_pub(sender),
                                     find_pub(req["to"]))
        op = sign_op(body, sender, req.get("mode", "normal"), req.get("sign_as"))
        saved = save_op(op, req.get("save")) if req.get("save") else None
        if req.get("dry_run"):
            return {"result": "PREPARED", "reason": f"zapisano {saved}, nie wyslano", "op_id": op["op_id"]}
        res = post_op(op, node)
        if saved:
            res["saved"] = saved
        return res
    return handle(go)


@app.post("/api/submit")
def submit(req: dict):
    """Wysyla zapisane operacje. items: [{file, node}] - kilka naraz = wyscig (T13)."""
    results = []

    def go(item):
        op = json.loads((OPS_DIR / item["file"]).read_text())
        r = post_op(op, item["node"])
        r["file"] = item["file"]
        results.append(r)

    threads = [threading.Thread(target=go, args=(i,)) for i in req["items"]]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


@app.get("/api/history")
def history(asset: str, node: str = "a"):
    return safe_get(node, f"/assets/{cli.resolve_asset(asset)}/history") or []


@app.get("/api/opstatus")
def opstatus(file: str):
    op = json.loads((OPS_DIR / file).read_text())
    out = {}
    for n in cli.NODES:
        st = safe_get(n, f"/ops/{op['op_id']}/status")
        out[n.upper()] = st["status"] if st else "node down"
    return {"file": file, "op_id": op["op_id"], "to": op["body"].get("to"), "status": out}


@app.post("/api/docker")
def docker_action(req: dict):
    n, action = req["node"].lower(), req["action"]
    if action in ("stop", "start"):
        cmd = ["docker", "compose", action, f"node_{n}"]
    elif action == "partition":
        cmd = ["docker", "network", "disconnect", cli.INTERNAL_NET, f"coupons-node-{n}"]
    elif action == "heal":
        cmd = ["docker", "network", "connect", "--alias", f"peer-{n}", cli.INTERNAL_NET, f"coupons-node-{n}"]
    else:
        return {"result": "FAILED", "reason": "nieznana akcja"}
    p = subprocess.run(cmd, capture_output=True, text=True)
    ok = p.returncode == 0
    return {"result": "SUCCESS" if ok else "FAILED", "reason": " ".join(cmd) + ("" if ok else " -> " + p.stderr.strip())}


if __name__ == "__main__":
    print("Panel: http://localhost:8080")
    uvicorn.run(app, host="127.0.0.1", port=8080, log_level="warning")
