"""01:00 / 14:00 IST progress report for Raj. The 01:00 run sends the single daily email covering every office repository. Built only from recorded job state (no invented success)."""
from __future__ import annotations

from ..reporting import build_daily_email, build_daily_report, send_email, send_whatsapp
from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult


class Department(BaseDepartment):
    def run(self, ctx: DeptContext) -> DeptResult:
        label = "AM" if ctx.dept.id.endswith("_am") else "PM"
        text = build_daily_report(ctx.state, ctx.cfg, ctx.now, label)
        out = ctx.repo / ".amala-run" / "reports"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{to_ist(ctx.slot_time).date().isoformat()}-{label}.txt"
        path.write_text(text, encoding="utf-8")
        ctx.log.info("daily report built", {"path": str(path)})
        if ctx.dry_run:
            return DeptResult("COMPLETED", "[dry-run] report built, not sent", {"report": text})
        status, detail = send_whatsapp(text)
        ctx.log.info(f"whatsapp: {status} ({detail})")
        details = {"report_text": text, "whatsapp_status": status, "whatsapp_detail": detail}
        if label == "AM":
            mail_status, mail_detail = send_email(*build_daily_email(ctx.state, ctx.cfg, ctx.now))
            ctx.log.info(f"daily email: {mail_status} ({mail_detail})")
            details.update(email_status=mail_status, email_detail=mail_detail)
            if mail_status == "ACCEPTED_BY_SMTP":
                return DeptResult("COMPLETED", f"Daily email accepted by the mail server; WhatsApp {status}.", details)
            if mail_status == "FAILED" and status != "ACCEPTED_BY_API":
                return DeptResult("FAILED", f"Report built but daily email failed: {mail_detail}", details)
        if status == "ACCEPTED_BY_API":
            return DeptResult("COMPLETED", f"Report built and accepted by WhatsApp API ({detail}).", details)
        if status == "FAILED":
            return DeptResult("FAILED", f"Report built but WhatsApp send failed: {detail}", details)
        return DeptResult("PARTIALLY_COMPLETED", f"Report built; WhatsApp {status}: {detail}. Not delivered.", details)
