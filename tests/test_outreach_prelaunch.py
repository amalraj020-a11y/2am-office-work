import json
import os
import re
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from amala.outreach import selftest
from amala.outreach.inbox import fetch_imap
from amala.outreach.mailer import Outgoing, SmtpProvider
from amala.privacy import audit_state_dir
from tests.test_outreach_core import FakeSmtpServer

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config/outreach.json").read_text())
CFG["sender"]["postal_address"] = "12 Anna Salai, Nagercoil, Tamil Nadu 629001, India"
TEST = "owner.test@multimax-test.example"
ENV = {"OUTREACH_TEST_EMAIL": TEST, "OUTREACH_FROM_EMAIL": "amala@multimax-test.example", "OUTREACH_REPLY_TO": "replies@multimax-test.example"}


def reply_raw(srv, text, subject="Re: hello"):
    sent = srv.received[-1]
    mid = re.search(r"(?is)\nmessage-id:\s*(<[^>]+>)", sent if isinstance(sent, str) else sent.decode() if isinstance(sent, bytes) else str(sent)).group(1)
    return f"From: {TEST}\r\nTo: amala@multimax-test.example\r\nSubject: {subject}\r\nMessage-ID: <reply-{len(text)}@t>\r\nIn-Reply-To: {mid}\r\n\r\n{text}\r\n".encode()


class PreLaunch(unittest.TestCase):
    def setUp(self):
        self.srv = FakeSmtpServer(); self.addCleanup(self.srv.close)

    def run_dept(self, dept, imap=None, **kw):
        return selftest.run_selftest(CFG, {**ENV, **kw.pop("env", {})}, dept, chain=None, provider=self.srv.provider(), imap_fetch=imap, **kw)

    def test_all_four_departments_pass_independently(self):
        for dept in ("bizdev_am", "localweb_am", "bizdev_pm", "localweb_pm"):
            n = len(self.srv.received)
            rep = self.run_dept(dept)
            self.assertEqual(rep.failed, [], f"{dept}: {rep.text()}")
            self.assertEqual(len(self.srv.received), n + 1, dept)

    def test_message_is_html_with_attachment_replyto_unsubscribe_and_only_goes_to_test_address(self):
        rep = self.run_dept("localweb_am")
        raw = self.srv.received[-1]
        raw = raw if isinstance(raw, str) else raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
        self.assertIn("text/html", raw); self.assertIn("demo-preview.html", raw); self.assertIn("Reply-To: replies@multimax-test.example", raw)
        self.assertIn("List-Unsubscribe", raw); self.assertIn("[TEST", raw)
        self.assertEqual(set(self.srv.rcpts), {TEST})
        self.assertFalse(rep.failed)

    def test_missing_credentials_block_sending_safely(self):
        for env in ({"OUTREACH_TEST_EMAIL": TEST}, {"OUTREACH_FROM_EMAIL": "a@b.example"}, {}):
            rep = selftest.run_selftest(CFG, env, "bizdev_am", provider=None)
            self.assertTrue(any(n == "end-to-end send" and s == "SKIPPED" for n, s, _ in rep.rows)); self.assertEqual(self.srv.received, [])
        rep = selftest.run_selftest(CFG, {"OUTREACH_TEST_EMAIL": TEST, "OUTREACH_FROM_EMAIL": "a@b.example"}, "bizdev_am", provider=None)
        self.assertTrue(rep.failed)    # missing provider is reported as a failure of the setup, never silently passed

    def test_guard_refuses_other_recipients_even_if_asked(self):
        g = selftest.TestRecipientGuard(self.srv.provider(), TEST)
        o = Outgoing(to="client@business.example", subject="s", text="t", html="<p>t</p>", message_id="<x@y>", sender_email="amala@multimax-test.example")
        self.assertEqual(g.send(o).outcome, "CONFIG"); self.assertEqual(self.srv.received, [])

    def test_reply_and_optout_detection(self):
        holder = {}
        def imap(env, days):
            return [reply_raw(self.srv, holder["text"])] if holder.get("text") and self.srv.received else []
        holder["text"] = "Yes please call me, interested."
        rep = self.run_dept("localweb_am", imap=imap, wait_minutes=0)
        self.assertTrue(any("reply detected" in n and s == "PASS" for n, s, _ in rep.rows), rep.text())
        self.srv.received.clear(); holder["text"] = "unsubscribe"
        rep = self.run_dept("bizdev_am", imap=imap, wait_minutes=0)
        self.assertTrue(any("reply detected" in n and "opt_outs=1" in d for n, s, d in rep.rows), rep.text())

    def test_no_reply_is_skipped_not_passed(self):
        rep = self.run_dept("localweb_am", imap=lambda e, d: [], wait_minutes=0)
        self.assertTrue(any("reply detected" in n and s == "SKIPPED" for n, s, _ in rep.rows))

    def test_selftest_report_never_contains_addresses(self):
        rep = self.run_dept("localweb_am")
        self.assertNotIn(TEST, rep.text()); self.assertNotIn("@", rep.text().replace("(OUTREACH_TEST_EMAIL)", ""))

    def test_pages_check(self):
        ok = lambda url, *a, **k: (b"<p>amala-pages-canary-ok</p>", url)
        self.assertTrue(selftest.pages_check(CFG, ok)[0])
        def nf(url, *a, **k): raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        good, detail = selftest.pages_check(CFG, nf); self.assertFalse(good); self.assertIn("404", detail)
        self.assertTrue((ROOT / "docs/demos/_canary/index.html").read_text().count("amala-pages-canary-ok"))

    def test_preflight_lists_every_missing_item_and_leaks_no_secret(self):
        rep = selftest.preflight({**CFG, "sender": {**CFG["sender"], "postal_address": ""}}, {"OUTREACH_SMTP_PASS": "supersecret"}, lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
        names = " | ".join(n for n, s, _ in rep.rows if s == "FAIL")
        for needle in ("AMALA_PRIVATE_STORE", "email provider", "IMAP", "sender identity", "OUTREACH_TEST_EMAIL", "GitHub Pages"):
            self.assertIn(needle, names)
        self.assertNotIn("supersecret", rep.text())

    def test_public_state_audit_rejects_private_client_data(self):
        d = Path(tempfile.mkdtemp()); (d / "logs").mkdir()
        (d / "logs" / "a.log").write_text("sent to owner@bistro.example.org"); self.assertTrue(audit_state_dir(d))
        (d / "logs" / "a.log").write_text("5 discovered, 3 accepted"); self.assertFalse(audit_state_dir(d))

    def test_preflight_live_flag_is_reported_and_defaults_to_disabled(self):
        down = lambda *a, **k: (_ for _ in ()).throw(OSError("x"))
        self.assertIn("DISABLED", selftest.preflight(CFG, {}, down).rows[0][0])
        self.assertIn("ENABLED", selftest.preflight(CFG, {"AMALA_OUTREACH_MODE": "live"}, down).rows[0][0])

    def test_dns_auth_reports_each_record(self):
        zone = {("multimax.example", "MX"): ["10 mx"], ("multimax.example", "TXT"): ['"v=spf1 include:x ~all"'],
                ("_dmarc.multimax.example", "TXT"): ['"v=DMARC1; p=none"'], ("s1._domainkey.multimax.example", "TXT"): ['"k=rsa; p=abc"']}
        def http(url, *a, **k):
            q = dict(x.split("=") for x in url.split("?")[1].split("&"))
            ans = [{"data": d} for d in zone.get((q["name"], q["type"]), [])]
            return json.dumps({"Answer": ans}).encode(), url
        got = {n: ok for n, ok, _ in selftest.dns_auth("multimax.example", http)}
        self.assertTrue(all(got.values()), got)
        del zone[("_dmarc.multimax.example", "TXT")]; del zone[("s1._domainkey.multimax.example", "TXT")]
        got = {n: (ok, d) for n, ok, d in selftest.dns_auth("multimax.example", http)}
        self.assertFalse(got["DNS: DMARC record"][0]); self.assertIn("_dmarc.multimax.example", got["DNS: DMARC record"][1])
        self.assertFalse(got["DNS: DKIM record"][0])

    def test_preflight_checks_real_connections_without_sending(self):
        srv = self.srv; port = srv.srv.server_address[1]
        env = {**ENV, "OUTREACH_SMTP_HOST": "127.0.0.1", "OUTREACH_SMTP_PORT": str(port), "OUTREACH_SMTP_USER": "u", "OUTREACH_SMTP_PASS": "p", "OUTREACH_SMTP_SECURITY": "none",
               "AMALA_PRIVATE_STORE": "sqlite::memory:"}
        ok, d = selftest.smtp_login_check(env); self.assertTrue(ok, d); self.assertEqual(srv.received, [])
        srv.auth_ok = False
        ok, d = selftest.smtp_login_check(env); self.assertFalse(ok); self.assertNotIn("p", d.split(":")[0])
        class Bad:
            def login(self, u, p): raise OSError("auth")
        self.assertFalse(selftest.imap_login_check({"OUTREACH_IMAP_HOST": "h", "OUTREACH_IMAP_USER": "u", "OUTREACH_IMAP_PASS": "p"}, lambda h: Bad())[0])
        class Good:
            def login(self, u, p): pass
            def select(self, *a, **k): self.ro = k.get("readonly") or (len(a) > 1 and a[1]); return "OK", []
            def logout(self): pass
        self.assertTrue(selftest.imap_login_check({"OUTREACH_IMAP_HOST": "h", "OUTREACH_IMAP_USER": "u", "OUTREACH_IMAP_PASS": "p"}, lambda h: Good())[0])
        rep = selftest.preflight(CFG, env, lambda *a, **k: (b'{"Answer": []}', "u"))
        row = {n: (s, d) for n, s, d in rep.rows}
        self.assertEqual(row["private database connection"][0], "PASS"); self.assertIn("schema version 2/2", row["private database connection"][1])

    def test_scheduler_uses_gated_auto_mode_never_the_repo_variable(self):
        wf = (ROOT / ".github/workflows/amala-scheduler.yml").read_text()
        self.assertIn("AMALA_OUTREACH_MODE: auto", wf); self.assertNotIn("vars.AMALA_OUTREACH_MODE", wf); self.assertNotIn("AMALA_OUTREACH_MODE: live", wf)


if __name__ == "__main__":
    unittest.main()


class DkimProviderSigningTests(unittest.TestCase):
    """A domain whose mail is submitted through its OWN provider (smtp.gmail.com for gmail.com) is DKIM-signed by that
    provider, with rotating selectors we cannot guess. A third-party relay is NOT covered and still needs a published key."""

    def test_own_provider_counts_as_signed(self):
        self.assertTrue(selftest.submits_through_own_provider("gmail.com", "smtp.gmail.com"))
        self.assertTrue(selftest.submits_through_own_provider("gmail.com", "SMTP.GMAIL.COM."))

    def test_third_party_relay_is_not_covered(self):
        for host in ("smtp-relay.brevo.com", "smtp.zoho.com", "smtp.resend.com", "smtp.gmail.com.evil.net"):
            self.assertFalse(selftest.submits_through_own_provider("multimax.in", host), host)

    def test_missing_host_is_not_covered(self):
        self.assertFalse(selftest.submits_through_own_provider("gmail.com", ""))
        self.assertFalse(selftest.submits_through_own_provider("gmail.com", None))
