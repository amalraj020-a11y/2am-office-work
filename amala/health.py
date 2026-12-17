"""Health monitoring: missed schedules, failures, stuck locks, provider circuit breakers, duplicates."""
from __future__ import annotations

import datetime as dt
import json

from .config import Config
from .scheduler import missed_slots, next_slots
from .state import State
from .timeutil import iso, to_ist


def health_check(cfg: Config, state: State, now: dt.datetime) -> dict:
    jobs = state.jobs_since(iso(now - dt.timedelta(hours=26)))
    issues = []
    for slot in missed_slots(cfg, state, now):
        issues.append({"severity": "critical", "type": "MISSED_SCHEDULE", "job": slot.job_key,
                       "detail": f"no run recorded for slot {slot.scheduled_at.isoformat()}"})
    for j in jobs:
        if j["status"] == "FAILED":
            issues.append({"severity": "critical", "type": "JOB_FAILED", "job": j["job_key"], "detail": j["error"], "attempts": j["attempts"]})
        elif j["status"] == "BLOCKED":
            issues.append({"severity": "warning", "type": "JOB_BLOCKED", "job": j["job_key"], "detail": j["error"]})
        elif j["status"] == "RUNNING" and (j["lock_expires_at"] or "") <= iso(now):
            issues.append({"severity": "critical", "type": "STUCK_RUNNING", "job": j["job_key"], "detail": "lock expired while RUNNING"})
        if j["report_status"] in ("FAILED",):
            issues.append({"severity": "warning", "type": "REPORT_DELIVERY_FAILED", "job": j["job_key"], "detail": j["report_detail"]})
    for p in state.provider_rows():
        if p["blocked_until"] > iso(now):
            issues.append({"severity": "warning", "type": "AI_PROVIDER_" + p["kind"].upper(), "job": None,
                           "detail": f"{p['provider']} blocked until {p['blocked_until']}: {p['reason']}"})
    status = "CRITICAL" if any(i["severity"] == "critical" for i in issues) else ("DEGRADED" if issues else "HEALTHY")
    return {"checked_at": iso(now), "checked_at_ist": to_ist(now).isoformat(), "status": status, "issues": issues,
            "jobs_last_26h": len(jobs),
            "next_slots": [f"{s.department.id} {s.scheduled_at.isoformat()}" for s in next_slots(cfg, now, 4)]}


def write_health(cfg: Config, report: dict) -> None:
    out = cfg.state_dir / "status"
    out.mkdir(parents=True, exist_ok=True)
    (out / "health.json").write_text(json.dumps(report, indent=2) + "\n")
