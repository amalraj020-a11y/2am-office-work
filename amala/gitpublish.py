"""Commit queued department outputs with the correct per-department GitHub identity, then push.

Raj departments are authored as Raj-max-pixal, Amala departments as amalraj020-a11y. A commit is only
recorded as a commit URL after `git push` succeeds; failures leave the queue intact.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import time
from pathlib import Path

from .config import Config
from .redact import redact
from .state import State

QUEUE = ".amala-run/commits.json"


def _git(repo: Path, *args: str, env: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env={**os.environ, **(env or {})})
    if check and proc.returncode != 0:
        raise RuntimeError(redact(f"git {' '.join(args[:2])} failed: {proc.stderr.strip()[:300]}"))
    return proc


def _auth_args() -> list[str]:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"]


def commit_outputs(cfg: Config, state: State | None, repo: Path, *, push: bool = True, branch: str = "main") -> list[dict]:
    queue_path = repo / QUEUE
    if not queue_path.exists():
        return []
    queue = json.loads(queue_path.read_text())
    done: list[dict] = []
    for item in queue:
        acct = cfg.accounts[item["account"]]
        existing = [p for p in item["paths"] if (repo / p).exists()]
        if not existing:
            continue
        _git(repo, "add", "--", *existing)
        if _git(repo, "diff", "--cached", "--quiet", check=False).returncode == 0:
            continue  # nothing new: idempotent
        ident = {"GIT_AUTHOR_NAME": acct["author_name"], "GIT_AUTHOR_EMAIL": acct["author_email"],
                 "GIT_COMMITTER_NAME": acct["author_name"], "GIT_COMMITTER_EMAIL": acct["author_email"]}
        _git(repo, "commit", "-m", item["message"], env=ident)
        sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
        done.append({**item, "sha": sha, "pushed": False})
    if push and done:
        auth = _auth_args()
        last = cfg.accounts[done[-1]["account"]]   # rebase rewrites commits and needs a committer identity (the runner has none configured)
        rident = {"GIT_COMMITTER_NAME": last["author_name"], "GIT_COMMITTER_EMAIL": last["author_email"]}
        for attempt in range(1, 5):   # concurrent departments push to the same branch: re-fetch and retry on a lost race
            _git(repo, *auth, "fetch", "origin", branch)
            _git(repo, "rebase", "FETCH_HEAD", env=rident)
            pushed = _git(repo, *auth, "push", "origin", f"HEAD:{branch}", check=False)
            if pushed.returncode == 0:
                break
            if attempt == 4:
                raise RuntimeError(redact(f"git push failed after {attempt} attempts: {pushed.stderr.strip()[:300]}"))
            time.sleep(2 * attempt)
        slug = os.environ.get("GITHUB_REPOSITORY", "amalraj020-a11y/2am-office-work")
        for entry in done:  # shas changed by rebase: resolve by message
            sha = _git(repo, "log", "--format=%H", "-1", "--grep", entry["message"], "--fixed-strings").stdout.strip() or entry["sha"]
            entry["sha"], entry["pushed"] = sha, True
            entry["url"] = f"https://github.com/{slug}/commit/{sha}"
            if state:
                state.set_commit_url(entry["job_key"], entry["url"])
    queue_path.unlink()
    return done
