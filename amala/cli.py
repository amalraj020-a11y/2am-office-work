"""Command line: tick | run | health | plan | identity | commit-outputs | report."""
from __future__ import annotations

import argparse
import datetime as dt
import re
import json
import os
import sys
import tempfile
from pathlib import Path

from . import gitpublish
from .config import ROOT, load_config
from .execlog import ExecLog
from .health import health_check, write_health
from .providers import Chain, build_providers
from .reporting import send_due_session_reports
from .runner import run_slot
from .scheduler import Slot, due_slots, next_slots
from .state import State
from .timeutil import iso, now_utc, parse_iso, slot_instant, to_ist


def _setup(args):
    sd = tempfile.mkdtemp(prefix="amala-dry-") if getattr(args, "dry_run", False) else args.state_dir
    cfg = load_config(state_dir=sd)
    state = State(cfg.state_dir)
    log = ExecLog(state)
    chain = Chain(build_providers(cfg.raw["providers"]), state=state)
    return cfg, state, log, chain


def _now(args) -> dt.datetime:
    return parse_iso(args.now) if getattr(args, "now", None) else now_utc()


def cmd_tick(args) -> int:
    cfg, state, log, chain = _setup(args)
    now = _now(args)
    slots = due_slots(cfg, now)
    if args.only:
        slots = [s for s in slots if s.department.id == args.only]
    log.info(f"tick at {to_ist(now).isoformat()} IST: {len(slots)} due slot(s): " + ", ".join(s.job_key for s in slots))
    ran = []
    for slot in slots:
        job = run_slot(cfg, state, chain, slot, log, repo=ROOT, now=now, dry_run=args.dry_run)
        if job is None:
            log.info(f"skip {slot.job_key}: already done, locked or retry not yet due")
        else:
            ran.append(job)
    if not args.dry_run:
        send_due_session_reports(cfg, state, now_utc() if not args.now else now, log)
    write_health(cfg, health_check(cfg, state, now))
    bad = [j for j in ran if j["status"] == "FAILED"]
    print(json.dumps({"ran": [{"job": j["job_key"], "status": j["status"]} for j in ran]}))
    return 1 if bad else 0


def cmd_run(args) -> int:
    cfg, state, log, chain = _setup(args)
    dept = cfg.departments[args.department]
    day = dt.date.fromisoformat(args.date) if args.date else to_ist(_now(args)).date()
    slot = Slot(dept, slot_instant(day, dept.ist_time))
    if args.force:
        state.clear_provider_blocks()  # a manual override also re-tests providers an earlier run had circuit-broken
    job = run_slot(cfg, state, chain, slot, log, repo=ROOT, now=_now(args), force=args.force, dry_run=args.dry_run)
    if job is None:
        prior = state.get(slot.job_key)
        print(json.dumps({"job": slot.job_key, "status": "NOT_RUN", "reason": "duplicate protection: " + (f"already {prior['status']}" if prior else "claim refused (running, retry window or attempt limit)")}))
    else:
        print(json.dumps({"job": job["job_key"], "status": job["status"], "error": job["error"]}, default=str))
    return 0 if job and job["status"] not in ("FAILED",) else (0 if job is None else 1)


def cmd_health(args) -> int:
    cfg, state, log, _ = _setup(args)
    report = health_check(cfg, state, _now(args))
    write_health(cfg, report)
    print(json.dumps(report, indent=2))
    return 1 if report["status"] == "CRITICAL" else 0


def cmd_probe(args) -> int:
    """Secret-safe connectivity check: which keys exist and what each provider answers. No state is changed."""
    from .providers import probe_all
    cfg = load_config(state_dir=args.state_dir)
    rows = probe_all(build_providers(cfg.raw["providers"]))
    lines = ["## Amala provider probe", "", "| Provider | Model | Key present | Paid gate | Result | Detail |", "|---|---|---|---|---|---|"]
    lines += [f"| {r['provider']} | `{r['model']}` | {r['key_present']} | {r['paid_gate']} | **{r['result']}** | {r.get('detail', '')} |" for r in rows]
    other = {n: bool(os.environ.get(n)) for n in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_TO", "SMTP_HOST", "SMTP_USER", "SMTP_PASS",
                                                    "REPORT_EMAIL_TO", "HACKERRANK_STORAGE_STATE_B64", "LEETCODE_SESSION_B64")}
    lines += ["", "Integration secrets present (values never printed): " + ", ".join(f"{k}={'yes' if v else 'NO'}" for k, v in other.items())]
    text = "\n".join(lines)
    print(text)
    out = cfg.state_dir / "status"
    out.mkdir(parents=True, exist_ok=True)
    (out / "probe.json").write_text(json.dumps({"checked_at": iso(now_utc()), "providers": rows, "secrets_present": other}, indent=2) + "\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    return 0 if any(r["result"] == "OK" for r in rows) else 1


def cmd_audit_state(args) -> int:
    from .privacy import audit_state_dir
    directory = Path(args.state_dir or ".amala-state")
    problems = audit_state_dir(directory)
    for item in problems:
        print(f"PRIVACY VIOLATION in public state: {item['kind']} in {item['file']} ({item['where']})")  # never prints the content
    print("state audit: " + ("FAILED, refusing to publish" if problems else "clean"))
    return 3 if problems else 0


def cmd_outreach_selftest(args) -> int:
    import json as _json, os
    from .outreach import selftest
    from .providers import Chain
    cfg = _json.loads((Path(__file__).resolve().parent.parent / "config" / "outreach.json").read_text())
    args.dry_run = True    # throw-away state dir: the self test never touches real state
    _, _, _, chain = _setup(args)
    rep = selftest.run_selftest(cfg, os.environ, args.department, chain=chain, wait_minutes=args.wait_minutes)
    print(rep.text()); print(f"selftest {args.department}: " + ("FAILED" if rep.failed else "no failures"))
    if os.environ.get("AMALA_PRIVATE_STORE") and not rep.failed:
        from .outreach.store import OutreachStore
        st = OutreachStore.open(os.environ["AMALA_PRIVATE_STORE"])
        ev = st.get_meta("golive_evidence", {}) or {}
        stamp = now_utc().isoformat(timespec="seconds")
        rows = {n: (s, d) for n, s, d in rep.rows}
        rd = rows.get("reply detected and linked to the sent message")
        if rd and rd[0] == "PASS":
            ev["optout_detected_at" if "opt_outs=1" in rd[1] else "reply_detected_at"] = stamp
        sup = rows.get("opted-out address is blocked by compliance gate")
        if sup and sup[0] == "PASS":
            ev["suppression_at"] = stamp
        if st.db.dialect == "postgres":   # real write-then-read round trip on the private PostgreSQL
            st.set_meta("persist_probe", stamp)
            if st.get_meta("persist_probe") == stamp:
                ev["db_persist_at"] = stamp
        pre = {n: s for n, s, _ in selftest.preflight(cfg, os.environ).rows}
        dns_ok = all(pre.get(n) == "PASS" for n in ("DNS: MX/receiving records exist for sending domain", "DNS: SPF record", "DNS: DKIM record", "DNS: DMARC record"))
        login_ok = (pre.get("SMTP login (nothing sent)") == "PASS") if os.environ.get("OUTREACH_SMTP_HOST") else bool(os.environ.get("RESEND_API_KEY"))
        imap_ok = pre.get("IMAP login (read-only)") == "PASS"
        if dns_ok and login_ok and imap_ok:
            ev["provider_auth_at"] = stamp
        st.set_meta("golive_evidence", ev)
        print("go-live evidence keys:", sorted(ev))
    return 1 if rep.failed else 0


def cmd_outreach_preflight(args) -> int:
    import json as _json, os
    from .outreach import selftest
    cfg = _json.loads((Path(__file__).resolve().parent.parent / "config" / "outreach.json").read_text())
    rep = selftest.preflight(cfg, os.environ)
    print(rep.text()); print(f"preflight: {len(rep.failed)} item(s) still to configure")
    return 0


def cmd_excel_sync(args) -> int:
    """Append finished jobs of the last 48 h to the owner's existing Drive workbook. Never fails the pipeline."""
    import os
    from . import excel_log
    state = State(Path(args.state_dir or ".amala-state"))
    jobs = [dict(j) for j in state.jobs_since(iso(now_utc() - dt.timedelta(hours=48)))]
    try:
        out = excel_log.sync(os.environ, jobs)
        print("excel sync:", out)
    except excel_log.NotConfigured as exc:
        print(f"excel sync: NOT_CONFIGURED ({exc})")
    except excel_log.Blocked as exc:
        print(f"excel sync: BLOCKED ({exc})")
    except Exception as exc:  # noqa: BLE001
        print(f"excel sync: FAILED ({type(exc).__name__}: {str(exc)[:160]})")
    return 0


def cmd_plan(args) -> int:
    cfg = load_config(state_dir=args.state_dir)
    for dept in sorted(cfg.departments.values(), key=lambda d: d.ist_time):
        print(f"{dept.ist_time} IST  {dept.id:<15} {'ENABLED ' if dept.enabled else 'disabled'} account={cfg.accounts[dept.github_account]['login']}")
    return 0


def cmd_identity(args) -> int:
    cfg = load_config(state_dir=args.state_dir)
    acct = cfg.account_for(args.department)
    print(json.dumps({"name": acct["author_name"], "email": acct["author_email"], "login": acct["login"]}))
    return 0


def cmd_commit(args) -> int:
    cfg = load_config(state_dir=args.state_dir)
    state = State(cfg.state_dir)
    done = gitpublish.commit_outputs(cfg, state, ROOT, push=not args.no_push)
    print(json.dumps([{k: v for k, v in d.items() if k != "paths"} for d in done], indent=2))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="amala")
    p.add_argument("--state-dir", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick"); t.add_argument("--now"); t.add_argument("--only"); t.add_argument("--dry-run", action="store_true"); t.set_defaults(fn=cmd_tick)
    r = sub.add_parser("run"); r.add_argument("department"); r.add_argument("--date"); r.add_argument("--now"); r.add_argument("--force", action="store_true"); r.add_argument("--dry-run", action="store_true"); r.set_defaults(fn=cmd_run)
    h = sub.add_parser("health"); h.add_argument("--now"); h.set_defaults(fn=cmd_health)
    sub.add_parser("probe").set_defaults(fn=cmd_probe)
    sub.add_parser("audit-state").set_defaults(fn=cmd_audit_state)
    s = sub.add_parser("outreach-selftest"); s.add_argument("department", choices=["bizdev_am", "bizdev_pm", "localweb_am", "localweb_pm"]); s.add_argument("--wait-minutes", type=float, default=0); s.set_defaults(fn=cmd_outreach_selftest)
    sub.add_parser("outreach-preflight").set_defaults(fn=cmd_outreach_preflight)
    sub.add_parser("excel-sync").set_defaults(fn=cmd_excel_sync)
    sub.add_parser("plan").set_defaults(fn=cmd_plan)
    i = sub.add_parser("identity"); i.add_argument("department"); i.set_defaults(fn=cmd_identity)
    c = sub.add_parser("commit-outputs"); c.add_argument("--no-push", action="store_true"); c.set_defaults(fn=cmd_commit)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
