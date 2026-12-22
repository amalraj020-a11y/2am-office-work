import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amala.config import load_config
from amala import leetcode_basics
from amala.departments import leetcode
from amala.execlog import ExecLog
from amala.providers import Chain, Provider
from amala.runner import run_slot
from amala.scheduler import Slot
from amala.state import State
from amala.timeutil import slot_instant

CATALOG = {p["slug"]: p for p in json.loads((ROOT / "config" / "leetcode-catalog.json").read_text())}

TWO_SUM = "class Solution:\n    def twoSum(self, nums: List[int], target: int) -> List[int]:\n        seen = {}\n        for i, x in enumerate(nums):\n            if target - x in seen:\n                return [seen[target - x], i]\n            seen[x] = i\n"
GROUP = "class Solution:\n    def groupAnagrams(self, strs):\n        d = defaultdict(list)\n        for w in strs:\n            d[''.join(sorted(w))].append(w)\n        return list(d.values())\n"
THREE = ("class Solution:\n    def threeSum(self, nums):\n        nums.sort(); out = []\n        for i in range(len(nums) - 2):\n"
         "            if i and nums[i] == nums[i-1]: continue\n            l, r = i + 1, len(nums) - 1\n            while l < r:\n"
         "                s = nums[i] + nums[l] + nums[r]\n                if s < 0: l += 1\n                elif s > 0: r -= 1\n"
         "                else:\n                    out.append([nums[i], nums[l], nums[r]]); l += 1\n                    while l < r and nums[l] == nums[l-1]: l += 1\n"
         "        return out\n")
COIN = "class Solution:\n    def coinChange(self, coins, amount):\n        INF = amount + 1\n        dp = [0] + [INF] * amount\n        for a in range(1, amount + 1):\n            for c in coins:\n                if c <= a: dp[a] = min(dp[a], dp[a - c] + 1)\n        return -1 if dp[amount] >= INF else dp[amount]\n"
MERGE = "class Solution:\n    def merge(self, intervals):\n        out = []\n        for a, b in sorted(intervals):\n            if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], b)\n            else: out.append([a, b])\n        return out\n"
STAIRS = "class Solution:\n    def climbStairs(self, n):\n        a, b = 1, 1\n        for _ in range(n): a, b = b, a + b\n        return a\n"


class CatalogAndHarness(unittest.TestCase):
    def assert_passes(self, slug, code):
        report = leetcode.verify(CATALOG[slug], code)
        self.assertTrue(all(r["passed"] for r in report), report)

    def test_correct_solutions_pass_all_catalog_tests(self):
        for slug, code in [("two-sum", TWO_SUM), ("group-anagrams", GROUP), ("3sum", THREE), ("coin-change", COIN),
                           ("merge-intervals", MERGE), ("climbing-stairs", STAIRS)]:
            with self.subTest(slug):
                self.assert_passes(slug, code)

    def test_wrong_and_crashing_and_slow_solutions_fail(self):
        wrong = "class Solution:\n    def climbStairs(self, n):\n        return n\n"
        crash = "class Solution:\n    def climbStairs(self, n):\n        return 1 // 0\n"
        slow = "class Solution:\n    def climbStairs(self, n):\n        while True: pass\n"
        for code in (wrong, crash, slow):
            report = leetcode.verify(CATALOG["climbing-stairs"], code)
            self.assertFalse(all(r["passed"] for r in report))

    def test_bool_is_not_int(self):
        self.assertFalse(leetcode.same("exact", 1, True)); self.assertTrue(leetcode.same("exact", True, True))
        self.assertTrue(leetcode.same("unordered", [["b", "a"], ["c"]], [["c"], ["a", "b"]]))

    def test_catalog_is_well_formed(self):
        self.assertGreaterEqual(len(CATALOG), 15)
        for p in CATALOG.values():
            self.assertTrue(p["url"].startswith("https://leetcode.com/problems/")); self.assertIn(p["method"], p["signature"])
            self.assertGreaterEqual(len(p["tests"]), 4)


class LeetCodeDepartment(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = load_config(state_dir=self.tmp / "s"); self.state = State(self.cfg.state_dir); self.log = ExecLog(self.state, echo=False)
        self.repo = self.tmp / "repo"; (self.repo / "config").mkdir(parents=True)
        shutil.copy(ROOT / "config/leetcode-catalog.json", self.repo / "config")
        only_main = mock.patch.object(leetcode_basics, "PROBLEMS", []); only_main.start(); self.addCleanup(only_main.stop)

    def chain(self, *codes):
        seq = [json.dumps({"code": c, "approach": "hash map", "time_complexity": "O(n)", "space_complexity": "O(n)"}) for c in codes]
        return Chain([Provider("gemini", "k", "m")], state=self.state, sleep=lambda s: None,
                     transport=lambda url, payload, headers, timeout=60: {"candidates": [{"content": {"parts": [{"text": seq.pop(0)}]}}]})

    def run_dept(self, chain):
        slot = Slot(self.cfg.departments["leetcode"], slot_instant(dt.date(2026, 12, 18), "13:00"))
        return run_slot(self.cfg, self.state, chain, slot, self.log, repo=self.repo, now=dt.datetime(2026, 12, 18, 7, 35, tzinfo=dt.timezone.utc))

    def test_account_is_raj_and_enabled_at_13_ist(self):
        d = self.cfg.departments["leetcode"]
        self.assertEqual((d.ist_time, d.github_account, d.enabled), ("13:00", "raj", True))

    def test_verified_solution_saved_with_honest_status(self):
        job = self.run_dept(self.chain(TWO_SUM))
        self.assertEqual(job["status"], "COMPLETED")
        entry = json.loads((self.repo / "leetcode/progress.json").read_text())["entries"][0]
        self.assertEqual((entry["slug"], entry["submission_status"], entry["leetcode_acceptance"]), ("two-sum", "NOT_SUBMITTED", "UNVERIFIED"))
        self.assertIn("NOT_SUBMITTED", (self.repo / "solutions/python/leetcode-two-sum.py").read_text())
        self.assertEqual(json.loads((self.repo / ".amala-run/commits.json").read_text())[0]["account"], "raj")

    def test_repair_then_pass_and_double_failure(self):
        bad = "class Solution:\n    def twoSum(self, nums, target):\n        return [0, 0]\n"
        self.assertEqual(self.run_dept(self.chain(bad, TWO_SUM))["status"], "COMPLETED")

    def test_double_failure_publishes_nothing(self):
        bad = "class Solution:\n    def twoSum(self, nums, target):\n        return [0, 0]\n"
        self.assertEqual(self.run_dept(self.chain(bad, bad))["status"], "FAILED")
        self.assertFalse((self.repo / "leetcode").exists())

    def test_next_problem_after_first_is_solved(self):
        self.run_dept(self.chain(TWO_SUM))
        self.assertEqual(sorted(leetcode.solved_slugs(self.repo)), ["two-sum"])
        todo = [t["slug"] for t in CATALOG.values() if t["slug"] not in leetcode.solved_slugs(self.repo)]
        self.assertNotIn("two-sum", todo)

    def test_day_folder_named_by_topic_and_old_days_backfilled(self):
        self.run_dept(self.chain(TWO_SUM))
        folder = self.repo / "leetcode-solution/day1-arrays"
        self.assertIn("Two Sum", (folder / "question.md").read_text()); self.assertIn("twoSum", (folder / "answer.py").read_text())
        progress = self.repo / "leetcode/progress.json"
        entries = json.loads(progress.read_text())["entries"]
        shutil.rmtree(folder)
        for key in ("day_number", "question_path", "answer_path"):
            del entries[0][key]
        files = leetcode.backfill(self.repo, entries, list(CATALOG.values()))
        self.assertEqual(sorted(files), ["leetcode-solution/day1-arrays/answer.py", "leetcode-solution/day1-arrays/question.md"])
        self.assertEqual(leetcode.backfill(self.repo, entries, list(CATALOG.values())), {})


class Basics(unittest.TestCase):
    def test_thirty_unique_problems_starting_with_if_else(self):
        slugs = [p["slug"] for p in leetcode_basics.PROBLEMS]
        self.assertEqual((len(slugs), len(set(slugs)), leetcode_basics.PROBLEMS[0]["topic"]), (30, 30, "if-else"))
        self.assertFalse(set(slugs) & set(CATALOG)); self.assertTrue(set(CATALOG) <= set(leetcode_basics.TOPICS))
        for p in leetcode_basics.PROBLEMS:
            self.assertGreaterEqual(len(p["tests"]), 4)


if __name__ == "__main__":
    unittest.main()
