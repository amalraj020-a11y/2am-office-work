import datetime as dt
import email
import email.policy
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path

from amala.outreach import compliance, inbox, mailer
from amala.outreach.sender import deliver, recover_stuck
from amala.outreach.store import OutreachStore

NOW = dt.datetime(2026, 12, 18, 4, 0, tzinfo=dt.timezone.utc)
CFG = json.loads((Path(__file__).resolve().parents[1] / "config/outreach.json").read_text())
FOLLOW = CFG["rules"]["followup_days"]


class FakeSmtpServer:
    """Minimal scriptable SMTP server (smtpd was removed from Python 3.12)."""

    def __init__(self, rcpt_code=250, data_mode="ok", auth_ok=True):
        self.rcpt_code, self.data_mode, self.auth_ok, self.received, self.rcpts = rcpt_code, data_mode, auth_ok, [], []
        outer = self

        class H(socketserver.StreamRequestHandler):
            def reply(self, line): self.wfile.write(line.encode() + b"\r\n"); self.wfile.flush()

            def handle(self):
                self.reply("220 fake ESMTP")
                while True:
                    line = self.rfile.readline().decode(errors="replace").strip()
                    if not line: return
                    cmd = line.split(" ")[0].upper()
                    if cmd in ("EHLO", "HELO"): self.reply("250-fake"); self.reply("250 AUTH PLAIN")
                    elif cmd == "AUTH": self.reply("235 ok" if outer.auth_ok else "535 5.7.8 bad credentials")
                    elif cmd == "MAIL": self.reply("250 ok")
                    elif cmd == "RCPT": outer.rcpts.append(line.split(":", 1)[1].strip().strip("<>")); self.reply(f"{outer.rcpt_code} recipient result")
                    elif cmd == "DATA":
                        self.reply("354 go")
                        buf = b""
                        while not buf.endswith(b"\r\n.\r\n"): buf += self.rfile.readline()
                        if outer.data_mode == "drop": return
                        if outer.data_mode == "defer": self.reply("451 try later"); continue
                        outer.received.append(buf[:-5]); self.reply("250 2.0.0 OK queued as ABC123")
                    elif cmd == "QUIT": self.reply("221 bye"); return
                    else: self.reply("250 ok")

        self.srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def provider(self):
        return mailer.SmtpProvider("127.0.0.1", self.port, "user", "pw", security="none", timeout=5)

    def close(self): self.srv.shutdown(); self.srv.server_close()


def out(to="owner@bistro.example.org", key="k1"):
    return mailer.Outgoing(to=to, subject="Idea for Bistro", text="Hello\n-- \nMultiMax", html="<p>Hello</p>", message_id="<m1@multimax.example>",
                           sender_email="amala@multimax.example", unsubscribe_mailto="amala@multimax.example", idempotency_key=key,
                           attachments=[("demo.txt", "text/plain", b"hi")])


def prospect_row(store, email="owner@bistro.example.org", country="IN", verified=True, name="Bistro"):
    pid = store.add_prospect({"kind": "local", "name": name, "source": "osm", "source_ref": email, "email": email, "country": country, "email_verified": verified,
                              "website": "https://bistro.example.org"}, NOW)
    return pid, store.prospect(pid)


class MailerTests(unittest.TestCase):
    def setUp(self):
        self.store = OutreachStore.open("sqlite::memory:")
        self.servers = []
        self.addCleanup(lambda: [s.close() for s in self.servers])

    def server(self, **kw):
        s = FakeSmtpServer(**kw); self.servers.append(s); return s

    def queued(self, pid):
        return self.store.queue_message(pid, "initial", 0, "Idea for Bistro", "Hello", "<p>Hello</p>", "<m1@multimax.example>", None, "template", NOW)

    def test_mime_has_both_parts_attachment_and_unsubscribe_header(self):
        m = mailer.build_mime(out())
        self.assertEqual(m["Message-ID"], "<m1@multimax.example>"); self.assertIn("mailto:amala@multimax.example", m["List-Unsubscribe"])
        kinds = [p.get_content_type() for p in m.walk()]
        self.assertIn("text/plain", kinds); self.assertIn("text/html", kinds); self.assertIn("text/plain", kinds)
        self.assertEqual([p.get_filename() for p in m.iter_attachments()], ["demo.txt"])

    def test_smtp_accepts_and_records_server_id_not_delivery(self):
        srv = self.server(); pid, _ = prospect_row(self.store); mid = self.queued(pid)
        res = deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW)
        self.assertEqual(res.outcome, "ACCEPTED"); self.assertIn("queued as ABC123", res.provider_id)
        row = self.store.message(mid)
        self.assertEqual((row["status"], row["delivery_status"]), ("ACCEPTED", None))     # accepted != delivered
        self.assertEqual(self.store.prospect(pid)["status"], "SENT")
        self.assertEqual(self.store.prospect(pid)["next_action_at"][:10], (NOW + dt.timedelta(days=FOLLOW[0])).date().isoformat())
        got = email.message_from_bytes(srv.received[0], policy=email.policy.default)
        self.assertEqual(got["Message-ID"], "<m1@multimax.example>")

    def test_second_claim_never_resends_even_concurrently(self):
        srv = self.server(); pid, _ = prospect_row(self.store); mid = self.queued(pid)
        results = []
        ts = [threading.Thread(target=lambda: results.append(deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW))) for _ in range(6)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(len(srv.received), 1); self.assertEqual(sum(r is not None for r in results), 1)

    def test_queue_is_idempotent_per_prospect_kind_seq(self):
        pid, _ = prospect_row(self.store)
        self.assertIsNotNone(self.queued(pid)); self.assertIsNone(self.queued(pid))

    def test_recipient_refused_is_rejected_permanently(self):
        srv = self.server(rcpt_code=550); pid, _ = prospect_row(self.store); mid = self.queued(pid)
        self.assertEqual(deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW).outcome, "REJECTED")
        self.assertEqual(self.store.prospect(pid)["status"], "REJECTED"); self.assertEqual(srv.received, [])
        self.assertIsNone(deliver(self.store, srv.provider(), mid, out(), NOW + dt.timedelta(days=1), FOLLOW))

    def test_temporary_failure_retries_later_then_succeeds_without_duplicates(self):
        srv = self.server(data_mode="defer"); pid, _ = prospect_row(self.store); mid = self.queued(pid)
        self.assertEqual(deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW).outcome, "TEMP_FAIL")
        self.assertEqual(self.store.message(mid)["status"], "FAILED_TEMP")
        self.assertIsNone(deliver(self.store, srv.provider(), mid, out(), NOW + dt.timedelta(minutes=5), FOLLOW))   # not due yet
        srv.data_mode = "ok"
        self.assertEqual(deliver(self.store, srv.provider(), mid, out(), NOW + dt.timedelta(minutes=40), FOLLOW).outcome, "ACCEPTED")
        self.assertEqual(len(srv.received), 1)

    def test_gives_up_after_three_attempts(self):
        srv = self.server(data_mode="defer"); pid, _ = prospect_row(self.store); mid = self.queued(pid)
        for i in range(5):
            deliver(self.store, srv.provider(), mid, out(), NOW + dt.timedelta(hours=3 * i), FOLLOW)
        self.assertEqual(self.store.message(mid)["status"], "FAILED"); self.assertEqual(self.store.message(mid)["attempts"], 3)

    def test_connection_lost_during_data_is_unknown_and_never_auto_retried(self):
        srv = self.server(data_mode="drop"); pid, _ = prospect_row(self.store); mid = self.queued(pid)
        self.assertEqual(deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW).outcome, "UNKNOWN")
        srv.data_mode = "ok"
        self.assertIsNone(deliver(self.store, srv.provider(), mid, out(), NOW + dt.timedelta(days=1), FOLLOW))
        self.assertEqual(srv.received, [])

    def test_bad_credentials_is_config_not_retryable_loop(self):
        srv = self.server(auth_ok=False); pid, _ = prospect_row(self.store); mid = self.queued(pid)
        self.assertEqual(deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW).outcome, "CONFIG")
        self.assertEqual(self.store.message(mid)["status"], "FAILED_CONFIG")

    def test_unreachable_server_is_temp_fail(self):
        pid, _ = prospect_row(self.store); mid = self.queued(pid)
        bad = mailer.SmtpProvider("127.0.0.1", 1, "u", "p", security="none", timeout=2)
        self.assertEqual(deliver(self.store, bad, mid, out(), NOW, FOLLOW).outcome, "TEMP_FAIL")

    def test_stuck_sending_becomes_unknown(self):
        pid, _ = prospect_row(self.store); mid = self.queued(pid); self.store.claim_for_send(mid, NOW)
        self.assertEqual(recover_stuck(self.store, NOW + dt.timedelta(hours=2)), 1)
        self.assertEqual(self.store.message(mid)["status"], "UNKNOWN")

    def test_sink_provider_never_reports_accepted(self):
        pid, _ = prospect_row(self.store); mid = self.queued(pid); sink = mailer.SinkProvider()
        self.assertNotEqual(deliver(self.store, sink, mid, out(), NOW, FOLLOW).outcome, "ACCEPTED"); self.assertEqual(len(sink.messages), 1)


class FakeResp:
    def __init__(self, body): self.body = body
    def read(self): return json.dumps(self.body).encode()
    def __enter__(self): return self
    def __exit__(self, *a): return False


class ResendTests(unittest.TestCase):
    def test_accept_idempotency_header_and_statuses(self):
        seen = {}
        def opener(req, timeout): seen["h"] = dict(req.header_items()); seen["body"] = json.loads(req.data); return FakeResp({"id": "re_123"})
        p = mailer.ResendProvider("key", opener)
        r = p.send(out(key="idem-1"))
        self.assertEqual((r.outcome, r.provider_id), ("ACCEPTED", "re_123"))
        self.assertEqual(seen["h"]["Idempotency-key"], "idem-1"); self.assertEqual(seen["body"]["headers"]["Message-ID"], "<m1@multimax.example>")
        self.assertEqual(seen["body"]["attachments"][0]["filename"], "demo.txt")
        for code, outcome in ((429, "TEMP_FAIL"), (503, "TEMP_FAIL"), (403, "CONFIG"), (422, "REJECTED")):
            def bad(req, timeout, code=code): raise urllib.error.HTTPError("u", code, "m", {}, None)
            self.assertEqual(mailer.ResendProvider("k", bad).send(out()).outcome, outcome)
        p2 = mailer.ResendProvider("k", lambda req, timeout: FakeResp({"last_event": "delivered"}))
        self.assertEqual(p2.delivery_status("re_123"), "DELIVERED")

    def test_provider_selection_from_env(self):
        self.assertIsNone(mailer.provider_from_env({}))
        self.assertEqual(mailer.provider_from_env({"RESEND_API_KEY": "x"}).name, "resend")
        self.assertEqual(mailer.provider_from_env({"OUTREACH_SMTP_HOST": "h", "OUTREACH_SMTP_USER": "u", "OUTREACH_SMTP_PASS": "p"}).name, "smtp")
        self.assertEqual(mailer.sender_from_env({"OUTREACH_FROM_EMAIL": "Amala <a@x.org>"}), "a@x.org")


class ComplianceTests(unittest.TestCase):
    def setUp(self):
        self.store = OutreachStore.open("sqlite::memory:")

    def test_all_gates(self):
        pid, p = prospect_row(self.store)
        self.assertEqual(compliance.check_send(self.store, p, CFG, NOW, 0), (True, "ok"))
        self.assertFalse(compliance.check_send(self.store, dict(p, email_verified=0), CFG, NOW, 0)[0])
        self.assertFalse(compliance.check_send(self.store, dict(p, country="DE"), CFG, NOW, 0)[0])
        self.assertFalse(compliance.check_send(self.store, dict(p, email="not-an-email"), CFG, NOW, 0)[0])
        self.assertFalse(compliance.check_send(self.store, dict(p, status="REPLIED"), CFG, NOW, 0)[0])

    def test_opt_out_is_immediate_and_blocks_everything(self):
        pid, p = prospect_row(self.store)
        mid = self.store.queue_message(pid, "initial", 0, "s", "t", "h", "<a@x>", None, "template", NOW)
        self.store.opt_out(p["email"], "asked", NOW)
        self.assertEqual(self.store.prospect(pid)["status"], "OPTED_OUT"); self.assertEqual(self.store.message(mid)["status"], "CANCELLED")
        self.assertFalse(self.store.claim_for_send(mid, NOW))
        self.assertEqual(compliance.check_send(self.store, self.store.prospect(pid), CFG, NOW, 0)[1], "opted out")
        self.assertIsNone(self.store.add_prospect({"kind": "local", "name": "Again", "source": "other", "source_ref": "9", "email": p["email"]}))

    def test_domain_opt_out_and_one_prospect_per_domain(self):
        pid, p = prospect_row(self.store)
        self.assertIsNone(self.store.add_prospect({"kind": "local", "name": "Sibling", "source": "osm", "source_ref": "s2", "email": "other@bistro.example.org"}))
        self.store.opt_out("x@blocked.example", "domain", NOW, whole_domain=True)
        self.assertTrue(self.store.is_opted_out("someone@blocked.example"))

    def test_daily_cap_and_domain_cooldown(self):
        small = dict(CFG, rules=dict(CFG["rules"], max_emails_per_day=1))
        srv = FakeSmtpServer(); self.addCleanup(srv.close)
        pid, p = prospect_row(self.store)
        mid = self.store.queue_message(pid, "initial", 0, "s", "t", "h", "<a@x>", None, "template", NOW); deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW)
        pid2, p2 = prospect_row(self.store, "b@other.example.org", name="B")
        self.assertEqual(compliance.check_send(self.store, p2, small, NOW, 0), (False, "daily send cap reached"))
        self.assertTrue(compliance.check_send(self.store, p2, CFG, NOW, 0)[0])

    def test_followup_rules(self):
        srv = FakeSmtpServer(); self.addCleanup(srv.close)
        pid, p = prospect_row(self.store)
        mid = self.store.queue_message(pid, "initial", 0, "s", "t", "h", "<a@x>", None, "template", NOW); deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW)
        p = self.store.prospect(pid)
        self.assertEqual(compliance.check_send(self.store, p, CFG, NOW + dt.timedelta(days=1), 1)[1], "follow-up interval not elapsed")
        self.assertTrue(compliance.check_send(self.store, p, CFG, NOW + dt.timedelta(days=FOLLOW[0] + 1), 1)[0])
        self.assertEqual(compliance.check_send(self.store, p, CFG, NOW + dt.timedelta(days=60), len(FOLLOW) + 1)[1], "follow-up limit reached")
        self.store.set_status(pid, "REPLIED")
        self.assertFalse(compliance.check_send(self.store, self.store.prospect(pid), CFG, NOW + dt.timedelta(days=20), 1)[0])

    def test_identity_gate_flags_placeholders(self):
        placeholder = dict(CFG, sender=dict(CFG["sender"], postal_address="Your postal address"))
        probs = compliance.sender_identity_problems(placeholder, {})
        self.assertTrue(any("postal_address" in x for x in probs)); self.assertTrue(any("OUTREACH_FROM_EMAIL" in x for x in probs))
        ok = dict(CFG, sender=dict(CFG["sender"], postal_address="12 Anna Salai, Nagercoil, Tamil Nadu 629001, India"))
        self.assertEqual(compliance.sender_identity_problems(ok, {"OUTREACH_FROM_EMAIL": "a@x.org"}), [])


def raw(from_="Owner <owner@bistro.example.org>", subject="Re: Idea for Bistro", body="Sounds interesting, call me", in_reply_to="<m1@multimax.example>", extra=""):
    return (f"From: {from_}\r\nTo: amala@multimax.example\r\nSubject: {subject}\r\nMessage-ID: <{abs(hash(body + subject + extra))}@x>\r\n"
            f"In-Reply-To: {in_reply_to}\r\n{extra}\r\n{body}\r\n").encode()


class InboxTests(unittest.TestCase):
    def setUp(self):
        self.store = OutreachStore.open("sqlite::memory:")
        srv = FakeSmtpServer(); self.addCleanup(srv.close)
        self.pid, _ = prospect_row(self.store)
        mid = self.store.queue_message(self.pid, "initial", 0, "s", "t", "h", "<m1@multimax.example>", None, "template", NOW)
        deliver(self.store, srv.provider(), mid, out(), NOW, FOLLOW)

    def test_reply_stops_followups(self):
        c = inbox.process_raw(self.store, [raw()], NOW)
        self.assertEqual(c["replies"], 1); self.assertEqual(self.store.prospect(self.pid)["status"], "REPLIED")
        self.assertIsNone(self.store.prospect(self.pid)["next_action_at"])

    def test_unsubscribe_reply_opts_out_immediately(self):
        c = inbox.process_raw(self.store, [raw(body="Please unsubscribe me, thanks")], NOW)
        self.assertEqual(c["opt_outs"], 1); self.assertTrue(self.store.is_opted_out("owner@bistro.example.org"))
        self.assertEqual(self.store.prospect(self.pid)["status"], "OPTED_OUT")

    def test_html_only_unsubscribe_opts_out(self):
        """Some clients (and Gmail's own API) send a reply with no text/plain part; reading only text/plain missed the opt-out."""
        html = ('From: Owner <owner@bistro.example.org>\r\nTo: amala@multimax.example\r\nSubject: Re: Idea for Bistro\r\n'
                'Message-ID: <html1@x>\r\nIn-Reply-To: <m1@multimax.example>\r\nMIME-Version: 1.0\r\n'
                'Content-Type: text/html; charset=UTF-8\r\n\r\n<div dir="ltr">unsubscribe<br><br>Please remove me.</div>\r\n').encode()
        c = inbox.process_raw(self.store, [html], NOW)
        self.assertEqual((c["replies"], c["opt_outs"]), (0, 1)); self.assertEqual(self.store.prospect(self.pid)["status"], "OPTED_OUT")

    def test_html_quoted_footer_does_not_trigger_opt_out(self):
        """Our own footer says 'unsubscribe'; quoted back inside a blockquote it must not opt the prospect out."""
        html = ('From: Owner <owner@bistro.example.org>\r\nTo: amala@multimax.example\r\nSubject: Re: Idea for Bistro\r\n'
                'Message-ID: <html2@x>\r\nIn-Reply-To: <m1@multimax.example>\r\nMIME-Version: 1.0\r\n'
                'Content-Type: text/html; charset=UTF-8\r\n\r\n<div>Sounds good, tell me more.</div>'
                '<blockquote class="gmail_quote">Reply "unsubscribe" at any time and we will not contact you again.</blockquote>\r\n').encode()
        c = inbox.process_raw(self.store, [html], NOW)
        self.assertEqual((c["replies"], c["opt_outs"]), (1, 0))

    def test_quoted_text_does_not_trigger_opt_out(self):
        c = inbox.process_raw(self.store, [raw(body="Yes please send details\r\n> To unsubscribe reply STOP")], NOW)
        self.assertEqual((c["replies"], c["opt_outs"]), (1, 0))

    def test_auto_reply_is_not_a_reply(self):
        c = inbox.process_raw(self.store, [raw(subject="Automatic reply: Idea", extra="Auto-Submitted: auto-replied\r\n")], NOW)
        self.assertEqual((c["auto_replies"], c["replies"]), (1, 0)); self.assertEqual(self.store.prospect(self.pid)["status"], "SENT")

    def test_hard_bounce_marks_contact_invalid(self):
        dsn = (b"From: MAILER-DAEMON@mx.example\r\nSubject: Undelivered\r\nMessage-ID: <d1@x>\r\nContent-Type: multipart/report; report-type=delivery-status; boundary=B\r\n\r\n"
               b"--B\r\nContent-Type: text/plain\r\n\r\nfailed\r\n--B\r\nContent-Type: message/delivery-status\r\n\r\nFinal-Recipient: rfc822; owner@bistro.example.org\r\nAction: failed\r\nStatus: 5.1.1\r\n\r\n--B--\r\n")
        c = inbox.process_raw(self.store, [dsn], NOW)
        self.assertEqual(c["hard_bounces"], 1); p = self.store.prospect(self.pid)
        self.assertEqual((p["status"], p["email_verified"]), ("BOUNCED", 0)); self.assertEqual(self.store.messages_for(self.pid)[0]["status"], "BOUNCED")

    def test_final_4xx_failure_counts_as_hard_bounce(self):
        dsn = (b"From: MAILER-DAEMON@mx.example\r\nSubject: Delivery Status Notification (Failure)\r\nMessage-ID: <d2@x>\r\nContent-Type: multipart/report; report-type=delivery-status; boundary=B\r\n\r\n"
               b"--B\r\nContent-Type: text/plain\r\n\r\ntimed out\r\n--B\r\nContent-Type: message/delivery-status\r\n\r\nFinal-Recipient: rfc822; owner@bistro.example.org\r\nAction: failed\r\nStatus: 4.4.1\r\n\r\n--B--\r\n")
        c = inbox.process_raw(self.store, [dsn], NOW)
        self.assertEqual(c["hard_bounces"], 1); self.assertEqual(self.store.prospect(self.pid)["status"], "BOUNCED")

    def test_delayed_4xx_stays_soft(self):
        dsn = (b"From: MAILER-DAEMON@mx.example\r\nSubject: Delivery Status Notification (Delay)\r\nMessage-ID: <d3@x>\r\nContent-Type: multipart/report; report-type=delivery-status; boundary=B\r\n\r\n"
               b"--B\r\nContent-Type: text/plain\r\n\r\nretrying\r\n--B\r\nContent-Type: message/delivery-status\r\n\r\nFinal-Recipient: rfc822; owner@bistro.example.org\r\nAction: delayed\r\nStatus: 4.4.1\r\n\r\n--B--\r\n")
        c = inbox.process_raw(self.store, [dsn], NOW)
        self.assertEqual((c["hard_bounces"], c["soft_bounces"]), (0, 1)); self.assertEqual(self.store.prospect(self.pid)["status"], "SENT")

    def test_same_mail_processed_once(self):
        r = raw(); inbox.process_raw(self.store, [r], NOW); c = inbox.process_raw(self.store, [r], NOW)
        self.assertEqual(c["replies"], 0)

    def test_provider_delivery_status(self):
        class P:
            name = "smtp"
            def delivery_status(self, i): return "DELIVERED"
        self.store.db.execute("UPDATE messages SET provider='smtp', provider_message_id='x1'")
        self.assertEqual(inbox.sync_delivery_status(self.store, P(), NOW)["delivered"], 1)
        self.assertEqual(self.store.messages_for(self.pid)[0]["delivery_status"], "DELIVERED")

    def test_imap_fetch_is_readonly(self):
        calls = []
        class Conn:
            def login(self, u, p): calls.append("login")
            def select(self, box, readonly=False): calls.append(("select", readonly))
            def search(self, *a): return "OK", [b"1"]
            def fetch(self, n, spec): calls.append(spec); return "OK", [(b"1", raw())]
            def logout(self): pass
        got = inbox.fetch_imap({"OUTREACH_IMAP_HOST": "h", "OUTREACH_IMAP_USER": "u", "OUTREACH_IMAP_PASS": "p"}, imap_factory=lambda h: Conn())
        self.assertEqual(len(got), 1); self.assertIn(("select", True), calls); self.assertIn("(BODY.PEEK[])", calls)


def start_postgres():
    bindir = next(iter(sorted(Path("/usr/lib/postgresql").glob("*/bin"))), None) if Path("/usr/lib/postgresql").exists() else None
    if not bindir or os.geteuid() != 0:
        return None
    d = Path(tempfile.mkdtemp(prefix="pgtest-")); shutil.chown(d, "postgres")
    def run(*a): return subprocess.run(["runuser", "-u", "postgres", "--", *a], capture_output=True, text=True, timeout=120)
    if run(str(bindir / "initdb"), "-D", str(d / "data"), "-A", "trust").returncode:
        return None
    port = 54329
    if run(str(bindir / "pg_ctl"), "-D", str(d / "data"), "-o", f"-p {port} -k {d}", "-l", str(d / "log"), "-w", "start").returncode:
        return None
    return d, bindir, port, run


class PostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import pg8000  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("pg8000 not installed")
        cls.pg = start_postgres()
        if not cls.pg:
            raise unittest.SkipTest("no local PostgreSQL available")

    @classmethod
    def tearDownClass(cls):
        d, bindir, port, run = cls.pg
        run(str(bindir / "pg_ctl"), "-D", str(d / "data"), "-m", "immediate", "stop"); shutil.rmtree(d, ignore_errors=True)

    def test_same_guarantees_on_postgres(self):
        port = self.pg[2]
        store = OutreachStore.open(f"postgresql://postgres@127.0.0.1:{port}/postgres?sslmode=disable")
        pid, p = prospect_row(store)
        self.assertIsNone(store.add_prospect({"kind": "local", "name": "Dup", "source": "osm", "source_ref": p["email"], "email": "z@z.org"}))   # same source ref
        self.assertIsNone(store.add_prospect({"kind": "local", "name": "Dup2", "source": "x", "source_ref": "2", "email": "other@bistro.example.org"}))
        mid = store.queue_message(pid, "initial", 0, "s", "t", "h", "<a@x>", None, "template", NOW)
        self.assertIsNone(store.queue_message(pid, "initial", 0, "s", "t", "h", "<a2@x>", None, "template", NOW))
        results = []
        ts = [threading.Thread(target=lambda: results.append(store.claim_for_send(mid, NOW))) for _ in range(1)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(results, [True]); self.assertFalse(store.claim_for_send(mid, NOW))
        store.set_meta("k", {"a": 1}); store.set_meta("k", {"a": 2}); self.assertEqual(store.get_meta("k"), {"a": 2})
        store.opt_out("owner@bistro.example.org", "t", NOW); self.assertTrue(store.is_opted_out("owner@bistro.example.org"))
        self.assertEqual(store.sent_today("2026-12-18"), 0)


if __name__ == "__main__":
    unittest.main()
