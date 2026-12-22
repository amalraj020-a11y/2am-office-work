"""Report building and delivery sinks (email via SMTP, WhatsApp Cloud API).

Delivery statuses are deliberately conservative: an API accepting a request is ACCEPTED_BY_*, never DELIVERED.
Unconfigured sinks report NOT_CONFIGURED with the exact missing variables.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage

from . import office_report
from .redact import redact
from .scheduler import next_slots
from .state import State
from .timeutil import IST, iso, to_ist

EMAIL_VARS = ("SMTP_HOST", "SMTP_USER", "SMTP_PASS", "REPORT_EMAIL_TO")
WHATSAPP_VARS = ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_TO")


def _missing(names) -> list[str]:
    return [n for n in names if not os.environ.get(n)]


def job_line(job: dict) -> str:
    result = json.loads(job["result"]) if job.get("result") else {}
    when = to_ist(dt.datetime.fromisoformat(job["scheduled_at"])).strftime("%H:%M")
    extra = f" | commit: {job['commit_url']}" if job.get("commit_url") else ""
    prov = f" | AI: {job['provider']}/{job['model']}" if job.get("provider") else ""
    err = f" | error: {job['error']}" if job.get("error") else ""
    return f"- {when} IST {job['department']} [{job['status']}] attempts={job['attempts']}{prov}: {result.get('summary', '')}{extra}{err}"


def build_session_report(job: dict) -> tuple[str, str]:
    result = json.loads(job["result"]) if job.get("result") else {}
    subject = f"[Amala] {job['department']} {job['status']} ({job['job_key']})"
    lines = [f"Department: {job['department']}", f"Job: {job['job_id']}  Key: {job['job_key']}",
             f"GitHub account: {job['github_account']}", f"Scheduled: {to_ist(dt.datetime.fromisoformat(job['scheduled_at'])).isoformat()}",
             f"Actual start: {job['started_at']}  End: {job['finished_at']}  (UTC)",
             f"Status: {job['status']}   Attempts: {job['attempts']}", f"AI provider: {job.get('provider')} / {job.get('model')}",
             f"Summary: {result.get('summary', '')}", f"Commit: {job.get('commit_url') or 'none'}",
             f"Excel update: NOT_CONFIGURED", f"LinkedIn post: NOT_CONFIGURED", f"Error: {job.get('error') or 'none'}",
             f"Provider attempts: {json.dumps(result.get('provider_attempts', []))[:600]}"]
    return subject, "\n".join(lines)


OUTREACH_FIELDS = [("discovered", "Businesses discovered"), ("verified", "Verified business contacts"), ("prototypes", "Prototypes generated / demos published"),
                   ("emails_attempted", "Emails attempted"), ("accepted", "Accepted by provider"), ("delivered", "Confirmed deliveries (provider evidence)"),
                   ("bounces", "Bounces"), ("replies", "Replies (interested to review)"), ("opt_outs", "Unsubscribe requests"), ("failed", "Send failures")]


def outreach_section(jobs) -> list[str]:
    tot = {k: 0 for k, _ in OUTREACH_FIELDS}
    seen = 0
    for j in jobs:
        if j["department"].startswith(("bizdev_", "localweb_")) and j.get("result"):
            seen += 1
            res = json.loads(j["result"])
            for k in tot:
                v = res.get(k)
                tot[k] += v if isinstance(v, (int, float)) else 0
    if not seen:
        return ["Outreach: no outreach job in this window"]
    return ["Outreach (counts only; names and addresses stay in the private store):"] + [f"- {label}: {tot[k]}" for k, label in OUTREACH_FIELDS]


def build_daily_report(state: State, cfg, now: dt.datetime, label: str, hours: int = 12) -> str:
    since = iso(now - dt.timedelta(hours=hours))
    jobs = [j for j in state.jobs_since(since) if not j["department"].startswith("report_")]
    counts: dict[str, int] = {}
    for j in jobs:
        counts[j["status"]] = counts.get(j["status"], 0) + 1
    problems = [j for j in jobs if j["status"] in ("FAILED", "BLOCKED")]
    nxt = next_slots(cfg, now, 4)
    lines = [f"Amala {label} report - {to_ist(now).strftime('%d %b %Y %H:%M')} IST (last {hours}h)", "",
             "Status counts: " + (", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "no jobs ran in this window"), "",
             *outreach_section(jobs), "", "Jobs:"] + ([job_line(j) for j in jobs] or ["- none"]) + ["", "Failed / blocked:"] + \
            ([job_line(j) for j in problems] or ["- none"]) + ["", "Provider circuit breakers:"] + \
            ([f"- {p['provider']} blocked until {p['blocked_until']} ({p['kind']})" for p in state.provider_rows()
              if p["blocked_until"] > iso(now)] or ["- none"]) + \
            ["", "Not yet connected: " + ", ".join(x for x, ok in (("Drive workbook", bool(os.environ.get("AMALA_WORKBOOK_FILE_ID"))), ("LinkedIn", False), ("app_dev/web_dev departments", False)) if not ok),
             "", "Next scheduled: " + ", ".join(f"{s.department.id} {s.scheduled_at.strftime('%H:%M')} IST" for s in nxt)]
    return "\n".join(lines)


STATUS_WORDS = {"COMPLETED": "Done", "PARTIALLY_COMPLETED": "Partly done", "SKIPPED": "Skipped", "FAILED": "FAILED", "BLOCKED": "BLOCKED"}


def build_daily_email(state: State, cfg, now: dt.datetime, hours: int = 24, get=office_report.github_get) -> tuple[str, str]:
    """One plain-language email with the last day of work from every office repository (9, 10, 11, 12, 2 and 3)."""
    since = now - dt.timedelta(hours=hours)
    before = [office_report.repo_section(r, t, since, get) for r, t in office_report.BEFORE_2AM]
    after = [office_report.repo_section(r, t, since, get) for r, t in office_report.AFTER_2AM]
    jobs = [j for j in state.jobs_since(iso(since)) if not j["department"].startswith("report_")]
    done = sum(j["status"] == "COMPLETED" for j in jobs)
    problems = sum(j["status"] in ("FAILED", "BLOCKED") for j in jobs)
    day = to_ist(now - dt.timedelta(hours=12)).strftime("%d %b %Y")
    attention = problems + sum(bad for _, bad in before + after)
    subject = f"Amala daily work - {day}: " + (f"{attention} to check" if attention else "all OK")
    lines = [f"Amala's work for {day} (last {hours} hours)", ""]
    for section, _ in before:
        lines += section
    lines += [f"2 AM office - All departments (2am-office-work): {done} of {len(jobs)} jobs done", ""]
    for j in sorted(jobs, key=lambda x: x["scheduled_at"]):
        result = json.loads(j["result"]) if j.get("result") else {}
        dept = cfg.departments.get(j["department"])
        when = to_ist(dt.datetime.fromisoformat(j["scheduled_at"])).strftime("%I:%M %p").lstrip("0")
        lines.append(f"{when} - {dept.name if dept else j['department']}: {STATUS_WORDS.get(j['status'], j['status'])}")
        lines += [f"   {x}" for x in (result.get("summary"), j.get("error") and f"Error: {j['error']}", j.get("commit_url")) if x]
        lines.append("")
    if not jobs:
        lines += ["No jobs ran in this window.", ""]
    lines += [*outreach_section(jobs), ""]
    for section, _ in after:
        lines += section
    return subject, redact("\n".join(lines))


def send_email(subject: str, body: str) -> tuple[str, str]:
    missing = _missing(EMAIL_VARS)
    if missing:
        return "NOT_CONFIGURED", "missing secrets: " + ", ".join(missing)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, os.environ.get("SMTP_FROM") or os.environ["SMTP_USER"], os.environ["REPORT_EMAIL_TO"]
    msg.set_content(body)
    try:
        with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=30) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
            smtp.send_message(msg)
        return "ACCEPTED_BY_SMTP", "server accepted the message; inbox delivery is not confirmed"
    except Exception as exc:  # noqa: BLE001
        return "FAILED", redact(f"{type(exc).__name__}: {exc}")


def send_whatsapp(text: str) -> tuple[str, str]:
    missing = _missing(WHATSAPP_VARS)
    if missing:
        return "NOT_CONFIGURED", "missing secrets: " + ", ".join(missing)
    url = f"https://graph.facebook.com/v21.0/{os.environ['WHATSAPP_PHONE_ID']}/messages"
    payload = {"messaging_product": "whatsapp", "to": os.environ["WHATSAPP_TO"], "type": "text", "text": {"body": text[:3800]}}
    req = urllib.request.Request(url, json.dumps(payload).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
        mid = (data.get("messages") or [{}])[0].get("id")
        return ("ACCEPTED_BY_API", f"message id {mid}; delivery receipt not confirmed") if mid else ("FAILED", "no message id returned")
    except urllib.error.HTTPError as exc:
        return "FAILED", redact(f"HTTP {exc.code}: {exc.read(300).decode('utf-8', 'replace')}")
    except Exception as exc:  # noqa: BLE001
        return "FAILED", redact(f"{type(exc).__name__}: {exc}")


def send_due_session_reports(cfg, state: State, now: dt.datetime, log, sender=send_email) -> int:
    """Email a report 55 min after each slot once its job is finished. Retries only until the job is 24h old."""
    after = dt.timedelta(minutes=cfg.scheduler["session_report_after_minutes"])
    sent = 0
    for job in state.jobs_since(iso(now - dt.timedelta(hours=24))):
        if job["department"].startswith("report_") or job["status"] == "RUNNING":
            continue
        if job["report_status"] in ("ACCEPTED_BY_SMTP", "ACCEPTED_BY_API") or job["report_attempts"] >= 3:
            continue
        if dt.datetime.fromisoformat(job["scheduled_at"]) + after > now:
            continue
        subject, body = build_session_report(job)
        status, detail = sender(subject, body)
        state.set_report(job["job_key"], status, detail)
        log.info(f"session report {job['job_key']}: {status} ({detail})")
        sent += 1
    return sent
