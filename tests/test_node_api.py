import os
import tempfile
import uuid

from coupons import crypto, ops

ISSUER_PRIV, ISSUER_PUB = crypto.generate_keypair()
os.environ["ISSUER_PUBKEY"] = ISSUER_PUB
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["PEERS"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from node.main import app  # noqa: E402

client = TestClient(app)


def register(name):
    priv, pub = crypto.generate_keypair()
    r = client.post("/ops", json=ops.finalize(ops.make_register(name, pub), priv))
    assert r.json()["result"] == "SUCCESS"
    return priv, pub


ALICE = register("alice")
BOB = register("bob")
CHARLIE = register("charlie")


def issue_to(pub):
    aid = str(uuid.uuid4())
    op = ops.finalize(ops.make_issue(aid, ISSUER_PUB, pub, "Zupa"), ISSUER_PRIV)
    assert client.post("/ops", json=op).json()["result"] == "SUCCESS"
    return aid


def head(aid):
    return client.get(f"/assets/{aid}").json()["head"]


def test_full_flow_and_replay():
    aid = issue_to(ALICE[1])
    t = ops.finalize(ops.make_transfer(aid, head(aid), ALICE[1], BOB[1]), ALICE[0])
    assert client.post("/ops", json=t).json()["result"] == "SUCCESS"
    # replay tej samej operacji
    r = client.post("/ops", json=t).json()
    assert r["result"] == "REJECTED"
    assert client.get(f"/assets/{aid}").json()["owner_name"] == "bob"


def test_not_owner_rejected():
    aid = issue_to(ALICE[1])
    t = ops.finalize(ops.make_transfer(aid, head(aid), CHARLIE[1], CHARLIE[1]), CHARLIE[0])
    assert client.post("/ops", json=t).json()["result"] == "REJECTED"
    assert client.get(f"/assets/{aid}").json()["owner_name"] == "alice"


def test_redeemed_is_final():
    aid = issue_to(BOB[1])
    r = ops.finalize(ops.make_redeem(aid, head(aid), BOB[1]), BOB[0])
    assert client.post("/ops", json=r).json()["result"] == "SUCCESS"
    r2 = ops.finalize(ops.make_redeem(aid, head(aid), BOB[1]), BOB[0])
    assert client.post("/ops", json=r2).json()["result"] == "REJECTED"
    t = ops.finalize(ops.make_transfer(aid, head(aid), BOB[1], CHARLIE[1]), BOB[0])
    assert client.post("/ops", json=t).json()["result"] == "REJECTED"
    a = client.get(f"/assets/{aid}").json()
    assert (a["owner_name"], a["status"]) == ("bob", "REDEEMED")


def test_history_has_all_ops():
    aid = issue_to(ALICE[1])
    for frm, to in ((ALICE, BOB), (BOB, CHARLIE)):
        t = ops.finalize(ops.make_transfer(aid, head(aid), frm[1], to[1]), frm[0])
        client.post("/ops", json=t)
    client.post("/ops", json=ops.finalize(ops.make_redeem(aid, head(aid), CHARLIE[1]), CHARLIE[0]))
    hist = client.get(f"/assets/{aid}/history").json()
    assert [h["type"] for h in hist] == ["ISSUE", "TRANSFER", "TRANSFER", "REDEEM"]
    assert len({h["op_id"] for h in hist}) == 4
