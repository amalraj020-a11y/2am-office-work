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
