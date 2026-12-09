"""Replikacja miedzy wezlami.

1. push - po przyjeciu operacji wezel od razu wysyla ja do peerow (best effort)
2. pull - co SYNC_INTERVAL sekund wezel pobiera log od kazdego peera i dopisuje
   brakujace operacje (anti-entropy). To wystarcza zeby wezel po awarii
   albo po partycji sam dogonil reszte.

Do logu trafia kazda poprawnie podpisana operacja, nawet jesli jest w
konflikcie z lokalnym stanem - o tym ktora wygra decyduje build_state()
(deterministycznie, tak samo na kazdym wezle).
"""
import threading
import time

import httpx

from coupons.ops import check_op


class Syncer:
    def __init__(self, store, peers, interval=2.0, node_name="?"):
        self.store = store
        self.peers = [p.strip().rstrip("/") for p in peers if p.strip()]
        self.interval = interval
        self.node_name = node_name
        self.last_ok = {}  # peer -> timestamp ostatniego udanego sync

    def accept(self, ops):
        """Przyjmuje operacje od innego wezla. Zwraca ile bylo nowych."""
        new = 0
        for op in ops:
            ok, _ = check_op(op)
            if ok and self.store.add(op):
                new += 1
        return new

    def push(self, op):
        def _send():
            for peer in self.peers:
                try:
                    httpx.post(f"{peer}/sync/ops", json=[op], timeout=1.0)
                except httpx.HTTPError:
                    pass  # peer lezy - dogoni przez pull
        threading.Thread(target=_send, daemon=True).start()

    def pull_once(self, timeout=2.0):
        for peer in self.peers:
            try:
                r = httpx.get(f"{peer}/ops", timeout=timeout)
                r.raise_for_status()
                new = self.accept(r.json())
                self.last_ok[peer] = time.time()
                if new:
                    print(f"[{self.node_name}] synced {new} ops from {peer}", flush=True)
            except (httpx.HTTPError, ValueError):
                pass

    def _loop(self):
        while True:
            self.pull_once()
            time.sleep(self.interval)

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def status(self):
        now = time.time()
        return {
            p: ("connected" if now - self.last_ok.get(p, 0) < self.interval * 3 else "unreachable")
            for p in self.peers
        }
