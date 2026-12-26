"""Reply / bounce / unsubscribe detection from the outreach mailbox (IMAP) and provider delivery-status polling.

Honest status model: an SMTP server accepting a message is ACCEPTED. DELIVERED is only recorded with real evidence (a Resend `delivered`
event). A hard bounce (DSN 5.x.x) marks the contact invalid. Auto-replies (out-of-office) never count as replies.
"""
from __future__ import annotations

import datetime as dt
import email
import email.policy
import imaplib
import re
from html import unescape
from email.utils import parseaddr

from .store import OutreachStore, email_domain

OPT_OUT_RE = re.compile(r"(?i)\b(unsubscribe|opt[\s-]?out|remove me|stop (?:emailing|contacting|sending)|do not (?:contact|email)|don'?t (?:contact|email)|take me off|no more emails?|^\s*stop\s*$)")
AUTO_RE = re.compile(r"(?i)^(automatic reply|auto(?:matic)?[\s-]?reply|out of office|autoreply)")


def fetch_imap(env, since_days: int = 14, limit: int = 300, imap_factory=None) -> list[bytes]:
    host, user, pw = env.get("OUTREACH_IMAP_HOST"), env.get("OUTREACH_IMAP_USER") or env.get("OUTREACH_SMTP_USER"), env.get("OUTREACH_IMAP_PASS") or env.get("OUTREACH_SMTP_PASS")
    if not (host and user and pw):
        raise RuntimeError("IMAP not configured")
    conn = imap_factory(host) if imap_factory else imaplib.IMAP4_SSL(host, timeout=30)
    try:
        conn.login(user, pw)
        conn.select("INBOX", readonly=True)   # read-only: never alters the mailbox
        since = (dt.date.today() - dt.timedelta(days=since_days)).strftime("%d-%b-%Y")
        _, data = conn.search(None, "SINCE", since)
        out = []
        for num in data[0].split()[-limit:]:
            _, parts = conn.fetch(num, "(BODY.PEEK[])")
            out.append(parts[0][1])
        return out
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


BLOCKQUOTE_RE = re.compile(r"(?is)<blockquote.*?</blockquote>")
SCRIPT_RE = re.compile(r"(?is)<(script|style)\b.*?</\1>")
BREAK_RE = re.compile(r"(?i)<(br\s*/?|/p|/div|/li|/tr)\s*>")
TAG_RE = re.compile(r"(?s)<[^>]+>")


def _html_to_text(html: str) -> str:
    """Plain text of an HTML-only reply. Quoted blocks go first, the way '>' lines do for text/plain."""
    html = SCRIPT_RE.sub(" ", BLOCKQUOTE_RE.sub(" ", html))
    return unescape(TAG_RE.sub(" ", BREAK_RE.sub("\n", html)))


def _body_text(msg) -> str:
    """Reply text for opt-out and auto-reply matching. Falls back to the HTML part: some clients (and Gmail's own API)
    send a reply with no text/plain part at all, and reading only text/plain there silently misses 'unsubscribe'."""
    part = msg.get_body(preferencelist=("plain",))
    if part is not None:
        text = part.get_content()
    else:
        html_part = msg.get_body(preferencelist=("html",))
        text = _html_to_text(html_part.get_content()) if html_part is not None else ""
    lines = [l for l in text.splitlines() if not l.lstrip().startswith(">")]
    return "\n".join(lines)[:1500]


def _dsn(msg):
    """Returns (failed_recipient, status_code) for a delivery-status notification, else None."""
    if msg.get_content_type() == "multipart/report" or "mailer-daemon" in (msg.get("From") or "").lower():
        for part in msg.walk():
            if part.get_content_type() == "message/delivery-status":
                text = "".join(str(p) for p in part.get_payload())
                rcpt = re.search(r"(?im)^Final-Recipient:\s*rfc822;\s*(\S+)", text) or re.search(r"(?im)^Original-Recipient:\s*rfc822;\s*(\S+)", text)
                status = re.search(r"(?im)^Status:\s*(\d\.\d+\.\d+)", text)
                action = re.search(r"(?im)^Action:\s*(\w+)", text)
                if rcpt:
                    code = status.group(1) if status else ""
                    # Gmail gives up on a dead server after days of retries with "Action: failed" but a 4.x.x code.
                    # That is final, so treat it as a hard bounce or the contact would still get follow-ups.
                    if action and action.group(1).lower() == "failed" and code.startswith("4"):
                        code = "5" + code[1:]
                    return rcpt.group(1).lower(), code
        body = _body_text(msg)
        m = re.search(r"(?i)(?:to|recipient)[:\s<]+([\w.+\-]+@[\w\-.]+\.\w+)", body)
        if m and re.search(r"(?i)\b5\d\d\b|does not exist|user unknown|no such user", body):
            return m.group(1).lower(), "5.1.1"
    return None


def process_raw(store: OutreachStore, raws: list[bytes], now: dt.datetime) -> dict:
    counts = {"replies": 0, "auto_replies": 0, "opt_outs": 0, "hard_bounces": 0, "soft_bounces": 0, "ignored": 0}
    seen = set(store.get_meta("inbox_seen", []))
    for raw in raws:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        mid = (msg.get("Message-ID") or "").strip()
        if mid in seen:
            continue
        seen.add(mid)
        dsn = _dsn(msg)
        if dsn:
            rcpt, status = dsn
            p = store.db.one("SELECT * FROM prospects WHERE email=?", (rcpt,))
            if p:
                if status.startswith("5"):
                    store.set_status(p["id"], "BOUNCED", None, None, now, email_verified=0)
                    store.db.execute("UPDATE messages SET status='BOUNCED', delivery_status='BOUNCED' WHERE prospect_id=? AND status='ACCEPTED'", (p["id"],))
                    store.event(p["id"], None, "hard_bounce", status, now); counts["hard_bounces"] += 1
                else:
                    store.event(p["id"], None, "soft_bounce", status, now); counts["soft_bounces"] += 1
            else:
                counts["ignored"] += 1
            continue
        sender = parseaddr(msg.get("From", ""))[1].lower()
        refs = " ".join(filter(None, [msg.get("In-Reply-To", ""), msg.get("References", "")]))
        ours = next((store.message_by_header(h) for h in re.findall(r"<[^>]+>", refs) if store.message_by_header(h)), None)
        prospect = store.prospect(ours["prospect_id"]) if ours else store.db.one("SELECT * FROM prospects WHERE email=?", (sender,))
        if not prospect:
            counts["ignored"] += 1
            continue
        body = _body_text(msg)
        subject = msg.get("Subject", "")
        if msg.get("Auto-Submitted", "no").lower() != "no" or AUTO_RE.match(subject) or (msg.get("Precedence", "").lower() in ("bulk", "auto_reply", "junk")):
            store.event(prospect["id"], ours and ours["id"], "auto_reply", subject[:80], now); counts["auto_replies"] += 1
            continue
        if OPT_OUT_RE.search(subject) or OPT_OUT_RE.search(body):
            store.opt_out(prospect["email"], "opt-out request by reply", now)
            if sender and sender != prospect["email"]:
                store.opt_out(sender, "opt-out request by reply", now)
            store.event(prospect["id"], ours and ours["id"], "opt_out", "", now); counts["opt_outs"] += 1
            continue
        store.set_status(prospect["id"], "REPLIED", "human review of reply", None, now)
        store.event(prospect["id"], ours and ours["id"], "reply", subject[:80], now); counts["replies"] += 1
    store.set_meta("inbox_seen", sorted(seen)[-800:])
    return counts


def sync_delivery_status(store: OutreachStore, provider, now: dt.datetime, limit: int = 100) -> dict:
    counts = {"checked": 0, "delivered": 0, "bounced": 0, "complained": 0}
    for m in store.db.query("SELECT * FROM messages WHERE status='ACCEPTED' AND provider_message_id IS NOT NULL AND (delivery_status IS NULL OR delivery_status IN ('SENT','DELAYED')) "
                            "AND provider=? LIMIT ?", (getattr(provider, "name", ""), limit)):
        st = provider.delivery_status(m["provider_message_id"])
        if not st:
            continue
        counts["checked"] += 1
        store.db.execute("UPDATE messages SET delivery_status=?, delivered_at=CASE WHEN ?='DELIVERED' THEN ? ELSE delivered_at END WHERE id=?",
                         (st, st, now.isoformat(timespec="seconds"), m["id"]))
        if st == "DELIVERED":
            counts["delivered"] += 1
        elif st in ("BOUNCED", "COMPLAINED"):
            p = store.prospect(m["prospect_id"])
            store.set_status(p["id"], "BOUNCED" if st == "BOUNCED" else "OPTED_OUT", None, None, now)
            if st == "COMPLAINED":
                store.opt_out(p["email"], "spam complaint", now, whole_domain=False)
            store.event(p["id"], m["id"], st.lower(), "provider event", now)
            counts["bounced" if st == "BOUNCED" else "complained"] += 1
    return counts
