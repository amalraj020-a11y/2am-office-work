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
