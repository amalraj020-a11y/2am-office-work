import datetime as dt
import json
import re
import shutil
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from amala.config import load_config
from amala.departments import research
from amala.execlog import ExecLog
from amala.providers import ProvidersExhausted
from amala.research import pipeline as P
from amala.research import sources as S
from amala.runner import run_slot
from amala.scheduler import Slot, slot_instant
from amala.state import State

NOW = dt.datetime(2026, 12, 17, 21, 35, tzinfo=dt.timezone.utc)   # 03:05 IST on 18 Dec
CFG = json.loads((Path(__file__).resolve().parents[1] / "config/research.json").read_text())
RSS = b"""<?xml version="1.0"?><rss><channel><item><title>New &amp; shiny model</title><link>https://blog.example.org/a?utm_source=x</link>
<pubDate>Wed, 16 Dec 2026 10:00:00 GMT</pubDate><description>&lt;p&gt;Details here&lt;/p&gt;</description></item>
<item><title>Old</title><link>https://blog.example.org/old</link><pubDate>Mon, 01 Jan 2024 10:00:00 GMT</pubDate></item></channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom post</title><link rel="alternate" href="https://a.example.org/p"/>
<updated>2026-12-16T08:00:00Z</updated><summary>Sum</summary></entry></feed>"""


def fake_get(url, headers=None):
    url = re.sub(r"(created_at_i%3E|created%3A%3E)[0-9-]+", "", url)   # dates in queries move daily; the fake world does not
    h = lambda: __import__('zlib').crc32(url.encode()) % 99999
    if "hn.algolia" in url:
        return json.dumps({"hits": [{"objectID": "1", "title": "HN story " + url[-6:], "url": f"https://hn.example.com/{h()}",
                                     "created_at": "2026-12-16T00:00:00Z", "points": 120, "num_comments": 10}]}).encode()
    if "api.github.com/search" in url:
        return json.dumps({"items": [{"full_name": "o/proj" + str(h()), "html_url": "https://github.com/o/proj" + str(h()),
                                      "description": "A tool", "created_at": "2026-12-10T00:00:00Z", "stargazers_count": 900,
                                      "license": {"spdx_id": "MIT"}, "language": "Python", "topics": ["llm"], "pushed_at": "2026-12-16T00:00:00Z"}]}).encode()
    if "releases/latest" in url:
        raise urllib.error.HTTPError(url, 404, "nf", {}, None)
    if "huggingface.co/api" in url:
        return json.dumps([{"id": "org/model-x", "likes": 50, "downloads": 1000, "tags": ["license:apache-2.0"], "createdAt": "2026-12-15T00:00:00Z",
                            "pipeline_tag": "text-generation"}]).encode()
    if "arxiv" in url:
        return ATOM
    if "cisa.gov" in url:
        return json.dumps({"vulnerabilities": [{"cveID": "CVE-2026-0001", "vendorProject": "V", "product": "P", "vulnerabilityName": "RCE",
                                                "dateAdded": "2026-12-16", "shortDescription": "bad", "requiredAction": "patch"}]}).encode()
    if "dev.to" in url:
        return json.dumps([{"title": "Dev post " + url[-20:], "url": "https://dev.to/x/" + str(h()), "published_at": "2026-12-16T00:00:00Z",
                            "description": "d", "public_reactions_count": 40}]).encode()
    return RSS


class FakeChain:
    def __init__(self, bad_analysis=False, bad_json=False):
        self.attempts, self.used, self.calls, self.bad_analysis, self.bad_json = [], {"provider": "fake", "model": "m1"}, 0, bad_analysis, bad_json

    def complete(self, messages):
        self.calls += 1
        if self.bad_json:
            return "not json at all"
        ids = re.findall(r'"id": "(r[0-9a-f]{10})"', messages[1]["content"])
        if "product strategist" in messages[0]["content"]:
            return json.dumps({"ideas": [
                {"title": f"Idea {n}", "category": "automation", "problem": "p", "solution": "s", "audience": "devs", "features": ["f"], "stack": ["py"],
                 "complexity": "low", "free_alternatives": ["x"], "monetization": "m", "based_on": ids[:2], "scores": {"demand": 5 - n, "feasibility": 4, "differentiation": 3, "fit": 4}}
                for n in range(4)] + [{"title": "Invented", "problem": "p", "solution": "s", "audience": "a", "based_on": ["rdeadbeef00"],
                                       "scores": {"demand": 5, "feasibility": 5, "differentiation": 5, "fit": 5}}]})
        rows = [] if self.bad_analysis else [{"id": i, "what_it_does": "Does X, see https://evil.example/phish", "applications": ["a"], "advantages": ["b"],
                                              "limitations": ["c"], "license_pricing": "free forever", "cost_class": "free", "relevance": 4,
                                              "relevance_reason": "fits", "implementation": "build it"} for i in ids]
        return json.dumps({"items": rows + [{"id": "rffffffffff", "what_it_does": "hallucinated", "relevance": 5}]})


class SourceTests(unittest.TestCase):
    def test_feed_parsing_normalizes_links_and_filters_old(self):
        items = S.parse_feed(RSS, "Blog", "official", "ai")
        self.assertEqual(items[0]["title"], "New & shiny model"); self.assertEqual(items[0]["published"], "2026-12-16")
        self.assertEqual(items[0]["snippet"], "Details here")
        self.assertEqual(S.item_id("https://www.blog.example.org/a/?utm_source=x#f"), S.item_id("https://blog.example.org/a"))
        self.assertTrue(S.within("2026-12-16", NOW, 7)); self.assertFalse(S.within("2024-01-01", NOW, 7)); self.assertFalse(S.within(None, NOW, 7))
        self.assertEqual(S.parse_feed(ATOM, "A", "primary", "ai")[0]["url"], "https://a.example.org/p")

    def test_dtd_feed_is_refused(self):
        with self.assertRaises(ValueError):
            S.parse_feed(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>', "x", "official", "ai")

    def test_collect_all_isolates_failures_and_reports_them(self):
        def get(url, headers=None):
            if "arxiv" in url: raise urllib.error.URLError("down")
            return fake_get(url, headers)
        items, report = S.collect_all(CFG, NOW, get)
        status = {r["source"]: r["status"] for r in report}
        self.assertTrue(status["arxiv"].startswith("ERROR")); self.assertEqual(status["hacker_news"], "OK")
        self.assertEqual(len({i["id"] for i in items}), len(items))
        self.assertTrue(any(i["meta"].get("license") == "apache-2.0" for i in items))
        self.assertTrue(any(i["source"] == "CISA KEV" for i in items))

    def test_ids_never_look_like_phone_numbers(self):
        self.assertTrue(re.fullmatch(r"r[0-9a-f]{10}", S.item_id("https://x.org/1")))


class PipelineTests(unittest.TestCase):
    def items(self):
        return S.collect_all(CFG, NOW, fake_get)[0]

    def test_selection_skips_seen_and_caps_categories(self):
        items = self.items()
        first = P.select_candidates(items, set(), set(), CFG)
        self.assertTrue(all(sum(1 for c in first if c["category"] == cat) <= CFG["per_category_cap"] for cat in {c["category"] for c in first}))
        again = P.select_candidates(items, {first[0]["id"]}, {S.normalize_url(first[1]["url"])}, CFG)
        self.assertNotIn(first[0]["id"], [c["id"] for c in again]); self.assertNotIn(first[1]["id"], [c["id"] for c in again])

    def test_selection_spreads_across_sources_and_categories(self):
        items = []
        for n in range(30):   # 30 high-popularity GitHub repos would otherwise fill every slot
            items.append(S.make_item(f"repo{n}", f"https://github.com/o/r{n}", "GitHub", "primary", "agents", "2026-12-16", "", stars=5000 + n))
        for n in range(6):
            items.append(S.make_item(f"post{n}", f"https://b{n}.example.org/p", f"Blog{n}", "official", ["cloud", "cyber", "ai", "fullstack", "devtools", "industry"][n], "2026-12-16", ""))
        chosen = P.select_candidates(items, set(), set(), dict(CFG, per_source_cap=4, per_category_cap=4))
        self.assertLessEqual(sum(1 for c in chosen if c["source"] == "GitHub"), 4)
        self.assertEqual({c["category"] for c in chosen}, {"agents", "cloud", "cyber", "ai", "fullstack", "devtools", "industry"})

    def test_analysis_drops_unknown_ids_strips_links_and_metadata_overrides_license(self):
        cands = [i for i in self.items() if i["meta"].get("license") == "MIT"][:2]
        out = P.analyze(FakeChain(), cands, CFG)
        self.assertEqual(set(out), {c["id"] for c in cands})
        self.assertNotIn("evil.example", out[cands[0]["id"]]["what_it_does"]); self.assertIn("[link removed]", out[cands[0]["id"]]["what_it_does"])
        self.assertEqual(out[cands[0]["id"]]["cost_class"], "open_source"); self.assertIn("MIT", out[cands[0]["id"]]["license_pricing"])

    def test_invalid_analysis_rows_rejected(self):
        batch = [{"id": "r1", "meta": {}}]
        self.assertEqual(P.validate_analysis({"items": [{"id": "r1", "what_it_does": "x", "relevance": 9}]}, batch), {})
        self.assertEqual(P.validate_analysis({"items": [{"id": "r1", "what_it_does": "", "relevance": 3}]}, batch), {})
        self.assertEqual(P.validate_analysis("garbage", batch), {})

    def test_ideas_need_evidence_valid_scores_and_are_ranked(self):
        raw = {"ideas": [{"title": "A", "problem": "p", "solution": "s", "audience": "a", "based_on": ["r1"], "complexity": "high",
                          "scores": {"demand": 5, "feasibility": 5, "differentiation": 5, "fit": 5}},
                         {"title": "B", "problem": "p", "solution": "s", "audience": "a", "based_on": ["r1"], "complexity": "low",
                          "scores": {"demand": 4, "feasibility": 4, "differentiation": 4, "fit": 4}},
                         {"title": "NoEvidence", "problem": "p", "solution": "s", "audience": "a", "based_on": ["zzz"], "scores": {"demand": 5, "feasibility": 5, "differentiation": 5, "fit": 5}},
                         {"title": "BadScore", "problem": "p", "solution": "s", "audience": "a", "based_on": ["r1"], "scores": {"demand": 9, "feasibility": 5, "differentiation": 5, "fit": 5}}]}
        ideas = P.validate_ideas(raw, {"r1"})
        self.assertEqual([i["title"] for i in ideas], ["A", "B"])    # A: 5.0-0.4 = 4.6 > B 4.0
        self.assertEqual(ideas[0]["verdict"], "watch / validate first")  # high complexity is never "worth developing"
        self.assertEqual(ideas[1]["verdict"], "worth developing")

    def test_link_checker_classification(self):
        class R:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False
        self.assertEqual(P.check_link("https://x", opener=lambda req, timeout: R())["status"], "OK")
        def err(code):
            def op(req, timeout): raise urllib.error.HTTPError("u", code, "m", {}, None)
            return op
        self.assertEqual(P.check_link("https://x", opener=err(404))["status"], "DEAD")
        self.assertEqual(P.check_link("https://x", opener=err(403))["status"], "BLOCKED_BY_SITE")
        self.assertEqual(P.check_link("https://x", opener=lambda r, timeout: (_ for _ in ()).throw(OSError("boom")))["status"], "DEAD")


class DepartmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = load_config(state_dir=self.tmp / "s"); self.state = State(self.cfg.state_dir); self.log = ExecLog(self.state, echo=False)
        self.repo = self.tmp / "repo"; (self.repo / "config").mkdir(parents=True)
        (self.repo / "config/research.json").write_text(json.dumps(CFG))
        self.dead = set()
        def checker(url, timeout=12): return {"status": "DEAD", "http": 404} if url in self.dead else {"status": "OK", "http": 200}
        for p in (mock.patch.object(research, "GET", fake_get), mock.patch.object(research, "LINK_CHECKER", checker)):
            p.start(); self.addCleanup(p.stop)

    def run_dept(self, chain=None, day=18):
        slot = Slot(self.cfg.departments["ai_research"], slot_instant(dt.date(2026, 12, day), "03:00"))
        return run_slot(self.cfg, self.state, chain or FakeChain(), slot, self.log, repo=self.repo,
                        now=dt.datetime(2026, 12, day - 1, 21, 35, tzinfo=dt.timezone.utc))

    def test_config(self):
        d = self.cfg.departments["ai_research"]
        self.assertEqual((d.ist_time, d.github_account, d.enabled, d.module), ("03:00", "raj", True, "research"))

    def test_full_run_writes_verified_report_index_and_commit_for_raj(self):
        job = self.run_dept()
        self.assertEqual(job["status"], "COMPLETED", job["error"])
        report = (self.repo / "research/reports/2026-12-18.md").read_text()
        self.assertIn("Top ideas for MultiMax", report); self.assertIn("Link check: OK", report); self.assertNotIn("evil.example", report)
        self.assertNotIn("Invented", report); self.assertNotIn("rffffffffff", report)
        data = json.loads((self.repo / "research/data/2026-12-18.json").read_text())
        index = json.loads((self.repo / "research/index.json").read_text())
        self.assertEqual(len(index["entries"]), len(data["items"]))
        self.assertTrue(all(i["link"]["status"] == "OK" for i in data["items"]))
        self.assertIn("2026-12-18", (self.repo / "research/INDEX.md").read_text())
        commit = json.loads((self.repo / ".amala-run/commits.json").read_text())[0]
        self.assertEqual(commit["account"], "raj"); self.assertIn("research/index.json", commit["paths"])

    def test_later_days_never_repeat_items_and_stop_when_nothing_new(self):
        self.run_dept(day=18)
        first = set(json.loads((self.repo / "research/index.json").read_text())["entries"])
        statuses, covered = [], set(first)
        for day in range(19, 25):
            job = self.run_dept(day=day); statuses.append(job["status"])
            data = self.repo / f"research/data/2026-12-{day}.json"
            if data.exists():
                ids = {i["id"] for i in json.loads(data.read_text())["items"]}
                self.assertFalse(ids & covered, "an item was reported twice"); covered |= ids
        self.assertEqual(statuses[-1], "SKIPPED", statuses)      # backlog drained -> no duplicate report is written
        self.assertFalse((self.repo / "research/reports/2026-12-24.md").exists())

    def test_same_day_second_report_never_overwrites_the_first(self):
        self.run_dept(day=18)
        first = (self.repo / "research/reports/2026-12-18.md").read_text()
        slot = Slot(self.cfg.departments["ai_research"], slot_instant(dt.date(2026, 12, 18), "03:00"))
        self.state.db.execute("update jobs set job_key='ai_research:2026-12-18:archived' where job_key='ai_research:2026-12-18'")
        self.run_dept(day=18)
        self.assertEqual((self.repo / "research/reports/2026-12-18.md").read_text(), first)
        self.assertTrue((self.repo / "research/reports/2026-12-18-2.md").exists())

    def test_duplicate_slot_is_not_run_twice(self):
        chain = FakeChain(); self.run_dept(chain); calls = chain.calls
        slot = Slot(self.cfg.departments["ai_research"], slot_instant(dt.date(2026, 12, 18), "03:00"))
        again = run_slot(self.cfg, self.state, chain, slot, self.log, repo=self.repo, now=NOW + dt.timedelta(minutes=5))
        self.assertEqual(chain.calls, calls); self.assertIsNone(again)   # claim refused: terminal job is never re-run

    def test_dead_links_are_dropped_and_not_indexed(self):
        items = S.collect_all(CFG, NOW, fake_get)[0]
        victim = P.select_candidates(items, set(), set(), CFG)[0]
        self.dead.add(victim["url"])
        job = self.run_dept()
        self.assertEqual(job["status"], "COMPLETED")
        index = json.loads((self.repo / "research/index.json").read_text())
        self.assertNotIn(victim["id"], index["entries"]); self.assertNotIn(victim["url"], (self.repo / "research/reports/2026-12-18.md").read_text())

    def test_unusable_ai_output_is_failed_and_publishes_nothing(self):
        for chain in (FakeChain(bad_analysis=True), FakeChain(bad_json=True)):
            job = self.run_dept(chain, day=18 if chain.bad_analysis else 19)
            self.assertEqual(job["status"], "FAILED")
        self.assertFalse((self.repo / "research").exists())

    def test_all_providers_down_is_blocked_not_completed(self):
        class Down:
            attempts = []; used = None
            def complete(self, m): raise ProvidersExhausted([{"provider": "gemini", "outcome": "failed:auth"}])
        job = self.run_dept(Down())
        self.assertEqual(job["status"], "BLOCKED"); self.assertFalse((self.repo / "research").exists())

    def test_total_source_outage_fails_honestly(self):
        with mock.patch.object(research, "GET", lambda url, headers=None: (_ for _ in ()).throw(urllib.error.URLError("offline"))):
            job = self.run_dept()
        self.assertEqual(job["status"], "FAILED"); self.assertIn("Source collection failed", job["error"] or json.loads(job["result"]).get("summary", "Source collection failed"))

    def test_thin_report_is_partial_not_complete(self):
        thin = dict(CFG, min_verified_items=999)
        (self.repo / "config/research.json").write_text(json.dumps(thin))
        job = self.run_dept()
        self.assertEqual(job["status"], "PARTIALLY_COMPLETED")
        self.assertIn("PARTIAL", (self.repo / "research/reports/2026-12-18.md").read_text())


if __name__ == "__main__":
    unittest.main()
