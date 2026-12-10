# Status — 2026-12-11 (Asia/Kolkata)

## Implemented

- GitHub Actions is configured for 02:00 and 14:00 IST, with manual dispatch and a non-canceling concurrency guard.
- The repository recognizes the Actions secrets `GEMINI`, `GROQ`, and `DEEPSEEK`, plus the `*_API_KEY` aliases.
- Generated solutions receive independent review. If rejected, the generator gets one bounded repair attempt using the reviewer’s findings.
- Generated test workloads are constrained, and malformed model JSON receives bounded correction attempts.
- Solutions are checked in a Docker sandbox on GitHub’s hosted runner. No local Docker install is needed.
- Publishing remains isolated and only runs after both candidate and independent implementations pass verification.

## Recent workflow evidence

- Run [48626339489](https://github.com/amalraj020-a11y/2am-office-work/actions/runs/48626339489): the reviewer correctly rejected an incorrect tree-path algorithm; nothing was published.
- Run [48631210605](https://github.com/amalraj020-a11y/2am-office-work/actions/runs/48631210605): reviewer feedback repair passed independent review. Docker then stopped the generated Java candidate at the 20-second timeout; nothing was published.
- Run [48631813092](https://github.com/amalraj020-a11y/2am-office-work/actions/runs/48631813092): model output was malformed JSON; nothing was published.
- Run [48632223056](https://github.com/amalraj020-a11y/2am-office-work/actions/runs/48632223056): Groq returned HTTP 429, so the session stopped before verification. No solution was published.

## Current limitations

- Docker verification passed for the offline fallback in run [48639732167](https://github.com/amalraj020-a11y/2am-office-work/actions/runs/48639732167), including all test cases. Publishing then exposed an artifact packaging omission; a fix is pending a rerun.
- If both free AI providers fail or quota is exhausted, the workflow creates a labeled offline challenge. It is still published only after Docker verifies both implementations.
- DeepSeek calls remain disabled unless the balance check confirms grant credits and zero topped-up balance.
- HackerRank account submissions and streaks are not automated or verified. Local practice does not count toward a HackerRank streak.
- No paid API or cloud service was enabled.
- The verifier now creates containers with interactive stdin enabled; without this, candidate programs received empty input.
