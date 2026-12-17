"""Dependency vulnerability lookup against OSV.dev (free, no key). Sends only package name + exact version."""
from __future__ import annotations

import json
import urllib.request

from .checks import finding


def osv_post(url: str, payload: dict) -> dict:
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json", "User-Agent": "Amala-MultiMax/1.0"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def vulnerable_dependencies(repo: str, deps: list[tuple[str, str, str]], post=osv_post) -> tuple[list[dict], str]:
    """Returns (findings, status) where status is OK / NO_DEPENDENCIES / UNAVAILABLE (never claims 'clean' when the lookup failed)."""
    if not deps:
        return [], "NO_DEPENDENCIES"
    found: list[dict] = []
    try:
        for i in range(0, len(deps), 100):
            chunk = deps[i:i + 100]
            body = {"queries": [{"package": {"ecosystem": eco, "name": name}, "version": ver} for eco, name, ver in chunk]}
            for (eco, name, ver), res in zip(chunk, post("https://api.osv.dev/v1/querybatch", body).get("results", [])):
                ids = [v["id"] for v in res.get("vulns", [])][:5]
                if ids:
                    found.append(finding(repo, "dependencies", "medium", f"Vulnerable dependency {name}=={ver} ({eco}): " + ", ".join(ids),"OSV advisories (severity not assessed)",
                                         f"{eco}:{name}"))
    except Exception as exc:  # noqa: BLE001
        return [], f"UNAVAILABLE ({type(exc).__name__})"
    return found, "OK"
