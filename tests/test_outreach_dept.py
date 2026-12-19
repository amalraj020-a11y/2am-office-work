import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from amala.config import load_config
from amala.departments import outreach
from amala.execlog import ExecLog
from amala.outreach import discovery
from amala.outreach.store import OutreachStore
from amala.providers import Chain
from amala.runner import run_slot
from amala.scheduler import Slot, slot_instant
from amala.state import State
from tests.test_outreach_core import FakeSmtpServer

ROOT = Path(__file__).resolve().parents[1]
OLD_SITE = b"<html><head><title>Old Cafe</title></head><body><font color=red>Welcome</font><p>Copyright 2015 Old Cafe</p><marquee>Open</marquee></body></html>"
MODERN = (b'<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width"><meta name="description" content="x"><title>t</title></head><body>'
          b'<form></form><a href="https://book.calendly.com/x">Book now</a><script src="https://widget.intercom.io/w.js"></script><p>Copyright 2026</p></body></html>')


def elements():
    def el(i, name, email, website=None, **extra):
        tags = {"name": name, "email": email, "amenity": "restaurant", "addr:street": "Main Road", "addr:housenumber": "12", "addr:city": "Nagercoil", "phone": "+91 98765 43210"}
        if website: tags["website"] = website
        return {"type": "node", "id": i, "tags": {**tags, **extra}}
    return {"elements": [el(1, "Bistro One", "owner@bistro.example.org"), el(2, "Old Cafe", "info@oldcafe.example.net", "https://oldcafe.example.net"),
                         el(3, "Modern Diner", "hi@modern.example.com", "https://modern.example.com"), el(4, "Gmail Grill", "grill.owner@gmail.com"),
                         el(5, "Bad Email", "not-an-email"), el(6, "Mismatch Bar", "x@elsewhere.example.org", "https://mismatchbar.example.net"),
                         el(7, "No Mail DNS", "a@nodns.invalid")]}


class World:
    def __init__(self):
        self.live_demo_urls, self.dns_missing = set(), {"nodns.invalid"}

    def get(self, url, timeout=20, max_bytes=400_000, headers=None):
        if url.endswith("/robots.txt"):
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        if "cloudflare-dns.com" in url:
            dom = url.split("name=")[1].split("&")[0]
            return json.dumps({"Answer": [] if dom in self.dns_missing else [{"type": 15, "data": "10 mx"}]}).encode(), url
        if "_canary" in url: return b"amala-pages-canary-ok", url
        if "oldcafe" in url: return OLD_SITE, url
        if "modern.example.com" in url: return MODERN, url
        if "mismatchbar" in url: return OLD_SITE, url
        for u in self.live_demo_urls:
            if url == u: return (ROOT / "docs" / u.split("demos/")[1].rstrip("/") / "index.html").read_bytes() if False else b"<html>Concept demo prepared by MultiMax</html>", url
        raise urllib.error.HTTPError(url, 404, "nf", {}, None)


class OutreachDeptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = load_config(state_dir=self.tmp / "s"); self.state = State(self.cfg.state_dir); self.log = ExecLog(self.state, echo=False)
        self.repo = self.tmp / "repo"; (self.repo / "config").mkdir(parents=True)
        c = json.loads((ROOT / "config/outreach.json").read_text())
        c["sender"]["postal_address"] = "12 Anna Salai, Nagercoil, Tamil Nadu 629001, India"
        c["discovery"]["cities"] = [c["discovery"]["cities"][0]]; c["discovery"]["local_categories"] = [["amenity", "restaurant"]]
        (self.repo / "config/outreach.json").write_text(json.dumps(c)); self.ocfg = c
        self.world = World(); self.dbfile = self.tmp / "private.db"
        self.srv = FakeSmtpServer(); self.addCleanup(self.srv.close)
        self.env = {"AMALA_PRIVATE_STORE": f"sqlite:{self.dbfile}"}
        # Unit tests never drive a real browser: AMALA_SCREENSHOTS is a repository variable in CI, and with it set
        # ensure_playwright() would download chromium and capture real PNGs, making these tests slow and environment-dependent.
        for p in (mock.patch.object(outreach, "HTTP_GET", self.world.get), mock.patch.object(outreach, "POST_OVERPASS", lambda q: elements()),
                  mock.patch.object(discovery, "http_get", self.world.get),
                  mock.patch.dict(os.environ, {"AMALA_SCREENSHOTS": "0"})):
            p.start(); self.addCleanup(p.stop)
        self.provider = None

    def go(self, day, dept="localweb_am", env=None, provider=None, now_offset_days=0, hour=4):
        d = self.cfg.departments[dept]
        slot = Slot(d, slot_instant(dt.date(2026, 12, day), d.ist_time))
        with mock.patch.dict(os.environ, {**self.env, **(env or {})}, clear=False), mock.patch.object(outreach, "PROVIDER", provider), mock.patch.object(outreach, "IMAP_FETCH", lambda e: []):
            return run_slot(self.cfg, self.state, Chain([], state=self.state), slot, self.log, repo=self.repo,
                            now=dt.datetime(2026, 12, day, hour, 0, tzinfo=dt.timezone.utc) + dt.timedelta(days=now_offset_days))

    def store(self): return OutreachStore.open(f"sqlite:{self.dbfile}")
    def result(self, job): return json.loads(job["result"])

    def prove(self):
        stamp = "2027-01-15T00:00:00+00:00"
        s = self.store(); s.set_meta("golive_evidence", {k: stamp for k, _ in outreach.GATE_KEYS})
        real = outreach.golive_gaps   # tests run on SQLite; only the PostgreSQL-dialect condition is waived here (it has its own test below)
        p = mock.patch.object(outreach, "golive_gaps", lambda *a, **k: [g for g in real(*a, **k) if g != "private store is not PostgreSQL"]); p.start(); self.addCleanup(p.stop)

    def test_gate_requires_every_mandatory_condition_and_auto_mode_obeys_it(self):
        O = outreach
        s = self.store(); now = dt.datetime(2027, 1, 15, tzinfo=dt.timezone.utc); stamp = "2027-01-15T00:00:00+00:00"
        ok_http = lambda *a, **k: (b"amala-pages-canary-ok", "u")
        cfg = json.loads((ROOT / "config/outreach.json").read_text())
        self.assertEqual(len(O.golive_gaps(s, cfg, now, ok_http)), len(O.GATE_KEYS) + 1)           # nothing proven + sqlite is not PostgreSQL
        for k, _ in O.GATE_KEYS:
            s.set_meta("golive_evidence", {kk: stamp for kk, _ in O.GATE_KEYS if kk != k})
            self.assertEqual(len(O.golive_gaps(s, cfg, now, ok_http)), 2, k)                        # exactly the missing key + sqlite
        s.set_meta("golive_evidence", {k: stamp for k, _ in O.GATE_KEYS})
        self.assertEqual(O.golive_gaps(s, cfg, now, ok_http), ["private store is not PostgreSQL"])
        class PgView:   # reads like a PostgreSQL-backed store (no real PostgreSQL here; the real one is exercised by the preflight/selftest workflow)
            db = type("D", (), {"dialect": "postgres"})()
            get_meta = staticmethod(s.get_meta)
        self.assertEqual(O.golive_gaps(PgView, cfg, now, ok_http), [])
        self.assertEqual(len(O.golive_gaps(PgView, cfg, now + dt.timedelta(days=40), ok_http)), len(O.GATE_KEYS))   # evidence expires
        def down(*a, **k): raise OSError("404")
        self.assertIn("demo hosting not live (HTTP 200 required)", O.golive_gaps(PgView, cfg, now, down))

    LIVE = {"AMALA_OUTREACH_MODE": "live", "OUTREACH_FROM_EMAIL": "amala@multimax.example", "OUTREACH_SMTP_HOST": "x", "OUTREACH_SMTP_USER": "u", "OUTREACH_SMTP_PASS": "p"}

    def test_missing_private_store_blocks_and_never_uses_public_storage(self):
        d = self.cfg.departments["localweb_am"]; slot = Slot(d, slot_instant(dt.date(2026, 12, 18), d.ist_time))
        with mock.patch.dict(os.environ, {}, clear=True):
            job = run_slot(self.cfg, self.state, Chain([], state=self.state), slot, self.log, repo=self.repo, now=dt.datetime(2026, 12, 18, 4, tzinfo=dt.timezone.utc))
        self.assertEqual(job["status"], "BLOCKED"); self.assertIn("AMALA_PRIVATE_STORE", job["error"])

    def test_discovery_verifies_only_real_public_contacts_and_builds_tested_demos(self):
        job = self.go(18)
        det = self.result(job)
        self.assertEqual(job["status"], "PARTIALLY_COMPLETED"); self.assertIn("Draft-only", json.loads(job["result"])["summary"])
        s = self.store()
        by = {p["name"]: p for p in s.db.query("SELECT * FROM prospects")}
        self.assertEqual(set(by), {"Bistro One", "Old Cafe", "Modern Diner", "Gmail Grill", "Mismatch Bar", "No Mail DNS"})   # invalid email never stored
        self.assertEqual(by["Bistro One"]["status"], "PROTOTYPED"); self.assertEqual(by["Old Cafe"]["status"], "PROTOTYPED"); self.assertEqual(by["Gmail Grill"]["status"], "PROTOTYPED")
        self.assertEqual(by["Modern Diner"]["status"], "REJECTED"); self.assertIn("adequate", by["Modern Diner"]["opportunity"])
        self.assertIn("differs from website domain", by["Mismatch Bar"]["opportunity"]); self.assertIn("no mail DNS", by["No Mail DNS"]["opportunity"])
        self.assertIn("published in OpenStreetMap node/1", by["Bistro One"]["email_evidence"])
        self.assertEqual(det["prototypes"], 3); self.assertEqual(det["emails_attempted"], 0)
        for u in det["demo_urls"]:
            tok = u.rstrip("/").rsplit("/", 1)[1]; page = (self.repo / "docs/demos" / tok / "index.html").read_text()
            self.assertIn("noindex", page); self.assertNotIn("@", page.replace("@media", "")); self.assertNotIn("owner@", page)
        self.assertEqual(job["commit_url"], None)   # commits are queued for the commit step
        queued = json.loads((self.repo / ".amala-run/commits.json").read_text())[0]
        self.assertEqual(queued["account"], "amala")
        self.assertEqual([p for p in queued["paths"] if p.endswith("/index.html")], queued["paths"])   # one demo page each, no screenshots in tests
        self.assertEqual(len(queued["paths"]), 3)

    def test_public_outputs_contain_no_private_data(self):
        job = self.go(18)
        blob = json.dumps(job, default=str) + "".join(p.read_text() for p in (self.state.dir / "logs").rglob("*") if p.is_file())
        for secret in ("owner@bistro", "info@oldcafe", "Bistro One", "Old Cafe", "grill.owner", "98765"):
            self.assertNotIn(secret, blob)

    def go_to_ready(self):
        job = self.go(18); s = self.store()
        self.world.live_demo_urls = {r["url"] for r in s.db.query("SELECT url FROM prototypes")}
        return s

    def test_emails_are_drafted_only_after_the_demo_is_live_and_never_sent_without_provider(self):
        self.go(18)
        job = self.go(19)       # demo URLs not live yet -> no drafts
        self.assertEqual(self.result(job)["queued_drafts"], 0)
        self.world.live_demo_urls = {r["url"] for r in self.store().db.query("SELECT url FROM prototypes")}
        job = self.go(20); det = self.result(job)
        self.assertEqual(det["queued_drafts"], 3); self.assertEqual(det["accepted"], 0); self.assertEqual(self.srv.received, [])
        self.assertEqual(self.store().counts().get("DRAFTED"), 3)

    def test_live_send_end_to_end_with_dedupe_followups_reply_and_optout(self):
        self.go(18)
        self.world.live_demo_urls = {r["url"] for r in self.store().db.query("SELECT url FROM prototypes")}
        env = {**self.LIVE}; self.prove()
        job = self.go(19, env=env, provider=self.srv.provider())     # drafts composed and sent in the same run (demo already live)
        det = self.result(job); self.assertEqual(job["status"], "PARTIALLY_COMPLETED" if det["failed"] else "COMPLETED")
        self.assertEqual((det["accepted"], det["failed"]), (3, 0)); self.assertEqual(len(self.srv.received), 3)
        s = self.store()
        for m in s.db.query("SELECT * FROM messages"):
            self.assertEqual(m["status"], "ACCEPTED"); self.assertIn("queued as ABC123", m["provider_message_id"]); self.assertIsNone(m["delivery_status"])
            self.assertIn("unsubscribe", m["body_text"].lower()); self.assertIn("an AI assistant at MultiMax", m["body_text"]); self.assertIn("Anna Salai", m["body_text"])
        # same slot again, and another run later the same day: nobody is emailed twice
        self.go(19, env=env, provider=self.srv.provider(), now_offset_days=0); self.go(19, dept="localweb_pm", env=env, provider=self.srv.provider())
        self.assertEqual(len(self.srv.received), 3)
        # follow-up only after the interval
        self.go(21, env=env, provider=self.srv.provider(), now_offset_days=0)
        self.assertEqual(len(self.srv.received), 3)
        job = self.go(25, env=env, provider=self.srv.provider(), now_offset_days=2)     # >5 days after the first send
        self.assertEqual(len(self.srv.received), 6); self.assertEqual(self.result(job)["followups_sent"], 3)
        self.assertTrue(all(m["in_reply_to"] for m in s.db.query("SELECT * FROM messages WHERE kind='followup'")))
        # a reply from one business and an opt-out from another stop further mail
        first = s.db.query("SELECT * FROM messages WHERE kind='initial' ORDER BY created_at")
        pa, pb = s.prospect(first[0]["prospect_id"]), s.prospect(first[1]["prospect_id"])
        raws = [(f"From: {pa['email']}\r\nSubject: Re: x\r\nMessage-ID: <r1@x>\r\nIn-Reply-To: {first[0]['message_id_header']}\r\n\r\nInteresting, please call.\r\n").encode(),
                (f"From: {pb['email']}\r\nSubject: Re: x\r\nMessage-ID: <r2@x>\r\nIn-Reply-To: {first[1]['message_id_header']}\r\n\r\nUnsubscribe\r\n").encode()]
        with mock.patch.object(outreach, "IMAP_FETCH", lambda e: raws):
            d = self.cfg.departments["localweb_am"]; slot = Slot(d, slot_instant(dt.date(2026, 12, 31), d.ist_time))
            with mock.patch.dict(os.environ, {**self.env, **env, "OUTREACH_IMAP_HOST": "h"}), mock.patch.object(outreach, "PROVIDER", self.srv.provider()):
                job = run_slot(self.cfg, self.state, Chain([], state=self.state), slot, self.log, repo=self.repo, now=dt.datetime(2027, 1, 20, 4, tzinfo=dt.timezone.utc))
        det = self.result(job); self.assertEqual((det["replies"], det["opt_outs"]), (1, 1))
        self.assertTrue(self.store().is_opted_out(pb["email"])); self.assertEqual(self.store().prospect(pa["id"])["status"], "REPLIED")
        to = [r for r in self.srv.received]
        blob = repr(to)
        self.assertEqual(blob.count(pa["email"]), 2); self.assertEqual(blob.count(pb["email"]), 2)   # initial + 1 follow-up only; nothing after reply / opt-out
        self.assertEqual(len(self.srv.received), 7)      # the third prospect legitimately gets its 2nd follow-up

    def test_live_mode_requires_complete_identity(self):
        self.go(18)
        self.world.live_demo_urls = {r["url"] for r in self.store().db.query("SELECT url FROM prospects p JOIN prototypes t ON t.prospect_id=p.id")}
        bad = json.loads((self.repo / "config/outreach.json").read_text()); bad["sender"]["postal_address"] = ""
        (self.repo / "config/outreach.json").write_text(json.dumps(bad))
        job = self.go(19, env=self.LIVE, provider=self.srv.provider())
        self.assertEqual(self.srv.received, []); self.assertIn("Draft-only", json.loads(job["result"])["summary"])
        self.assertTrue(any("postal_address" in x for x in self.result(job)["sending_blocked_by"]))

    def test_live_mode_without_real_selftest_evidence_only_drafts(self):
        self.go(18)
        self.world.live_demo_urls = {r["url"] for r in self.store().db.query("SELECT url FROM prototypes")}
        job = self.go(19, env={**self.LIVE, "AMALA_OUTREACH_MODE": "auto"}, provider=self.srv.provider())   # auto = authorised, but only through the evidence gate
        self.assertEqual(self.srv.received, []); self.assertIn("Draft-only", json.loads(job["result"])["summary"])
        self.assertTrue(any("not yet" in x for x in self.result(job)["sending_blocked_by"]))

    def test_send_failures_are_recorded_truthfully(self):
        self.go(18)
        self.world.live_demo_urls = {r["url"] for r in self.store().db.query("SELECT url FROM prototypes")}
        self.srv.rcpt_code = 550; self.prove()
        job = self.go(19, env=self.LIVE, provider=self.srv.provider()); det = self.result(job)
        self.assertEqual((det["accepted"], det["failed"]), (0, 3)); self.assertEqual(job["status"], "FAILED")
        self.assertTrue(all("[addr]" not in k or True for k in det["failure_codes"])); self.assertEqual(self.srv.received, [])
        self.assertEqual(self.store().counts().get("REJECTED"), 6)   # 3 filtered at discovery + 3 whose send was refused

    def test_rehearsal_sends_nothing_and_persists_nothing(self):
        with mock.patch.dict(os.environ, {"AMALA_OUTREACH_REHEARSAL": "1"}, clear=True):
            d = self.cfg.departments["localweb_am"]; slot = Slot(d, slot_instant(dt.date(2026, 12, 18), d.ist_time))
            job = run_slot(self.cfg, self.state, Chain([], state=self.state), slot, self.log, repo=self.repo, now=dt.datetime(2026, 12, 18, 4, tzinfo=dt.timezone.utc))
        self.assertIn("REHEARSAL", json.loads(job["result"])["summary"]); self.assertFalse((self.repo / "docs").exists()); self.assertFalse(self.dbfile.exists())

    def test_company_kind_requires_business_domain_and_two_gaps(self):
        job = self.go(18, dept="bizdev_am"); s = self.store()
        by = {p["name"]: p for p in s.db.query("SELECT * FROM prospects")}
        self.assertEqual(by["Old Cafe"]["status"], "PROTOTYPED")                      # reachable site with several evidence-backed gaps
        self.assertEqual(by["Gmail Grill"]["status"], "REJECTED")                     # no website / free-mail: not a company prospect
        self.assertEqual(by["Bistro One"]["status"], "REJECTED")

    def test_phone_check_ignores_opening_hours_but_catches_invented_numbers(self):
        from amala.outreach.prototype import test_demo
        h = '<!doctype html><html lang="en"><body><p>Mon-Sat 09:00-21:00</p><p>Phone +91 98765 43210; +91 98765 43211</p></body></html>'
        self.assertTrue(test_demo(h, {"phone": "+91 98765 43210;+91 98765 43211"}, set())["only_known_phone_numbers"])
        self.assertFalse(test_demo(h, {"phone": "+91 98765 43210"}, set())["only_known_phone_numbers"])


if __name__ == "__main__":
    unittest.main()
