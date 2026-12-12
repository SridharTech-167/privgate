"""Hash-chained audit log. Stores counts, timings and a hashed session id only: never raw text or identifiers."""
import hashlib, json, sqlite3, threading, time

GENESIS = "0" * 64


class AuditLog:
    def __init__(self, path: str):
        self.path, self._lock = path, threading.Lock()
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, body TEXT, prev TEXT, hash TEXT)")

    def _db(self):
        return sqlite3.connect(self.path, timeout=10, isolation_level=None)

    @staticmethod
    def session_ref(sid: str) -> str:
        return hashlib.sha256(sid.encode()).hexdigest()[:10]

    def log(self, payload: dict) -> dict:
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        body = json.dumps({"ts": ts, **payload}, sort_keys=True, separators=(",", ":"))
        with self._lock:
            db = self._db()
            try:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
                prev = row[0] if row else GENESIS
                h = hashlib.sha256((prev + body).encode()).hexdigest()
                cur = db.execute("INSERT INTO events(ts,body,prev,hash) VALUES(?,?,?,?)", (ts, body, prev, h))
                db.execute("COMMIT")
            finally:
                db.close()
        return {"seq": cur.lastrowid, "hash": h}

    def recent(self, n: int = 20) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT seq,body,prev,hash FROM events ORDER BY seq DESC LIMIT ?", (n,)).fetchall()
        return [{"seq": s, **json.loads(b), "prev": p, "hash": h} for s, b, p, h in rows]

    def verify(self) -> dict:
        prev, n = GENESIS, 0
        with self._db() as db:
            for seq, body, p, h in db.execute("SELECT seq,body,prev,hash FROM events ORDER BY seq"):
                n += 1
                if p != prev or hashlib.sha256((prev + body).encode()).hexdigest() != h:
                    return {"ok": False, "count": n, "broken_at": seq}
                prev = h
        return {"ok": True, "count": n, "broken_at": None}
