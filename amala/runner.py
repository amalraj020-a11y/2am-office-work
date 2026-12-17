"""Executes one claimed job: timeout, error classification, honest status, state + log recording."""
from __future__ import annotations

import datetime as dt
import json
import os
import signal
import traceback
from pathlib import Path

from .config import STATUSES, Config
from .departments import load_department
from .departments.base import DeptContext, DeptResult, MissingIntegration
from .execlog import ExecLog
from .providers import Chain, ProvidersExhausted
from .redact import redact
from .scheduler import Slot
from .state import State
from .timeutil import now_utc

COMMITS_FILE = ".amala-run/commits.json"


class JobTimeout(Exception):
    pass


def _alarm(seconds: int):
    def handler(signum, frame):
        raise JobTimeout(f"job exceeded {seconds}s")
    signal.signal(signal.SIGALRM, handler)
    signal.alarm(seconds)


def queue_commits(repo: Path, job_key: str, commits: list) -> None:
    if not commits:
        return
    path = repo / COMMITS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(path.read_text()) if path.exists() else []
    existing.extend({**c, "job_key": job_key} for c in commits)
    path.write_text(json.dumps(existing, indent=2))


def run_slot(cfg: Config, state: State, chain: Chain, slot: Slot, log: ExecLog, *, repo: Path,
             now: dt.datetime | None = None, force: bool = False, dry_run: bool = False) -> dict | None:
    now = now or now_utc()
    sch = cfg.scheduler
    dept = slot.department
    job = state.claim(job_key=slot.job_key, department=dept.id, scheduled_at=slot.scheduled_at.astimezone(dt.timezone.utc).isoformat(timespec="seconds"),
                      github_account=cfg.account_for(dept.id)["login"], run_id=os.environ.get("GITHUB_RUN_ID", "local"),
                      now=now, lock_minutes=sch["lock_minutes"], max_attempts=sch["max_attempts"], force=force)
    if job is None:
        return None  # duplicate trigger, already finished, or locked by another run
    jlog = log.bind(job["job_id"])
    jlog.info(f"START {dept.id} slot={slot.scheduled_at.isoformat()} attempt={job['attempts']} account={job['github_account']}")
    chain.attempts.clear(); chain.used = None
    ctx = DeptContext(cfg, dept, state, jlog, chain, now, slot.scheduled_at, slot.job_key, repo, dry_run)
    status, error, result = "FAILED", None, DeptResult("FAILED", "")
    try:
        _alarm(dept.timeout_s)
        result = load_department(dept.module).run(ctx)
        if result.status not in STATUSES:
            raise ValueError(f"department returned invalid status {result.status!r}")
        status = result.status
        if status in ("COMPLETED", "PARTIALLY_COMPLETED"):
            queue_commits(repo, slot.job_key, result.commits)
    except ProvidersExhausted as exc:
        status, error = "BLOCKED", f"all AI providers unavailable: {redact(exc)}"
        result = DeptResult("BLOCKED", error, {"provider_attempts": exc.attempts})
    except MissingIntegration as exc:
        status, error = "BLOCKED", f"missing integration: {redact(exc)}"
        result = DeptResult("BLOCKED", error)
    except Exception as exc:  # noqa: BLE001 - every failure must be recorded, never swallowed
        status = "FAILED"
        error = redact(f"{type(exc).__name__}: {exc}")
        jlog.error(error, {"trace": redact(traceback.format_exc())[-1500:]})
        result = DeptResult("FAILED", error)
    finally:
        signal.alarm(0)
    finished = now_utc()
    retry = sch["blocked_retry_minutes"] if status == "BLOCKED" else sch["failed_retry_minutes"]
    used = chain.used or {}
    payload = {"summary": result.summary, **result.details, "provider_attempts": chain.attempts}
    state.finish(slot.job_key, status=status, result=payload, error=error, now=finished,
                 provider=used.get("provider"), model=used.get("model"), fallbacks=chain.attempts, retry_minutes=retry)
    jlog.info(f"END {dept.id} status={status} provider={used.get('provider')} :: {redact(result.summary)[:300]}")
    return state.get(slot.job_key)
