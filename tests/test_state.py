import random
import uuid

from coupons import crypto, ops
from coupons.state import ACTIVE, REDEEMED, build_state


def keys():
    return crypto.generate_keypair()


ISSUER_PRIV, ISSUER_PUB = keys()
ALICE_PRIV, ALICE_PUB = keys()
BOB_PRIV, BOB_PUB = keys()
CHARLIE_PRIV, CHARLIE_PUB = keys()


def issue(to_pub):
    aid = str(uuid.uuid4())
    return aid, ops.finalize(ops.make_issue(aid, ISSUER_PUB, to_pub, "Obiad dnia"), ISSUER_PRIV)


def test_issue_gives_active_coupon():
    aid, op = issue(ALICE_PUB)
    st = build_state([op], ISSUER_PUB)
    assert st[aid]["owner"] == ALICE_PUB
    assert st[aid]["status"] == ACTIVE


def test_issue_from_random_key_is_ignored():
    aid = str(uuid.uuid4())
    fake = ops.finalize(ops.make_issue(aid, ALICE_PUB, ALICE_PUB, "x"), ALICE_PRIV)
    assert aid not in build_state([fake], ISSUER_PUB)


def test_transfer_and_redeem():
    aid, i = issue(ALICE_PUB)
    t = ops.finalize(ops.make_transfer(aid, i["op_id"], ALICE_PUB, BOB_PUB), ALICE_PRIV)
    r = ops.finalize(ops.make_redeem(aid, t["op_id"], BOB_PUB), BOB_PRIV)
    st = build_state([i, t, r], ISSUER_PUB)[aid]
    assert st["owner"] == BOB_PUB
    assert st["status"] == REDEEMED
    assert [o["body"]["type"] for o in st["chain"]] == ["ISSUE", "TRANSFER", "REDEEM"]


def test_transfer_by_not_owner_ignored():
    aid, i = issue(ALICE_PUB)
    t = ops.finalize(ops.make_transfer(aid, i["op_id"], CHARLIE_PUB, CHARLIE_PUB), CHARLIE_PRIV)
    st = build_state([i, t], ISSUER_PUB)[aid]
    assert st["owner"] == ALICE_PUB


def test_nothing_after_redeem():
    aid, i = issue(ALICE_PUB)
    r = ops.finalize(ops.make_redeem(aid, i["op_id"], ALICE_PUB), ALICE_PRIV)
    t = ops.finalize(ops.make_transfer(aid, r["op_id"], ALICE_PUB, BOB_PUB), ALICE_PRIV)
    st = build_state([i, r, t], ISSUER_PUB)[aid]
    assert st["owner"] == ALICE_PUB
    assert st["status"] == REDEEMED


def test_conflict_same_result_in_any_order():
    aid, i = issue(ALICE_PUB)
    t1 = ops.finalize(ops.make_transfer(aid, i["op_id"], ALICE_PUB, BOB_PUB), ALICE_PRIV)
    t2 = ops.finalize(ops.make_transfer(aid, i["op_id"], ALICE_PUB, CHARLIE_PUB), ALICE_PRIV)
    expected = BOB_PUB if t1["op_id"] < t2["op_id"] else CHARLIE_PUB

    log = [i, t1, t2]
    for _ in range(10):
        random.shuffle(log)
        assert build_state(log, ISSUER_PUB)[aid]["owner"] == expected


def test_signature_checks():
    aid, i = issue(ALICE_PUB)
    unsigned = ops.finalize(ops.make_transfer(aid, i["op_id"], ALICE_PUB, BOB_PUB))
    assert ops.check_op(unsigned) == (False, "missing signature")

    wrong = ops.finalize(ops.make_transfer(aid, i["op_id"], ALICE_PUB, BOB_PUB), CHARLIE_PRIV)
    assert ops.check_op(wrong) == (False, "invalid signature")

    ok = ops.finalize(ops.make_transfer(aid, i["op_id"], ALICE_PUB, BOB_PUB), ALICE_PRIV)
    assert ops.check_op(ok)[0]
