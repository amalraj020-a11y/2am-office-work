# Outreach activation checklist

Status: code complete and tested. **Live sending is OFF** until every box in sections A-C is ticked. Nothing here enables AWS or any paid service; everything runs on GitHub Actions. Free options are marked (free).

Check progress any time: Actions -> **outreach-selftest** -> Run workflow. It runs the tests, a preflight that lists exactly what is still missing, a public-state privacy scan, and the end-to-end self test (which only ever emails your test address).

## A. Credentials (GitHub -> Settings -> Secrets and variables -> Actions)
- [ ] `AMALA_PRIVATE_STORE` (secret): a private PostgreSQL URL, `postgresql://user:pass@host/db` (free: Neon or Supabase). Holds prospects and message history; never the public `amala-state` branch.
- [ ] Mailbox on a domain you own, **either**
  - SMTP + IMAP secrets: `OUTREACH_SMTP_HOST`, `OUTREACH_SMTP_PORT`, `OUTREACH_SMTP_USER`, `OUTREACH_SMTP_PASS`, `OUTREACH_IMAP_HOST` (+ `OUTREACH_IMAP_USER`/`OUTREACH_IMAP_PASS` if different from SMTP); variable `OUTREACH_SMTP_SECURITY` = `starttls` (default) or `ssl`. IMAP is read-only and is how replies, bounces and opt-outs are detected. Use an app password, not your personal account password, and a dedicated mailbox rather than a personal one.
  - **or** `RESEND_API_KEY` (free tier 100/day, needs a verified domain; gives real delivery events).
- [ ] `OUTREACH_FROM_EMAIL` (secret), optional `OUTREACH_REPLY_TO` (secret). Set SPF, DKIM and DMARC DNS records for the sending domain.
- [ ] `OUTREACH_TEST_EMAIL` (secret): the one address the self test may send to.

## B. Configuration
- [ ] `config/outreach.json` -> `sender.postal_address`: a real physical address (legally required in commercial email in many countries). Live sending is blocked while empty.
- [ ] Review `rules.allowed_countries` (default IN, US, CA, AU, NZ, SG, AE, ZA, GB) against the anti-spam laws that apply to you. Not legal advice.
- [ ] GitHub Pages: Settings -> Pages -> Source "Deploy from a branch" -> `main` / `/docs`. Verify: the preflight line "GitHub Pages serves demo URLs" turns PASS (it fetches `/demos/_canary/`). I cannot change this repo setting from here.
- [ ] Optional variable `AMALA_SCREENSHOTS=1` to attach a preview PNG.

## C. Prove it, then go live
1. [ ] Run **outreach-selftest** for each department (`localweb_am`, `bizdev_am`, `localweb_pm`, `bizdev_pm`) with `wait_minutes` = 10. Check your test inbox: HTML renders, attachment opens, links work, Reply-To is right. Reply to it once with normal text and once with "unsubscribe" on separate runs; both must show as detected.
2. [ ] All lines PASS (delivery evidence is "SKIPPED" for SMTP - acceptance only is ever claimed; Resend can show DELIVERED).
3. [ ] Set variable `AMALA_OUTREACH_MODE` = `live`. Limits: 5 new emails per run, 20 per day, follow-ups at day 5 and 12 only.
4. Rollback: set `AMALA_OUTREACH_MODE` to anything else; sending stops at the next run.

## D. Not part of outreach activation yet
Excel/Google Drive workbook logging (needs your workbook link and a Google service account or OAuth), WhatsApp, LinkedIn, `RAJ_GITHUB_TOKEN`, report-email SMTP secrets.

## What is enforced in code
Test mode can only address `OUTREACH_TEST_EMAIL` (guard refuses anything else); missing credentials never send; public sources only; MX/DNS and domain checks before a contact is verified; opt-out, country, daily-cap, domain-cooldown and follow-up rules checked before every send; claim-before-send plus idempotency key prevents duplicates; unknown outcomes are never auto-retried; "accepted" means the provider took the message, "delivered" only with delivery evidence; all public logs/state hold counts only and are audited for addresses before every push. Many email providers forbid cold email in their acceptable-use policy; use your own domain's mailbox.
