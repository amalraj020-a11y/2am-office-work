"""1:00 PM IST LeetCode department (GitHub account: Raj-max-pixal). Same standards as the HackerRank department.

Picks the next unsolved problem from amala/leetcode_basics.py, then config/leetcode-catalog.json (own-words summaries, expected outputs from independent
brute-force references), asks the AI chain for a `class Solution`, runs it through a harness in the resource-limited sandbox,
allows one repair attempt, then saves code + explanation + progress and queues a commit.

Nothing here logs in to LeetCode, so no submission is made: submission_status is NOT_SUBMITTED and
leetcode_acceptance is UNVERIFIED. A repository commit is never reported as a LeetCode acceptance. CAPTCHAs, login
protections and contests/assessments are never touched.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import leetcode_basics
from ..sandbox import parse_json_object, run_python
from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult

SYSTEM = ("You are a careful competitive programmer. Return exactly one JSON object with keys: code (Python 3 source that "
          "defines `class Solution` with the requested method; no input(), no printing, no tests), approach, time_complexity, "
          "space_complexity. No markdown fences.")

HARNESS = '''
import json as _json, sys as _sys, copy as _copy
_tests = _json.loads(_sys.stdin.read())
_res = []
for _t in _tests:
    try:
        _res.append({"ok": True, "value": getattr(Solution(), %(method)r)(*_copy.deepcopy(_t["args"]))})
    except Exception as _e:
        _res.append({"ok": False, "error": type(_e).__name__ + ": " + str(_e)[:80]})
print(_json.dumps(_res))
'''
PRELUDE = "from typing import *\nimport collections, heapq, bisect, itertools, math, functools, re, string\nfrom collections import *\n"


def canon(value):
    if isinstance(value, list):
        return sorted((canon(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value


def same(compare: str, got, expected) -> bool:
    if compare == "sorted_flat":
        return isinstance(got, list) and sorted(got) == sorted(expected)
    if compare == "unordered":
        return canon(got) == canon(expected)
    return got == expected and isinstance(got, bool) == isinstance(expected, bool)


def verify(task: dict, code: str) -> list[dict]:
    program = PRELUDE + code + "\n" + HARNESS % {"method": task["method"]}
    out, err, rc = run_python(program, json.dumps(task["tests"]), timeout=10.0)
    if rc != 0:
        return [{"test": 0, "passed": False, "error": (err or "crashed")[-300:]}]
    try:
        results = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return [{"test": 0, "passed": False, "error": "harness produced no JSON result"}]
    report = []
    for index, (test, res) in enumerate(zip(task["tests"], results), 1):
        ok = bool(res.get("ok")) and same(task["compare"], res.get("value"), test["expected"])
        report.append({"test": index, "passed": ok, "error": "" if ok else (res.get("error") or "wrong answer")})
    if len(report) != len(task["tests"]):
        report.append({"test": 0, "passed": False, "error": "missing results"})
    return report


def solved_slugs(repo: Path) -> set[str]:
    path = repo / "leetcode" / "progress.json"
    if not path.exists():
        return set()
    return {e["slug"] for e in json.loads(path.read_text()).get("entries", []) if e.get("verified_locally")}


def prompt_for(task: dict) -> str:
    sample = task["tests"][0]
    return (f"Solve this public practice problem in Python 3.\nTitle: {task['title']}\nURL: {task['url']}\nDifficulty: {task['difficulty']}\n"
            f"Summary: {task['summary']}\nRequired signature inside `class Solution:`  {task['signature']}\n"
            f"Example call arguments: {json.dumps(sample['args'])}  ->  expected result: {json.dumps(sample['expected'])}\n"
            "Write an efficient, original solution. Return the JSON object only.")


def day_paths(day: int, slug: str) -> tuple[str, str]:
    folder = f"leetcode-solution/day{day}-{leetcode_basics.TOPICS.get(slug, slug)}"
    return f"{folder}/question.md", f"{folder}/answer.py"


def question_md(day: int, task: dict, date: str) -> str:
    sample = task["tests"][0]
    return (f"# Day {day}: {task['title']} ({task['difficulty']})\n\n- Problem: {task['url']}\n"
            f"- Topic: {leetcode_basics.TOPICS.get(task['slug'], 'general')}\n- Date (IST): {date}\n\n"
            f"## Summary\n{task['summary']}\n\n## Signature\n`{task['signature']}`\n\n"
            f"## Sample\nInput (args): {json.dumps(sample['args'])}\n\nExpected output: {json.dumps(sample['expected'])}\n")


def backfill(repo: Path, entries: list[dict], catalog: list[dict]) -> dict[str, str]:
    """Day folders for problems solved before folders existed. Updates the entries; returns {path: content}."""
    tasks, files = {t["slug"]: t for t in catalog}, {}
    for day, e in enumerate(entries, 1):
        source = repo / e.get("solution_path", "")
        if e.get("answer_path") or e["slug"] not in tasks or not source.is_file():
            continue
        question, answer = day_paths(day, e["slug"])
        files[question] = question_md(day, tasks[e["slug"]], e["date_ist"])
        files[answer] = source.read_text(encoding="utf-8")
        e.update(day_number=day, question_path=question, answer_path=answer)
    return files


class Department(BaseDepartment):
    def run(self, ctx: DeptContext) -> DeptResult:
        repo = ctx.repo
        catalog = leetcode_basics.PROBLEMS + json.loads((repo / "config" / "leetcode-catalog.json").read_text())
        todo = [t for t in catalog if t["slug"] not in solved_slugs(repo)]
        if not todo:
            return DeptResult("SKIPPED", "LeetCode catalog exhausted; add problems to amala/leetcode_basics.py. No repeat work done.",
                              {"catalog_size": len(catalog)})
        task = todo[0]
        ctx.log.info(f"selected {task['slug']} ({task['url']})")
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt_for(task)}]
        solution, report = None, []
        for attempt in (1, 2):
            raw = ctx.chain.complete(messages)
            try:
                solution = parse_json_object(raw)
                code = solution["code"]
                if not isinstance(code, str) or "class Solution" not in code or len(code) > 20000:
                    raise ValueError("code must define class Solution")
            except (ValueError, KeyError) as exc:
                report = [{"test": 0, "passed": False, "error": f"unusable model output: {exc}"}]
            else:
                report = verify(task, code)
                if report and all(r["passed"] for r in report):
                    break
            ctx.log.warn(f"attempt {attempt} failed verification", {"failed": [r for r in report if not r["passed"]][:4]})
            messages += [{"role": "assistant", "content": raw},
                         {"role": "user", "content": "Your solution failed: " + json.dumps([r for r in report if not r['passed']][:5])[:1200] +
                          " Fix it and return the JSON object only."}]
        else:
            return DeptResult("FAILED", f"No verified solution for {task['slug']} after repair attempt.", {"failures": [r for r in report if not r["passed"]][:5]})

        total = len(report)
        date = to_ist(ctx.slot_time).date().isoformat()
        used = ctx.chain.used or {}
        rel_code, rel_doc = f"solutions/python/leetcode-{task['slug']}.py", f"leetcode/explanations/{task['slug']}.md"
        path = repo / "leetcode" / "progress.json"
        progress = json.loads(path.read_text()) if path.exists() else {"entries": []}
        day_number = len(progress.get("entries", [])) + 1
        rel_question, rel_answer = day_paths(day_number, task["slug"])
        old_days = backfill(repo, progress["entries"], catalog)
        header = (f'"""LeetCode: {task["title"]} ({task["difficulty"]})\nURL: {task["url"]}\nVerified locally on {date} (IST): {total}/{total} tests.\n'
                  f'Time: {solution["time_complexity"]}  Space: {solution["space_complexity"]}\n'
                  f'Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).\n"""\n')
        explanation = (f"# {task['title']} ({task['difficulty']})\n\n- Problem: {task['url']}\n- Language: Python 3\n- Date (IST): {date}\n"
                       f"- Generated by: {used.get('provider')} / {used.get('model')}\n- Local verification: {total}/{total} tests passed\n"
                       f"- **LeetCode submission: NOT_SUBMITTED. Acceptance: UNVERIFIED.**\n\n## Approach\n{solution['approach']}\n\n"
                       f"## Complexity\n- Time: {solution['time_complexity']}\n- Space: {solution['space_complexity']}\n")
        question = question_md(day_number, task, date)
        answer_file = header + solution["code"].rstrip() + "\n"
        entry = {"slug": task["slug"], "title": task["title"], "url": task["url"], "difficulty": task["difficulty"], "date_ist": date,
                 "language": "python3", "verified_locally": True, "tests_passed": total, "submission_status": "NOT_SUBMITTED",
                 "leetcode_acceptance": "UNVERIFIED", "provider": used.get("provider"), "model": used.get("model"),
                 "solution_path": rel_code, "day_number": day_number, "question_path": rel_question, "answer_path": rel_answer,
                 "job_key": ctx.job_key}
        progress["entries"] = [e for e in progress["entries"] if e["slug"] != task["slug"]] + [entry]
        if ctx.dry_run:
            return DeptResult("COMPLETED", f"[dry-run] verified {task['slug']}; nothing written.", {"entry": entry})
        for rel, content in ((rel_code, answer_file), (rel_doc, explanation), (rel_question, question), (rel_answer, answer_file), *old_days.items(),
                             ("leetcode/progress.json", json.dumps(progress, indent=2) + "\n")):
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return DeptResult("COMPLETED",
                          f"Solved and locally verified '{task['title']}' ({total}/{total} tests). Saved to repo (day {day_number}: {rel_answer}). "
                          f"LeetCode submission NOT performed; acceptance UNVERIFIED.",
                          {"problem_url": task["url"], "solution": rel_code, "tests_passed": total, "submission_status": "NOT_SUBMITTED",
                           "leetcode_acceptance": "UNVERIFIED", "day_number": day_number},
                          commits=[{"account": ctx.cfg.departments[ctx.dept.id].github_account,
                                    "paths": [rel_code, rel_doc, rel_question, rel_answer, *old_days, "leetcode/progress.json"],
                                    "message": f"LeetCode practice: {task['title']} (day {day_number}, verified locally, not submitted)"}])
