"""Minimal GitHub REST helper. Public reads work without a token; writes need RAJ_GITHUB_TOKEN (issues/PRs in Raj-max-pixal repos)."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class GitHubError(Exception):
    pass


def request(method: str, path: str, body: dict | None = None, token: str | None = None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Amala-MultiMax/1.0", "X-GitHub-Api-Version": "2022-11-28"}
    token = token or os.environ.get("GITHUB_TOKEN")  # reads of public data use the run's own token (avoids shared-IP rate limits)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request("https://api.github.com" + path, json.dumps(body).encode() if body is not None else None, headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise GitHubError(f"HTTP {exc.code} for {method} {path}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise GitHubError(f"{type(exc).__name__} for {method} {path}") from None


def list_owner_repos(owner: str, api=request) -> list[dict]:
    repos = api("GET", f"/users/{owner}/repos?per_page=100&type=owner&sort=pushed")
    return [r for r in repos if not r.get("fork") and not r.get("archived")]


def latest_failed_run(repo: str, api=request, token=None) -> dict | None:
    runs = api("GET", f"/repos/{repo}/actions/runs?per_page=5&status=completed", token=token).get("workflow_runs", [])
    return runs[0] if runs and runs[0].get("conclusion") == "failure" else None


def file_issue(repo: str, title: str, body: str, marker: str, token: str, api=request) -> tuple[str, str]:
    """Create an issue unless an open one already carries the marker. Returns (status, url)."""
    existing = api("GET", f"/repos/{repo}/issues?state=open&per_page=100", token=token)
    for issue in existing:
        if marker in (issue.get("body") or "") and "pull_request" not in issue:
            return "ALREADY_OPEN", issue["html_url"]
    created = api("POST", f"/repos/{repo}/issues", {"title": title[:200], "body": f"{body}\n\n<!-- {marker} -->"}, token=token)
    return "CREATED", created["html_url"]


def open_pr(repo: str, head: str, base: str, title: str, body: str, token: str, api=request) -> str:
    return api("POST", f"/repos/{repo}/pulls", {"title": title, "head": head, "base": base, "body": body}, token=token)["html_url"]
