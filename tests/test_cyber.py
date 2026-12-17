import datetime as dt
import json
import shutil
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from amala.config import load_config
from amala.cyber import advisories as adv
from amala.cyber import posture, static
from amala.departments import cyber_ops
from amala.execlog import ExecLog
from amala.providers import Chain
from amala.runner import run_slot
from amala.scheduler import Slot, slot_instant
from amala.state import State

NOW = dt.datetime(2026, 12, 18, 6, 35, tzinfo=dt.timezone.utc)
FAKE_AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
BAD_PY = '''
import subprocess, pickle, yaml, hashlib, requests, os, tempfile
def a(user, cur, req):
    eval(user)
    subprocess.run("ls " + user, shell=True)
    pickle.loads(user)
    yaml.load(user)
    hashlib.md5(user)
    requests.get("https://x", verify=False)
    cur.execute(f"select * from t where n = {user}")
    cur.execute("select * from t where n = %s", (user,))
    cur.execute("select 1")
    eval("1+1")
    subprocess.run(["ls", user])
    yaml.load(user, Loader=yaml.SafeLoader)
    tempfile.mktemp()
app.run(debug=True)
'''
BAD_WF = '''name: ci
on: pull_request_target
jobs:
  b:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha }}
      - uses: some/action@v1
      - run: echo "${{ github.event.pull_request.title }}"
      - run: |
          echo hello
          echo ${{ secrets.TOKEN }}
          echo "${{ github.head_ref }}"
      - name: ok
        env:
          T: ${{ github.event.pull_request.title }}
        run: echo "$T"
'''


class StaticTests(unittest.TestCase):
    def test_python_rules_flag_dangerous_calls_only(self):
        titles = [f["title"] for f in static.scan_python("o/r", "app.py", BAD_PY)]
        for expect in ("Dynamic eval() call", "subprocess with shell=True", "pickle.loads can execute code from untrusted data", "yaml.load without a safe Loader",
                       "Weak hash md5", "TLS certificate verification disabled (verify=False)", "SQL statement built with string formatting",
                       "Web app started with debug=True", "tempfile.mktemp is race-prone"):
            self.assertIn(expect, titles)
        self.assertEqual(sum(t == "SQL statement built with string formatting" for t in titles), 1)   # parameterised queries are fine
        self.assertEqual(sum(t == "Dynamic eval() call" for t in titles), 1)                         # eval of a constant is fine
        self.assertEqual(sum(t == "yaml.load without a safe Loader" for t in titles), 1)
        f = next(f for f in static.scan_python("o/r", "app.py", BAD_PY) if "shell=True" in f["title"])
        self.assertEqual(f["severity"], "high"); self.assertIn("argument list", f["detail"])

    def test_test_files_are_downgraded_and_syntax_errors_ignored(self):
        self.assertTrue(all(f["severity"] == "low" for f in static.scan_python("o/r", "tests/test_x.py", "eval(x)\n")))
        self.assertEqual(static.scan_python("o/r", "bad.py", "def (:"), [])

    def test_js_rules(self):
        js = "el.innerHTML = user;\nconst x = eval(s);\n// eval(commented)\nconst y = {rejectUnauthorized: false};\nchild_process.exec(`ls ${dir}`);\nel.textContent = ok;\nmyeval(1)\n"
        titles = [f["title"] for f in static.scan_js("o/r", "a.js", js)]
        self.assertEqual(len(titles), 4); self.assertNotIn("commented", json.dumps(titles))

    def test_workflow_rules(self):
        out = static.scan_workflow("o/r", ".github/workflows/ci.yml", BAD_WF)
        titles = [f["title"] for f in out]
        self.assertEqual(sum("script injection" in t for t in titles), 2)                      # title in run, head_ref in run block; env-passed one is safe
        self.assertTrue(any("Secret expanded" in t for t in titles))
        self.assertTrue(any("pull_request_target checks out" in t for t in titles))
        self.assertTrue(any("not pinned" in t and t.startswith("1 ") for t in titles))        # actions/* exempt, some/action flagged
        self.assertTrue(any("does not declare permissions" in t for t in titles))
        safe = "name: ok\non: push\npermissions:\n  contents: read\njobs:\n  j:\n    steps:\n      - uses: actions/checkout@v4\n      - run: echo hi\n"
        self.assertEqual(static.scan_workflow("o/r", "w.yml", safe), [])


class AdvisoryTests(unittest.TestCase):
    def test_audit_uses_advisory_severity_and_fixed_version(self):
        def post(url, payload):
            return {"results": [{"vulns": [{"id": "GHSA-1"}, {"id": "GHSA-2"}]}, {}]}
        def get(url, *a):
            return {"GHSA-1": {"database_specific": {"severity": "CRITICAL"}, "affected": [{"package": {"name": "lodash", "ecosystem": "npm"},
                                                                                              "ranges": [{"events": [{"introduced": "0"}, {"fixed": "4.17.21"}]}]}]},
                    "GHSA-2": {"database_specific": {"severity": "LOW"}}}[url.rsplit("/", 1)[1]]
        found, status = adv.audit_dependencies("o/r", [("npm", "lodash", "4.17.0"), ("npm", "ok", "1.0.0")], post, get)
        self.assertEqual(status, "OK"); self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["severity"], "high"); self.assertIn("Upgrade lodash from 4.17.0 to 4.17.21", found[0]["detail"])

    def test_lookup_failure_is_unavailable_never_clean(self):
        def post(url, payload): raise urllib.error.URLError("down")
        self.assertEqual(adv.audit_dependencies("o/r", [("npm", "a", "1")], post, post), ([], "UNAVAILABLE"))
        self.assertEqual(adv.audit_dependencies("o/r", [], post, post), ([], "NO_DEPENDENCIES"))

    def test_intel_matching_is_exact_for_advisories_and_labelled_possible_for_kev(self):
        a = [{"id": "GHSA-9", "severity": "critical", "summary": "s", "url": "u", "packages": [("npm", "hono"), ("PyPI", "other")]}]
        k = [{"cve": "CVE-1", "vendor": "Django", "product": "Django", "name": "n", "url": "u"}]
        rows = adv.match_intel(a, k, {"o/r": [("npm", "hono", "4.0"), ("PyPI", "django", "5.0"), ("npm", "dj", "1")]})
        self.assertEqual({(r["kind"], r["package"]) for r in rows}, {("exact", "hono"), ("possible", "django")})

    def test_recent_filters_by_date(self):
        def get(url, payload=None, headers=None):
            return [{"ghsa_id": "G1", "published_at": "2026-12-15T00:00:00Z", "summary": "new", "html_url": "u", "vulnerabilities": [{"package": {"ecosystem": "pip", "name": "x"}}]},
                    {"ghsa_id": "G0", "published_at": "2026-01-01T00:00:00Z", "summary": "old", "html_url": "u", "vulnerabilities": []}]
        out = adv.recent_advisories(get, None, NOW, 14)
        self.assertEqual({a["id"] for a in out}, {"G1"}); self.assertEqual(out[0]["packages"], [("PyPI", "x")])


class PostureTests(unittest.TestCase):
    T = {"o/site": "https://site.example.org/"}

    def test_scope_guard(self):
        for bad in ("https://other.example.org/", "http://127.0.0.1/", "https://10.0.0.5/"):
            with self.assertRaises(posture.ScopeError):
                posture.assert_authorized(bad, {"x": bad} if "10." in bad or "127." in bad else self.T)
        self.assertEqual(posture.assert_authorized("https://site.example.org/", self.T), "site.example.org")

    def test_findings_for_missing_headers_http_and_tls(self):
        fetch = lambda url: {"status": 200, "headers": {"x-content-type-options": "nosniff"}, "final_url": url}
        found, info = posture.check_target("o/site", "https://site.example.org/", self.T, NOW, fetch,
                                           lambda h: {"status": 200, "location": ""}, lambda h: {"not_after": "Dec 25 00:00:00 2026 GMT", "version": "TLSv1.3"})
        titles = [f["title"] for f in found]
        self.assertIn("Missing HSTS header", titles); self.assertNotIn("Missing X-Content-Type-Options", titles)
        self.assertIn("Plain HTTP is not redirected to HTTPS", titles); self.assertTrue(any("expires in 6 days" in t for t in titles))

    def test_healthy_target_has_no_findings_and_unreachable_is_high(self):
        hdrs = {h[0]: "x" for h in posture.HEADERS}
        ok, _ = posture.check_target("o/site", "https://site.example.org/", self.T, NOW, lambda u: {"status": 200, "headers": hdrs, "final_url": u},
                                     lambda h: {"status": 301, "location": "https://site.example.org/"}, lambda h: {"not_after": "Dec 25 00:00:00 2027 GMT", "version": "TLSv1.3"})
        self.assertEqual(ok, [])
        def boom(u): raise OSError("x")
        bad, _ = posture.check_target("o/site", "https://site.example.org/", self.T, NOW, boom)
        self.assertEqual(bad[0]["severity"], "high")


def make_repo(dest: Path, name="o/shop"):
    dest.mkdir(parents=True)
    (dest / "app.py").write_text(BAD_PY)
    (dest / "secrets.py").write_text(f'KEY = "{FAKE_AWS}"\n')
    (dest / "requirements.txt").write_text("django==3.0.0\n")
    (dest / ".github/workflows").mkdir(parents=True)
    (dest / ".github/workflows/ci.yml").write_text(BAD_WF)


class DepartmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = load_config(state_dir=self.tmp / "s"); self.state = State(self.cfg.state_dir); self.log = ExecLog(self.state, echo=False)
        self.repo = self.tmp / "repo"; (self.repo / "config").mkdir(parents=True)
        cfg = json.loads((Path(__file__).resolve().parents[1] / "config/cyber.json").read_text())
        cfg.update(owners=["o"], authorized_targets={"o/shop": "https://shop.example.org/"}, max_repos_per_run=2)
        (self.repo / "config/cyber.json").write_text(json.dumps(cfg))
        self.cloned = []
        self.osv_down = False
        def clone(repo, dest, token): self.cloned.append((repo, token)); make_repo(dest)
        def gh(method, path, body=None, token=None):
            return [{"full_name": "o/shop", "fork": False, "archived": False}, {"full_name": "o/other", "fork": False, "archived": False}]
        def http(url, payload=None, headers=None, timeout=30):
            if self.osv_down: raise urllib.error.URLError("down")
            if "querybatch" in url: return {"results": [{"vulns": [{"id": "GHSA-1"}]}]}
            if "/vulns/" in url: return {"database_specific": {"severity": "HIGH"}, "affected": [{"package": {"name": "django", "ecosystem": "PyPI"}, "ranges": [{"events": [{"fixed": "3.0.5"}]}]}]}
            if "api.github.com/advisories" in url:
                return [{"ghsa_id": "GHSA-77", "published_at": "2026-12-16T00:00:00Z", "summary": "django bug", "html_url": "https://github.com/advisories/GHSA-77",
                         "vulnerabilities": [{"package": {"ecosystem": "pip", "name": "Django"}}]}] if "critical" in url else []
            return {"vulnerabilities": [{"cveID": "CVE-2026-1", "vendorProject": "Acme", "product": "Widget", "vulnerabilityName": "RCE", "dateAdded": "2026-12-16", "requiredAction": "patch"}]}
        posture_fake = lambda repo, url, auth, now: ([posture.finding("o/shop", "deployment-security", "medium", "Missing HSTS header", "Add HSTS", url)], {"url": url, "status": 200})
        for p in (mock.patch.object(cyber_ops, "CLONE", clone), mock.patch.object(cyber_ops, "GH_API", gh), mock.patch.object(cyber_ops, "HTTP", http),
                  mock.patch.object(cyber_ops, "POSTURE", posture_fake)):
            p.start(); self.addCleanup(p.stop)

    def go(self, dept, day=18, hour="00:00"):
        slot = Slot(self.cfg.departments[dept], slot_instant(dt.date(2026, 12, day), hour))
        return run_slot(self.cfg, self.state, Chain([], state=self.state), slot, self.log, repo=self.repo, now=dt.datetime(2026, 12, day, 6, 35, tzinfo=dt.timezone.utc))

    def test_configuration(self):
        for d, t in (("cyber_night", "00:00"), ("cyber_day", "12:00")):
            dep = self.cfg.departments[d]; self.assertEqual((dep.ist_time, dep.github_account, dep.enabled, dep.module), (t, "amala", True, "cyber_ops"))

    def test_night_shift_supply_chain_report(self):
        job = self.go("cyber_night")
        self.assertEqual(job["status"], "COMPLETED", job["error"])
        report = (self.repo / "security/reports/2026-12-18-night.md").read_text()
        self.assertIn("Upgrade django from 3.0.0 to 3.0.5", report); self.assertIn("script injection", report)
        self.assertIn("Sensitive findings (counts only, details withheld): **2**", report)
        self.assertNotIn(FAKE_AWS, report); self.assertNotIn("secrets.py", report)           # secrets: count only, no value, no location
        self.assertNotIn("eval()", report)                                                   # static analysis belongs to the day shift
        self.assertTrue(all(tok is None for _, tok in self.cloned))                         # public clones carry no credentials
        mem = json.loads((self.repo / "security/findings.json").read_text())
        self.assertNotIn(FAKE_AWS, json.dumps(mem)); self.assertIn("(withheld)", json.dumps(mem))
        self.assertEqual(json.loads((self.repo / ".amala-run/commits.json").read_text())[0]["account"], "amala")

    def test_day_shift_static_posture_and_intel(self):
        job = self.go("cyber_day", hour="12:00")
        self.assertEqual(job["status"], "COMPLETED", job["error"])
        report = (self.repo / "security/reports/2026-12-18-day.md").read_text()
        self.assertIn("Dynamic eval() call", report); self.assertIn("SQL statement built with string formatting", report)
        self.assertIn("Missing HSTS header", report); self.assertIn("GHSA-77", report); self.assertIn("CVE-2026-1", report)
        self.assertIn("affects Django", report)                                              # exact dependency match from threat intel
        self.assertNotIn("Vulnerable dependency", report)                                    # night-shift check

    def test_rotation_and_resolution_tracking(self):
        self.go("cyber_night", 18)
        self.assertEqual(sorted(json.loads((self.repo / "security/findings.json").read_text())["last_inspected"]["night"]), ["o/other", "o/shop"])
        mem_before = json.loads((self.repo / "security/findings.json").read_text())
        n_open = len(mem_before["open"])
        def clone(repo, dest, token): make_repo(dest); (dest / "secrets.py").unlink()
        with mock.patch.object(cyber_ops, "CLONE", clone):
            self.go("cyber_night", 19)
        mem = json.loads((self.repo / "security/findings.json").read_text())
        self.assertLess(len(mem["open"]), n_open); self.assertTrue(any(r["title"] == "(withheld)" for r in mem["resolved"]))
        self.assertIn("resolved", (self.repo / "security/reports/2026-12-19-night.md").read_text())

    def test_osv_outage_is_partial_not_clean(self):
        self.osv_down = True
        job = self.go("cyber_night")
        self.assertEqual(job["status"], "PARTIALLY_COMPLETED")

    def test_no_repos_clonable_fails_and_no_repos_listed_blocks(self):
        def clone(repo, dest, token): raise RuntimeError("x")
        with mock.patch.object(cyber_ops, "CLONE", clone):
            self.assertEqual(self.go("cyber_night")["status"], "FAILED")
        with mock.patch.object(cyber_ops, "GH_API", lambda *a, **k: []):
            self.assertEqual(self.go("cyber_night", 19)["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
