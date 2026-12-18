# Outreach activation checklist

Status: code complete and tested. **Live sending is OFF** until every box in sections A-C is ticked. Nothing here enables AWS or any paid service; everything runs on GitHub Actions. Free options are marked (free).

Check progress any time: Actions -> **outreach-selftest** -> Run workflow. It runs the tests, a preflight that lists exactly what is still missing, a public-state privacy scan, and the end-to-end self test (which only ever emails your test address).

## A. Credentials (GitHub -> Settings -> Secrets and variables -> Actions)
- [ ] `AMALA_PRIVATE_STORE` (secret): a private PostgreSQL URL, `postgresql://user:pass@host/db?sslmode=require` (free: Neon or Supabase). Holds prospects and message history; never the public `amala-state` branch. Tables are created and upgraded automatically (versioned migrations, tested on real PostgreSQL 16); the preflight prints the schema version.
- [ ] Mailbox on a domain you own, **either**
  - SMTP + IMAP secrets: `OUTREACH_SMTP_HOST`, `OUTREACH_SMTP_PORT`, `OUTREACH_SMTP_USER`, `OUTREACH_SMTP_PASS`, `OUTREACH_IMAP_HOST` (+ `OUTREACH_IMAP_USER`/`OUTREACH_IMAP_PASS` if different from SMTP); variable `OUTREACH_SMTP_SECURITY` = `starttls` (default) or `ssl`. IMAP is read-only and is how replies, bounces and opt-outs are detected. Use an app password, not your personal account password, and a dedicated mailbox rather than a personal one.
  - **or** `RESEND_API_KEY` (free tier 100/day, needs a verified domain; gives real delivery events).
- [ ] `OUTREACH_FROM_EMAIL` (secret), optional `OUTREACH_REPLY_TO` (secret). Set SPF, DKIM and DMARC DNS records for the sending domain.
- [ ] `OUTREACH_TEST_EMAIL` (secret): the one address the self test may send to.

## B. Configuration
- [ ] `config/outreach.json` -> `sender.postal_address`: a real physical address (legally required in commercial email in many countries). Live sending is blocked while empty.
- [ ] Review `rules.allowed_countries` (default IN, US, CA, AU, NZ, SG, AE, ZA, GB) against the anti-spam laws that apply to you. Not legal advice.
- [x] (done) GitHub Pages: Settings -> Pages -> Source "Deploy from a branch" -> `main` / `/docs`. Verify: the preflight line "GitHub Pages serves demo URLs" turns PASS (it fetches `/demos/_canary/`). I cannot change this repo setting from here.
- [ ] Optional variable `AMALA_SCREENSHOTS=1` to attach a preview PNG.

## C. Prove it, then go live
1. [ ] Run **outreach-selftest** for each department (`localweb_am`, `bizdev_am`, `localweb_pm`, `bizdev_pm`) with `wait_minutes` = 10. Check your test inbox: HTML renders, attachment opens, links work, Reply-To is right. Reply to it once with normal text and once with "unsubscribe" on separate runs; both must show as detected.
2. [ ] All lines PASS (delivery evidence is "SKIPPED" for SMTP - acceptance only is ever claimed; Resend can show DELIVERED).
3. [ ] Set variable `AMALA_OUTREACH_MODE` = `live`. Limits: 5 new emails per run, 20 per day, follow-ups at day 5 and 12 only.
4. Rollback: set `AMALA_OUTREACH_MODE` to anything else; sending stops at the next run.

## D. Google Drive workbook logging (your existing workbook, never a new one)
- [ ] In Google Cloud Console create a service account (free), create a JSON key, and enable the **Google Drive API** and **Google Sheets API** for that project.
- [ ] Share your existing workbook with the service account's `client_email` as **Editor**.
- [ ] Secrets: `GOOGLE_SERVICE_ACCOUNT_JSON` (the whole JSON), `AMALA_WORKBOOK_FILE_ID` (the long id in the workbook URL). Optional variable `AMALA_WORKBOOK_TAB` (default `Amala Log`; created inside your workbook if missing).
- A native Google Sheet is appended losslessly. An uploaded `.xlsx` is supported only if it holds no charts, images, pivots or macros (rewriting would destroy them); otherwise the sync reports BLOCKED and leaves the file untouched - use File > Save as Google Sheets and give me that id.
- Rows contain counts and statuses only, one row per job, idempotent on `job_key`. Until configured the step prints `NOT_CONFIGURED` and does nothing.

## E. Safe test-email procedure (no real client is ever contacted)
1. Secrets from section A in place; `AMALA_OUTREACH_MODE` left unset (live stays disabled).
2. Actions -> **outreach-selftest** -> Run workflow, department `localweb_am`, `wait_minutes` `10`.
3. Within 10 minutes open your test inbox: check formatting, the attachment, the links, and press Reply with a normal sentence. The run reports "reply detected".
4. Run again, this time answering with the word `unsubscribe`; expect `opt_outs=1`.
5. Repeat for `bizdev_am`, `localweb_pm`, `bizdev_pm`.
6. The run also scans the public `amala-state` branch for email addresses; it must print "no email addresses found".
Guarantees: the recipient guard refuses any address other than `OUTREACH_TEST_EMAIL`; the store is a throw-away in-memory database; nothing is committed or persisted. SMTP only proves the provider *accepted* the message; "delivered" is claimed only with Resend delivery events.

## F. GitHub Pages - DONE 2026-12-18 (kept for reference)
Enabled via the repository settings (main, /docs); the canary URL returns HTTP 200 (checked from Actions). Earlier cause of the 404:
GitHub Pages is not enabled on this repository (`has_pages: false`; the workflow token gets HTTP 403 when it tries to enable it - only a repository admin can). Fix, 30 seconds:
Repository -> **Settings** -> **Pages** -> *Build and deployment* -> Source **Deploy from a branch** -> Branch **main**, folder **/docs** -> **Save**. After about a minute `https://amalraj020-a11y.github.io/2am-office-work/demos/_canary/` must return 200. Verify by running the **pages-setup** workflow (prints the HTTP code) or the preflight line "GitHub Pages serves demo URLs".

## G. Scheduling
GitHub's `schedule` trigger is best-effort: observed on this repo, 2 of 14 daily cron runs fired and both were hours late (the old per-slot crons are replaced). The scheduler now polls at minutes 7, 27 and 47 of every hour; `tick` is idempotent and catches up for 6 hours, so each department starts within about 20 minutes of its slot when GitHub delivers the poll, and duplicate runs are impossible. Check delivery with the health monitor or `gh run list --event schedule`.

## H. Not part of outreach activation yet
WhatsApp, LinkedIn, `RAJ_GITHUB_TOKEN`, report-email SMTP secrets.

## What is enforced in code
Test mode can only address `OUTREACH_TEST_EMAIL` (guard refuses anything else); missing credentials never send; public sources only; MX/DNS and domain checks before a contact is verified; opt-out, country, daily-cap, domain-cooldown and follow-up rules checked before every send; claim-before-send plus idempotency key prevents duplicates; unknown outcomes are never auto-retried; "accepted" means the provider took the message, "delivered" only with delivery evidence; all public logs/state hold counts only and are audited for addresses before every push. Many email providers forbid cold email in their acceptable-use policy; use your own domain's mailbox.

## I. Exact secret formats (copy this list; never commit values)
| Name | Kind | Format / example shape |
|---|---|---|
| `AMALA_PRIVATE_STORE` | secret | `postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require` (Neon: copy "Connection string", pooled or direct both work) |
| `OUTREACH_FROM_EMAIL` | secret | `amala@yourdomain.tld` |
| `OUTREACH_REPLY_TO` | secret (optional) | monitored mailbox, may equal the from address |
| `OUTREACH_SMTP_HOST` / `_PORT` / `_USER` / `_PASS` | secret | e.g. `smtp.yourprovider.com` / `587` / mailbox login / app password |
| `OUTREACH_SMTP_SECURITY` | variable | `starttls` (587) or `ssl` (465) |
| `OUTREACH_IMAP_HOST` (+ `_USER`, `_PASS` if different) | secret | e.g. `imap.yourprovider.com` (SSL, port 993) |
| `RESEND_API_KEY` | secret | alternative to SMTP: `re_...` |
| `OUTREACH_TEST_EMAIL` | secret | the one inbox the self test may email |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | secret | whole JSON key file contents |
| `AMALA_WORKBOOK_FILE_ID` | secret or variable | id from `https://docs.google.com/spreadsheets/d/<ID>/edit` |

## J. Go-live gate (current state, 2026-12-18)
Both scheduler and self-test workflows are **pinned to `AMALA_OUTREACH_MODE: test`** in the workflow files; the repository variable of the same name is ignored (it still holds `live` because GitHub required an email-verification step to edit it). To go live after you confirm: change the pinned line in `.github/workflows/amala-scheduler.yml` to `${{ vars.AMALA_OUTREACH_MODE }}` and set the variable to `live`.
