# Amala infrastructure and deployment status

Last verified 2026-12-18 ~14:20 IST. "Verified" = observed on a real GitHub Actions run or in the live browser. "Implemented" = code and tests exist, nothing real exercised.

## Departments (IST)
| Dept | Slot | Status 2026-12-18 | Evidence |
|---|---|---|---|
| cyber_night | 00:00 | COMPLETED | Actions |
| hackerrank | 01:00 | COMPLETED | Actions |
| report_am | 02:00 | PARTIALLY_COMPLETED | report built; email/WhatsApp secrets missing |
| ai_research | 03:00 | COMPLETED | Actions |
| bizdev_am | 09:00 | BLOCKED | AMALA_PRIVATE_STORE not set |
| localweb_am | 10:00 | BLOCKED | AMALA_PRIVATE_STORE not set (rehearsal on real Overpass data passed) |
| app_dev | 11:00 | COMPLETED | built, tested and committed RepoBoard Agent |
| cyber_day | 12:00 | COMPLETED | Actions |
| leetcode | 13:00 | COMPLETED | Actions |
| report_pm | 14:00 | PARTIALLY_COMPLETED | WhatsApp/email secrets missing |
| qa_maintenance | 15:00 | COMPLETED (earlier run) | Actions |
| bizdev_pm / localweb_pm | 21:00 / 22:00 | not yet due | |
| web_dev | 23:00 | COMPLETED (manual dispatch) | site committed; 23:00 scheduled run pending |

## Infrastructure
| Item | Status |
|---|---|
| Heartbeat + 20-min poll | Verified (chain running, tick idempotent) |
| GitHub Pages | Verified: canary and `/site/` render in a browser |
| `docs/site` MultiMax website, `docs/apps` prototypes | Verified live |
| PostgreSQL (`AMALA_PRIVATE_STORE`) | NOT configured. Migrations tested only on a local PostgreSQL 16 |
| Email provider, IMAP, DNS SPF/DKIM/DMARC | NOT configured; preflight lists each missing item |
| Real test email / reply / unsubscribe / suppression | NOT run (needs the above). No evidence exists |
| Google Sheets | Implemented, tested against a fake Google server only |
| WhatsApp / report email | Implemented; secrets missing |
| Outreach mode | `auto`: sends only when the evidence gate passes (currently drafts only) |
| Client emails sent | 0 |

## Free PostgreSQL comparison (checked 2026-12-18)
- **Neon Free (recommended):** no card, no time limit; per project 1 GB storage and 100 CU-hours/month; compute scales to zero after 5 minutes and wakes on connect; data is never paused or deleted. Over-quota writes fail rather than bill.
- **Supabase Free:** 500 MB, 2 projects, project PAUSES after a week of low activity. Amala runs several times daily so it would stay awake, but a failed week would pause it. Needs a (free) account too.
- **Render Free Postgres:** rejected. Expires 30 days after creation, then inaccessible. The authorised Render workspace already holds the free slot for another project (nanjil-db), and its older database is suspended. Not touched.
Both Neon and Supabase need an account created through your own login; none exists for Amala, so the database could not be configured here.
