import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amala.config import load_config
from amala.departments import qa_maintenance as qa
from amala.execlog import ExecLog
from amala.providers import Chain
from amala.qa import checks, fixes, github, osv
from amala.runner import run_slot
from amala.scheduler import Slot
from amala.state import State
from amala.timeutil import slot_instant

FAKE_AWS = "AKIA" + "ABCDEFGHIJKLMNOP"          # built at runtime: this test file must not itself look like a leak
FAKE_PASSWORD = "hunter2" + "hunter2hunter2"


def make_fixture(root: Path) -> None:
    (root / "web").mkdir(parents=True)
    (root / "web/index.html").write_text('<html><head><title>Shop</title></head><body><img src="logo.png"><a href="missing.html">x</a>'
                                         '<a href="about.html">ok</a><a href="https://example.org">ext</a></body></html>')
    (root / "web/about.html").write_text('<html><head><meta name="viewport" content="width=device-width"><title>About</title></head><body></body></html>')
    (root / "app.py").write_text("def broken(:\n    pass\n")
    (root / "good.py").write_text("print('ok')\n")
    (root / "data.json").write_text("{not json")
    (root / "requirements.txt").write_text("flask==0.12.0\nrequests>=2\n# comment\n")
    (root / "config.py").write_text(f'AWS_KEY = "{FAKE_AWS}"\nPASSWORD = "{FAKE_PASSWORD}"\nAPI_KEY = os.environ["API_KEY"]\nTOKEN = "your_token_here_please"\n')
    (root / ".env").write_text("SECRET=abc\n")
    (root / "node_modules").mkdir(); (root / "node_modules/x.py").write_text("def broken(:\n")  # must be skipped


class ChecksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        make_fixture(self.tmp)
        self.findings = checks.scan_repo("o/r", self.tmp)
        self.titles = [f["title"] for f in self.findings]

    def test_expected_defects_found(self):
        joined = " | ".join(self.titles)
        for needle in ("no viewport meta", "Broken local reference: missing.html", "image(s) without alt", "Python syntax error", "Invalid JSON", "No README", "No LICENSE"):
            self.assertIn(needle, joined)
        self.assertNotIn("about.html", joined)            # valid page, valid link: no false positive
        self.assertEqual(sum("syntax" in t for t in self.titles), 1)  # node_modules skipped

    def test_secrets_flagged_sensitive_without_values_and_placeholders_ignored(self):
        sens = [f for f in self.findings if f["sensitive"]]
        kinds = " ".join(f["title"] for f in sens)
        self.assertIn("AWS access key", kinds); self.assertIn("Hard-coded credential", kinds); self.assertIn("Environment file", kinds)
        self.assertEqual(len([f for f in sens if f["path"] == "config.py"]), 2)   # env lookup + "your_token_here" ignored
        blob = json.dumps(self.findings)
        self.assertNotIn(FAKE_AWS, blob); self.assertNotIn(FAKE_PASSWORD, blob)

    def test_dependency_parsing_only_exact_pins(self):
        self.assertEqual(checks.parse_deps(self.tmp), [("PyPI", "flask", "0.12.0")])

    def test_osv_reports_vulns_and_never_claims_clean_when_unavailable(self):
        deps = checks.parse_deps(self.tmp)
        found, status = osv.vulnerable_dependencies("o/r", deps, lambda url, body: {"results": [{"vulns": [{"id": "GHSA-1"}]}]})
        self.assertEqual(status, "OK"); self.assertIn("flask==0.12.0", found[0]["title"])
        def boom(url, body): raise OSError("offline")
        found, status = osv.vulnerable_dependencies("o/r", deps, boom)
        self.assertEqual(found, []); self.assertTrue(status.startswith("UNAVAILABLE"))

    def test_known_false_positives_are_not_flagged(self):
        t = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, t, True)
        (t / "README.md").write_text("x"); (t / "LICENSE").write_text("x"); (t / ".gitignore").write_text("x")
        (t / "index.html").write_text('<html><head><meta name="viewport" content="a"><title>t</title></head><body>'
                                      '<script type="module" src="/src/main.tsx"></script><link href="/vite.svg"><script src="flutter_bootstrap.js"></script></body></html>')
        (t / "tsconfig.json").write_text('{\n // comments are legal in tsconfig\n "a": 1,\n}')
        (t / "out").mkdir(); (t / "out/bad.json").write_text("{x"); (t / "App.worktrees").mkdir(); (t / "App.worktrees/bad.py").write_text("def x(:\n")
        titles = [f["title"] for f in checks.scan_repo("o/r", t)]
        self.assertEqual([x for x in titles if "Broken" in x or "Invalid JSON" in x or "syntax" in x], [])
        self.assertTrue(any("worktree directory committed" in x for x in titles))

    def test_fingerprints_never_look_like_phone_numbers(self):
        from amala import privacy
        for i in range(2000):
            f = checks.fp("o/r", "c", f"t{i}")
            self.assertTrue(f[0].isalpha()); self.assertEqual(privacy.scan_text(f"- `{f}`: NOT_FILED"), [])
        self.assertEqual(privacy.scan_text("- `f9872838902`: NOT_FILED"), [])   # the letter prefix makes the colliding hash safe
        self.assertEqual(privacy.scan_text("- `9872838902`: NOT_FILED"), ["phone-like number"])  # a bare mobile-looking number is still flagged

    def test_safe_fix_adds_viewport_and_finding_disappears(self):
        self.assertEqual(fixes.apply_safe_fixes(self.tmp), {"viewport": ["web/index.html"]})
        after = [f["title"] for f in checks.scan_repo("o/r", self.tmp)]
        self.assertFalse(any("viewport" in t for t in after))
        self.assertEqual(fixes.apply_safe_fixes(self.tmp), {})   # idempotent


class GitHubTests(unittest.TestCase):
    def test_issue_dedupe_by_marker(self):
        calls = []
        def api(method, path, body=None, token=None):
            calls.append((method, path))
            if method == "GET": return [{"html_url": "https://x/1", "body": "text <!-- amala-qa:abc -->"}]
            return {"html_url": "https://x/2"}
        self.assertEqual(github.file_issue("o/r", "t", "b", "amala-qa:abc", "tok", api), ("ALREADY_OPEN", "https://x/1"))
        self.assertEqual(github.file_issue("o/r", "t", "b", "amala-qa:new", "tok", api), ("CREATED", "https://x/2"))
        self.assertEqual([c[0] for c in calls], ["GET", "GET", "POST"])


class QADepartmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = load_config(state_dir=self.tmp / "s"); self.state = State(self.cfg.state_dir); self.log = ExecLog(self.state, echo=False)
        self.repo = self.tmp / "repo"; (self.repo / "config").mkdir(parents=True)
        (self.repo / "config/qa.json").write_text(json.dumps({"owners": ["o"], "extra_repos": ["o/shop"], "exclude": [], "autofix_repos": [],
                                                              "deployments": {"o/shop": "https://shop.test/"}, "file_issues": True,
                                                              "max_repos_per_run": 2, "run_tests_for": [], "slow_response_seconds": 4}))
        self.issues = []
        def clone(repo, dest, token): make_fixture(dest)
        def gh(method, path, body=None, token=None):
            if path.startswith("/users/"): return [{"full_name": "o/shop", "fork": False, "archived": False}, {"full_name": "o/forked", "fork": True, "archived": False},
                                                   {"full_name": "o/other", "fork": False, "archived": False}]
            if "/actions/runs" in path: return {"workflow_runs": [{"conclusion": "failure", "name": "CI", "html_url": "https://x/run"}]}
            if method == "GET": return []
            self.issues.append(body["title"]); return {"html_url": f"https://x/i{len(self.issues)}"}
        patches = [mock.patch.object(qa, "CLONE", clone), mock.patch.object(qa, "GH_API", gh),
                   mock.patch.object(qa, "CHECK_URL", lambda url, timeout=10: {"ok": False, "status": 503, "seconds": 0.4}),
                   mock.patch.object(qa, "OSV_POST", lambda url, body: {"results": [{"vulns": [{"id": "GHSA-9"}]}]})]
        for p in patches: p.start(); self.addCleanup(p.stop)

    def run_dept(self, now="2026-12-18T09:35:00+00:00"):
        slot = Slot(self.cfg.departments["qa_maintenance"], slot_instant(dt.date(2026, 12, 18), "15:00"))
        return run_slot(self.cfg, self.state, Chain([], state=self.state), slot, self.log, repo=self.repo, now=dt.datetime.fromisoformat(now))

    def test_account_and_schedule(self):
        d = self.cfg.departments["qa_maintenance"]
        self.assertEqual((d.ist_time, d.github_account, d.enabled), ("15:00", "raj", True))

    def test_report_without_token_withholds_sensitive_and_does_not_file_issues(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RAJ_GITHUB_TOKEN", None)
            job = self.run_dept()
        self.assertEqual(job["status"], "COMPLETED")
        result = json.loads(job["result"])
        self.assertGreater(result["sensitive_withheld"], 0); self.assertEqual(result["counts"]["high"] > 0, True)
        report = (self.repo / "qa/reports/2026-12-18.md").read_text()
        self.assertIn("Deployment https://shop.test/: DOWN", report); self.assertIn("Latest GitHub Actions run failed: CI", report)
        everything = report + job["result"] + (self.repo / "qa/findings.json").read_text()
        for secret in (FAKE_AWS, FAKE_PASSWORD, "config.py"):
            self.assertNotIn(secret, everything)           # no value AND no location of sensitive findings in public output
        self.assertTrue(all(i["status"].startswith("NOT_FILED") for i in result["issues"]))
        self.assertEqual(self.issues, [])
        self.assertEqual(json.loads((self.repo / ".amala-run/commits.json").read_text())[0]["account"], "raj")

    def test_with_token_files_issue_once_and_rotates_repos(self):
        with mock.patch.dict(os.environ, {"RAJ_GITHUB_TOKEN": "tok-abcdefgh"}):
            job = self.run_dept()
        self.assertEqual(job["status"], "COMPLETED")
        self.assertGreater(len(self.issues), 0)
        memory = json.loads((self.repo / "qa/findings.json").read_text())
        self.assertEqual(sorted(memory["last_inspected"]), ["o/other", "o/shop"])   # forks skipped, both inspected
        n = len(self.issues)
        # next day: findings already have an issue recorded -> no duplicates
        slot = Slot(self.cfg.departments["qa_maintenance"], slot_instant(dt.date(2026, 12, 19), "15:00"))
        with mock.patch.dict(os.environ, {"RAJ_GITHUB_TOKEN": "tok-abcdefgh"}):
            run_slot(self.cfg, self.state, Chain([], state=self.state), slot, self.log, repo=self.repo, now=dt.datetime(2026, 12, 19, 9, 35, tzinfo=dt.timezone.utc))
        self.assertEqual(len(self.issues), n)

    def test_unclonable_repo_is_partial_not_fake_success(self):
        def clone(repo, dest, token): raise RuntimeError("x")
        with mock.patch.object(qa, "CLONE", clone):
            job = self.run_dept()
        self.assertEqual(job["status"], "PARTIALLY_COMPLETED")

    def test_pr_flow_pushes_branch_not_default_and_uses_raj_identity(self):
        remote, src = self.tmp / "r.git", self.tmp / "src"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        make_fixture(src); subprocess.run(["git", "init", "-q", "-b", "main", str(src)], check=True)
        subprocess.run(["git", "-C", str(src), "remote", "add", "origin", str(remote)], check=True)
        subprocess.run(["git", "-C", str(src), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(src), "-c", "user.name=s", "-c", "user.email=s@s", "commit", "-qm", "seed"], check=True)
        subprocess.run(["git", "-C", str(src), "push", "-q", "origin", "main"], check=True)
        prs = []
        with mock.patch.object(qa, "GH_API", lambda m, p, body=None, token=None: (prs.append(body) or {"html_url": "https://x/pr1"})):
            ctx = mock.Mock(); ctx.cfg = self.cfg; ctx.dept = self.cfg.departments["qa_maintenance"]
            url = qa.Department().open_fix_pr(ctx, "o/shop", src, "tok", dt.datetime(2026, 12, 18, 9, 30, tzinfo=dt.timezone.utc))
        self.assertEqual(url, "https://x/pr1"); self.assertEqual(prs[0]["head"], "amala-qa/2026-12-18"); self.assertEqual(prs[0]["base"], "main")
        out = subprocess.run(["git", "-C", str(remote), "log", "-1", "--format=%an", "amala-qa/2026-12-18"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(out, "Raj-max-pixal")
        main_has = subprocess.run(["git", "-C", str(remote), "show", "main:web/index.html"], capture_output=True, text=True).stdout
        self.assertNotIn("viewport", main_has)               # default branch untouched


if __name__ == "__main__":
    unittest.main()
