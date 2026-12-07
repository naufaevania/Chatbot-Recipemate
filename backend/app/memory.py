"""Conversation memory (SQLite): riwayat pesan + state sesi terstruktur (resep aktif, profil bahan, alergi, diet, substitusi)."""
from __future__ import annotations
import copy
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, title TEXT, created REAL, updated REAL, state TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, text TEXT,
  intent TEXT, picks TEXT, entities TEXT, meta TEXT DEFAULT '{}', ts REAL, FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS ix_msg_session ON messages(session_id, id);
"""

EMPTY_STATE = {
    "last_keys": [],
    "last_names": {},
    "current_key": None,
    "shown_keys": [],
    "last_entities": {},
    "pantry_ingredients": [],
    "allergies": [],
    "prohibitions": [],
    "dislikes": [],
    "diet_profile": [],
    "preferred_cuisines": [],
    "cooking_prefs": [],
    "discussed_subs": [],
    "modifications": [],
    "unresolved_question": None,
    "last_mode": None,
    "pending": None,
}


def _fresh_state() -> dict:
    return copy.deepcopy(EMPTY_STATE)


class Memory:
    def __init__(self, path=DB_PATH):
        self.path = str(path)
        with self._c() as c:
            c.executescript(SCHEMA)
            cols = {r["name"] for r in c.execute("PRAGMA table_info(messages)").fetchall()}
            if "meta" not in cols:
                c.execute("ALTER TABLE messages ADD COLUMN meta TEXT DEFAULT '{}'")

    @contextmanager
    def _c(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def ensure_session(self, sid: str | None, first_text: str = "") -> str:
        with self._c() as c:
            if sid:
                row = c.execute("SELECT title FROM sessions WHERE id=?", (sid,)).fetchone()
                if row:
                    if (not row["title"] or row["title"] == "Percakapan baru") and first_text.strip():
                        c.execute("UPDATE sessions SET title=? WHERE id=?", (first_text.strip()[:60], sid))
                    return sid
            sid = sid or uuid.uuid4().hex[:12]
            now = time.time()
            title = first_text.strip()[:60] or "Percakapan baru"
            c.execute(
                "INSERT OR IGNORE INTO sessions(id,title,created,updated,state) VALUES(?,?,?,?,?)",
                (sid, title, now, now, json.dumps(_fresh_state())),
            )
            return sid

    def state(self, sid: str) -> dict:
        with self._c() as c:
            r = c.execute("SELECT state FROM sessions WHERE id=?", (sid,)).fetchone()
        base = _fresh_state()
        if r and r["state"]:
            loaded = json.loads(r["state"])
            if isinstance(loaded, dict):
                base.update(loaded)
        return base

    def save_state(self, sid: str, state: dict):
        with self._c() as c:
            c.execute(
                "UPDATE sessions SET state=?, updated=? WHERE id=?",
                (json.dumps(state, ensure_ascii=False), time.time(), sid),
            )

    def add(
        self,
        sid: str,
        role: str,
        text: str,
        intent: str | None = None,
        picks=None,
        entities=None,
        meta: dict | None = None,
    ):
        with self._c() as c:
            now = time.time()
            c.execute(
                "INSERT INTO messages(session_id,role,text,intent,picks,entities,meta,ts) VALUES(?,?,?,?,?,?,?,?)",
                (
                    sid,
                    role,
                    text,
                    intent,
                    json.dumps(picks or [], ensure_ascii=False),
                    json.dumps(entities or {}, ensure_ascii=False),
                    json.dumps(meta or {}, ensure_ascii=False),
                    now,
                ),
            )
            c.execute("UPDATE sessions SET updated=? WHERE id=?", (now, sid))

    def history(self, sid: str, turns: int) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT role,text FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (sid, turns * 2),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def messages(self, sid: str) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT role,text,intent,picks,meta,ts FROM messages WHERE session_id=? ORDER BY id",
                (sid,),
            ).fetchall()
        out = []
        for r in rows:
            meta = json.loads(r["meta"] or "{}") if r["meta"] else {}
            out.append(
                {
                    "role": r["role"],
                    "text": r["text"],
                    "intent": r["intent"],
                    "picks": json.loads(r["picks"] or "[]"),
                    "used_gemini": bool(meta.get("used_gemini", False)),
                    "answer_by": meta.get("answer_by"),
                    "fallback_reason": meta.get("fallback_reason"),
                    "quick_replies": meta.get("quick_replies") or [],
                    "ts": r["ts"],
                }
            )
        return out

    def pop_last_turn_for_regen(self, sid: str) -> str | None:
        """Hapus balasan AI terakhir (dan pesan user terakhir) agar bisa diproses ulang tanpa duplikasi riwayat."""
        with self._c() as c:
            rows = c.execute(
                "SELECT id,role,text FROM messages WHERE session_id=? ORDER BY id DESC LIMIT 4",
                (sid,),
            ).fetchall()
            if not rows:
                return None
            # Cari pesan user paling akhir
            user_row = next((r for r in rows if r["role"] == "user"), None)
            if user_row is None:
                return None
            c.execute("DELETE FROM messages WHERE session_id=? AND id >= ?", (sid, user_row["id"]))
            return user_row["text"]

    def sessions(self, limit: int = 50) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                """SELECT s.id,s.title,s.updated,(SELECT COUNT(*) FROM messages m WHERE m.session_id=s.id) n
                   FROM sessions s ORDER BY s.updated DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows if r["n"] > 0]

    def delete(self, sid: str) -> bool:
        with self._c() as c:
            return c.execute("DELETE FROM sessions WHERE id=?", (sid,)).rowcount > 0
