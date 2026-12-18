"""Pre-send gate. Every rule is a hard stop, evaluated for initial emails AND follow-ups. Nothing here can be bypassed by a department."""
from __future__ import annotations

import datetime as dt
import re

from .store import OutreachStore, email_domain, now_iso

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
PLACEHOLDER = re.compile(r"(?i)^\s*$|your|example|placeholder|todo|xxx|<.*>")
STOP_STATES = ("OPTED_OUT", "BOUNCED", "REJECTED", "REPLIED", "COMPLETED")


def sender_identity_problems(cfg: dict, env) -> list[str]:
    s, out = cfg["sender"], []
    if PLACEHOLDER.search(s.get("postal_address", "")) or len(s.get("postal_address", "")) < 12:
        out.append("config/outreach.json sender.postal_address (a real physical address is a legal requirement in many countries, e.g. CAN-SPAM)")
    if not s.get("name") or PLACEHOLDER.search(s.get("name", "")):
        out.append("sender.name")
    if not env.get("OUTREACH_FROM_EMAIL"):
        out.append("secret OUTREACH_FROM_EMAIL")
    if not env.get("OUTREACH_REPLY_TO") and not env.get("OUTREACH_FROM_EMAIL"):
        out.append("a monitored reply mailbox")
    return out


def check_send(store: OutreachStore, p: dict, cfg: dict, now: dt.datetime, seq: int, live: bool = True) -> tuple[bool, str]:
    email = (p.get("email") or "").lower()
    if not EMAIL_RE.match(email):
        return False, "invalid email syntax"
    if not p.get("email_verified"):
        return False, "contact not verified"
    if store.is_opted_out(email):
        return False, "opted out"
    if p["status"] in STOP_STATES:
        return False, f"prospect state {p['status']} stops outreach"
    rules = cfg["rules"]
    if (p.get("country") or "").upper() not in [c.upper() for c in rules["allowed_countries"]]:
        return False, f"country {p.get('country')} not in allowed_countries"
    if email_domain(email) in [d.lower() for d in rules.get("blocked_domains", [])]:
        return False, "blocked domain"
    day = now.astimezone(dt.timezone.utc).date().isoformat()
    if store.sent_today(day) >= rules["max_emails_per_day"]:
        return False, "daily send cap reached"
    if seq == 0 and store.domain_contacted_since(email_domain(email), now_iso(now - dt.timedelta(days=rules["domain_cooldown_days"]))):
        return False, "domain contacted within cooldown"
    if seq > rules["max_followups"]:
        return False, "follow-up limit reached"
    if seq > 0:
        prior = store.messages_for(p["id"])
        if len(prior) != seq or any(m["status"] != "ACCEPTED" for m in prior):
            return False, "previous message not cleanly accepted"
        if (now - dt.datetime.fromisoformat(prior[-1]["sent_at"])) < dt.timedelta(days=rules["followup_days"][seq - 1] - 0.01):
            return False, "follow-up interval not elapsed"
    return True, "ok"
