"""1:00 AM IST HackerRank department (GitHub account: Raj-max-pixal).

Flow: pick next unsolved curated public-practice task -> ask AI chain for an original Python solution ->
execute it against sample + extra tests in a resource-limited subprocess with no secrets -> one bounded repair
attempt on failure -> save verified code, explanation and progress record -> queue a commit.

A repository commit is NOT an accepted HackerRank submission. Nothing here logs in to HackerRank, so
submission_status is always recorded as NOT_SUBMITTED until a human (or an authorised, supported flow)
submits and verifies it. The problem statement is never scraped: only the catalog's own short summary is used.
"""
from __future__ import annotations

import json
import os
import re
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult

LANG = "python"
SYSTEM = ("You are a careful competitive programmer. Return exactly one JSON object with keys: code (complete standalone "
          "Python 3 program reading stdin, writing stdout), approach, time_complexity, space_complexity. No markdown fences.")


def parse_json_object(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in model output")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("model output is not an object")
    return value


def _limits() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 2**20, 512 * 2**20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1 * 2**20, 1 * 2**20))
    os.setsid()


def run_python(code: str, stdin: str, timeout: float = 6.0) -> tuple[str, str, int]:
    """Run untrusted code: isolated mode, empty environment, temp cwd, CPU/memory/file limits."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "solution.py"
        path.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run([sys.executable, "-I", str(path)], input=stdin, capture_output=True, text=True,
                                  timeout=timeout, cwd=tmp, env={"PATH": "/usr/bin:/bin"}, preexec_fn=_limits)
            return proc.stdout, proc.stderr[-400:], proc.returncode
        except subprocess.TimeoutExpired:
            return "", "timeout", -9


def _norm(text: str) -> list[str]:
    return [line.rstrip() for line in text.strip().splitlines()]


def verify(code: str, tests: list[dict]) -> list[dict]:
    report = []
    for index, test in enumerate(tests, 1):
        out, err, rc = run_python(code, test["input"])
        ok = rc == 0 and _norm(out) == _norm(test["output"])
        report.append({"test": index, "passed": ok, "returncode": rc, "stderr": err if not ok else ""})
    return report


def solved_slugs(repo: Path) -> set[str]:
    """Slugs already finished: Accepted manual sessions + our own progress file."""
    done: set[str] = set()
    for path in (repo / "daily-reports").glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        text = f"{data.get('result', '')} {data.get('submission', '')}".lower()
        url = data.get("problem_url", "")
        if data.get("platform") == "HackerRank" and ("accept" in text or "solved" in text) and "/challenges/" in url:
            done.add(url.split("/challenges/", 1)[1].split("/", 1)[0])
    progress = repo / "hackerrank" / "progress.json"
    if progress.exists():
        for item in json.loads(progress.read_text()).get("entries", []):
            if item.get("verified_locally"):
                done.add(item["slug"])
    return done


def prompt_for(task: dict) -> str:
    return (f"Write an original, complete Python 3 solution for this public practice exercise.\n"
            f"Title: {task['title']}\nURL: {task['url']}\nSummary: {task['summary']}\n"
            f"Sample INPUT:\n{task['sample_input']}\nSample OUTPUT:\n{task['sample_output']}\n"
            "Read all input from stdin, print only the required output. No external packages, files or network. "
            "Return the JSON object only.")


class Department(BaseDepartment):
    def run(self, ctx: DeptContext) -> DeptResult:
        repo = ctx.repo
        catalog = json.loads((repo / "config" / "hackerrank-catalog.json").read_text())
        done = solved_slugs(repo)
        todo = [t for t in catalog if t["slug"] not in done]
        if not todo:
            return DeptResult("SKIPPED", "Curated HackerRank catalog is exhausted; add more public practice tasks to "
                                         "config/hackerrank-catalog.json. No repeat work was done.", {"catalog_size": len(catalog)})
        task = todo[0]
        ctx.log.info(f"selected {task['slug']} ({task['url']})")
        tests = [{"input": task["sample_input"], "output": task["sample_output"]}] + \
                [{"input": t["input"], "output": t["output"]} for t in task.get("extra_tests", [])]

        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt_for(task)}]
        solution, report = None, []
        for attempt in (1, 2):  # initial + one bounded repair, same conversation context
            raw = ctx.chain.complete(messages)
            try:
                solution = parse_json_object(raw)
                code = solution["code"]
                if not isinstance(code, str) or len(code) > 20000:
                    raise ValueError("invalid code field")
            except (ValueError, KeyError, json.JSONDecodeError) as exc:
                report = [{"test": 0, "passed": False, "stderr": f"unparseable model output: {exc}"}]
            else:
                report = verify(code, tests)
                if all(r["passed"] for r in report):
                    break
            ctx.log.warn(f"attempt {attempt} failed verification", {"report": report})
            messages += [{"role": "assistant", "content": raw},
                         {"role": "user", "content": "Your solution failed these checks: " + json.dumps(report)[:1200] +
                          " Fix it and return the JSON object only."}]
        else:
            return DeptResult("FAILED", f"No verified solution for {task['slug']} after repair attempt.", {"tests": report})

        passed = len(report)
        date = to_ist(ctx.slot_time).date().isoformat()
        used = ctx.chain.used or {}
        rel_code = f"solutions/python/hackerrank-{task['slug']}.py"
        rel_doc = f"hackerrank/explanations/{task['slug']}.md"
        header = (f'"""HackerRank practice: {task["title"]}\nURL: {task["url"]}\nVerified locally on {date} (IST) against '
                  f'{passed} tests.\nTime: {solution["time_complexity"]}  Space: {solution["space_complexity"]}\n'
                  f'Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).\n"""\n')
        explanation = (f"# {task['title']}\n\n- Problem: {task['url']}\n- Language: Python 3\n- Date (IST): {date}\n"
                       f"- Generated by: {used.get('provider')} / {used.get('model')}\n- Local verification: {passed}/{passed} tests passed "
                       f"(sample + extra)\n- **HackerRank submission: NOT_SUBMITTED.** Accepted status is unknown until a verified "
                       f"submission exists.\n\n## Approach\n{solution['approach']}\n\n## Complexity\n- Time: {solution['time_complexity']}"
                       f"\n- Space: {solution['space_complexity']}\n")
        progress_path = repo / "hackerrank" / "progress.json"
        progress = json.loads(progress_path.read_text()) if progress_path.exists() else {"entries": []}
        entry = {"slug": task["slug"], "title": task["title"], "url": task["url"], "date_ist": date, "language": LANG,
                 "verified_locally": True, "tests_passed": passed, "submission_status": "NOT_SUBMITTED",
                 "accepted_on_platform": False, "provider": used.get("provider"), "model": used.get("model"),
                 "solution_path": rel_code, "job_key": ctx.job_key}
        progress["entries"] = [e for e in progress["entries"] if e["slug"] != task["slug"]] + [entry]

        if ctx.dry_run:
            return DeptResult("COMPLETED", f"[dry-run] verified {task['slug']}; nothing written.", {"entry": entry})
        for rel, content in ((rel_code, header + solution["code"].rstrip() + "\n"), (rel_doc, explanation),
                             ("hackerrank/progress.json", json.dumps(progress, indent=2) + "\n")):
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        account = ctx.cfg.account_for(ctx.dept.id)
        return DeptResult("COMPLETED",
                          f"Solved and locally verified '{task['title']}' ({passed}/{passed} tests, Python). Saved to repo. "
                          f"HackerRank submission NOT performed (manual step).",
                          {"problem_url": task["url"], "solution": rel_code, "explanation": rel_doc, "tests_passed": passed,
                           "submission_status": "NOT_SUBMITTED", "accepted_on_platform": False},
                          commits=[{"account": ctx.cfg.departments[ctx.dept.id].github_account, "paths": [rel_code, rel_doc, "hackerrank/progress.json"],
                                    "message": f"HackerRank practice: {task['title']} (verified locally, not submitted)"}])
