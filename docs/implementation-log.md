# Implementation log

## 2026-12-18 (IST): Phase A foundation + Phase B HackerRank department
- Added `amala/` package, `config/amala.json`, two workflows (`amala-scheduler.yml`, `amala-health.yml`), `scripts/amala_state.sh`.
- Existing Hackarang code and workflows were not modified.
- Tests: `tests/test_amala.py` (35 tests) and existing `tests/test_core.py` (5): 40 pass.
- Fixed during testing: health check reported pre-launch slots as missed on a fresh install, so a `go_live` cutoff was added
  (first slots that count: 02:00 IST on 2026-12-18).
- End-to-end rehearsal in a scratch clone: real CLI tick, stand-in model server on the Ollama port, verification of 3 tests,
  commit authored by Raj-max-pixal, push to a local bare remote, duplicate trigger refused. Not yet run on GitHub Actions
  with real provider keys.

## 2026-12-18 (IST), second session
- Renamed references: canonical repo is `2am-office-work`.
- First real Actions run: BLOCKED (Gemini primary model timed out, Groq HTTP 403 from Python's default User-Agent). Fixed (custom User-Agent,
  Gemini fallback model, timeout handling, hanging-model bench). Probe run confirmed Gemini flash-lite OK and Groq OK. Second run COMPLETED: Gemini
  generated "A Very Big Sum", 3/3 tests passed, commit a72ddf6 authored as Raj-max-pixal and pushed by Actions.
- Added LeetCode (17 problems / 89 tests) and QA departments, public-state privacy audit, private-store interface, retired old cron workflows.
- Tests: 76+ passing across test_amala, test_core, test_leetcode, test_qa, test_ops_safety.

## 2026-12-18 - 03:00 AI research department
- `amala/research/sources.py`: 8 real collectors (Hacker News, GitHub new repos + releases, Hugging Face, arXiv, 11 RSS/Atom feeds, CISA KEV, DEV). Each source's outcome is recorded; a dead source degrades the run but never hides.
- `amala/research/pipeline.py`: category-capped selection, dedup index, AI analysis (schema-validated, URLs stripped, license facts from metadata), link re-fetch, evidence-based ranked ideas, quality gate.
- `amala/departments/research.py`: COMPLETED only if the gate in `config/research.json` is met; otherwise PARTIALLY_COMPLETED (gaps listed) / FAILED / BLOCKED. Items enter the index only after analysis AND a reachable link.
- Output: `research/reports/DATE.md`, `research/data/DATE.json`, `research/index.json`, `research/INDEX.md`; committed as Raj-max-pixal.
- Tests: `tests/test_research.py` (18).

## 2026-12-18 - Cybersecurity Operations (12 AM night / 12 PM day)
- Scope (config/cyber.json): public repos of the listed owners + explicitly authorized deployment URLs only. No exploitation, fuzzing, credential testing or port scanning; private repos never included (reports are public).
- Night shift = supply chain: OSV advisories with severity + fixed version, committed-secret counts (details withheld), workflow security (script injection, pull_request_target, write-all, unpinned actions), hygiene.
- Day shift = code & exposure: Python (ast) and JS static analysis, passive posture of authorized targets (headers, HTTP->HTTPS, TLS expiry), threat intel (GitHub Advisory DB + CISA KEV) matched to our dependencies.
- Findings tracked in security/findings.json (new / open / resolved); reports in security/reports/DATE-shift.md; commits as amalraj020-a11y.
- Tests: tests/test_cyber.py (17).

### Verification evidence (2026-12-18, GitHub Actions)
- Research run 1 (pre-fix): collected 239 items from 19 sources but analysed items came from only 2 sources -> quality gate correctly returned PARTIALLY_COMPLETED. Fixed with round-robin selection + per-source cap; the earlier manual-test job row was renamed `...:manual-test-1` in the state DB (history kept) so the real slot key was free.
- Research run 2 (run 50164654402): COMPLETED - 24 verified items from 13 sources across all 12 areas, 7 ranked ideas, all 24 links OK, commit e62043a by Raj-max-pixal. Report saved as `2026-12-18-2` because the earlier partial report was not overwritten.
- Duplicate dispatch (run 50165122182): `NOT_RUN - duplicate protection: already COMPLETED`, no commit.
- Cyber night (run 50152547486) and day (run 50152745292): COMPLETED on 5 repos each; commits 174dfce / dc75aac as amalraj020-a11y; duplicate dispatch refused.
- Open observation: the new amala-* cron triggers had not fired by 03:13 IST (the old workflows' crons did fire earlier). GitHub can delay first schedules for new cron workflows; if they still do not fire, `tick` catch-up cannot help because the hourly health cron is the same mechanism. Manual dispatch works.

## 2026-12-18 - Client outreach system (bizdev_am/pm, localweb_am/pm)
- Built: provider abstraction (SMTP/Resend/sink), private store (SQLite/PostgreSQL), compliance gate, claim-before-send sender, IMAP reply/bounce/opt-out sync, OSM discovery + site analysis + contact verification, tested demo generator, email composer, department module, workflow secrets. See docs/outreach-setup.md.
- Verified: 39 outreach tests (incl. real PostgreSQL 16); full suite 154 OK.
- Actions rehearsals (no send, no persistence): real Overpass discovery returned 10 candidates with public emails, 5 recorded, 1 verified, 1 demo built and passed all checks. Company kind: 3 candidates, 0 verified (correctly strict). Overpass is intermittently rate-limited; failures are reported, mirrors tried.
- NOT verified: any real email send/delivery (no provider credentials), Pages-hosted demo URL, Drive workbook.
- Fixed during rehearsal: phone check false positive on opening hours; rehearsal had consumed the real slot (now never persists state).

## 2026-12-18 - Pre-launch verification and infrastructure
- Added `outreach-selftest` workflow + `amala outreach-selftest/outreach-preflight`: test-address-only end-to-end send, recipient guard, reply/opt-out detection, public-state privacy scan. Unit-tested against a fake SMTP server and fake inbox only; **no real email has been sent or delivered, no real mailbox verified.**
- Preflight now names every missing secret, tests DB connection + schema version, SMTP login (nothing sent), IMAP login (read-only), SPF/DKIM/DMARC/MX via DoH, Pages canary, deployment files.
- Versioned DB migrations (`schema_migrations`, v1 schema, v2 indexes); tested upgrade of a legacy DB and idempotence on SQLite and real PostgreSQL 16.
- Scheduling finding: only 2 of ~14 expected daily `schedule` runs fired for the Amala workflows (hours late); replaced per-slot crons by a 20-minute poll (`7,27,47 * * * *`) relying on idempotent `tick` catch-up. To be re-verified after a day of observation.
- Pages: `has_pages=false`; token cannot enable (403); the built-in browser is not signed in to GitHub. Manual step documented (docs/outreach-setup.md section F).
- Excel/Drive: `amala/excel_log.py` + `amala excel-sync` step (service account, existing workbook id only, Google Sheet append or lossless-only .xlsx update, idempotent, counts only). Tested against a fake Google API; **not run against Drive: needs GOOGLE_SERVICE_ACCOUNT_JSON and AMALA_WORKBOOK_FILE_ID.**
- Tests: 176 OK. Live outreach remains disabled (`AMALA_OUTREACH_MODE` unset).
- Pages enabled (main, /docs) through the owner's signed-in Chrome; canary URL HTTP 200 from Actions. Scheduler poll not yet observed firing (checked 05:56 UTC, change pushed ~05:42); re-check scheduled.
- 2026-12-18 06:54 UTC: the 20-min cron produced 0 of 7 expected runs. Added `amala-heartbeat` (self-dispatching loop every ~17 min that triggers the idempotent scheduler; hourly cron revives it). First beat verified: it dispatched a scheduler run that succeeded. Continuity of the chain to be verified.
- 07:22 UTC: heartbeat chain verified over 2 beats (06:55 -> 07:12, scheduler succeeded each time, ~17 min cadence).
- 2026-12-18 07:40 UTC: owner authorised go-live. Variable AMALA_OUTREACH_MODE=live set (via owner's signed-in Chrome). Sending still gated: repository secrets present are only AI keys (DEEPSEEK, DEEPSEEKV4, FLINT, GEMINI, GROQ, MUSE, NVIDIA); no AMALA_PRIVATE_STORE, mailbox, FROM address or postal address, so bizdev/localweb jobs end BLOCKED (verified 09:00/10:00 AM runs). Cyber, LeetCode and QA ran COMPLETED today.
- 2026-12-18 07:40 UTC: owner asked to revert to test. GitHub required sudo-mode email verification to edit/delete the repo variable (cannot be completed by Claude), so workflows are now pinned to `AMALA_OUTREACH_MODE: test` (variable ignored; unit-tested). Evidence: heartbeat 3 beats/3 scheduler runs, 0 failures; 12 of 14 departments enabled and scheduled (app_dev, web_dev not built); today's jobs: cyber_night, hackerrank, ai_research, cyber_day, leetcode, qa_maintenance COMPLETED, report_am PARTIALLY_COMPLETED (report SMTP missing), bizdev_am/localweb_am BLOCKED (no private store). Real test-email, delivery, reply/unsubscribe and DB-persistence checks NOT run: no credentials exist.
- 2026-12-18 08:00 UTC: master-mission brief received. Added (safety only): live sending now additionally requires recorded real self-test evidence in the private store (reply detected, unsubscribe detected) plus live demo hosting; `outreach-selftest` writes that evidence only when its real checks PASS. Twice-daily report now carries outreach counts (discovered, verified, prototypes, attempted, accepted, delivered, bounces, replies, unsubscribes, failures). Workflows remain pinned to `AMALA_OUTREACH_MODE: test` per the owner's 13:07 IST instruction; unpinning awaits the owner (auto mode refused an unrequested unpin). 178 tests OK.

## 2026-12-18 (IST evening) - app_dev, web_dev, gated auto go-live

**app_dev (11:00) and web_dev (23:00) are implemented, enabled and verified on GitHub Actions.**
- `amala/departments/app_dev.py` + `amala/devs/appbuild.py`: takes the lowest-complexity unbuilt idea from the 3 AM research reports, has the AI chain write one self-contained HTML/JS prototype, and publishes it to `docs/apps/<slug>/` only if it passes static policy checks (no network, no eval, no external resources, single h1, size), `node --check`, and a load-time smoke run in a node `vm`. Pages carry a "concept prototype" banner and noindex. Failing prototypes are never published (status FAILED).
- `amala/departments/web_dev.py` + `amala/devs/sitebuild.py`: rebuilds `docs/site/` deterministically from real inputs (published prototypes, verified research links), HTML-escapes third-party titles, validates (no scripts, no email addresses, no unverifiable claims, internal links exist) and checks the live URL.
- Actions evidence (workflow_dispatch of amala-scheduler.yml, 2026-12-18 08:23 UTC): run 50256324083 `app_dev` COMPLETED with provider gemini, built "RepoBoard Agent", committed `docs/apps/repoboard-agent-aaa159/`. Run 50256348238 `web_dev` COMPLETED (6 research links; live URL then HTTP 404 because the site was not yet deployed), but its commit step FAILED.
- **Bug found by that run and fixed:** `gitpublish` rebased after a lost push race with no committer identity ("empty ident name"). It now sets the identity for the rebase and retries lost races (test `test_lost_push_race_rebases_without_configured_identity`). The web_dev job for 2026-12-18 is terminal in state, so the site is first committed by the scheduled 23:00 IST run today. That run is the verification still outstanding for web_dev's commit and live URL.

**Gated automatic go-live.** The workflow now runs `AMALA_OUTREACH_MODE: auto` (the repo variable, still `live`, remains ignored). `auto` can only send when `golive_gaps` is empty: evidence written solely by `amala outreach-selftest` for reply detected (real test email received), unsubscribe detected, suppression verified, PostgreSQL write-read persistence, provider authentication (SMTP/Resend login, IMAP login, SPF/DKIM/DMARC/MX), within 30 days; plus the private store being PostgreSQL and demo hosting answering HTTP 200 on every run. None of that evidence exists, so Amala currently sends nothing (drafts only). Tests: gate requires each condition individually; `auto` without evidence only drafts. 188 tests pass.

## 2026-12-18 14:20 IST - web_dev rerun, infrastructure inventory
- web_dev: freed the 2026-12-18 slot (its first commit failed on the runner-identity bug), re-dispatched: run 50258225307 succeeded and committed `docs/site/`. The deployed page renders at `.../2am-office-work/site/` (read in a browser; I did not read an HTTP status code).
- outreach-selftest preflight on Actions: Pages canary PASS; every database, email, IMAP, DNS and identity row FAIL or SKIPPED because no secrets exist; nothing sent. The self-test exits non-zero in that state by design.
- Free Postgres comparison and Render check: see docs/infrastructure-status.md. No account or credential was created. The authorised Gmail and Render connectors were deliberately NOT used for outreach: they belong to the owner's personal accounts and are not available to scheduled runs.

## 2026-12-18 14:25 IST - Neon connected
- Neon connector authorised by the owner; project `mute-bread-45443716`, branch `br-autumn-bird-aqd6hxe6` ("production", Postgres 18, empty, region chosen by owner).
- Verified on the REAL Neon branch: every Amala migration statement (7 tables incl. schema_migrations created by the app, 6 indexes) executes on Postgres 18; run inside a block that raises to roll back, so the database was left empty. This is a DDL check only; persistence is not yet verified.
- NOT done: secret `AMALA_PRIVATE_STORE` (entering a database password into a form is a credential entry that I do not do). Owner must paste the connection string into the GitHub secret; then bizdev/localweb runs migrate on first connect and `outreach-selftest` records `db_persist_at`.
