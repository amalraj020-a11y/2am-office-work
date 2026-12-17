"""Persistent job state (SQLite). Atomic claim gives duplicate-run protection and idempotency."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any, Optional

from .timeutil import iso, now_utc

TERMINAL_OK = ("COMPLETED", "PARTIALLY_COMPLETED", "SKIPPED", "AWAITING_RESPONSE")
RETRYABLE = ("FAILED", "BLOCKED")

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
 job_key TEXT PRIMARY KEY, job_id TEXT NOT NULL, department TEXT NOT NULL, scheduled_at TEXT NOT NULL,
 status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, started_at TEXT, finished_at TEXT,
 lock_expires_at TEXT, next_retry_at TEXT, github_account TEXT, provider TEXT, model TEXT,
 fallbacks TEXT, result TEXT, error TEXT, run_id TEXT, commit_url TEXT,
 report_status TEXT, report_attempts INTEGER NOT NULL DEFAULT 0, report_detail TEXT);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, ts TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL, data TEXT);
CREATE TABLE IF NOT EXISTS provider_status(
 provider TEXT PRIMARY KEY, blocked_until TEXT, reason TEXT, kind TEXT, updated_at TEXT);
"""


class State:
    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "amala.db"
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=DELETE")  # single file: safe to commit to a git branch
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # ---- claiming / finishing -------------------------------------------------
    def claim(self, *, job_key: str, department: str, scheduled_at: str, github_account: str,
              run_id: str, now: dt.datetime, lock_minutes: int, max_attempts: int,
              force: bool = False) -> Optional[dict]:
        """Atomically claim a job. Returns the row, or None if it must not run now."""
        now_s = iso(now)
        lock = iso(now + dt.timedelta(minutes=lock_minutes))
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT * FROM jobs WHERE job_key=?", (job_key,)).fetchone()
            if row is None:
                job_id = uuid.uuid4().hex[:12]
                self.db.execute(
                    "INSERT INTO jobs(job_key,job_id,department,scheduled_at,status,attempts,started_at,lock_expires_at,github_account,run_id)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (job_key, job_id, department, scheduled_at, "RUNNING", 1, now_s, lock, github_account, run_id))
            else:
                status = row["status"]
                if status == "RUNNING" and (row["lock_expires_at"] or "") > now_s and not force:
                    self.db.execute("ROLLBACK"); return None
                if status in TERMINAL_OK:  # even a manual force never re-runs finished work (no duplicate commits/messages)
                    self.db.execute("ROLLBACK"); return None
                if status in RETRYABLE and not force:
                    if row["attempts"] >= max_attempts or (row["next_retry_at"] or "") > now_s:
                        self.db.execute("ROLLBACK"); return None
                if status == "RUNNING" and row["attempts"] >= max_attempts and not force:
                    self.db.execute("UPDATE jobs SET status='FAILED', error='stale lock after max attempts', finished_at=? WHERE job_key=?", (now_s, job_key))
                    self.db.execute("COMMIT"); return None
                self.db.execute(
                    "UPDATE jobs SET status='RUNNING', attempts=attempts+1, started_at=?, finished_at=NULL, lock_expires_at=?,"
                    " run_id=?, error=NULL WHERE job_key=?", (now_s, lock, run_id, job_key))
            self.db.execute("COMMIT")
        except Exception:
            try: self.db.execute("ROLLBACK")
            except sqlite3.Error: pass
            raise
        return self.get(job_key)

    def finish(self, job_key: str, *, status: str, result: Any, error: str | None, now: dt.datetime,
               provider: str | None, model: str | None, fallbacks: list, retry_minutes: int | None) -> None:
        retry = iso(now + dt.timedelta(minutes=retry_minutes)) if (status in RETRYABLE and retry_minutes) else None
        self.db.execute(
            "UPDATE jobs SET status=?, finished_at=?, lock_expires_at=NULL, next_retry_at=?, provider=?, model=?,"
            " fallbacks=?, result=?, error=? WHERE job_key=?",
            (status, iso(now), retry, provider, model, json.dumps(fallbacks), json.dumps(result, default=str), error, job_key))

    def set_commit_url(self, job_key: str, url: str) -> None:
        self.db.execute("UPDATE jobs SET commit_url=? WHERE job_key=?", (url, job_key))

    def set_report(self, job_key: str, status: str, detail: str) -> None:
        self.db.execute("UPDATE jobs SET report_status=?, report_detail=?, report_attempts=report_attempts+1 WHERE job_key=?",
                        (status, detail, job_key))

    # ---- queries ---------------------------------------------------------------
    def get(self, job_key: str) -> Optional[dict]:
        row = self.db.execute("SELECT * FROM jobs WHERE job_key=?", (job_key,)).fetchone()
        return dict(row) if row else None

    def jobs_since(self, since_iso: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM jobs WHERE scheduled_at>=? ORDER BY scheduled_at", (since_iso,)).fetchall()
        return [dict(r) for r in rows]

    def all_jobs(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM jobs ORDER BY scheduled_at")]

    # ---- events ------------------------------------------------------------------
    def add_event(self, job_id: str | None, level: str, message: str, data: Any = None) -> None:
        self.db.execute("INSERT INTO events(job_id,ts,level,message,data) VALUES(?,?,?,?,?)",
                        (job_id, iso(now_utc()), level, message, json.dumps(data, default=str) if data is not None else None))

    def events_for(self, job_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM events WHERE job_id=? ORDER BY id", (job_id,))]

    # ---- provider circuit breaker -------------------------------------------------
    def block_provider(self, provider: str, until: dt.datetime, kind: str, reason: str) -> None:
        self.db.execute(
            "INSERT INTO provider_status(provider,blocked_until,reason,kind,updated_at) VALUES(?,?,?,?,?)"
            " ON CONFLICT(provider) DO UPDATE SET blocked_until=excluded.blocked_until, reason=excluded.reason,"
            " kind=excluded.kind, updated_at=excluded.updated_at",
            (provider, iso(until), reason[:300], kind, iso(now_utc())))

    def provider_blocked(self, provider: str, now: dt.datetime) -> Optional[dict]:
        row = self.db.execute("SELECT * FROM provider_status WHERE provider=?", (provider,)).fetchone()
        if row and (row["blocked_until"] or "") > iso(now):
            return dict(row)
        return None

    def clear_provider_blocks(self) -> None:
        self.db.execute("DELETE FROM provider_status")

    def provider_rows(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM provider_status ORDER BY provider")]
