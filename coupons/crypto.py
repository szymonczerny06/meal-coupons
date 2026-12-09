"""Podpisy Ed25519 + hashowanie operacji.

Klucz prywatny jest trzymany tylko po stronie klienta (wallets/<user>.json),
wezel dostaje tylko klucz publiczny i podpis.
"""
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def generate_keypair():
    """Zwraca (private_hex, public_hex)."""
    priv = Ed25519PrivateKey.generate()
    priv_bytes = priv.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return priv_bytes.hex(), public_from_private(priv_bytes.hex())


def public_from_private(priv_hex):
    priv = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(priv_hex))
    pub_bytes = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return pub_bytes.hex()


def canonical_json(obj):
    # sort_keys zeby kazdy wezel liczyl ten sam hash
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def hash_body(body):
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def sign(priv_hex, message):
    priv = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(priv_hex))
    return priv.sign(message.encode("utf-8")).hex()


def verify(pub_hex, message, sig_hex):
    try:
        pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub_hex))
        pub.verify(bytes.fromhex(sig_hex), message.encode("utf-8"))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False
