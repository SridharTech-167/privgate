"""Encrypted per-session token vault (SQLite + Fernet) with expiry."""
import logging, os, secrets, sqlite3, time
from cryptography.fernet import Fernet

log = logging.getLogger("privgate.vault")


class Vault:
    def __init__(self, path: str, key: str | None, ttl: int = 3600):
        if not key:
            key = Fernet.generate_key().decode()
            log.warning("PRIVGATE_VAULT_KEY not set: using an ephemeral key (vault unreadable after restart)")
        self.fernet = Fernet(key.encode())
        self.path, self.ttl = path, ttl
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions(sid TEXT PRIMARY KEY, expires REAL)")
            db.execute("CREATE TABLE IF NOT EXISTS items(sid TEXT, k TEXT, v BLOB, PRIMARY KEY(sid,k))")

    def _db(self):
        return sqlite3.connect(self.path, timeout=10)

    def new_session(self) -> str:
        sid = secrets.token_urlsafe(16)
        with self._db() as db:
            db.execute("INSERT INTO sessions VALUES(?,?)", (sid, time.time() + self.ttl))
        self.purge()
        return sid

    def alive(self, sid: str | None) -> bool:
        if not sid:
            return False
        with self._db() as db:
            row = db.execute("SELECT expires FROM sessions WHERE sid=?", (sid,)).fetchone()
        return bool(row and row[0] > time.time())

    def put(self, sid: str, k: str, v: str) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO items VALUES(?,?,?)", (sid, k, self.fernet.encrypt(v.encode())))

    def load(self, sid: str) -> dict[str, str]:
        if not self.alive(sid):
            return {}
        with self._db() as db:
            rows = db.execute("SELECT k,v FROM items WHERE sid=?", (sid,)).fetchall()
        return {k: self.fernet.decrypt(v).decode() for k, v in rows}

    def delete(self, sid: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM items WHERE sid=?", (sid,))
            db.execute("DELETE FROM sessions WHERE sid=?", (sid,))

    def purge(self) -> int:
        with self._db() as db:
            dead = [r[0] for r in db.execute("SELECT sid FROM sessions WHERE expires<=?", (time.time(),))]
            for sid in dead:
                db.execute("DELETE FROM items WHERE sid=?", (sid,))
                db.execute("DELETE FROM sessions WHERE sid=?", (sid,))
        return len(dead)
