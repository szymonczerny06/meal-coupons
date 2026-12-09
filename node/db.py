"""Trwaly stan wezla - kazdy wezel ma WLASNY plik sqlite (osobny volume w dockerze)."""
import json
import os
import sqlite3
import threading
import time

_lock = threading.Lock()


class OpStore:
    def __init__(self, path):
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS ops (
                op_id TEXT PRIMARY KEY,
                body TEXT NOT NULL,
                sig TEXT NOT NULL,
                received_at REAL NOT NULL
            )"""
        )
        self.conn.commit()

    def has(self, op_id):
        with _lock:
            cur = self.conn.execute("SELECT 1 FROM ops WHERE op_id = ?", (op_id,))
            return cur.fetchone() is not None

    def add(self, op):
        """Zwraca True jesli operacja byla nowa."""
        with _lock:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO ops(op_id, body, sig, received_at) VALUES (?, ?, ?, ?)",
                (op["op_id"], json.dumps(op["body"]), op["sig"], time.time()),
            )
            self.conn.commit()
            return cur.rowcount == 1

    def all(self):
        with _lock:
            rows = self.conn.execute(
                "SELECT op_id, body, sig FROM ops ORDER BY received_at"
            ).fetchall()
        return [{"op_id": r[0], "body": json.loads(r[1]), "sig": r[2]} for r in rows]

    def ids(self):
        with _lock:
            return [r[0] for r in self.conn.execute("SELECT op_id FROM ops").fetchall()]

    def count(self):
        with _lock:
            return self.conn.execute("SELECT COUNT(*) FROM ops").fetchone()[0]
