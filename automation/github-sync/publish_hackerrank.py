#!/usr/bin/env python3
"""Write a HackerRank solution only when sandbox and visible accepted checks pass."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--verification", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=Path("."))
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    verification = json.loads(args.verification.read_text(encoding="utf-8"))
    result = json.loads(args.result.read_text(encoding="utf-8"))
    if verification.get("verified") is not True:
        raise SystemExit("Sandbox verification did not pass; nothing was published.")
    if result.get("accepted") is not True or result.get("result") != "Accepted":
        raise SystemExit("No visibly accepted HackerRank verdict; nothing was published.")

    problem, solution = bundle["problem"], bundle["solution"]
    slug = problem["slug"]
    if not re.fullmatch(r"[a-z0-9-]+", slug) or not str(problem["url"]).startswith("https://www.hackerrank.com/challenges/"):
        raise SystemExit("Challenge metadata did not pass source validation.")
    session_id = bundle["session_id"]
    date, slot = bundle["date"], bundle["session"]
    suffix = f"{date}-{slot}-hackerrank-{slug}"
    root = args.repo
    problem_path = root / "problems" / f"{suffix}.json"
    solution_path = root / "solutions" / "python" / f"{suffix}.py"
    report_path = root / "daily-reports" / f"{session_id}.json"
    review_path = root / "ai-reviews" / f"{suffix}.json"
    if report_path.exists():
        raise SystemExit(f"Session report already exists: {report_path}; duplicate publication prevented.")

    metadata = {
        "slug": slug, "title": problem["title"], "source": "HackerRank public practice",
        "source_url": problem["url"], "description": problem["summary"],
        "difficulty": "public practice", "language": "python",
        "approach": solution["approach"], "time_complexity": solution["time_complexity"],
        "space_complexity": solution["space_complexity"], "completed_at": date,
        "result": "Accepted", "score": result.get("points"),
    }
    report = {
        "date": date, "timezone": "Asia/Kolkata", "session": session_id,
        "platform": "HackerRank", "problem": problem["title"], "problem_url": problem["url"],
        "language": "Python 3", "result": "Accepted", "score": result.get("points"),
        "submission_id": result.get("submission_id"), "submission_url": result.get("result_url"),
        "tests": {"local_sandbox": verification.get("tests", []), "sample_run_on_hackerrank": "passed"},
        "generator": bundle["generator"], "reviewer": bundle["review"]["provider"],
        "streak": "Accepted activity was verified for this date. The platform's consecutive-day streak counter is not claimed.",
        "repository_sync": "published after accepted result",
    }
    review = {"problem": problem["title"], "verdict": bundle["review"]["verdict"],
              "issues": bundle["review"]["issues"], "generator": bundle["generator"],
              "reviewer": bundle["review"]["provider"],
              "independent_approach": bundle["review"].get("approach", "")}

    for path in (problem_path, solution_path, report_path, review_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    problem_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    solution_path.write_text(
        f"# Problem: {problem['title']}\n# Source: {problem['url']}\n"
        f"# Approach: {solution['approach']}\n# Time: {solution['time_complexity']} | Space: {solution['space_complexity']}\n\n"
        + solution["code"].rstrip() + "\n", encoding="utf-8")
    review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for index, test in enumerate(bundle["tests"], start=1):
        (root / "test-cases" / f"{suffix}-{index}.in").write_text(test["input"], encoding="utf-8")
        (root / "test-cases" / f"{suffix}-{index}.expected").write_text(test["expected"], encoding="utf-8")
    print(f"Published accepted HackerRank work: {problem['title']} ({result.get('submission_id') or 'accepted record visible'}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

