import unittest

from amala.outreach import compose, discovery


def _dns_ok(url, *a, **k):
    return b'{"Answer": [{"type": 15}]}', "application/json"


class AddressRules(unittest.TestCase):
    def p(self, email, website="https://bistro.example.org/"):
        return {"email": email, "kind": "local", "website": website, "email_evidence": "published in OpenStreetMap node/1"}

    def test_role_inbox_rejected(self):
        for local in ("hr", "support", "feedback", "careers"):
            ok, why = discovery.verify_contact(self.p(f"{local}@bistro.example.org"), {"reachable": True, "emails": []}, _dns_ok)
            self.assertFalse(ok, local); self.assertIn("role inbox", why)

    def test_dead_website_same_domain_rejected(self):
        ok, why = discovery.verify_contact(self.p("info@bistro.example.org"), {"reachable": False, "emails": []}, _dns_ok)
        self.assertFalse(ok); self.assertIn("does not load", why)

    def test_freemail_with_dead_website_still_allowed(self):
        ok, _ = discovery.verify_contact(self.p("bistro@gmail.com"), {"reachable": False, "emails": []}, _dns_ok)
        self.assertTrue(ok)

    def test_live_site_info_inbox_allowed(self):
        ok, _ = discovery.verify_contact(self.p("info@bistro.example.org"), {"reachable": True, "emails": []}, _dns_ok)
        self.assertTrue(ok)

    def test_alarm_subjects_flagged(self):
        for s in ("Website not loading", "Pokeatery website access", "Website loading issue"):
            self.assertTrue(compose.ALARM_SUBJECT.search(s), s)
        self.assertFalse(compose.ALARM_SUBJECT.search("A website concept for Pokeatery"))


if __name__ == "__main__":
    unittest.main()
