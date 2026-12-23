import dataclasses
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

from amala import gitpublish, health, reporting
from amala.config import load_config
from amala.departments import hackerrank
from amala.execlog import ExecLog
from amala.providers import Chain, HttpError, Provider, ProviderError, ProvidersExhausted, build_providers, classify
from amala.redact import redact
from amala.runner import run_slot
from amala.scheduler import Slot, due_slots, missed_slots, next_slots
from amala.state import State
from amala.timeutil import IST, UTC, slot_instant

UTC_ = dt.timezone.utc


def utc(s):
    return dt.datetime.fromisoformat(s).astimezone(UTC_)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = load_config(state_dir=self.tmp / "state")
        self.cfg.scheduler["go_live"] = "2026-12-01T00:00:00+05:30"
        self.state = State(self.cfg.state_dir)
        self.log = ExecLog(self.state, echo=False)


class SchedulerTests(Base):
    def test_all_14_departments_and_account_separation(self):
        self.assertEqual(len(self.cfg.departments), 14)
        raj = {d.id for d in self.cfg.departments.values() if d.github_account == "raj"}
        self.assertEqual(raj, {"hackerrank", "ai_research", "leetcode", "qa_maintenance"})
        self.assertEqual({self.cfg.accounts["raj"]["login"], self.cfg.accounts["amala"]["login"]}, {"Raj-max-pixal", "amalraj020-a11y"})
        times = sorted(d.ist_time for d in self.cfg.departments.values())
        self.assertEqual(times, ["00:00", "01:00", "01:00", "03:00", "09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "21:00", "22:00", "23:00"])

    def test_cron_polls_often_enough_to_catch_every_slot(self):
        wf = (ROOT / ".github/workflows/amala-scheduler.yml").read_text()
        self.assertIn("'7,27,47 * * * *'", wf)   # tick is idempotent; 20-min polling + 6h catch-up beats GitHub's dropped/late crons

    def test_utc_evening_is_next_ist_day(self):
        now = utc("2026-12-17T19:31:00+00:00")  # 01:01 IST on 18th
        slots = due_slots(self.cfg, now)
        keys = [s.job_key for s in slots]
        self.assertIn("cyber_night:2026-12-18", keys); self.assertIn("hackerrank:2026-12-18", keys)
        self.assertTrue(all(k.endswith("2026-12-18") or k.split("_pm:")[0] in ("bizdev", "localweb") or k.startswith("web_dev:") for k in keys))   # 21:00/22:00 IST of the 17th are within catch-up

    def test_catchup_for_delayed_cron_but_not_beyond_window(self):
        late = utc("2026-12-17T21:00:00+00:00")  # 02:30 IST: report_am due (+hackerrank within 6h)
        keys = [s.job_key for s in due_slots(self.cfg, late)]
        self.assertIn("report_am:2026-12-18", keys)
        very_late = utc("2026-12-18T05:00:00+00:00")  # 10:30 IST, hackerrank 9.5h old
        self.assertNotIn("hackerrank:2026-12-18", [s.job_key for s in due_slots(self.cfg, very_late)])

    def test_missed_slot_detection(self):
        now = utc("2026-12-17T22:00:00+00:00")  # 03:30 IST; no records at all
        keys = {s.job_key for s in missed_slots(self.cfg, self.state, now)}
        self.assertIn("hackerrank:2026-12-18", keys)
        self.assertIn("report_am:2026-12-18", keys)
        self.assertNotIn("ai_research:2026-12-18", keys)  # 03:00 + 45min grace = 03:45 > 03:30: still within grace
        self.assertNotIn("report_pm:2026-12-18", keys)

    def test_nothing_before_go_live_is_due_or_missed(self):
        self.cfg.scheduler["go_live"] = "2026-12-18T01:00:00+05:30"
        now = utc("2026-12-17T20:00:00+00:00")  # 01:30 IST
        self.assertEqual([s.job_key for s in due_slots(self.cfg, now)], ["hackerrank:2026-12-18", "report_am:2026-12-18"])
        self.assertEqual({s.job_key for s in missed_slots(self.cfg, self.state, now)}, set())

    def test_next_slots(self):
        nxt = next_slots(self.cfg, utc("2026-12-17T19:35:00+00:00"), 2)
        self.assertEqual([s.department.id for s in nxt], ["ai_research", "bizdev_am"])


class StateTests(Base):
    def claim(self, now, **kw):
        return self.state.claim(job_key="x:1", department="x", scheduled_at="t", github_account="a", run_id="r", now=now,
                                lock_minutes=40, max_attempts=3, **kw)

    def test_duplicate_trigger_is_refused_while_running(self):
        now = utc("2026-12-18T00:00:00+00:00")
        self.assertIsNotNone(self.claim(now))
        self.assertIsNone(self.claim(now + dt.timedelta(minutes=5)))

    def test_completed_job_never_reruns(self):
        now = utc("2026-12-18T00:00:00+00:00")
        self.claim(now)
        self.state.finish("x:1", status="COMPLETED", result={}, error=None, now=now, provider=None, model=None, fallbacks=[], retry_minutes=30)
        self.assertIsNone(self.claim(now + dt.timedelta(hours=3)))

    def test_failed_retries_after_cooldown_up_to_max(self):
        now = utc("2026-12-18T00:00:00+00:00")
        for attempt in range(1, 4):
            row = self.claim(now)
            self.assertIsNotNone(row, attempt); self.assertEqual(row["attempts"], attempt)
            self.state.finish("x:1", status="FAILED", result={}, error="e", now=now, provider=None, model=None, fallbacks=[], retry_minutes=30)
            self.assertIsNone(self.claim(now + dt.timedelta(minutes=10)))  # cooldown
            now += dt.timedelta(minutes=31)
        self.assertIsNone(self.claim(now))  # max attempts reached

    def test_stale_lock_is_recovered_after_restart(self):
        now = utc("2026-12-18T00:00:00+00:00")
        self.claim(now)  # crashed run never finished
        row = self.claim(now + dt.timedelta(minutes=41))
        self.assertIsNotNone(row); self.assertEqual(row["attempts"], 2)


class ProviderTests(Base):
    def chain(self, behaviours, **kw):
        names = ["gemini", "groq", "deepseek", "openai", "claude", "ollama"]
        provs = [Provider(n, "k" if n != "ollama" else None, "m", gate, requires_key=n != "ollama")
                 for n, gate in zip(names, [None, None, "AMALA_DEEPSEEK_FREE_OK", "AMALA_ALLOW_PAID", "AMALA_ALLOW_PAID", None])]
        calls = []

        def transport(url, payload, headers, timeout=90):
            calls.append((url, payload))
            host = next(n for n in ("generativelanguage", "groq", "deepseek", "openai", "anthropic", "localhost") if n in url)
            b = behaviours.get(host, "ok")
            if isinstance(b, Exception):
                raise b
            if host == "generativelanguage":
                return {"candidates": [{"content": {"parts": [{"text": "hi from gemini"}]}}]}
            if host == "anthropic":
                return {"content": [{"text": "hi from claude"}]}
            return {"choices": [{"message": {"content": f"hi from {host}"}}]}
        chain = Chain(provs, state=self.state, transport=transport, sleep=lambda s: None, **kw)
        return chain, calls

    def test_order_and_first_provider_wins(self):
        chain, calls = self.chain({})
        self.assertEqual(chain.complete([{"role": "user", "content": "q"}]), "hi from gemini")
        self.assertEqual(len(calls), 1)

    def test_quota_falls_back_and_context_is_preserved(self):
        chain, calls = self.chain({"generativelanguage": HttpError(429, "RESOURCE_EXHAUSTED quota exceeded")})
        msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "task"}, {"role": "assistant", "content": "prev"}]
        self.assertEqual(chain.complete(msgs), "hi from groq")
        self.assertEqual(calls[1][1]["messages"], msgs)  # identical context sent to fallback
        self.assertIn("failed:quota", chain.attempts[0]["outcome"])
        self.assertEqual(chain.used["provider"], "groq")

    def test_auth_vs_quota_are_distinguished(self):
        self.assertEqual(classify(HttpError(401, "bad key")).kind, "auth")
        self.assertEqual(classify(HttpError(402, "")).kind, "quota")
        self.assertEqual(classify(HttpError(429, "Rate limit reached for requests, quota")).kind, "quota")
        self.assertEqual(classify(HttpError(429, "slow down")).kind, "transient")
        self.assertEqual(classify(HttpError(503, "")).kind, "transient")

    def test_transient_retries_are_bounded_then_falls_back(self):
        chain, calls = self.chain({"generativelanguage": HttpError(503, "")}, max_transient_retries=2)
        self.assertEqual(chain.complete([{"role": "user", "content": "q"}]), "hi from groq")
        self.assertEqual(sum("generativelanguage" in c[0] for c in calls), 3)  # 1 + 2 retries, no infinite loop

    def test_paid_providers_are_gated(self):
        chain, calls = self.chain({"generativelanguage": HttpError(401, ""), "groq": HttpError(401, ""), "localhost": ProviderError("unavailable", "down")})
        with self.assertRaises(ProvidersExhausted) as ctx:
            chain.complete([{"role": "user", "content": "q"}])
        hosts = " ".join(c[0] for c in calls)
        self.assertNotIn("openai.com", hosts); self.assertNotIn("anthropic", hosts); self.assertNotIn("deepseek", hosts)
        self.assertTrue(any("paid_gate" in a["outcome"] for a in ctx.exception.attempts))

    def test_gate_opens_only_when_enabled(self):
        chain, calls = self.chain({"generativelanguage": HttpError(401, ""), "groq": HttpError(401, "")})
        with mock.patch.dict(os.environ, {"AMALA_DEEPSEEK_FREE_OK": "1"}):
            self.assertEqual(chain.complete([{"role": "user", "content": "q"}]), "hi from deepseek")

    def test_circuit_breaker_avoids_repeat_requests(self):
        chain, calls = self.chain({"generativelanguage": HttpError(401, "")})
        chain.complete([{"role": "user", "content": "q"}])
        before = sum("generativelanguage" in c[0] for c in calls)
        chain2, calls2 = self.chain({"generativelanguage": HttpError(401, "")})
        chain2.complete([{"role": "user", "content": "q"}])
        self.assertEqual(sum("generativelanguage" in c[0] for c in calls2), 0)
        self.assertEqual(before, 1)

    def test_manual_force_never_reruns_completed_work(self):
        now = utc("2026-12-18T00:00:00+00:00")
        self.state.claim(job_key="k", department="x", scheduled_at="t", github_account="a", run_id="r", now=now, lock_minutes=1, max_attempts=3)
        self.state.finish("k", status="COMPLETED", result={}, error=None, now=now, provider=None, model=None, fallbacks=[], retry_minutes=None)
        self.assertIsNone(self.state.claim(job_key="k", department="x", scheduled_at="t", github_account="a", run_id="r", now=now, lock_minutes=1, max_attempts=3, force=True))

    def test_final_fallback_ollama(self):
        chain, _ = self.chain({"generativelanguage": HttpError(401, ""), "groq": HttpError(401, "")})
        with mock.patch.dict(os.environ, {}, clear=False):
            chain.providers[2].api_key = None  # deepseek unconfigured
        chain.providers = [p for p in chain.providers if p.name in ("gemini", "groq", "ollama")]
        self.assertEqual(chain.complete([{"role": "user", "content": "q"}]), "hi from localhost")

    def test_build_providers_reads_env_and_alt_names(self):
        provs = build_providers(self.cfg.raw["providers"], {"GEMINI": "abc", "GROQ_API_KEY": "def"})
        by = {p.name: p for p in provs}
        self.assertEqual(by["gemini"].api_key, "abc"); self.assertEqual(by["groq"].api_key, "def"); self.assertIsNone(by["claude"].api_key)
        self.assertEqual([p.name for p in provs], ["gemini", "gemini", "groq", "deepseek", "openai", "claude", "ollama"])
        self.assertEqual(provs[1].model, "gemini-3.5-flash-lite")  # same provider, second model

    def test_urllib_transport_sends_custom_user_agent_and_maps_timeout(self):
        import urllib.error
        from amala import providers
        seen = {}

        def fake_urlopen(req, timeout=0):
            seen["ua"] = req.get_header("User-agent"); raise TimeoutError()
        with mock.patch("urllib.request.urlopen", fake_urlopen):
            with self.assertRaises(ProviderError) as ctx:
                providers.urllib_transport("https://x.test", {}, {})
        self.assertNotIn("urllib", seen["ua"].lower()); self.assertEqual(ctx.exception.kind, "transient")

    def test_timeout_is_retried_only_once_then_next_provider(self):
        chain, calls = self.chain({"generativelanguage": ProviderError("transient", "timeout")})
        self.assertEqual(chain.complete([{"role": "user", "content": "q"}]), "hi from groq")
        self.assertEqual(sum("generativelanguage" in c[0] for c in calls), 2)

    def test_hanging_model_is_benched_but_provider_stays_usable(self):
        chain, calls = self.chain({"generativelanguage": ProviderError("transient", "timeout")})
        chain.complete([{"role": "user", "content": "q"}])
        self.assertIsNotNone(self.state.provider_blocked("gemini:m", utc("2026-12-18T00:00:00+00:00")) or self.state.provider_blocked("gemini:m", dt.datetime.now(UTC_)))
        self.assertIsNone(self.state.provider_blocked("gemini", dt.datetime.now(UTC_)))
        chain2, calls2 = self.chain({"generativelanguage": ProviderError("transient", "timeout")})
        chain2.complete([{"role": "user", "content": "q"}])
        self.assertEqual(sum("generativelanguage" in c[0] for c in calls2), 0)

    def test_probe_reports_presence_without_secret_values(self):
        from amala.providers import probe_all
        provs = [Provider("gemini", "SECRETKEY123456", "m"), Provider("groq", None, "m"), Provider("claude", "k", "m", "AMALA_ALLOW_PAID")]

        def transport(url, payload, headers, timeout=60):
            raise HttpError(403, json.dumps({"error": {"message": "blocked SECRETKEY123456"}}))
        with mock.patch.dict(os.environ, {"AMALA_ALLOW_PAID": ""}):
            rows = probe_all(provs, transport)
        self.assertEqual([r["result"] for r in rows], ["HTTP_403_AUTH", "NO_KEY", "SKIPPED_PAID_GATE"])
        self.assertNotIn("SECRETKEY123456", json.dumps(rows))


class RedactTests(unittest.TestCase):
    def test_tokens_and_env_secrets_are_removed(self):
        with mock.patch.dict(os.environ, {"MY_SECRET_TOKEN": "supersecretvalue123"}):
            out = redact("auth ghp_abcdefghijklmnop1234 and supersecretvalue123 and AIzaSyABCDEFGHIJ12345")
        self.assertNotIn("ghp_abcdefghijklmnop1234", out); self.assertNotIn("supersecretvalue123", out); self.assertNotIn("AIzaSyABCDEFGHIJ12345", out)


GOOD = {"code": "n=int(input());print(sum(map(int,input().split())))", "approach": "Sum with Python big ints.", "time_complexity": "O(n)", "space_complexity": "O(n)"}
BAD = {**GOOD, "code": "print(0)"}


class HackerRankTests(Base):
    def make_repo(self):
        repo = self.tmp / "repo"
        (repo / "config").mkdir(parents=True); (repo / "daily-reports").mkdir()
        shutil.copy(ROOT / "config/hackerrank-catalog.json", repo / "config")
        return repo

    def chain_returning(self, *payloads):
        seq = list(payloads)

        def transport(url, payload, headers, timeout=90):
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(seq.pop(0))}]}}]}
        provs = [Provider("gemini", "k", "m")]
        return Chain(provs, state=self.state, transport=transport, sleep=lambda s: None)

    def run_dept(self, repo, chain):
        slot = Slot(self.cfg.departments["hackerrank"], slot_instant(dt.date(2026, 12, 18), "01:00"))
        return run_slot(self.cfg, self.state, chain, slot, self.log, repo=repo, now=utc("2026-12-17T19:35:00+00:00"))

    def test_verified_solution_is_saved_and_commit_not_confused_with_acceptance(self):
        repo = self.make_repo()
        job = self.run_dept(repo, self.chain_returning(GOOD))
        self.assertEqual(job["status"], "COMPLETED")
        self.assertTrue((repo / "solutions/python/hackerrank-a-very-big-sum.py").exists())
        progress = json.loads((repo / "hackerrank/progress.json").read_text())["entries"][0]
        self.assertEqual(progress["submission_status"], "NOT_SUBMITTED"); self.assertFalse(progress["accepted_on_platform"])
        doc = (repo / "hackerrank/explanations/a-very-big-sum.md").read_text()
        self.assertIn("NOT_SUBMITTED", doc); self.assertIn("O(n)", doc)
        self.assertEqual(job["provider"], "gemini")
        queue = json.loads((repo / ".amala-run/commits.json").read_text())
        self.assertEqual(queue[0]["account"], "raj")

    def test_wrong_solution_gets_one_repair_then_passes(self):
        repo = self.make_repo()
        job = self.run_dept(repo, self.chain_returning(BAD, GOOD))
        self.assertEqual(job["status"], "COMPLETED")

    def test_unverifiable_solution_fails_and_publishes_nothing(self):
        repo = self.make_repo()
        job = self.run_dept(repo, self.chain_returning(BAD, BAD))
        self.assertEqual(job["status"], "FAILED")
        self.assertFalse((repo / "solutions").exists()); self.assertFalse((repo / ".amala-run/commits.json").exists())

    def test_no_providers_means_blocked_not_fake_success(self):
        repo = self.make_repo()
        chain = Chain([Provider("gemini", None, "m")], state=self.state)
        job = self.run_dept(repo, chain)
        self.assertEqual(job["status"], "BLOCKED"); self.assertIn("no_credentials", job["error"])

    def test_sandbox_blocks_runaway_and_hides_secrets(self):
        out, err, rc = hackerrank.run_python("while True: pass", "", timeout=6)
        self.assertNotEqual(rc, 0)
        with mock.patch.dict(os.environ, {"SECRET_TOKEN": "abcd1234efgh"}):
            out, _, _ = hackerrank.run_python("import os;print(os.environ.get('SECRET_TOKEN'))", "")
        self.assertEqual(out.strip(), "None")

    def test_catalog_exhaustion_is_skipped_honestly(self):
        repo = self.make_repo()
        entries = [{"slug": t["slug"], "verified_locally": True} for t in json.loads((repo / "config/hackerrank-catalog.json").read_text())]
        (repo / "hackerrank").mkdir(); (repo / "hackerrank/progress.json").write_text(json.dumps({"entries": entries}))
        job = self.run_dept(repo, self.chain_returning())
        self.assertEqual(job["status"], "SKIPPED")

    def test_second_trigger_same_day_does_nothing(self):
        repo = self.make_repo()
        chain = self.chain_returning(GOOD)
        self.run_dept(repo, chain)
        self.assertIsNone(self.run_dept(repo, chain))


class GitPublishTests(Base):
    def sh(self, *a, cwd=None):
        return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def test_commit_identity_per_account_and_push(self):
        remote = self.tmp / "remote.git"; work = self.tmp / "work"
        self.sh("git", "init", "--bare", "-b", "main", str(remote))
        self.sh("git", "init", "-b", "main", str(work))
        self.sh("git", "remote", "add", "origin", str(remote), cwd=work)
        self.sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-m", "init", cwd=work)
        self.sh("git", "push", "origin", "main", cwd=work)
        (work / "a.txt").write_text("raj work"); (work / "b.txt").write_text("amala work")
        (work / ".amala-run").mkdir()
        (work / ".amala-run/commits.json").write_text(json.dumps([
            {"account": "raj", "paths": ["a.txt"], "message": "raj dept", "job_key": "hackerrank:2026-12-18"},
            {"account": "amala", "paths": ["b.txt"], "message": "amala dept", "job_key": "bizdev_am:2026-12-18"}]))
        self.state.claim(job_key="hackerrank:2026-12-18", department="hackerrank", scheduled_at="t", github_account="x", run_id="r",
                         now=utc("2026-12-18T00:00:00+00:00"), lock_minutes=1, max_attempts=3)
        done = gitpublish.commit_outputs(self.cfg, self.state, work, push=True)
        self.assertEqual(len(done), 2)
        self.assertEqual(self.sh("git", "log", "-1", "--format=%an <%ae>", "--grep", "raj dept", cwd=remote), "Raj-max-pixal <256284238+Raj-max-pixal@users.noreply.github.com>")
        self.assertEqual(self.sh("git", "log", "-1", "--format=%an", "--grep", "amala dept", cwd=remote), "amalraj020-a11y")
        self.assertEqual(self.sh("git", "show", "main:a.txt", cwd=remote), "raj work")  # really on the remote
        self.assertTrue(self.state.get("hackerrank:2026-12-18")["commit_url"].startswith("https://github.com/"))
        self.assertFalse((work / ".amala-run/commits.json").exists())

    def test_lost_push_race_rebases_without_configured_identity(self):
        remote = self.tmp / "r2.git"; a = self.tmp / "wa"; b = self.tmp / "wb"
        self.sh("git", "init", "--bare", "-b", "main", str(remote))
        self.sh("git", "init", "-b", "main", str(a)); self.sh("git", "remote", "add", "origin", str(remote), cwd=a)
        self.sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-m", "init", cwd=a); self.sh("git", "push", "origin", "main", cwd=a)
        self.sh("git", "clone", str(remote), str(b))
        (b / "other.txt").write_text("o"); self.sh("git", "add", ".", cwd=b)
        self.sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "other dept", cwd=b); self.sh("git", "push", "origin", "main", cwd=b)   # remote moved on
        (a / "a.txt").write_text("x"); (a / ".amala-run").mkdir()
        (a / ".amala-run/commits.json").write_text(json.dumps([{"account": "amala", "paths": ["a.txt"], "message": "mine", "job_key": "k"}]))
        env = {"HOME": str(self.tmp / "nohome"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "PATH": os.environ["PATH"]}
        with mock.patch.dict(os.environ, env, clear=True):
            done = gitpublish.commit_outputs(self.cfg, self.state, a, push=True)
        self.assertTrue(done[0]["pushed"]); self.assertEqual(self.sh("git", "show", "main:other.txt", cwd=remote), "o"); self.assertEqual(self.sh("git", "show", "main:a.txt", cwd=remote), "x")

    def test_push_failure_keeps_queue_and_records_no_commit_url(self):
        work = self.tmp / "work2"; self.sh("git", "init", "-b", "main", str(work))
        self.sh("git", "remote", "add", "origin", str(self.tmp / "nope.git"), cwd=work)
        (work / "a.txt").write_text("x"); (work / ".amala-run").mkdir()
        (work / ".amala-run/commits.json").write_text(json.dumps([{"account": "raj", "paths": ["a.txt"], "message": "m", "job_key": "k"}]))
        with self.assertRaises(RuntimeError):
            gitpublish.commit_outputs(self.cfg, self.state, work, push=True)
        self.assertTrue((work / ".amala-run/commits.json").exists())


class ReportHealthTests(Base):
    def test_unconfigured_sinks_never_claim_delivery(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(reporting.send_email("s", "b")[0], "NOT_CONFIGURED")
            status, detail = reporting.send_whatsapp("x")
        self.assertEqual(status, "NOT_CONFIGURED"); self.assertIn("WHATSAPP_TOKEN", detail)

    def test_daily_report_department_is_partial_when_whatsapp_missing(self):
        slot = Slot(self.cfg.departments["report_am"], slot_instant(dt.date(2026, 12, 18), "01:00"))
        chain = Chain([], state=self.state)
        with mock.patch.dict(os.environ, {}, clear=True):
            job = run_slot(self.cfg, self.state, chain, slot, self.log, repo=self.tmp, now=utc("2026-12-17T20:35:00+00:00"))
        self.assertEqual(job["status"], "PARTIALLY_COMPLETED")
        self.assertIn("NOT_CONFIGURED", json.loads(job["result"])["whatsapp_status"])

    def test_one_daily_email_covers_the_whole_day(self):
        for dept, at, status in (("ai_research", "2026-12-16T21:30:00+00:00", "COMPLETED"), ("app_dev", "2026-12-17T05:30:00+00:00", "FAILED")):
            key = f"{dept}:x"
            self.state.claim(job_key=key, department=dept, scheduled_at=at, github_account="a", run_id="r", now=utc(at), lock_minutes=40, max_attempts=3)
            self.state.finish(key, status=status, result={"summary": f"{dept} summary"}, error=None, now=utc(at), provider="gemini", model="m", fallbacks=[], retry_minutes=None)
        mails, now = [], utc("2026-12-17T20:35:00+00:00")
        sender = lambda s, b: (mails.append((s, b)) or ("ACCEPTED_BY_SMTP", "ok"))
        def get(path):
            repo = path.split("/")[3]
            if repo == "12am-office-work":
                raise OSError("down")
            if "/commits" in path:
                return [{"commit": {"message": f"work from {repo}\n\nbody"}}]
            run = {"name": "Office", "status": "completed", "conclusion": "failure" if repo == "10am-office-work" else "success", "created_at": "2026-12-17T04:30:00Z", "html_url": "https://x/run"}
            return {"workflow_runs": [run]}
        build = lambda *a: reporting.build_daily_email(*a, get=get)
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("amala.departments.daily_report.send_email", sender), \
                mock.patch("amala.departments.daily_report.build_daily_email", build):
            am = run_slot(self.cfg, self.state, Chain([], state=self.state), Slot(self.cfg.departments["report_am"], slot_instant(dt.date(2026, 12, 18), "01:00")), self.log, repo=self.tmp, now=now)
            run_slot(self.cfg, self.state, Chain([], state=self.state), Slot(self.cfg.departments["report_pm"], slot_instant(dt.date(2026, 12, 18), "14:00")), self.log, repo=self.tmp, now=utc("2026-12-18T08:35:00+00:00"))
        self.assertEqual((am["status"], len(mails)), ("COMPLETED", 1))
        self.assertEqual(mails[0][0], "Amala daily work - 17 Dec 2026: 3 to check")  # app_dev, 10am, 12am
        for text in ("work from 9am-office-work", "work from 3am-office-work", "Local business websites (10am-office-work): NEEDS ATTENTION",
                     "Cyber Guardian (12am-office-work): COULD NOT CHECK", "1 of 2 jobs done"):
            self.assertIn(text, mails[0][1])
        print_order = [mails[0][1].index(r) for r in ("9am-", "10am-", "11am-", "12am-", "2am-", "3am-")]
        self.assertEqual(print_order, sorted(print_order))
        self.assertIn("ai_research summary", mails[0][1]); self.assertIn("app_dev summary", mails[0][1])

    def test_office_section_judges_the_latest_run_not_old_or_test_runs(self):
        from amala import office_report
        def run(name, path, at, conclusion, event="schedule"):
            return {"name": name, "path": path, "created_at": f"2026-12-17T{at}:00Z", "status": "completed" if conclusion else "in_progress",
                    "conclusion": conclusion, "event": event, "html_url": f"https://x/{at}"}
        def section(*runs):
            get = lambda path: [] if "/commits" in path else {"workflow_runs": list(runs)}
            lines, bad = office_report.repo_section("r", "R", utc("2026-12-17T00:00:00+00:00"), get)
            return "\n".join(lines), bad
        text, bad = section(run("Old name", "a.yml", "01:00", "failure"), run("New name", "a.yml", "02:00", "success"), run("Test", "t.yml", "03:00", "failure", "push"))
        self.assertEqual(bad, 0); self.assertIn("New name: done, last at 7:30 AM (1 earlier try failed, fixed since)", text); self.assertNotIn("Test", text)
        text, bad = section(run("W", "a.yml", "01:00", "success"), run("W", "a.yml", "02:00", "failure"), run("W", "a.yml", "03:00", None))
        self.assertEqual(bad, 1); self.assertIn("NOT DONE - the last run failed at 7:30 AM: https://x/02:00", text)

    def test_session_report_sent_55_minutes_after_slot_only(self):
        now0 = utc("2026-12-17T19:35:00+00:00")
        self.state.claim(job_key="hackerrank:2026-12-18", department="hackerrank", scheduled_at="2026-12-17T19:30:00+00:00",
                         github_account="a", run_id="r", now=now0, lock_minutes=40, max_attempts=3)
        self.state.finish("hackerrank:2026-12-18", status="COMPLETED", result={"summary": "ok"}, error=None, now=now0, provider="gemini", model="m", fallbacks=[], retry_minutes=None)
        sent = []
        sender = lambda s, b: (sent.append(s) or ("ACCEPTED_BY_SMTP", "ok"))
        self.assertEqual(reporting.send_due_session_reports(self.cfg, self.state, utc("2026-12-17T20:20:00+00:00"), self.log, sender), 0)  # +50m
        self.assertEqual(reporting.send_due_session_reports(self.cfg, self.state, utc("2026-12-17T20:26:00+00:00"), self.log, sender), 1)  # +56m
        self.assertEqual(reporting.send_due_session_reports(self.cfg, self.state, utc("2026-12-17T21:00:00+00:00"), self.log, sender), 0)  # not resent

    def test_health_flags_missed_failed_and_quota(self):
        now = utc("2026-12-17T21:00:00+00:00")
        self.state.block_provider("gemini", now + dt.timedelta(hours=3), "quota", "exhausted")
        report = health.health_check(self.cfg, self.state, now)
        types = {i["type"] for i in report["issues"]}
        self.assertIn("MISSED_SCHEDULE", types); self.assertIn("AI_PROVIDER_QUOTA", types)
        self.assertEqual(report["status"], "CRITICAL")

    def test_pending_module_when_forced_reports_skipped(self):
        d = self.cfg.departments["app_dev"]
        d2 = dataclasses.replace(d, module="pending")
        self.cfg.departments["app_dev"] = d2
        slot = Slot(d2, slot_instant(dt.date(2026, 12, 18), "11:00"))
        job = run_slot(self.cfg, self.state, Chain([], state=self.state), slot, self.log, repo=self.tmp, now=utc("2026-12-18T04:00:00+00:00"))
        self.assertEqual(job["status"], "SKIPPED")


if __name__ == "__main__":
    unittest.main()
