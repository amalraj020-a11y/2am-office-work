"""Outreach record store: prospects, prototypes, messages, events, opt-outs. Business rules (dedupe, opt-out, claim-before-send) live here
so that every department and the tests exercise the same guarantees."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid

from .db import Db, connect

TERMINAL_PROSPECT = ("OPTED_OUT", "BOUNCED", "REJECTED", "REPLIED", "COMPLETED")


def now_iso(now: dt.datetime | None = None) -> str:
    return (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].strip().lower()


class OutreachStore:
    def __init__(self, db: Db):
        self.db = db
        db.init_schema()

    @classmethod
    def open(cls, spec: str) -> "OutreachStore":
        return cls(connect(spec))

    # ---- opt-outs (checked before EVERY send, including follow-ups) -------------------------------------------------------
    def opt_out(self, email: str, reason: str, now=None, whole_domain: bool = False):
        email = email.strip().lower()
        self.db.execute("INSERT INTO optouts(email,domain,reason,at) VALUES(?,?,?,?) ON CONFLICT(email) DO NOTHING",
                        (email, email_domain(email) if not whole_domain else "*" + email_domain(email), reason[:200], now_iso(now)))
        self.db.execute("UPDATE prospects SET status='OPTED_OUT', next_action=NULL, next_action_at=NULL, updated_at=? WHERE email=?", (now_iso(now), email))
        self.db.execute("UPDATE messages SET status='CANCELLED' WHERE status IN ('QUEUED') AND prospect_id IN (SELECT id FROM prospects WHERE email=?)", (email,))

    def is_opted_out(self, email: str) -> bool:
        email = email.strip().lower()
        return self.db.one("SELECT 1 AS x FROM optouts WHERE email=? OR domain=?", (email, "*" + email_domain(email))) is not None

    # ---- prospects ---------------------------------------------------------------------------------------------------------
    def add_prospect(self, p: dict, now=None) -> str | None:
        """Returns the new id, or None when it is a duplicate (same source ref, same email, or same email domain already known)."""
        email = (p.get("email") or "").lower() or None
        if email and (self.db.one("SELECT 1 AS x FROM prospects WHERE email=?", (email,)) or self.is_opted_out(email)):
            return None
        if email and self.db.one("SELECT 1 AS x FROM prospects WHERE email_domain=? AND status NOT IN ('REJECTED')", (email_domain(email),)):
            return None   # one prospect per domain: never contact two people at the same company from different discoveries
        pid = "p" + uuid.uuid4().hex[:12]
        try:
            self.db.execute("""INSERT INTO prospects(id,kind,name,country,location,website,category,source,source_ref,contact_name,email,email_domain,email_evidence,
                email_verified,opportunity,analysis,facts,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (pid, p["kind"], p["name"], p.get("country"), p.get("location"), p.get("website"), p.get("category"), p["source"], p["source_ref"],
                             p.get("contact_name"), email, email_domain(email) if email else None, p.get("email_evidence"), int(bool(p.get("email_verified"))),
                             p.get("opportunity"), json.dumps(p.get("analysis") or {}), json.dumps(p.get("facts") or {}), p.get("status", "DISCOVERED"),
                             now_iso(now), now_iso(now)))
        except Exception as exc:  # unique(source, source_ref) race/duplicate
            if "unique" in str(exc).lower() or "duplicate" in str(exc).lower() or "UNIQUE" in str(exc):
                return None
            raise
        self.event(pid, None, "discovered", p["source"], now)
        return pid

    def known_source_ref(self, source: str, ref: str) -> bool:
        return self.db.one("SELECT 1 AS x FROM prospects WHERE source=? AND source_ref=?", (source, ref)) is not None

    def set_status(self, pid: str, status: str, next_action: str | None = None, next_action_at: str | None = None, now=None, **cols):
        sets, vals = ["status=?", "next_action=?", "next_action_at=?", "updated_at=?"], [status, next_action, next_action_at, now_iso(now)]
        for k, v in cols.items():
            sets.append(f"{k}=?"); vals.append(v)
        self.db.execute(f"UPDATE prospects SET {', '.join(sets)} WHERE id=?", (*vals, pid))

    def prospect(self, pid: str):
        return self.db.one("SELECT * FROM prospects WHERE id=?", (pid,))

    def by_status(self, status: str, kind: str | None = None, limit: int = 50):
        if kind:
            return self.db.query("SELECT * FROM prospects WHERE status=? AND kind=? ORDER BY created_at LIMIT ?", (status, kind, limit))
        return self.db.query("SELECT * FROM prospects WHERE status=? ORDER BY created_at LIMIT ?", (status, limit))

    # ---- prototypes --------------------------------------------------------------------------------------------------------
    def add_prototype(self, pid: str, url: str, path: str, tests: dict, screenshot: str | None = None, now=None) -> str:
        rid = "t" + uuid.uuid4().hex[:12]
        self.db.execute("INSERT INTO prototypes(id,prospect_id,url,path,tests,screenshot,created_at) VALUES(?,?,?,?,?,?,?)",
                        (rid, pid, url, path, json.dumps(tests), screenshot, now_iso(now)))
        return rid

    def prototype_for(self, pid: str):
        return self.db.one("SELECT * FROM prototypes WHERE prospect_id=? ORDER BY created_at DESC", (pid,))

    def mark_prototype_live(self, tid: str, now=None):
        self.db.execute("UPDATE prototypes SET live_checked_at=? WHERE id=?", (now_iso(now), tid))

    # ---- messages: claim-before-send (duplicate prevention) ----------------------------------------------------------------
    @staticmethod
    def idem_key(pid: str, kind: str, seq: int) -> str:
        return hashlib.sha256(f"{pid}|{kind}|{seq}".encode()).hexdigest()[:32]

    def queue_message(self, pid: str, kind: str, seq: int, subject: str, text: str, html: str, message_id: str, in_reply_to: str | None,
                      generation: str, now=None) -> str | None:
        """Creates the message row. Returns None when (prospect, kind, seq) was already queued/sent: the unique idempotency key is the
        duplicate guard, so even two concurrent runs cannot produce two rows."""
        mid = "m" + uuid.uuid4().hex[:12]
        try:
            self.db.execute("""INSERT INTO messages(id,prospect_id,seq,kind,subject,body_text,body_html,message_id_header,in_reply_to,status,generation,
                idempotency_key,created_at) VALUES(?,?,?,?,?,?,?,?,?,'QUEUED',?,?,?)""",
                            (mid, pid, seq, kind, subject, text, html, message_id, in_reply_to, generation, self.idem_key(pid, kind, seq), now_iso(now)))
        except Exception as exc:
            if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
                return None
            raise
        return mid

    def claim_for_send(self, mid: str, now=None) -> bool:
        """Atomic QUEUED(/FAILED_TEMP due) -> SENDING. Only the caller that gets True may talk to the provider."""
        n = self.db.execute("UPDATE messages SET status='SENDING', attempts=attempts+1, next_attempt_at=NULL WHERE id=? AND "
                            "(status='QUEUED' OR (status='FAILED_TEMP' AND (next_attempt_at IS NULL OR next_attempt_at<=?)))", (mid, now_iso(now)))
        return n == 1

    def finish_send(self, mid: str, status: str, provider: str, provider_id: str | None, error: str | None, now=None, retry_at: str | None = None):
        self.db.execute("UPDATE messages SET status=?, provider=?, provider_message_id=?, error=?, sent_at=CASE WHEN ?='ACCEPTED' THEN ? ELSE sent_at END, "
                        "next_attempt_at=? WHERE id=?", (status, provider, provider_id, (error or "")[:300] or None, status, now_iso(now), retry_at, mid))

    def message(self, mid: str):
        return self.db.one("SELECT * FROM messages WHERE id=?", (mid,))

    def messages_for(self, pid: str):
        return self.db.query("SELECT * FROM messages WHERE prospect_id=? ORDER BY seq", (pid,))

    def message_by_header(self, header: str):
        return self.db.one("SELECT * FROM messages WHERE message_id_header=?", (header,))

    def stuck_sending(self, older_than: dt.datetime):
        return self.db.query("SELECT * FROM messages WHERE status='SENDING' AND created_at<?", (now_iso(older_than),))

    def sent_today(self, day_prefix: str) -> int:
        return self.db.one("SELECT COUNT(*) AS n FROM messages WHERE status='ACCEPTED' AND sent_at LIKE ?", (day_prefix + "%",))["n"]

    def domain_contacted_since(self, domain: str, since_iso: str) -> bool:
        return self.db.one("SELECT 1 AS x FROM messages m JOIN prospects p ON p.id=m.prospect_id WHERE p.email_domain=? AND m.status IN ('ACCEPTED','SENDING','UNKNOWN') "
                           "AND m.created_at>=?", (domain, since_iso)) is not None

    # ---- events & meta -----------------------------------------------------------------------------------------------------
    def event(self, pid, mid, typ: str, detail: str = "", now=None):
        self.db.execute("INSERT INTO events(id,prospect_id,message_id,type,detail,at) VALUES(?,?,?,?,?,?)",
                        ("e" + uuid.uuid4().hex[:12], pid, mid, typ, detail[:300], now_iso(now)))

    def events_for(self, pid: str):
        return self.db.query("SELECT * FROM events WHERE prospect_id=? ORDER BY at", (pid,))

    def get_meta(self, k: str, default=None):
        row = self.db.one("SELECT v FROM meta WHERE k=?", (k,))
        return json.loads(row["v"]) if row else default

    def set_meta(self, k: str, v):
        self.db.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    def counts(self) -> dict:
        return {r["status"]: r["n"] for r in self.db.query("SELECT status, COUNT(*) AS n FROM prospects GROUP BY status")}
