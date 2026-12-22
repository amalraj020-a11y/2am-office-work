# Amala foundation (Phase A + B)

Stdlib-only Python package `amala/`, run by GitHub Actions. It sits beside the existing Hackarang code
(`automation/`, `daily-practice.yml`, `hackerrank-practice.yml`), which is unchanged.

## How a run works
1. `amala-scheduler.yml` has one cron per IST slot (14 total, UTC equivalents; IST = UTC+5:30, no DST).
2. Each trigger restores state from the `amala-state` branch and runs `python -m amala tick`.
3. `tick` finds slots that are due (within a 6 h catch-up window, never before `go_live`), and `claim`s each
   one atomically in SQLite. A slot that is finished, locked or in retry cool-down is skipped, so duplicate or
   late triggers are harmless.
4. The department runs with a hard timeout. Outcomes: COMPLETED, PARTIALLY_COMPLETED, FAILED, BLOCKED
   (no credentials / all AI quota exhausted / missing integration), SKIPPED, AWAITING_RESPONSE.
5. Verified outputs are queued, then `commit-outputs` commits them with the department's identity
   (Raj departments: Raj-max-pixal, all others: amalraj020-a11y) and pushes; the commit URL is stored only after the push succeeds.
6. State, logs and `status/health.json` are pushed to `amala-state` (not `main`).
7. `amala-health.yml` runs hourly: catch-up tick, then a health check that fails the workflow when CRITICAL
   (missed schedule, failed job, stuck lock). GitHub's failure email is the alert channel until WhatsApp/email are connected.

## Modules
| File | Role |
|---|---|
| `config/amala.json` | 14 departments, accounts, scheduler policy, provider order |
| `amala/scheduler.py` | IST slots, catch-up, missed-run detection |
| `amala/state.py` | SQLite jobs/events/provider circuit breaker; atomic claim, retry cool-downs, stale-lock recovery |
| `amala/providers.py` | Gemini → Groq → DeepSeek → OpenAI Codex → Claude → Ollama Qwen3 chain |
| `amala/runner.py` | Executes one job, classifies errors honestly, records provider/model/fallbacks |
| `amala/execlog.py`, `redact.py` | Central JSONL + DB log; secrets redacted everywhere |
| `amala/reporting.py` | Session report (+55 min) and daily report builders; SMTP and WhatsApp Cloud API sinks |
| `amala/health.py` | Health checks |
| `amala/gitpublish.py` | Per-account commit identity, rebase, push |
| `amala/departments/` | `hackerrank` (1 AM), `daily_report` (1 AM daily email for all offices / 2 PM), `pending` (not built) |

## Cost and safety rules enforced in code
- Gemini and Groq are used first. DeepSeek is skipped unless the repo variable `AMALA_DEEPSEEK_FREE_OK=1`.
  OpenAI and Claude are skipped unless `AMALA_ALLOW_PAID=1`. Nothing paid is used silently.
- Auth failures and exhausted quota open a persistent circuit breaker (12 h / 6 h) so later runs do not keep calling.
- If every provider is unavailable the job is BLOCKED (paused), logged, and shown in the next report. No fallback to paid.
- Model-written code runs in an isolated Python subprocess: empty environment, temp directory, CPU/memory/file limits.
- A repository commit is never described as an accepted HackerRank submission.

## Secrets (GitHub → Settings → Secrets and variables → Actions)
AI: `GEMINI_API_KEY` (or `GEMINI`), `GROQ_API_KEY` (or `GROQ`), optional `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`.
Reports: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_TO`; `SMTP_HOST`, `SMTP_USER`, `SMTP_PASS`, `REPORT_EMAIL_TO`.
Variables (not secrets): `AMALA_DEEPSEEK_FREE_OK`, `AMALA_ALLOW_PAID`.

## Known limits
- This repository is public: `amala-state` is public too. Do not store outreach contacts or other personal data there;
  business-development records will need a private store before those departments go live.
- The default `GITHUB_TOKEN` only writes to this repository. Authoring a commit as Raj-max-pixal sets the identity;
  pushing into a repository owned by Raj-max-pixal would need a separate token (`RAJ_GITHUB_TOKEN`, not yet used).
- The existing `daily-practice.yml` and `hackerrank-practice.yml` still fire at 02:00 and 14:00 IST. They are independent of Amala.

## Update 2026-12-18: LeetCode, QA, operational safety
- **Canonical repository:** `amalraj020-a11y/2am-office-work` (the old name `Hackerrang-ai` redirects). No other repository exists or is needed.
- **LeetCode (13:00 IST, Raj-max-pixal):** `amala/departments/leetcode.py`, catalog `config/leetcode-catalog.json` built by
  `scripts/build_leetcode_catalog.py` (own-words summaries; expected outputs from independent brute-force references, never from the AI).
  Records `submission_status=NOT_SUBMITTED` and `leetcode_acceptance=UNVERIFIED`; never logs in or touches CAPTCHAs/contests.
- **QA (15:00 IST, Raj-max-pixal):** `amala/departments/qa_maintenance.py` + `amala/qa/`. Rotates through the owner's public repos
  (`config/qa.json`). Static checks, OSV.dev dependency advisories, deployment availability, latest Actions result, unit tests for trusted repos only.
  Fixes are PRs, never direct pushes. Issues/PRs in other repos need the `RAJ_GITHUB_TOKEN` secret; without it findings are reported as NOT_FILED.
  Possible secrets are counted but never published (value or location).
- **Public-state guard:** `python -m amala audit-state` runs before every `amala-state` push and aborts it if an email, phone number, secret or
  `[[PRIVATE]]` marker is present in any file or database column.
- **Private store for client/outreach data:** `amala/private_store.py`. Business-development departments must call `get_private_store()`;
  with no `AMALA_PRIVATE_STORE` secret the job is BLOCKED (never falls back to public storage). Dev backend is SQLite outside any git tree.
  Recommended production backend: free-tier Postgres (Neon or Supabase, TLS) or the Google Drive workbook once connected; Postgres backend is not implemented yet.
- **Old workflows:** `daily-practice.yml` and `hackerrank-practice.yml` no longer run on a schedule (both were failing every run); manual dispatch still works.
- **AWS:** disabled in `config/amala.json`; a test fails if any AWS credential/SDK reference appears in Amala code or workflows.
