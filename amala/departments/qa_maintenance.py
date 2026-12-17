"""3:00 PM IST MultiMax quality assurance and maintenance (GitHub account: Raj-max-pixal).

Inspects the owner's public repos plus configured extras (config/qa.json), rotating through the least recently inspected.
Per repo: static checks (frontend, accessibility, Python/JSON validity, hygiene), dependency advisories (OSV.dev),
deployment availability/latency, latest GitHub Actions result, and for explicitly trusted repos the unit-test suite.

Safety: repository code is never executed except for repos listed in `run_tests_for`; possible secrets are reported only
as counts (never values or locations) because the state/report branches are public; fixes are opened as pull requests,
never pushed to a default branch; issues/PRs need RAJ_GITHUB_TOKEN and are otherwise reported as NOT_FILED.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..qa import checks, fixes, github, osv
from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult

SEV = {"high": 0, "medium": 1, "low": 2}


def clone_repo(repo: str, dest: Path, token: str | None) -> None:
    url = f"https://github.com/{repo}.git"
    cmd = ["git"] + (["-c", "http.https://github.com/.extraheader=AUTHORIZATION: basic " +
                      __import__("base64").b64encode(f"x-access-token:{token}".encode()).decode()] if token else []) + \
          ["clone", "--quiet", "--depth", "1", url, str(dest)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        raise RuntimeError("clone failed")  # stderr may contain URLs/tokens: deliberately not propagated


def check_url(url: str, timeout: int = 10) -> dict:
    started = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": "Amala-MultiMax-QA/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read(2048)
            return {"ok": resp.status < 400, "status": resp.status, "seconds": round(time.monotonic() - started, 2)}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code, "seconds": round(time.monotonic() - started, 2)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": None, "error": type(exc).__name__, "seconds": round(time.monotonic() - started, 2)}


def run_unit_tests(root: Path) -> dict:
    """Trusted repos only. Isolated mode, short timeout, no secrets in the environment."""
    tests = root / "tests"
    if not tests.exists():
        return {"ran": False, "reason": "no tests directory"}
    mods = sorted(p.stem for p in tests.glob("test_*.py"))
    try:
        proc = subprocess.run([sys.executable, "-m", "unittest", *[f"tests.{m}" for m in mods]], cwd=root, capture_output=True, text=True,
                              timeout=300, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONDONTWRITEBYTECODE": "1"})
    except subprocess.TimeoutExpired:
        return {"ran": True, "passed": False, "detail": "timeout after 300s"}
    return {"ran": True, "passed": proc.returncode == 0, "detail": proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else ""}


# Replaceable in tests
CLONE, CHECK_URL, GH_API, OSV_POST, RUN_TESTS = clone_repo, check_url, github.request, osv.osv_post, run_unit_tests


class Department(BaseDepartment):
    def pick_repos(self, ctx, qa, memory) -> list[str]:
        names = list(qa["extra_repos"])
        for owner in qa["owners"]:
            try:
                names += [r["full_name"] for r in github.list_owner_repos(owner, GH_API)]
            except github.GitHubError as exc:
                ctx.log.warn(f"could not list repos for {owner}: {exc}")
        names = [n for n in dict.fromkeys(names) if n not in qa["exclude"]]
        names.sort(key=lambda n: memory.get("last_inspected", {}).get(n, ""))  # least recently inspected first
        return names[: qa["max_repos_per_run"]]

    def inspect(self, ctx, repo, qa, token) -> dict:
        tmp = Path(tempfile.mkdtemp(prefix="amala-qa-"))
        info = {"repo": repo, "findings": [], "notes": []}
        try:
            try:
                CLONE(repo, tmp / "src", token)
            except Exception:  # noqa: BLE001
                info["notes"].append("could not clone (private, renamed, or network)")
                info["findings"].append(checks.finding(repo, "access", "medium", "Repository could not be cloned for inspection"))
                return info
            src = tmp / "src"
            info["findings"] += checks.scan_repo(repo, src)
            vulns, status = osv.vulnerable_dependencies(repo, checks.parse_deps(src), OSV_POST)
            info["findings"] += vulns
            info["notes"].append(f"dependency advisory lookup: {status}")
            if repo in qa.get("run_tests_for", []):
                result = RUN_TESTS(src)
                info["tests"] = result
                if result.get("ran") and not result.get("passed"):
                    info["findings"].append(checks.finding(repo, "backend", "high", "Unit tests failing", result.get("detail", "")))
            url = qa["deployments"].get(repo)
            if url:
                live = CHECK_URL(url)
                info["deployment"] = {"url": url, **live}
                if not live["ok"]:
                    info["findings"].append(checks.finding(repo, "deployment", "high", f"Deployment unavailable ({live.get('status') or live.get('error')})", url))
                elif live["seconds"] > qa["slow_response_seconds"]:
                    info["findings"].append(checks.finding(repo, "performance", "low", f"Slow response ({live['seconds']}s)", url))
            try:
                run = github.latest_failed_run(repo, GH_API, token)
                if run:
                    info["findings"].append(checks.finding(repo, "ci", "medium", f"Latest GitHub Actions run failed: {run.get('name')}", run.get("html_url", "")))
            except github.GitHubError:
                info["notes"].append("Actions status unavailable")
            if token and repo in qa.get("autofix_repos", []) and any(f.get("fixable") for f in info["findings"]):
                info["pr"] = self.open_fix_pr(ctx, repo, tmp / "src", token, ctx.slot_time)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return info

    def open_fix_pr(self, ctx, repo, src: Path, token: str, when) -> str:
        applied = fixes.apply_safe_fixes(src)
        if not applied:
            return "NO_SAFE_FIX_APPLICABLE"
        branch = f"amala-qa/{to_ist(when).date().isoformat()}"
        acct = ctx.cfg.account_for(ctx.dept.id)
        env = {**os.environ, "GIT_AUTHOR_NAME": acct["author_name"], "GIT_AUTHOR_EMAIL": acct["author_email"],
               "GIT_COMMITTER_NAME": acct["author_name"], "GIT_COMMITTER_EMAIL": acct["author_email"]}
        auth = ["-c", "http.https://github.com/.extraheader=AUTHORIZATION: basic " + __import__("base64").b64encode(f"x-access-token:{token}".encode()).decode()]
        base = subprocess.run(["git", "-C", str(src), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True).stdout.strip()
        for cmd in (["checkout", "-q", "-b", branch], ["add", "-A"], ["commit", "-q", "-m", "QA: add missing viewport meta tag (automated, safe fix)"]):
            subprocess.run(["git", "-C", str(src), *cmd], check=True, capture_output=True, env=env)
        try:
            subprocess.run(["git", "-C", str(src), *auth, "push", "-q", "origin", branch], check=True, capture_output=True, timeout=120)
            return github.open_pr(repo, branch, base, "QA: add viewport meta tag", "Automated, reversible fix by Amala QA: " + json.dumps(applied), token, GH_API)
        except Exception as exc:  # noqa: BLE001
            return f"PR_FAILED ({type(exc).__name__})"

    def run(self, ctx: DeptContext) -> DeptResult:
        qa = json.loads((ctx.repo / "config" / "qa.json").read_text())
        mem_path = ctx.repo / "qa" / "findings.json"
        memory = json.loads(mem_path.read_text()) if mem_path.exists() else {"last_inspected": {}, "findings": {}}
        token = os.environ.get("RAJ_GITHUB_TOKEN") or None
        repos = self.pick_repos(ctx, qa, memory)
        if not repos:
            return DeptResult("BLOCKED", "No repositories could be listed or are configured for inspection.", {})
        date = to_ist(ctx.slot_time).date().isoformat()
        results = []
        for repo in repos:
            ctx.log.info(f"inspecting {repo}")
            results.append(self.inspect(ctx, repo, qa, token))
            memory["last_inspected"][repo] = date
        public, sensitive_count, issue_log = [], 0, []
        for res in results:
            for f in sorted(res["findings"], key=lambda f: SEV[f["severity"]]):
                if f["sensitive"]:
                    sensitive_count += 1
                    continue
                public.append(f)
                prev = memory["findings"].get(f["fingerprint"], {"first_seen": date})
                memory["findings"][f["fingerprint"]] = {**{k: f[k] for k in ("repo", "severity", "title", "path")}, "first_seen": prev["first_seen"],
                                                       "last_seen": date, "issue": prev.get("issue")}
                if qa["file_issues"] and f["severity"] in ("high", "medium") and f["repo"] != "" and not prev.get("issue"):
                    if token and f["category"] != "access":
                        try:
                            status, url = github.file_issue(f["repo"], f"[QA] {f['title']}", f"{f['detail']}\n\nPath: `{f['path']}`", f"amala-qa:{f['fingerprint']}", token, GH_API)
                            memory["findings"][f["fingerprint"]]["issue"] = url
                            issue_log.append({"fingerprint": f["fingerprint"], "status": status, "url": url})
                        except github.GitHubError as exc:
                            issue_log.append({"fingerprint": f["fingerprint"], "status": f"FAILED ({exc})"})
                    else:
                        issue_log.append({"fingerprint": f["fingerprint"], "status": "NOT_FILED (RAJ_GITHUB_TOKEN missing)" if not token else "NOT_FILED"})
        counts = {s: sum(1 for f in public if f["severity"] == s) for s in SEV}
        report = self.render(date, results, public, sensitive_count, issue_log, counts)
        rel_report = f"qa/reports/{date}.md"
        if ctx.dry_run:
            return DeptResult("COMPLETED", "[dry-run] QA report built; nothing written.", {"counts": counts})
        (ctx.repo / "qa" / "reports").mkdir(parents=True, exist_ok=True)
        (ctx.repo / rel_report).write_text(report, encoding="utf-8")
        mem_path.write_text(json.dumps(memory, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        clone_failures = sum(1 for r in results if any(f["category"] == "access" for f in r["findings"]))
        status = "PARTIALLY_COMPLETED" if clone_failures else "COMPLETED"
        summary = (f"Inspected {len(results)} repo(s): {counts['high']} high / {counts['medium']} medium / {counts['low']} low findings; "
                   f"{sensitive_count} sensitive finding(s) withheld from public output; "
                   f"issues: {sum(1 for i in issue_log if i['status'] == 'CREATED')} created, {sum(1 for i in issue_log if i['status'].startswith('NOT_FILED'))} not filed."
                   + (f" {clone_failures} repo(s) could not be cloned." if clone_failures else ""))
        return DeptResult(status, summary, {"repos": [r["repo"] for r in results], "counts": counts, "sensitive_withheld": sensitive_count,
                                            "report": rel_report, "issues": issue_log},
                          commits=[{"account": ctx.cfg.departments[ctx.dept.id].github_account, "paths": [rel_report, "qa/findings.json"],
                                    "message": f"QA health report {date}: {counts['high']}H/{counts['medium']}M/{counts['low']}L"}])

    def render(self, date, results, public, sensitive_count, issue_log, counts) -> str:
        lines = [f"# MultiMax project-health report - {date} (IST)", "",
                 f"Findings: **{counts['high']} high**, {counts['medium']} medium, {counts['low']} low. "
                 f"Sensitive findings withheld from this public report: **{sensitive_count}**"
                 + (" (re-run the scan locally to see them; no private channel is configured)." if sensitive_count else "."), ""]
        for res in results:
            lines += [f"## {res['repo']}", ""]
            if "deployment" in res:
                d = res["deployment"]
                lines.append(f"- Deployment {d['url']}: {'UP' if d['ok'] else 'DOWN'} (status {d.get('status') or d.get('error')}, {d['seconds']}s)")
            if "tests" in res:
                t = res["tests"]
                lines.append(f"- Unit tests: {'PASSED' if t.get('passed') else ('NOT RUN: ' + t.get('reason', '') if not t.get('ran') else 'FAILED: ' + t.get('detail', ''))}")
            lines += [f"- {n}" for n in res["notes"]]
            if "pr" in res:
                lines.append(f"- Safe-fix pull request: {res['pr']}")
            mine = [f for f in public if f["repo"] == res["repo"]]
            lines += ([f"- [{f['severity'].upper()}] {f['title']}" + (f" (`{f['path']}`)" if f["path"] else "") for f in mine] or ["- No public findings."])
            lines.append("")
        if issue_log:
            lines += ["## Issue filing", ""] + [f"- `{i['fingerprint']}`: {i['status']} {i.get('url', '')}" for i in issue_log] + [""]
        lines.append("Not checked: runtime behaviour of third-party repositories (their code is never executed), private repositories, and API/backend endpoints that are not listed in config/qa.json.")
        return "\n".join(lines) + "\n"
