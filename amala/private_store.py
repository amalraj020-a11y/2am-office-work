"""Private record store for client / outreach data (prospects, contact history, opt-outs, follow-ups).

Why: this repository and its `amala-state` branch are PUBLIC. Business-development departments must never write prospect
names, emails, phone numbers or message text there. They obtain a store via `get_private_store()`. If no private backend is
configured the call raises MissingIntegration, so the job is BLOCKED rather than silently falling back to public storage.

Backends (env `AMALA_PRIVATE_STORE`):
  sqlite:/absolute/path.db   development/local only; refused if the path is inside a git working tree.
  postgres://...             recommended production backend (free-tier Neon/Supabase, TLS): NOT implemented yet.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from pathlib import Path

from .departments.base import MissingIntegration


class PrivateStore:
    def seen(self, prospect_key: str) -> bool: raise NotImplementedError
    def opted_out(self, prospect_key: str) -> bool: raise NotImplementedError
    def record_contact(self, prospect_key: str, channel: str, status: str, data: dict, follow_up: str | None = None) -> None: raise NotImplementedError
    def set_opt_out(self, prospect_key: str) -> None: raise NotImplementedError
    def due_follow_ups(self, now: dt.datetime) -> list[dict]: raise NotImplementedError


class SqlitePrivateStore(PrivateStore):
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.executescript("""CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY AUTOINCREMENT, prospect_key TEXT NOT NULL,
            channel TEXT NOT NULL, status TEXT NOT NULL, data TEXT, follow_up TEXT, at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS opt_outs(prospect_key TEXT PRIMARY KEY, at TEXT NOT NULL);""")

    def seen(self, k): return self.db.execute("SELECT 1 FROM contacts WHERE prospect_key=?", (k,)).fetchone() is not None
    def opted_out(self, k): return self.db.execute("SELECT 1 FROM opt_outs WHERE prospect_key=?", (k,)).fetchone() is not None

    def record_contact(self, k, channel, status, data, follow_up=None):
        if self.opted_out(k):
            raise PermissionError("prospect has opted out; contact refused")
        self.db.execute("INSERT INTO contacts(prospect_key,channel,status,data,follow_up,at) VALUES(?,?,?,?,?,?)",
                        (k, channel, status, json.dumps(data), follow_up, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")))

    def set_opt_out(self, k):
        self.db.execute("INSERT OR REPLACE INTO opt_outs VALUES(?,?)", (k, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")))
        self.db.execute("UPDATE contacts SET follow_up=NULL WHERE prospect_key=?", (k,))

    def due_follow_ups(self, now):
        rows = self.db.execute("SELECT prospect_key,channel,follow_up FROM contacts WHERE follow_up IS NOT NULL AND follow_up<=? AND prospect_key NOT IN (SELECT prospect_key FROM opt_outs)",
                               (now.isoformat(timespec="seconds"),)).fetchall()
        return [{"prospect_key": a, "channel": b, "follow_up": c} for a, b, c in rows]


def inside_git_tree(path: Path) -> bool:
    return any((parent / ".git").exists() for parent in [path.resolve().parent, *path.resolve().parents])


def get_private_store(env=None) -> PrivateStore:
    spec = (os.environ if env is None else env).get("AMALA_PRIVATE_STORE", "")
    if not spec:
        raise MissingIntegration("AMALA_PRIVATE_STORE is not set: client/outreach records need a private store; refusing to use public storage")
    if spec.startswith("sqlite:"):
        path = Path(spec[len("sqlite:"):])
        if not path.is_absolute() or inside_git_tree(path):
            raise MissingIntegration("sqlite private store must be an absolute path outside any git working tree")
        return SqlitePrivateStore(path)
    if spec.startswith(("postgres://", "postgresql://")):
        raise MissingIntegration("postgres private store backend is not implemented yet")
    raise MissingIntegration("unrecognised AMALA_PRIVATE_STORE scheme")
