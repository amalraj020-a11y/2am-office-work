"""12:00 AM (night) and 12:00 PM (day) IST MultiMax Cybersecurity Operations (GitHub account: amalraj020-a11y).

Two rotating shifts over the same authorized scope (config/cyber.json):
  night - supply chain: dependency advisories (severity + fixed version from OSV), committed-secret COUNTS, workflow security, hygiene
  day   - code & exposure: static analysis, passive posture of authorized deployments, threat intel matched to our dependencies
Each shift inspects the least-recently-inspected repos for ITS focus. Findings are tracked (new / still open / resolved) in
security/findings.json. Possible secrets are only counted - values and locations never appear in public output.
Scope guard: no exploitation, fuzzing, credential testing or port scanning; posture checks run only against listed targets.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from ..cyber import advisories, posture, static
from ..qa import checks, github
from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult
from .qa_maintenance import clone_repo

CLONE, GH_API, HTTP = clone_repo, github.request, advisories.http_json
POSTURE = posture.check_target
SEV = {"high": 0, "medium": 1, "low": 2}


class Department(BaseDepartment):
    def pick_repos(self, ctx, cfg, memory, shift) -> list[str]:
        names = list(cfg["extra_repos"])
        for owner in cfg["owners"]:
            try:
                names += [r["full_name"] for r in github.list_owner_repos(owner, GH_API)]
            except github.GitHubError as exc:
                ctx.log.warn(f"could not list repos for {owner}: {exc}")
        names = [n for n in dict.fromkeys(names) if n not in cfg["exclude"]]
        seen = memory.get("last_inspected", {}).get(shift, {})
        names.sort(key=lambda n: seen.get(n, ""))
        return names[: cfg["max_repos_per_run"]]

    def inspect(self, ctx, repo, cfg, focus, now) -> dict:
        tmp = Path(tempfile.mkdtemp(prefix="amala-cyber-"))
        info = {"repo": repo, "findings": [], "notes": [], "deps": []}
        try:
            try:
                CLONE(repo, tmp / "src", None)       # public clone, no credentials
            except Exception:  # noqa: BLE001
                info["notes"].append("could not clone")
                info["failed"] = True
                return info
            src = tmp / "src"
            deps = checks.parse_deps(src)
            info["deps"] = deps
            if "dependencies" in focus:
                found, status = advisories.audit_dependencies(repo, deps, HTTP, HTTP)
                info["findings"] += found; info["notes"].append(f"dependency advisory lookup: {status}")
                if status == "UNAVAILABLE":
                    info["partial"] = True
            if "secrets" in focus:
                n = 0
                for p in checks.iter_files(src):
                    text = checks.read_text(p) if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".zip", ".pdf", ".woff", ".woff2", ".ttf", ".db"} else None
                    if p.name == ".env" or (p.name.startswith(".env.") and not p.name.endswith((".example", ".sample", ".template"))):
                        n += 1
                    elif text:
                        n += len(checks.check_secrets(repo, "", text))
                info["secrets_count"] = n
                if n:   # count only: the report branch is public
                    info["findings"].append(checks.finding(repo, "secrets", "high", f"{n} possible committed secret(s) detected (details withheld)",
                                                           "Rotate the credential first, then remove it from history (git filter-repo/BFG). Run the scan locally for locations.", sensitive=True))
            if "workflows" in focus:
                info["findings"] += static.workflow_scan(repo, src)
            if "hygiene" in focus:
                info["findings"] += static.hygiene_scan(repo, src)
            if "static" in focus:
                info["findings"] += static.static_scan(repo, src)
            if "posture" in focus and repo in cfg["authorized_targets"]:
                found, meta = POSTURE(repo, cfg["authorized_targets"][repo], cfg["authorized_targets"], now)
                info["findings"] += found; info["posture"] = meta
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return info

    def run(self, ctx: DeptContext) -> DeptResult:
        cfg = json.loads((ctx.repo / "config" / "cyber.json").read_text())
        shift_cfg = cfg["shifts"][ctx.dept.id]
        shift, focus = shift_cfg["label"], shift_cfg["focus"]
        date = to_ist(ctx.slot_time).date().isoformat()
        mem_path = ctx.repo / "security" / "findings.json"
        memory = json.loads(mem_path.read_text()) if mem_path.exists() else {"open": {}, "resolved": [], "last_inspected": {}}
        repos = self.pick_repos(ctx, cfg, memory, shift)
        if not repos:
            return DeptResult("BLOCKED", "No in-scope repositories could be listed (GitHub API unreachable or owners empty).", {})
        results = []
        for repo in repos:
            ctx.log.info(f"[{shift}] inspecting {repo}")
            results.append(self.inspect(ctx, repo, cfg, focus, ctx.now))
        ok = [r for r in results if not r.get("failed")]
        if not ok:
            return DeptResult("FAILED", "None of the in-scope repositories could be cloned.", {"repos": repos})

        intel = {"advisories": [], "kev": [], "matches": [], "status": "not in this shift"}
        if "intel" in focus:
            try:
                tok = os.environ.get("GITHUB_TOKEN")
                adv = advisories.recent_advisories(HTTP, tok, ctx.now, cfg["intel_days"])
                kev = advisories.recent_kev(HTTP, now=ctx.now, days=cfg["intel_days"])
                matches = advisories.match_intel(adv, kev, {r["repo"]: r["deps"] for r in ok})
                intel = {"advisories": adv[:12], "kev": kev[:10], "matches": matches, "status": "OK"}
                for m in matches:
                    ok[0]["findings"].append(checks.finding(m["repo"], "threat-intel", "high" if m["kind"] == "exact" else "medium",
                                                            f"Recent {m['severity']} advisory/KEV {m['id']} {'affects' if m['kind'] == 'exact' else 'may relate to'} {m['package']}",
                                                            f"{m['summary']} - review {m['url']} and upgrade/mitigate.", f"intel:{m['id']}"))
            except Exception as exc:  # noqa: BLE001
                intel["status"] = f"UNAVAILABLE ({type(exc).__name__})"

        all_findings = [f for r in ok for f in r["findings"]]
        seen_fp = {f["fingerprint"] for f in all_findings}
        inspected = {r["repo"] for r in ok}
        new = [f for f in all_findings if f["fingerprint"] not in memory["open"]]
        resolved = [fp for fp, v in memory["open"].items() if v["repo"] in inspected and v.get("shift") == shift and fp not in seen_fp]
        counts = {s: sum(1 for f in all_findings if f["severity"] == s) for s in SEV}
        sensitive = sum(1 for f in all_findings if f.get("sensitive"))
        partial = [r["repo"] for r in results if r.get("failed") or r.get("partial")] + ([f"intel:{intel['status']}"] if intel["status"].startswith("UNAVAIL") else [])
        status = "PARTIALLY_COMPLETED" if partial else "COMPLETED"
        public = [f for f in all_findings if not f.get("sensitive")]
        report = self.render(date, shift, cfg, results, public, sensitive, counts, intel, new, resolved, partial)
        rel = f"security/reports/{date}-{shift}.md"
        summary = (f"{shift.title()} shift: {len(ok)}/{len(results)} repos inspected, {counts['high']}H/{counts['medium']}M/{counts['low']}L findings "
                   f"({len(new)} new, {len(resolved)} resolved)" + (f"; partial: {', '.join(partial)}" if partial else ""))
        if ctx.dry_run:
            return DeptResult(status, "[dry-run] " + summary, {"counts": counts})
        now_iso = ctx.now.isoformat()
        for f in all_findings:
            prev = memory["open"].get(f["fingerprint"], {})
            memory["open"][f["fingerprint"]] = {"repo": f["repo"], "severity": f["severity"], "title": ("(withheld)" if f.get("sensitive") else f["title"])[:140],
                                                "first_seen": prev.get("first_seen", date), "last_seen": date, "shift": shift}
        for fp in resolved:
            memory["resolved"] = ([{**memory["open"].pop(fp), "resolved": date, "fingerprint": fp}] + memory["resolved"])[:100]
        memory["last_inspected"].setdefault(shift, {}).update({r["repo"]: now_iso for r in ok})
        (ctx.repo / "security" / "reports").mkdir(parents=True, exist_ok=True)
        (ctx.repo / rel).write_text(report, encoding="utf-8")
        mem_path.write_text(json.dumps(memory, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return DeptResult(status, summary,
                          {"shift": shift, "repos": [r["repo"] for r in ok], "counts": counts, "new": len(new), "resolved": len(resolved),
                           "sensitive_withheld": sensitive, "intel_status": intel["status"], "partial": partial, "report": rel},
                          commits=[{"account": ctx.cfg.departments[ctx.dept.id].github_account, "paths": [rel, "security/findings.json"],
                                    "message": f"Security {shift} shift {date}: {counts['high']}H/{counts['medium']}M/{counts['low']}L, {len(new)} new, {len(resolved)} resolved"}])

    def render(self, date, shift, cfg, results, public, sensitive, counts, intel, new, resolved, partial) -> str:
        L = [f"# MultiMax Cybersecurity Operations - {shift} shift - {date} (IST)", "",
             f"**Scope:** {cfg['scope_statement']}", "",
             f"Findings: **{counts['high']} high**, {counts['medium']} medium, {counts['low']} low | {len(new)} new, {len(resolved)} resolved since last inspection. "
             f"Sensitive findings (counts only, details withheld): **{sensitive}**."]
        if partial:
            L.append(f"\n**Partial coverage:** {', '.join(partial)}")
        L.append("")
        new_fp = {f["fingerprint"] for f in new}
        for r in results:
            L.append(f"## {r['repo']}\n")
            if r.get("failed"):
                L += ["- could not be cloned; not inspected", ""]; continue
            L += [f"- {n}" for n in r["notes"]]
            if "posture" in r:
                L.append(f"- authorized deployment check: {json.dumps(r['posture'])}")
            rows = sorted([f for f in r["findings"] if not f.get("sensitive")], key=lambda f: (SEV[f["severity"]], f["title"]))
            for f in rows[:40]:
                loc = f" (`{f['path']}{':' + str(f['line']) if f.get('line') else ''}`)" if f.get("path") else ""
                L.append(f"- [{f['severity'].upper()}]{' **NEW**' if f['fingerprint'] in new_fp else ''} {f['title']}{loc}\n  - Remediation: {f['detail']}")
            if len(rows) > 40:
                L.append(f"- ... {len(rows) - 40} more")
            L.append("")
        if intel["status"] != "not in this shift":
            L += ["## Threat intelligence (public sources)", "", f"Status: {intel['status']}. Sources: GitHub Advisory Database (reviewed, critical/high), CISA Known Exploited Vulnerabilities.", ""]
            L += [f"- {a['severity'].upper()} {a['id']} ({a['published']}): {a['summary']} - {a['url']}" for a in intel["advisories"][:8]]
            L += [f"- KEV {k['cve']} ({k['added']}): {k['vendor']} {k['product']} - {k['name']}" for k in intel["kev"][:8]]
            L.append(f"\nMatches against our dependencies: {len(intel['matches'])}" + ("" if intel["matches"] else " (none)"))
        L += ["", "Not covered: private repositories, runtime/authenticated testing, anything outside the listed authorized targets."]
        return "\n".join(L) + "\n"
