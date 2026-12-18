"""Tiny portable SQL layer: one schema, two backends (SQLite for local/tests, PostgreSQL via pg8000 for production).
SQL is written with `?` placeholders and translated for PostgreSQL. All timestamps are ISO-8601 UTC strings."""
from __future__ import annotations

import sqlite3
import threading
import urllib.parse
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS prospects(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, country TEXT, location TEXT, website TEXT, category TEXT,
  source TEXT NOT NULL, source_ref TEXT NOT NULL, contact_name TEXT, email TEXT, email_domain TEXT, email_evidence TEXT,
  email_verified INTEGER NOT NULL DEFAULT 0, opportunity TEXT, analysis TEXT, facts TEXT, status TEXT NOT NULL,
  next_action TEXT, next_action_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(source, source_ref));
CREATE TABLE IF NOT EXISTS prototypes(
  id TEXT PRIMARY KEY, prospect_id TEXT NOT NULL, url TEXT, path TEXT, tests TEXT, screenshot TEXT, live_checked_at TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages(
  id TEXT PRIMARY KEY, prospect_id TEXT NOT NULL, seq INTEGER NOT NULL, kind TEXT NOT NULL, subject TEXT, body_text TEXT, body_html TEXT,
  message_id_header TEXT, in_reply_to TEXT, provider TEXT, provider_message_id TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
  error TEXT, generation TEXT, idempotency_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, sent_at TEXT, delivery_status TEXT, delivered_at TEXT,
  next_attempt_at TEXT);
CREATE TABLE IF NOT EXISTS events(
  id TEXT PRIMARY KEY, prospect_id TEXT, message_id TEXT, type TEXT NOT NULL, detail TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS optouts(
  email TEXT PRIMARY KEY, domain TEXT NOT NULL, reason TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE INDEX IF NOT EXISTS ix_prospects_status ON prospects(status);
CREATE INDEX IF NOT EXISTS ix_messages_prospect ON messages(prospect_id);
CREATE INDEX IF NOT EXISTS ix_messages_hdr ON messages(message_id_header);
"""


class Db:
    def __init__(self, conn, dialect: str):
        self.conn, self.dialect, self.lock = conn, dialect, threading.RLock()

    def _q(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.dialect == "postgres" else sql

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self.lock:
            return self._execute(sql, params)

    def _execute(self, sql, params):
        cur = self.conn.cursor()
        try:
            cur.execute(self._q(sql), params)
            self.conn.commit()
            return cur.rowcount
        except Exception:
            self.conn.rollback()
            raise
        finally:
            cur.close()

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.lock:
            return self._query(sql, params)

    def _query(self, sql, params):
        cur = self.conn.cursor()
        try:
            cur.execute(self._q(sql), params)
            cols = [c[0] for c in cur.description or []]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            self.conn.commit()
            return rows
        except Exception:
            self.conn.rollback()
            raise
        finally:
            cur.close()

    def one(self, sql: str, params: tuple = ()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def init_schema(self):
        for stmt in [s.strip() for s in SCHEMA.split(";") if s.strip()]:
            self.execute(stmt)

    def close(self):
        self.conn.close()


def connect(spec: str) -> Db:
    if spec.startswith("sqlite:"):
        path = spec[len("sqlite:"):]
        conn = sqlite3.connect(path if path == ":memory:" else Path(path), check_same_thread=False)
        conn.execute("PRAGMA foreign_keys=ON")
        return Db(conn, "sqlite")
    if spec.startswith(("postgres://", "postgresql://")):
        try:
            import pg8000.dbapi as pg
        except ImportError as exc:  # workflow installs it; local dev: pip install pg8000
            raise RuntimeError("pg8000 is required for a postgres private store (pip install pg8000)") from exc
        u = urllib.parse.urlsplit(spec)
        q = dict(urllib.parse.parse_qsl(u.query))
        kwargs = dict(user=urllib.parse.unquote(u.username or ""), password=urllib.parse.unquote(u.password or ""), host=u.hostname,
                      port=u.port or 5432, database=(u.path or "/").lstrip("/") or "postgres", timeout=30)
        if q.get("sslmode", "require") != "disable":
            import ssl
            kwargs["ssl_context"] = ssl.create_default_context()
        conn = pg.connect(**kwargs)
        return Db(conn, "postgres")
    raise ValueError("unsupported private store URL")
