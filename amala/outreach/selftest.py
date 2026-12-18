"""Pre-launch end-to-end self test. Sends ONLY to OUTREACH_TEST_EMAIL (hard guard), never touches the real prospect store, never sends to a business.

Report lines are PASS / FAIL / SKIPPED with reason codes only: the Actions log of a public repo must not contain addresses.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import tempfile
import time
import urllib.request
from email import message_from_bytes, policy
from pathlib import Path

from . import compliance, compose, discovery, inbox, mailer, prototype, screenshot
from .sender import deliver
from .store import OutreachStore

TEST_BANNER = "[TEST - not sent to a business] "
HREF = re.compile(r'href="([^"]+)"')


class TestRecipientGuard:
    """Wraps a provider: anything addressed to someone other than the authorised test address is refused before it reaches the network."""
    def __init__(self, inner, allowed: str):
        self.inner, self.allowed, self.name = inner, allowed.lower(), getattr(inner, "name", "guard")
        self.refused = 0

    def send(self, out):
        if out.to.lower() != self.allowed:
            self.refused += 1
            return mailer.SendResult("CONFIG", self.name, None, "guard: recipient is not the authorised test address")
        return self.inner.send(out)

    def delivery_status(self, pid):
        fn = getattr(self.inner, "delivery_status", None)
        return fn(pid) if fn else None


class Report:
    def __init__(self):
        self.rows: list[tuple[str, str, str]] = []

    def add(self, name, ok, detail=""):
        self.rows.append((name, "PASS" if ok is True else ("SKIPPED" if ok == "skip" else "FAIL"), detail))

    @property
    def failed(self):
        return [r for r in self.rows if r[1] == "FAIL"]

    def text(self):
        return "\n".join(f"{s:7} {n}{(' - ' + d) if d else ''}" for n, s, d in self.rows)


def _fetch_raw(env, imap_fetch):
    return (imap_fetch or inbox.fetch_imap)(env, 1)


def run_selftest(cfg: dict, env, dept_id: str, chain=None, provider=None, imap_fetch=None, wait_minutes: float = 0, http=None, now=None, sleep=time.sleep) -> Report:
    r = Report()
    now = now or dt.datetime.now(dt.timezone.utc)
    http = http or discovery.http_get
    kind = "company" if dept_id.startswith("bizdev") else "local"
    test_to = (env.get("OUTREACH_TEST_EMAIL") or "").strip().lower()
    r.add("test address configured (OUTREACH_TEST_EMAIL)", bool(compliance.EMAIL_RE.match(test_to)), "" if test_to else "missing - nothing can be sent")
    provider = provider or mailer.provider_from_env(env)
    sender_email = mailer.sender_from_env(env)
    r.add("email provider configured", provider is not None, "" if provider else "no OUTREACH_SMTP_* / RESEND_API_KEY")
    r.add("sender address configured (OUTREACH_FROM_EMAIL)", bool(sender_email))
    gaps = compliance.sender_identity_problems(cfg, env)
    r.add("sender identity complete for LIVE use", not gaps, "; ".join(g[:50] for g in gaps))
    if not (test_to and provider and sender_email):
        r.add("end-to-end send", "skip", "blocked safely: missing credentials, nothing was sent")
        return r
    guard = TestRecipientGuard(provider, test_to)
    cfg = json.loads(json.dumps(cfg))
    if gaps:
        cfg["sender"]["postal_address"] = cfg["sender"].get("postal_address") or "[TEST MODE: postal address not configured]"
    store = OutreachStore.open("sqlite::memory:")
    prospect = {"kind": kind, "name": "MultiMax Test Cafe" if kind == "local" else "MultiMax Test Software Ltd", "country": "IN", "location": "Nagercoil",
                "website": None if kind == "local" else "https://example.org", "category": "amenity=cafe" if kind == "local" else "software",
                "source": "selftest", "source_ref": "selftest/1", "email": test_to, "email_evidence": "self test address supplied by the owner", "email_verified": True,
                "opportunity": "no website", "analysis": {"opportunities": [{"id": "no_website", "text": "no website is listed for the business in public records", "evidence": "selftest"}]},
                "facts": {"name": "MultiMax Test Cafe", "address": "1 Test Street, Nagercoil", "phone": "+91 99999 00000", "hours": "Mo-Su 09:00-18:00"}, "status": "VERIFIED"}
    pid = store.add_prospect(prospect, now)
    r.add("prospect record created in ephemeral store", bool(pid))
    p = store.prospect(pid); p["facts"] = json.loads(p["facts"] or "{}")
    ops = json.loads(p["analysis"] or "{}").get("opportunities", [])
    # demo build + tests ------------------------------------------------------------------------------------------------------------------------------
    out_root = Path(tempfile.mkdtemp(prefix="amala-selftest-"))
    demo = prototype.build_demo(p, ops, chain, cfg, out_root)
    ok = bool(demo) and not demo.get("failed")
    r.add("demo built and passed automated checks", ok, "" if ok else f"failed: {(demo or {}).get('failed')}")
    if not ok:
        return r
    page = (out_root / demo["token"] / "index.html")
    shot = screenshot.capture(page, out_root / demo["token"] / "preview.png")
    attachments = [("demo-preview.html", "text/html", page.read_bytes())]
    if shot:
        attachments.append(("preview.png", "image/png", shot.read_bytes()))
    # compose ------------------------------------------------------------------------------------------------------------------------------------------------
    em = compose.initial_email(p, ops, demo["url"], cfg, chain)
    subject = TEST_BANNER + em["subject"]
    msgid = mailer.new_message_id(sender_email)
    mid = store.queue_message(p["id"], "initial", 0, subject, em["text"], em["html"], msgid, None, em["generation"], now)
    r.add("email queued with idempotency key", bool(mid))
    reply_to = env.get("OUTREACH_REPLY_TO") or sender_email
    out = mailer.Outgoing(to=test_to, subject=subject, text=em["text"], html=em["html"], message_id=msgid, sender_email=sender_email,
                          sender_name=f"{cfg['sender']['name']} ({cfg['sender']['company']})", reply_to=reply_to, unsubscribe_mailto=reply_to,
                          attachments=attachments, idempotency_key=store.message(mid)["idempotency_key"])
    # formatting checks on the MIME we are about to send ----------------------------------------------------------------------------------------
    mime = message_from_bytes(mailer.build_mime(out).as_bytes(), policy=policy.default)
    kinds = {part.get_content_type() for part in mime.walk()}
    r.add("MIME has plain-text and HTML parts", {"text/plain", "text/html"} <= kinds)
    r.add("attachments present", len(list(mime.iter_attachments())) == len(attachments), f"{len(attachments)} attached")
    r.add("Reply-To header set", bool(mime["Reply-To"]))
    r.add("List-Unsubscribe header set", "unsubscribe" in (mime["List-Unsubscribe"] or "").lower())
    body = em["html"]
    r.add("HTML has doctype-free safe structure (no scripts, no remote images)", "<script" not in body.lower() and "<img" not in body.lower().replace('src="cid:', ""))
    r.add("signature and postal address and opt-out line in text", all(x in em["text"] for x in ("MultiMax", cfg["sender"]["postal_address"][:12])) and "unsubscribe" in em["text"].lower())
    links = HREF.findall(body)
    allowed = ("mailto:", demo["url"], cfg["sender"]["website"])
    r.add("every link is the demo, mailto or MultiMax website", all(l.startswith(allowed) for l in links), f"{len(links)} links")
    # real send ----------------------------------------------------------------------------------------------------------------------------------------------
    res = deliver(store, guard, mid, out, now, cfg["rules"]["followup_days"])
    r.add("provider accepted the test email", bool(res) and res.outcome == "ACCEPTED", (res.outcome if res else "no result") + (": " + re.sub(r"[\w.+-]+@[\w.-]+", "[addr]", res.detail)[:80] if res and res.outcome != "ACCEPTED" else ""))
    row = store.message(mid)
    r.add("provider message id recorded", bool(row["provider_message_id"]))
    r.add("second send of same message is refused (duplicate prevention)", deliver(store, guard, mid, out, now) is None)
    r.add("re-queueing same email is refused (idempotency)", store.queue_message(p["id"], "initial", 0, subject, em["text"], em["html"], mailer.new_message_id(sender_email), None, "x", now) is None)
    other = mailer.Outgoing(**{**out.__dict__, "to": "someone.else@example.org"})
    r.add("recipient guard refuses any non-test address", guard.send(other).outcome == "CONFIG" and guard.refused == 1)
    if res and res.outcome != "ACCEPTED":
        return r
    st = guard.delivery_status(row["provider_message_id"]) if provider.name == "resend" else None
    r.add("delivery evidence", True if st == "DELIVERED" else "skip", st or "SMTP gives acceptance only; delivery is never claimed without evidence")
    # opt-out enforcement on an isolated copy (does not disturb the message above) ---------------------------------------------------------------
    s2 = OutreachStore.open("sqlite::memory:")
    p2 = dict(prospect); p2["source_ref"] = "selftest/2"
    pid2 = s2.add_prospect(p2, now)
    s2.opt_out(test_to, "selftest", now)
    ok1, why = compliance.check_send(s2, s2.prospect(pid2), cfg, now, 0)
    r.add("opted-out address is blocked by compliance gate", (not ok1) and why in ("opted out", "prospect state OPTED_OUT stops outreach"), why)
    # reply detection ----------------------------------------------------------------------------------------------------------------------------------------
    if not (env.get("OUTREACH_IMAP_HOST") or imap_fetch):
        r.add("reply detection", "skip", "IMAP not configured")
        return r
    deadline = time.time() + wait_minutes * 60
    counts = {"replies": 0, "opt_outs": 0}
    while True:
        try:
            counts = inbox.process_raw(store, _fetch_raw(env, imap_fetch), now)
        except Exception as exc:  # noqa: BLE001
            r.add("IMAP read-only sync", False, f"{type(exc).__name__}: {re.sub(r'[\\w.+-]+@[\\w.-]+', '[addr]', str(exc))[:80]}")
            return r
        if counts["replies"] or counts["opt_outs"] or time.time() >= deadline:
            break
        sleep(30)
    if counts["replies"] or counts["opt_outs"]:
        r.add("reply detected and linked to the sent message", True, f"replies={counts['replies']} opt_outs={counts['opt_outs']}")
        after = store.prospect(pid)
        r.add("reply/opt-out stops further outreach", compliance.check_send(store, after, cfg, now + dt.timedelta(days=30), 1)[0] is False, after["status"])
    else:
        r.add("reply detected and linked to the sent message", "skip", f"no reply arrived within {wait_minutes} min - reply to the test email (or answer 'unsubscribe') and run again")
    return r


def pages_check(cfg: dict, http=None) -> tuple[bool, str]:
    http = http or discovery.http_get
    url = cfg["demo"]["base_url"] + "_canary/"
    try:
        body, _ = http(url, 20, 20000)
    except Exception as exc:  # noqa: BLE001
        return False, f"{url} not reachable ({getattr(exc, 'code', type(exc).__name__)}): enable GitHub Pages (Settings > Pages > main /docs)"
    return (b"amala-pages-canary-ok" in body), url + (" live" if b"amala-pages-canary-ok" in body else " answered but is not the canary")


def preflight(cfg: dict, env, http=None) -> Report:
    r = Report()
    r.add("AMALA_PRIVATE_STORE set", bool(env.get("AMALA_PRIVATE_STORE")), "private PostgreSQL URL")
    if env.get("AMALA_PRIVATE_STORE"):
        try:
            OutreachStore.open(env["AMALA_PRIVATE_STORE"]).counts()
            r.add("private store reachable", True)
        except Exception as exc:  # noqa: BLE001
            r.add("private store reachable", False, type(exc).__name__)
    r.add("email provider (SMTP or Resend)", mailer.provider_from_env(env) is not None)
    r.add("IMAP for replies/bounces/opt-outs", bool(env.get("OUTREACH_IMAP_HOST") and (env.get("OUTREACH_IMAP_USER") or env.get("OUTREACH_SMTP_USER"))))
    for g in compliance.sender_identity_problems(cfg, env):
        r.add("sender identity", False, g[:70])
    r.add("OUTREACH_TEST_EMAIL set (for self test)", bool(env.get("OUTREACH_TEST_EMAIL")))
    r.add("AMALA_OUTREACH_MODE=live", env.get("AMALA_OUTREACH_MODE") == "live", "set only after the self test passes")
    ok, detail = pages_check(cfg, http)
    r.add("GitHub Pages serves demo URLs", ok, detail)
    return r
