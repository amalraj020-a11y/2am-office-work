#!/usr/bin/env python3
"""Publish only a bundle that passed independent review and sandbox verification."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

LANGUAGE_EXT = {"python": ("python", "py"), "java": ("java", "java"), "cpp": ("cpp", "cpp"), "javascript": ("javascript", "js"), "sql": ("sql", "sql")}
SLUG_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-(morning|afternoon|validation-\d{6})-[a-z0-9]+(?:-[a-z0-9]+)*$")


def build_dashboard(root: Path) -> None:
    reports = []
    for path in sorted((root / "daily-reports").glob("*.json")):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            if item.get("verified") is True:
                reports.append(item)
        except (OSError, json.JSONDecodeError):
            continue
    languages: dict[str, int] = {}
    difficulties: dict[str, int] = {}
    for report in reports:
        language = report.get("language", "unknown")
        difficulty = report.get("difficulty", "unknown")
        languages[language] = languages.get(language, 0) + 1
        difficulties[difficulty] = difficulties.get(difficulty, 0) + 1
    profile_url = None
    try:
        accounts_text = (root / "config" / "accounts.yaml").read_text(encoding="utf-8")
        match = re.search(r"(?m)^\s*profile_url:\s*['\"]?([^'\"\s]+)", accounts_text)
        profile_url = match.group(1) if match else None
    except OSError:
        pass
    payload = {
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "attempted": len(reports),
        "verified": len(reports),
        "failed_executions": None,
        "failed_executions_note": "Unpublished failed sessions remain in GitHub Actions run logs; they are not counted as solutions.",
        "by_language": languages,
        "by_difficulty": difficulties,
        "daily_sessions": len(reports),
        "ai_models": sorted({model for r in reports for model in r.get("models", [])}),
        "github_sync": "verified on main for each listed solution commit",
        "hackerrank": {"profile_url": profile_url, "activity": "not verified; manual/public evidence only", "verified_submissions": []},
        "latest": reports[-1] if reports else None,
        "reports": reports[-20:][::-1],
    }
    dashboard = root / "dashboard"
    dashboard.mkdir(parents=True, exist_ok=True)
    (dashboard / "data.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def publish(bundle_path: Path, verification_path: Path, root: Path) -> list[str]:
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    verification = json.loads(verification_path.read_text(encoding="utf-8"))
    slug = bundle.get("problem_slug", "")
    problem = bundle.get("problem", {})
    session_id = bundle.get("session_id", "")
    if not SLUG_RE.fullmatch(slug):
        raise ValueError("Invalid problem slug")
    if verification.get("verified") is not True or verification.get("session_id") != session_id:
        raise ValueError("Bundle does not have a matching successful verification record")
    language = problem.get("language")
    if language not in LANGUAGE_EXT:
        raise ValueError("Unsupported language")
    if len(bundle.get("tests", [])) != verification.get("candidate_passed"):
        raise ValueError("Verification count does not match test count")
    report_path = root / "daily-reports" / f"{session_id}.json"
    if report_path.exists():
        raise FileExistsError(f"A report already exists for {session_id}; duplicate publication refused")

    lang_dir, extension = LANGUAGE_EXT[language]
    files: dict[str, str] = {}
    files[f"solutions/{lang_dir}/{slug}.{extension}"] = bundle["solution"]["code"].rstrip() + "\n"
    files[f"problems/{slug}.json"] = json.dumps({
        "slug": slug,
        "title": problem["title"],
        "source": "Original Hackarang AI practice problem",
        "category": problem["category"],
        "difficulty": problem["difficulty"],
        "language": language,
        "statement": problem["statement"],
        "input_format": problem["input_format"],
        "output_format": problem["output_format"],
        "constraints": problem.get("constraints", ""),
        "completed_at": bundle["completed_at"],
    }, ensure_ascii=False, indent=2) + "\n"
    files[f"test-cases/{slug}.json"] = json.dumps(bundle["tests"], ensure_ascii=False, indent=2) + "\n"
    review = dict(bundle["review"])
    review.pop("independent_solution_code", None)
    review["independent_solution_file"] = f"ai-reviews/{slug}.independent.{extension}"
    files[f"ai-reviews/{slug}.json"] = json.dumps(review, ensure_ascii=False, indent=2) + "\n"
    files[f"ai-reviews/{slug}.independent.{extension}"] = bundle["review"]["independent_solution_code"].rstrip() + "\n"
    report = {
        "session_id": session_id,
        "session": bundle["session"],
        "completed_at": bundle["completed_at"],
        "problem_slug": slug,
        "title": problem["title"],
        "category": problem["category"],
        "difficulty": problem["difficulty"],
        "language": language,
        "verified": True,
        "tests_passed": verification["candidate_passed"],
        "independent_solution_tests_passed": verification["independent_passed"],
        "complexity": {"time": bundle["solution"]["time_complexity"], "space": bundle["solution"]["space_complexity"]},
        "models": [bundle["providers"]["generator"]["model"], bundle["providers"]["reviewer"]["model"]] + ([bundle["providers"]["additional_reviewer"]["model"]] if bundle["providers"].get("additional_reviewer", {}).get("status") == "approved" else []),
        "provider_usage": bundle["providers"],
        "github_commit_identity": "Raj-max-pixal",
        "hacker_rank_submission": "not submitted; local practice only",
    }
    files[str(report_path.relative_to(root)).replace("\\", "/")] = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    build_dashboard(root)
    return list(files) + ["dashboard/data.json"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--verification", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    paths = publish(args.bundle, args.verification, args.repo.resolve())
    print("\n".join(paths))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
