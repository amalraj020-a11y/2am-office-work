"""What the other office repositories did in the last day, read from public GitHub data for the single daily email."""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request

from .timeutil import to_ist

OWNER = "amalraj020-a11y"
BEFORE_2AM = (("9am-office-work", "9 AM / 9 PM - Business AI outreach"), ("10am-office-work", "10 AM / 10 PM - Local business websites"),
              ("11am-office-work", "11 AM / 11 PM - Websites and apps"), ("12am-office-work", "12 AM / 12 PM - Cyber Guardian"))
AFTER_2AM = (("3am-office-work", "3 AM / 3 PM - Video studio"),)
IGNORED_WORKFLOWS = ("pages build and deployment",)
MAX_COMMITS = 8


def github_get(path: str):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "AmalaDailyMail/1.0"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    with urllib.request.urlopen(urllib.request.Request("https://api.github.com" + path, headers=headers), timeout=30) as r:
        return json.loads(r.read())


def _clock(value: str) -> str:
    return to_ist(dt.datetime.fromisoformat(value.replace("Z", "+00:00"))).strftime("%I:%M %p").lstrip("0")


def repo_section(repo: str, title: str, since: dt.datetime, get=github_get) -> tuple[list[str], int]:
    """Lines for one repository, and 1 if it needs attention (its latest run of some workflow failed, or nothing ran)."""
    stamp = since.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    head = f"{title} ({repo})"
    try:
        runs = get(f"/repos/{OWNER}/{repo}/actions/runs?per_page=100&created=%3E%3D{stamp}").get("workflow_runs", [])
        commits = get(f"/repos/{OWNER}/{repo}/commits?per_page=50&since={stamp}")
    except Exception as exc:  # noqa: BLE001 - one unreadable repository must not stop the mail
        return [f"{head}: COULD NOT CHECK ({type(exc).__name__})", ""], 1
    flows: dict[str, list[dict]] = {}
    for run in sorted(runs, key=lambda r: r["created_at"]):
        if run["name"] not in IGNORED_WORKFLOWS and run.get("conclusion") not in ("skipped", "cancelled"):
            flows.setdefault(run["name"], []).append(run)
    failing = [name for name, rs in flows.items() if rs[-1].get("conclusion") in ("failure", "timed_out", "startup_failure")]
    word = "NO RUNS FOUND" if not flows else "NEEDS ATTENTION" if failing else "OK"
    lines = [f"{head}: {word}"]
    for name, rs in flows.items():
        ok = sum(r.get("conclusion") == "success" for r in rs)
        running = sum(r.get("status") != "completed" for r in rs)
        parts = [f"{ok} worked", f"{len(rs) - ok - running} failed"] + ([f"{running} still running"] if running else [])
        lines.append(f"   {name}: {', '.join(parts)}; last at {_clock(rs[-1]['created_at'])}" + (f" - {rs[-1]['html_url']}" if name in failing else ""))
    titles = list(dict.fromkeys(c["commit"]["message"].splitlines()[0][:110] for c in commits))
    if titles:
        lines.append("   Saved work:")
        lines += [f"   - {t}" for t in titles[:MAX_COMMITS]] + ([f"   - and {len(titles) - MAX_COMMITS} more"] if len(titles) > MAX_COMMITS else [])
    return lines + [""], int(word != "OK")
