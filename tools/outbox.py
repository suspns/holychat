"""Durable synthetic client state. Never store real content with this demo."""

import json
import random
import secrets
import sqlite3
import time

from holychat.relay import BODIES, CONTENT


def packet(target, kind="sample", ref=None, ttl=3600):
    item = dict(
        client_id=secrets.token_hex(16),
        target_device=target,
        roster_version=1,
        kind=kind,
        ttl_s=ttl,
        body=BODIES[kind],
    )
    if ref is not None:
        item["ref_seq"] = ref
    return item


class Local:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS pending(
            id TEXT PRIMARY KEY, packet TEXT, expires INTEGER, attempts INTEGER DEFAULT 0,
            due REAL DEFAULT 0, failure TEXT);
        CREATE TABLE IF NOT EXISTS timeline(
            seq INTEGER PRIMARY KEY, kind TEXT, state INTEGER, expires INTEGER, hidden INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS seen(seq INTEGER PRIMARY KEY, expires INTEGER);
        """)

    def close(self):
        self.db.close()

    def prune(self):
        with self.db:
            for table in ("pending", "timeline", "seen"):
                self.db.execute(
                    "DELETE FROM " + table + " WHERE expires<=?", (int(time.time()),)
                )

    def queue(self, p):
        if p["body"] != BODIES[p["kind"]]:
            raise ValueError("Synthetic packets only")
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO pending(id,packet,expires) VALUES(?,?,?)",
                (
                    p["client_id"],
                    json.dumps(p, sort_keys=True),
                    int(time.time()) + p["ttl_s"],
                ),
            )

    def flush(self, send):
        self.prune()
        results = []
        rows = self.db.execute(
            "SELECT id,packet,attempts,expires FROM pending WHERE due<=? AND failure IS NULL ORDER BY rowid",
            (time.time(),),
        ).fetchall()
        for cid, payload, n, expiry in rows:
            msg = json.loads(payload)
            try:
                r = send(msg)
            except (OSError, TimeoutError):
                r = {"ok": False, "error": "network"}
            with self.db:
                if r.get("ok"):
                    self.db.execute("DELETE FROM pending WHERE id=?", (cid,))
                    if msg["kind"] in CONTENT:
                        self.db.execute(
                            "INSERT INTO timeline(seq,kind,state,expires) VALUES(?,?,1,?) ON CONFLICT(seq) DO UPDATE SET kind=excluded.kind, expires=excluded.expires",
                            (r["seq"], msg["kind"], expiry),
                        )
                    if msg["kind"] == "delete":
                        self.db.execute(
                            "UPDATE timeline SET hidden=1 WHERE seq=?",
                            (msg["ref_seq"],),
                        )
                elif r.get("error") in (
                    "network",
                    "rate_limited",
                    "mailbox_full",
                    "service_unavailable",
                    "unauthorized",
                ):
                    delay = max(
                        r.get("retry_after", 0),
                        min(60, 2 ** min(n, 6)) + random.random(),
                    )
                    self.db.execute(
                        "UPDATE pending SET attempts=attempts+1,due=? WHERE id=?",
                        (time.time() + delay, cid),
                    )
                else:
                    self.db.execute(
                        "UPDATE pending SET failure=? WHERE id=?",
                        (r.get("error", "failed"), cid),
                    )
            results.append(r)
        return results

    def save(self, item):
        """Commit locally before inbox.ack. Return False on redelivery."""
        self.prune()
        seq, kind, expires = item["seq"], item["kind"], item["expires_at"]
        if item["body"] != BODIES[kind] or expires <= time.time():
            return False
        with self.db:
            if not self.db.execute(
                "INSERT OR IGNORE INTO seen VALUES(?,?)", (seq, expires)
            ).rowcount:
                return False
            if kind in CONTENT:
                self.db.execute(
                    "INSERT OR IGNORE INTO timeline(seq,kind,state,expires) VALUES(?,?,2,?)",
                    (seq, kind, expires),
                )
            elif kind == "delete":
                self.db.execute(
                    "INSERT INTO timeline VALUES(?,'delete',0,?,1) ON CONFLICT(seq) DO UPDATE SET hidden=1",
                    (item["ref_seq"], expires),
                )
            else:
                state = 3 if kind == "read" else 2
                self.db.execute(
                    "INSERT INTO timeline(seq,kind,state,expires) VALUES(?,'receipt',?,?) ON CONFLICT(seq) DO UPDATE SET state=max(state,excluded.state)",
                    (item["ref_seq"], state, expires),
                )
        return True

    def hide(self, seq):
        with self.db:
            self.db.execute("UPDATE timeline SET hidden=1 WHERE seq=?", (seq,))

    def status(self, seq):
        self.prune()
        row = self.db.execute(
            "SELECT state FROM timeline WHERE seq=? AND hidden=0", (seq,)
        ).fetchone()
        return ("pending", "sent", "delivered", "read")[row[0]] if row else None
