"""Dependency advisories with severity + fixed versions (OSV.dev) and a public threat-intelligence digest (GitHub Advisory DB, CISA KEV).

Only package names/versions are sent to OSV. Threat intel is matched to our dependencies by exact ecosystem+package name;
fuzzy CISA-product matches are labelled "possible".
"""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.request

from ..qa.checks import finding

UA = {"User-Agent": "Amala-MultiMax-Cyber/1.0", "Accept": "application/json"}
SEV = {"CRITICAL": "high", "HIGH": "high", "MODERATE": "medium", "MEDIUM": "medium", "LOW": "low"}
ECO = {"pip": "PyPI", "npm": "npm", "go": "Go", "maven": "Maven", "rubygems": "RubyGems", "rust": "crates.io", "composer": "Packagist", "nuget": "NuGet"}


def http_json(url: str, payload: dict | None = None, headers: dict | None = None, timeout: int = 30):
    req = urllib.request.Request(url, json.dumps(payload).encode() if payload is not None else None, {**UA, **(headers or {}), **({"Content-Type": "application/json"} if payload is not None else {})},
                                 method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _vkey(v: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"[.\-+]", v)]


def fixed_version(vuln: dict, eco: str, name: str, current: str) -> str | None:
    best = None
    for aff in vuln.get("affected", []):
        pkg = aff.get("package", {})
        if pkg.get("name", "").lower() != name.lower() or pkg.get("ecosystem") != eco:
            continue
        for rng in aff.get("ranges", []):
            for ev in rng.get("events", []):
                fx = ev.get("fixed")
                if fx:
                    try:
                        if _vkey(fx) > _vkey(current) and (best is None or _vkey(fx) < _vkey(best)):
                            best = fx
                    except TypeError:
                        best = best or fx
    return best


def severity_of(vuln: dict) -> str:
    s = str((vuln.get("database_specific") or {}).get("severity", "")).upper()
    return SEV.get(s, "medium")


def audit_dependencies(repo: str, deps, post=http_json, get=http_json, detail_cap: int = 40) -> tuple[list[dict], str]:
    """Returns (findings, status OK|NO_DEPENDENCIES|UNAVAILABLE). Severity comes from the advisory itself; unknown -> medium."""
    if not deps:
        return [], "NO_DEPENDENCIES"
    try:
        hits = []   # (eco, name, ver, [ids])
        for i in range(0, len(deps), 100):
            chunk = deps[i:i + 100]
            res = post("https://api.osv.dev/v1/querybatch", {"queries": [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in chunk]}).get("results", [])
            for (e, n, v), r in zip(chunk, res):
                ids = [x["id"] for x in r.get("vulns", [])]
                if ids:
                    hits.append((e, n, v, ids))
        details, fetched = {}, 0
        out = []
        for e, n, v, ids in hits:
            sev, fixes, shown = "low", set(), []
            for vid in ids[:8]:
                if vid not in details and fetched < detail_cap:
                    try:
                        details[vid] = get(f"https://api.osv.dev/v1/vulns/{vid}"); fetched += 1
                    except Exception:  # noqa: BLE001 - severity stays unknown (medium) rather than guessed
                        details[vid] = None
                d = details.get(vid)
                s = severity_of(d) if d else "medium"
                sev = max((sev, s), key=("low", "medium", "high").index)
                if d and fixed_version(d, e, n, v):
                    fixes.add(fixed_version(d, e, n, v))
                shown.append(vid)
            fix = max(fixes, key=_vkey) if fixes else None
            advice = f"Upgrade {n} from {v} to {fix} or later." if fix else f"Upgrade {n} (no fixed version found in the advisory data) or replace it."
            out.append(finding(repo, "dependencies", sev, f"Vulnerable dependency {n}=={v} ({e}): {', '.join(shown[:4])}" + (" ..." if len(ids) > 4 else ""),
                               advice, f"{e}:{n}"))
        return out, "OK"
    except Exception:  # noqa: BLE001
        return [], "UNAVAILABLE"


def recent_advisories(get=http_json, token=None, now=None, days: int = 14) -> list[dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    hdr = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})}
    out = []
    for sev in ("critical", "high"):
        for a in get(f"https://api.github.com/advisories?type=reviewed&severity={sev}&per_page=20&sort=published&direction=desc", None, hdr):
            pub = (a.get("published_at") or "")[:10]
            try:
                if (now.date() - dt.date.fromisoformat(pub)).days > days:
                    continue
            except ValueError:
                continue
            pkgs = [(ECO.get((v.get("package") or {}).get("ecosystem", "").lower(), (v.get("package") or {}).get("ecosystem")), (v.get("package") or {}).get("name"))
                    for v in a.get("vulnerabilities", []) if v.get("package")]
            out.append({"id": a.get("ghsa_id"), "cve": a.get("cve_id"), "severity": sev, "summary": (a.get("summary") or "")[:160], "published": pub,
                        "url": a.get("html_url"), "packages": pkgs[:5]})
    return out


def recent_kev(get=http_json, url="https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", now=None, days: int = 14) -> list[dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    out = []
    for v in get(url).get("vulnerabilities", []):
        try:
            if (now.date() - dt.date.fromisoformat(v.get("dateAdded", ""))).days <= days:
                out.append({"cve": v["cveID"], "vendor": v.get("vendorProject"), "product": v.get("product"), "name": v.get("vulnerabilityName"),
                            "added": v.get("dateAdded"), "action": (v.get("requiredAction") or "")[:160], "url": f"https://nvd.nist.gov/vuln/detail/{v['cveID']}"})
        except ValueError:
            continue
    return out[:15]


def match_intel(advisories: list[dict], kev: list[dict], deps_by_repo: dict) -> list[dict]:
    """deps_by_repo: {repo: [(eco, name, ver)]}. Exact package match for advisories; token match (>=4 chars) for KEV, labelled possible."""
    rows = []
    for adv in advisories:
        for repo, deps in deps_by_repo.items():
            names = {(e, n.lower()) for e, n, _ in deps}
            for e, n in adv["packages"]:
                if n and (e, n.lower()) in names:
                    rows.append({"repo": repo, "kind": "exact", "id": adv["id"], "package": n, "severity": adv["severity"], "summary": adv["summary"], "url": adv["url"]})
    for k in kev:
        tokens = {t for t in re.split(r"[^a-z0-9]+", f"{k['vendor']} {k['product']}".lower()) if len(t) >= 4}
        for repo, deps in deps_by_repo.items():
            hit = sorted({n for _, n, _ in deps if n.lower() in tokens})
            if hit:
                rows.append({"repo": repo, "kind": "possible", "id": k["cve"], "package": ", ".join(hit[:3]), "severity": "high", "summary": k["name"], "url": k["url"]})
    return rows
