"""Uruchomienie 3 wezlow bez dockera (do developmentu).

    python run_local.py

Kazdy wezel ma osobny plik bazy w data/. Ctrl+C zamyka wszystkie.
Uwaga: partycji (cli.py net ...) nie da sie tak zrobic - do tego jest docker compose.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

NODES = {"A": 8001, "B": 8002, "C": 8003}


def issuer_pubkey():
    env = Path(".env")
    if not env.exists():
        sys.exit("Brak .env - najpierw: python cli.py init")
    return env.read_text().strip().split("=", 1)[1]


def main():
    procs = []
    for name, port in NODES.items():
        peers = ",".join(f"http://localhost:{p}" for n, p in NODES.items() if n != name)
        env = dict(os.environ, NODE_NAME=name, DB_PATH=f"data/node_{name.lower()}.db",
                   PEERS=peers, ISSUER_PUBKEY=issuer_pubkey(), SYNC_INTERVAL="2")
        cmd = [sys.executable, "-m", "uvicorn", "node.main:app", "--port", str(port),
               "--log-level", "warning"]
        procs.append(subprocess.Popen(cmd, env=env))
        print(f"wezel {name} -> http://localhost:{port}")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
