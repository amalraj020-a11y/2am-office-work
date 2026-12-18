"""Send orchestration: claim-before-send, truthful outcome recording, safe retries, follow-up scheduling."""
from __future__ import annotations

import datetime as dt

from .mailer import Outgoing, SendResult
from .store import OutreachStore, now_iso

MAX_ATTEMPTS = 3


def recover_stuck(store: OutreachStore, now: dt.datetime, minutes: int = 30) -> int:
    """A run that died while SENDING leaves an ambiguous message. It is flagged UNKNOWN for a human and is never re-sent automatically."""
    rows = store.stuck_sending(now - dt.timedelta(minutes=minutes))
    for r in rows:
        store.finish_send(r["id"], "UNKNOWN", r["provider"] or "?", None, "run ended while sending; may or may not have been delivered", now)
        store.event(r["prospect_id"], r["id"], "send_unknown", "stuck in SENDING", now)
    return len(rows)


def deliver(store: OutreachStore, provider, mid: str, out: Outgoing, now: dt.datetime, followup_days: list[int] | None = None) -> SendResult | None:
    """Returns None if another worker/run already owns this message (duplicate prevention)."""
    if not store.claim_for_send(mid, now):
        return None
    msg = store.message(mid)
    pid = msg["prospect_id"]
    res = provider.send(out)
    if res.outcome == "ACCEPTED":
        store.finish_send(mid, "ACCEPTED", res.provider, res.provider_id, None, now)
        store.event(pid, mid, "accepted", f"{res.provider} accepted ({res.detail})", now)
        seq, days = msg["seq"], followup_days or []
        if seq < len(days):
            due = now + dt.timedelta(days=days[seq])
            store.set_status(pid, "SENT", f"follow-up {seq + 1}", now_iso(due), now)
        else:
            store.set_status(pid, "SENT", "none (follow-ups exhausted)", None, now)
    elif res.outcome == "REJECTED":
        store.finish_send(mid, "REJECTED", res.provider, None, res.detail, now)
        store.set_status(pid, "REJECTED", None, None, now)
        store.event(pid, mid, "rejected", res.detail, now)
    elif res.outcome == "TEMP_FAIL":
        if msg["attempts"] >= MAX_ATTEMPTS:
            store.finish_send(mid, "FAILED", res.provider, None, res.detail, now)
            store.event(pid, mid, "failed", f"gave up after {msg['attempts']} attempts: {res.detail}", now)
        else:
            store.finish_send(mid, "FAILED_TEMP", res.provider, None, res.detail, now, now_iso(now + dt.timedelta(minutes=30 * msg["attempts"])))
            store.event(pid, mid, "retry_scheduled", res.detail, now)
    elif res.outcome == "CONFIG":
        store.finish_send(mid, "FAILED_CONFIG", res.provider, None, res.detail, now)
        store.event(pid, mid, "config_error", res.detail, now)
    else:   # UNKNOWN
        store.finish_send(mid, "UNKNOWN", res.provider, None, res.detail, now)
        store.event(pid, mid, "send_unknown", res.detail, now)
    return res
