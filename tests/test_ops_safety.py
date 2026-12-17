import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amala import privacy
from amala.departments.base import MissingIntegration
from amala.private_store import SqlitePrivateStore, get_private_store


class PrivacyAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_clean_state_passes(self):
        (self.tmp / "logs").mkdir()
        (self.tmp / "logs/a.jsonl").write_text(json.dumps({"ts": "2026-12-18T01:00:00+05:30", "msg": "START hackerrank 20261218", "author": "256284238+Raj-max-pixal@users.noreply.github.com"}))
        db = sqlite3.connect(self.tmp / "amala.db"); db.execute("create table jobs(result text)"); db.execute("insert into jobs values('Solved 3/3 tests, commit https://github.com/a/b/commit/abc123')"); db.commit(); db.close()
        self.assertEqual(privacy.audit_state_dir(self.tmp), [])

    def test_detects_email_phone_secret_and_marker_in_files_and_db(self):
        (self.tmp / "x.txt").write_text("contact owner@clinic-example.com or +91 98765 43210")
        (self.tmp / "y.txt").write_text("token " + "ghp_" + "A" * 30 + " and [[PRIVATE]]")
        db = sqlite3.connect(self.tmp / "amala.db"); db.execute("create table events(message text)"); db.execute("insert into events values('emailed ceo@bigcorp-example.org')"); db.commit(); db.close()
        kinds = {(p["file"], p["kind"]) for p in privacy.audit_state_dir(self.tmp)}
        for expected in [("x.txt", "email address"), ("x.txt", "phone-like number"), ("y.txt", "secret/token pattern"), ("y.txt", "PRIVATE marker"), ("amala.db", "email address")]:
            self.assertIn(expected, kinds)
        self.assertNotIn("owner@", json.dumps(privacy.audit_state_dir(self.tmp)))   # the audit itself never echoes content

    def test_timestamps_and_job_ids_are_not_phone_numbers(self):
        self.assertEqual(privacy.scan_text("2026-12-18T01:00:00+05:30 job 945b93b1e53b run 50147019489 epoch 1796912481 slot 2026-12-18"), [])
        self.assertEqual(privacy.scan_text("call 9876543210"), ["phone-like number"])

    def test_cli_audit_blocks_push_script_path(self):
        (self.tmp / "leak.txt").write_text("a@b-example.com")
        import subprocess
        r = subprocess.run([sys.executable, "-m", "amala", "--state-dir", str(self.tmp), "audit-state"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 3); self.assertNotIn("a@b-example.com", r.stdout + r.stderr)
        self.assertIn("audit-state", (ROOT / "scripts/amala_state.sh").read_text())


class PrivateStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_unconfigured_store_blocks_instead_of_using_public_storage(self):
        with self.assertRaises(MissingIntegration):
            get_private_store({})

    def test_store_inside_git_tree_is_refused(self):
        with self.assertRaises(MissingIntegration):
            get_private_store({"AMALA_PRIVATE_STORE": f"sqlite:{ROOT}/prospects.db"})
        with self.assertRaises(MissingIntegration):
            get_private_store({"AMALA_PRIVATE_STORE": "sqlite:relative.db"})

    def test_dedupe_optout_and_followups(self):
        store = get_private_store({"AMALA_PRIVATE_STORE": f"sqlite:{self.tmp}/p.db"})
        self.assertIsInstance(store, SqlitePrivateStore)
        self.assertFalse(store.seen("acme.example"))
        store.record_contact("acme.example", "email", "SENT", {"note": "x"}, follow_up="2026-12-25T00:00:00")
        self.assertTrue(store.seen("acme.example"))
        import datetime as dt
        self.assertEqual(len(store.due_follow_ups(dt.datetime(2026, 12, 26))), 1)
        store.set_opt_out("acme.example")
        self.assertTrue(store.opted_out("acme.example")); self.assertEqual(store.due_follow_ups(dt.datetime(2026, 12, 26)), [])
        with self.assertRaises(PermissionError):
            store.record_contact("acme.example", "whatsapp", "SENT", {})

    def test_postgres_backend_is_honestly_unimplemented(self):
        with self.assertRaises(MissingIntegration):
            get_private_store({"AMALA_PRIVATE_STORE": "postgres://u:p@h/db"})


class InfrastructureGuards(unittest.TestCase):
    def test_aws_disabled_and_not_referenced(self):
        cfg = json.loads((ROOT / "config/amala.json").read_text())
        self.assertFalse(cfg["infrastructure"]["aws"]["enabled"]); self.assertEqual(cfg["infrastructure"]["primary"], "github_actions")
        for path in list((ROOT / "amala").rglob("*.py")) + [ROOT / ".github/workflows/amala-scheduler.yml", ROOT / ".github/workflows/amala-health.yml"]:
            self.assertIsNone(re.search(r"boto3|aws-actions|AWS_ACCESS_KEY|aws_secret", path.read_text(), re.I), path)

    def test_paid_gates_are_never_hard_enabled_in_workflows(self):
        for name in ("amala-scheduler.yml", "amala-health.yml"):
            text = (ROOT / ".github/workflows" / name).read_text()
            self.assertNotRegex(text, r"AMALA_ALLOW_PAID:\s*['\"]?1")
            self.assertNotRegex(text, r"AMALA_DEEPSEEK_FREE_OK:\s*['\"]?1")

    def test_only_amala_workflows_are_scheduled(self):
        import yaml
        for f in (ROOT / ".github/workflows").glob("*.yml"):
            on = yaml.safe_load(f.read_text())[True]
            if "schedule" in on:
                self.assertTrue(f.name.startswith("amala-"), f"{f.name} still has a cron schedule")


if __name__ == "__main__":
    unittest.main()
