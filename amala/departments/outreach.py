"""9 AM / 9 PM company outreach (bizdev_*) and 10 AM / 10 PM local-business outreach (localweb_*).  GitHub account: amalraj020-a11y.

Per run: sync replies/bounces/opt-outs -> send due follow-ups -> send proposals whose demo is verifiably LIVE -> discover and verify new prospects ->
build and test demos for them (published by the commit step; emailed in a later run once the URL answers 200).
All prospect data stays in the private store. Public outputs (state branch, logs, run summary) contain counts and reason codes only.
Sending requires AMALA_OUTREACH_MODE=live AND a configured provider AND a complete sender identity; otherwise emails are drafted/queued, never sent.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import tempfile
from pathlib import Path

from ..outreach import compliance, compose, discovery, inbox, mailer, prototype, screenshot
from ..outreach.sender import deliver, recover_stuck
from ..outreach.store import OutreachStore, now_iso
from ..private_store import inside_git_tree
from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult, MissingIntegration

HTTP_GET = discovery.http_get       # replaceable in tests
POST_OVERPASS = None                # replaceable in tests
PROVIDER = None                     # replaceable in tests (else built from env)
IMAP_FETCH = inbox.fetch_imap
EMAIL_IN_TEXT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def open_store(env, rehearsal: bool) -> OutreachStore:
    spec = env.get("AMALA_PRIVATE_STORE", "")
    if rehearsal and not spec:
        return OutreachStore.open("sqlite::memory:")
    if not spec:
        raise MissingIntegration("AMALA_PRIVATE_STORE is not set. Outreach records must live in a private database (e.g. a free Neon/Supabase PostgreSQL URL "
                                 "postgresql://user:pass@host/db) stored as a GitHub secret; refusing to use public storage.")
    if spec.startswith("sqlite:"):
        path = Path(spec[len("sqlite:"):])
        if not path.is_absolute() or inside_git_tree(path):
            raise MissingIntegration("sqlite private store must be an absolute path outside any git working tree")
    return OutreachStore.open(spec)


def shot_files(stored: str) -> list[tuple[str, str]]:
    """[(attachment filename, path relative to the demo dir)] for the screenshots that belong to one prototype."""
    token = stored.split("/")[0]
    return [("desktop.png", f"{token}/desktop.png"), ("mobile.png", f"{token}/mobile.png")]


def shot_urls(cfg: dict, proto: dict) -> list[str]:
    """Public URLs of the screenshots. Same Pages folder as the demo, so they stay inside the allowed-link rule."""
    if not proto or not proto.get("screenshot"):
        return []
    token = proto["screenshot"].split("/")[0]
    return [f"{cfg['demo']['base_url']}{token}/{k}.png" for k in ("desktop", "mobile")]


def source_url(cfg: dict, proto: dict) -> str | None:
    """Link to the generated page's source in the public repository, when a base is configured."""
    base = cfg["demo"].get("source_base_url")
    if not base or not proto or not proto.get("url"):
        return None
    return base.rstrip("/") + "/" + proto["url"].rstrip("/").rsplit("/", 1)[-1] + "/"


EVIDENCE_MAX_AGE_DAYS = 30


GATE_KEYS = (("reply_detected_at", "real test email not yet confirmed received (reply detection unproven)"),
             ("optout_detected_at", "unsubscribe reply detection not yet proven"),
             ("suppression_at", "suppression mechanism not yet verified"),
             ("db_persist_at", "private PostgreSQL persistence not yet verified"),
             ("provider_auth_at", "email provider authentication (login + SPF/DKIM/DMARC/MX) not yet verified"))


def golive_gaps(store, cfg, now, http=None) -> list[str]:
    """All mandatory go-live conditions. Evidence is written ONLY by `amala outreach-selftest` after a genuine passing run against real services; nothing else
    writes these keys. Evidence expires after EVIDENCE_MAX_AGE_DAYS. Live PostgreSQL and demo hosting are re-checked on every run."""
    gaps = []
    ev = store.get_meta("golive_evidence", {}) or {}
    for key, label in GATE_KEYS:
        at = ev.get(key)
        try:
            stale = not at or dt.datetime.fromisoformat(at) < now - dt.timedelta(days=EVIDENCE_MAX_AGE_DAYS)
        except ValueError:
            stale = True
        if stale:
            gaps.append(label)
    if getattr(store.db, "dialect", "") != "postgres":
        gaps.append("private store is not PostgreSQL")
    from ..outreach import selftest
    ok, _ = selftest.pages_check(cfg, http or discovery.http_get)
    if not ok:
        gaps.append("demo hosting not live (HTTP 200 required)")
    return gaps


def code_only(detail: str) -> str:
    """Public-safe failure reason: strips anything that could echo an address or provider text."""
    return EMAIL_IN_TEXT.sub("[addr]", detail)[:60]


class Department(BaseDepartment):
    def run(self, ctx: DeptContext) -> DeptResult:
        kind = "company" if ctx.dept.id.startswith("bizdev") else "local"
        cfg = json.loads((ctx.repo / "config" / "outreach.json").read_text())
        env = os.environ
        rehearsal = ctx.dry_run or env.get("AMALA_OUTREACH_REHEARSAL") == "1"
        store = open_store(env, rehearsal)
        now = ctx.now
        provider = PROVIDER or mailer.provider_from_env(env)
        sender_email = mailer.sender_from_env(env)
        identity_gaps = compliance.sender_identity_problems(cfg, env)
        wants_live = env.get("AMALA_OUTREACH_MODE") in ("live", "auto")   # "auto" = authorised to go live by itself, but only through the evidence gate
        gate_gaps = golive_gaps(store, cfg, now, HTTP_GET) if wants_live and not rehearsal else ["mode is not live"]
        live = wants_live and provider is not None and not identity_gaps and not gate_gaps and not rehearsal
        stats = {"synced": {}, "followups_sent": 0, "emails_attempted": 0, "accepted": 0, "failed": 0, "queued_drafts": 0, "blocked_by_compliance": {},
                 "discovered": 0, "verified": 0, "rejected": 0, "prototypes": 0, "replies": 0, "opt_outs": 0, "bounces": 0, "followups_scheduled": 0, "delivered": 0,
                 "failure_codes": {}, "demo_urls": []}
        commits_paths: list[str] = []

        # A. sync mailbox + delivery evidence ------------------------------------------------------------------------------------
        stats["stuck_flagged_unknown"] = recover_stuck(store, now)
        if provider and not rehearsal:
            try:
                if env.get("OUTREACH_IMAP_HOST") or env.get("OUTREACH_SMTP_HOST"):
                    c = inbox.process_raw(store, IMAP_FETCH(env), now)
                    stats["synced"].update(c); stats["replies"], stats["opt_outs"], stats["bounces"] = c["replies"], c["opt_outs"], c["hard_bounces"]
                stats["synced"]["delivery"] = inbox.sync_delivery_status(store, provider, now)
                stats["delivered"] = stats["synced"]["delivery"].get("delivered", 0)
            except Exception as exc:  # noqa: BLE001
                stats["synced"]["error"] = type(exc).__name__
                ctx.log.warn(f"mailbox sync failed: {type(exc).__name__}")

        # B/C. send: queued drafts + due follow-ups --------------------------------------------------------------------------------
        budget = cfg["rules"]["max_new_emails_per_run"]
        if live:
            self.send_queued(ctx, store, cfg, provider, sender_email, env, kind, now, stats, budget)
            self.send_followups(ctx, store, cfg, provider, sender_email, env, kind, now, stats, budget)

        # D. emails for demos that are verifiably live --------------------------------------------------------------------------
        self.compose_for_live_demos(ctx, store, cfg, kind, now, stats, rehearsal)
        if live:
            self.send_queued(ctx, store, cfg, provider, sender_email, env, kind, now, stats, budget)

        # E. discover + verify new prospects -----------------------------------------------------------------------------------------
        self.discover(ctx, store, cfg, kind, now, stats)

        # F. build + test demos ------------------------------------------------------------------------------------------------------
        self.build_prototypes(ctx, store, cfg, kind, now, stats, commits_paths, rehearsal)

        stats["followups_scheduled"] = store.db.one("SELECT COUNT(*) AS n FROM prospects WHERE status='SENT' AND next_action_at IS NOT NULL")["n"]
        stats["pipeline"] = store.counts()
        store.set_meta(f"digest:{ctx.job_key}", self.private_digest(store, now))
        status, summary = self.judge(kind, stats, live, provider, identity_gaps, rehearsal)
        details = {k: v for k, v in stats.items()}
        details.update({"mode": "rehearsal" if rehearsal else ("live" if live else "draft-only"), "sending_blocked_by": [g[:60] for g in identity_gaps] + ([] if provider else ["no email provider secrets"]) + [g[:60] for g in gate_gaps if g != "mode is not live"]})
        return DeptResult(status, summary, details, commits=[{"account": ctx.cfg.departments[ctx.dept.id].github_account, "paths": commits_paths,
                                                            "message": f"Outreach demos {to_ist(ctx.slot_time).date().isoformat()} ({kind}): {stats['prototypes']} new"}] if commits_paths and not rehearsal else [])

    # ------------------------------------------------------------------------------------------------------------------------------
    def judge(self, kind, s, live, provider, gaps, rehearsal):
        did = f"{s['discovered']} discovered, {s['verified']} verified, {s['prototypes']} demos built, {s['emails_attempted']} emails attempted, {s['accepted']} accepted by provider"
        if rehearsal:
            return "PARTIALLY_COMPLETED", f"REHEARSAL (nothing sent, nothing persisted): {did}."
        if not live:
            why = "no email provider secrets" if not provider else ("sender identity incomplete" if gaps else "AMALA_OUTREACH_MODE is not 'live'")
            return "PARTIALLY_COMPLETED", f"Draft-only ({why}): {did}, {s['queued_drafts']} drafts queued."
        if s["failed"] and not s["accepted"] and s["emails_attempted"]:
            return "FAILED", f"All {s['emails_attempted']} send attempts failed: {did}."
        if s["failed"]:
            return "PARTIALLY_COMPLETED", f"{did}; {s['failed']} send failures."
        return "COMPLETED", f"{did}."

    def private_digest(self, store, now) -> str:
        """Names/emails: PRIVATE. Stored in the private DB only and appended to the email report sent to Raj."""
        rows = store.db.query("SELECT p.name, p.location, p.email, p.status, p.next_action, p.website, m.subject, m.status AS mstatus, m.provider_message_id, m.delivery_status, "
                              "m.sent_at, m.error, t.url AS demo FROM prospects p LEFT JOIN messages m ON m.prospect_id=p.id LEFT JOIN prototypes t ON t.prospect_id=p.id "
                              "WHERE p.updated_at>=? ORDER BY p.updated_at DESC LIMIT 40", (now_iso(now - dt.timedelta(hours=26)),))
        lines = []
        for r in rows:
            lines.append(f"- {r['name']} ({r['location']}) <{r['email']}> status={r['status']} email={r['mstatus'] or 'none'}"
                         f"{' id=' + r['provider_message_id'] if r['provider_message_id'] else ''}{' delivery=' + r['delivery_status'] if r['delivery_status'] else ''} "
                         f"demo={r['demo'] or '-'} next={r['next_action'] or '-'}{' error=' + r['error'] if r['error'] else ''}")
        return "\n".join(lines) or "(no prospect activity)"

    def outgoing_from_row(self, m, p, cfg, env, sender_email, demo_dir: Path | None):
        attachments = []
        t = p.get("_proto")
        if t and t.get("screenshot") and demo_dir:
            for name, rel in shot_files(t["screenshot"]):
                f = demo_dir / cfg["demo"]["dir"] / rel
                if f.exists():
                    attachments.append((name, "image/png", f.read_bytes()))
        reply = env.get("OUTREACH_REPLY_TO") or sender_email
        return mailer.Outgoing(to=p["email"], subject=m["subject"], text=m["body_text"], html=m["body_html"], message_id=m["message_id_header"], sender_email=sender_email,
                               sender_name=f"{cfg['sender']['name']} ({cfg['sender']['company']})", reply_to=reply, in_reply_to=m["in_reply_to"], references=m["in_reply_to"],
                               unsubscribe_mailto=reply, attachments=attachments, idempotency_key=m["idempotency_key"])

    def send_queued(self, ctx, store, cfg, provider, sender_email, env, kind, now, stats, budget):
        rows = store.db.query("SELECT m.* FROM messages m JOIN prospects p ON p.id=m.prospect_id WHERE p.kind=? AND m.kind='initial' AND (m.status='QUEUED' OR "
                              "(m.status='FAILED_TEMP' AND (m.next_attempt_at IS NULL OR m.next_attempt_at<=?))) ORDER BY m.created_at LIMIT 20", (kind, now_iso(now)))
        for m in rows:
            if stats["emails_attempted"] >= budget:
                break
            p = store.prospect(m["prospect_id"]); p["_proto"] = store.prototype_for(p["id"])
            ok, why = compliance.check_send(store, p, cfg, now, 0)
            if not ok:
                stats["blocked_by_compliance"][why] = stats["blocked_by_compliance"].get(why, 0) + 1
                if why in ("opted out", "country not in allowed_countries") or why.startswith("prospect state"):
                    store.db.execute("UPDATE messages SET status='CANCELLED' WHERE id=?", (m["id"],))
                continue
            res = deliver(store, provider, m["id"], self.outgoing_from_row(m, p, cfg, env, sender_email, ctx.repo), now, cfg["rules"]["followup_days"])
            self.tally(stats, res)

    def send_followups(self, ctx, store, cfg, provider, sender_email, env, kind, now, stats, budget):
        due = store.db.query("SELECT * FROM prospects WHERE kind=? AND status='SENT' AND next_action_at IS NOT NULL AND next_action_at<=? ORDER BY next_action_at LIMIT 20", (kind, now_iso(now)))
        for p in due:
            if stats["emails_attempted"] >= budget:
                break
            prior = store.messages_for(p["id"]); seq = len(prior)
            ok, why = compliance.check_send(store, p, cfg, now, seq)
            if not ok:
                stats["blocked_by_compliance"][why] = stats["blocked_by_compliance"].get(why, 0) + 1
                continue
            proto = store.prototype_for(p["id"])
            em = compose.followup_email(p, seq, proto["url"], prior[0]["subject"], cfg)
            mid_hdr = mailer.new_message_id(mailer.sender_from_env(env))
            mid = store.queue_message(p["id"], "followup", seq, em["subject"], em["text"], em["html"], mid_hdr, prior[0]["message_id_header"], em["generation"], now)
            if mid is None:
                continue
            m = store.message(mid)
            res = deliver(store, provider, mid, self.outgoing_from_row(m, p, cfg, env, sender_email, None), now, cfg["rules"]["followup_days"])
            self.tally(stats, res)
            stats["followups_sent"] += 1 if res and res.outcome == "ACCEPTED" else 0

    def tally(self, stats, res):
        if res is None:
            return
        stats["emails_attempted"] += 1
        if res.outcome == "ACCEPTED":
            stats["accepted"] += 1
        else:
            stats["failed"] += 1
            code = f"{res.outcome}:{code_only(res.detail)}"
            stats["failure_codes"][code] = stats["failure_codes"].get(code, 0) + 1

    def compose_for_live_demos(self, ctx, store, cfg, kind, now, stats, rehearsal):
        for p in store.by_status("PROTOTYPED", kind, 10):
            t = store.prototype_for(p["id"])
            if not t or not self.demo_is_live(t["url"], rehearsal):
                continue
            store.mark_prototype_live(t["id"], now)
            ops = json.loads(p["analysis"] or "{}").get("opportunities", [])
            em = compose.initial_email(p, ops, t["url"], cfg, ctx.chain, source_url=source_url(cfg, t), shots=shot_urls(cfg, t))
            sender = mailer.sender_from_env(os.environ) or "amala@invalid.example"
            msgid = mailer.new_message_id(sender)
            if store.queue_message(p["id"], "initial", 0, em["subject"], em["text"], em["html"], msgid, None, em["generation"], now):
                store.set_status(p["id"], "DRAFTED", "send when provider live", None, now)
                stats["queued_drafts"] += 1

    def demo_is_live(self, url: str, rehearsal: bool) -> bool:
        if rehearsal:
            return False
        try:
            body, _ = HTTP_GET(url, 15, 200_000)
            return b"Concept demo prepared by MultiMax" in body
        except Exception:  # noqa: BLE001
            return False

    def discover(self, ctx, store, cfg, kind, now, stats):
        dcfg = cfg["discovery"]
        cands, tried = [], []
        for _ in range(dcfg.get("max_searches_per_run", 4)):
            city, key, value = discovery.next_search(store, dcfg, kind)
            tried.append(f"{city['name']}/{key}={value}")
            try:
                cands = discovery.fetch_candidates(dcfg, kind, city, key, value, POST_OVERPASS)
            except Exception as exc:  # noqa: BLE001
                stats["discovery_error"] = str(exc)[:200]
                ctx.log.warn(f"discovery query failed: {str(exc)[:200]}")
                break
            if cands:
                break
        stats["search"] = tried
        stats["candidates_with_public_email"] = len(cands)
        ctx.log.info(f"discovery searches={len(tried)} candidates_with_public_email={len(cands)}")
        fetches = 0
        for p in cands:
            if store.known_source_ref("osm", p["source_ref"]):
                continue
            analysis = None
            if p.get("website"):
                if fetches >= dcfg["max_site_fetches_per_run"]:
                    continue
                fetches += 1
                analysis = discovery.analyze_site(p["website"], now, HTTP_GET)
            ops = discovery.opportunities(p, analysis)
            fits, why = discovery.qualifies(p, ops, analysis)
            verified, vwhy = discovery.verify_contact(p, analysis, HTTP_GET) if fits else (False, why)
            p["analysis"] = {"opportunities": ops, "site": {k: v for k, v in (analysis or {}).items() if k in ("title", "reachable", "https", "signals", "headings", "description")}}
            p["opportunity"] = "; ".join(o["text"] for o in ops[:3])
            p["email_verified"] = verified
            p["status"] = "VERIFIED" if verified else "REJECTED"
            if not verified:
                p["opportunity"] = f"rejected: {vwhy}"
            if store.add_prospect(p, now):
                stats["discovered"] += 1
                stats["verified" if verified else "rejected"] += 1

    def build_prototypes(self, ctx, store, cfg, kind, now, stats, commits_paths, rehearsal=False):
        out_root = Path(tempfile.mkdtemp(prefix="amala-demos-")) if rehearsal else ctx.repo / cfg["demo"]["dir"]
        for p in store.by_status("VERIFIED", kind, cfg["demo"]["max_new_prototypes_per_run"]):
            ops = json.loads(p["analysis"] or "{}").get("opportunities", [])
            p["facts"] = json.loads(p["facts"] or "{}")
            demo = prototype.build_demo(p, ops, ctx.chain, cfg, out_root)
            if demo is None or demo.get("failed"):
                stats.setdefault("demo_failed_checks", []).extend((demo or {}).get("failed", ["unknown"]))
                ctx.log.warn(f"demo failed checks: {(demo or {}).get('failed')}")
                store.set_status(p["id"], "REJECTED", None, None, now, opportunity="demo failed automated tests")
                continue
            shot = None
            if not ctx.dry_run:
                got = screenshot.capture_pair(out_root / demo["token"] / "index.html", out_root / demo["token"])
                if got.get("desktop"):
                    shot = f"{demo['token']}/desktop.png"
                for kind in ("desktop", "mobile"):
                    if got.get(kind):
                        commits_paths.append(f"{cfg['demo']['dir']}/{demo['token']}/{kind}.png")
            store.add_prototype(p["id"], demo["url"], demo["path"], demo["tests"], shot, now)
            store.set_status(p["id"], "PROTOTYPED", "email once demo URL is live", None, now)
            commits_paths.append(demo["path"])
            stats["prototypes"] += 1
            stats["demo_urls"].append(demo["url"])
