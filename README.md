# Hackerrang-ai

## Project

Hackarang AI is configured for daily practice sessions at 02:00 and 14:00 Asia/Kolkata. It creates an original challenge, requests an AI review and a second implementation, tests both in an isolated Docker sandbox, and commits only verified work.

## Setup

The repository is now named [2am-office-work](https://github.com/amalraj020-a11y/2am-office-work). The earlier Hackerrang-ai URL redirects to it.

- Optional provider secrets: `GEMINI`, `GROQ`, `DEEPSEEK`, `MUSE`, `NVIDIA`, and `FLINT`. OpenRouter keys are sent only to pinned `:free` models; DeepSeek is called only when its balance check finds free grant credit and zero topped-up balance.
- Manual runs: **Actions → Hackarang daily practice → Run workflow**. Choose `validation` for a one-off AI-only end-to-end check that does not replace a scheduled slot.
- Check the three OpenRouter keys without creating a challenge: **Actions → Hackarang free AI provider probe → Run workflow**. It makes one small request per key and reports status without committing anything.
- Docker runs on GitHub's hosted Ubuntu runner; it does not need to be installed on your PC.
- A challenge must be generated and independently reviewed by AI models, then pass isolated execution. If providers or verification fail, the session fails and nothing is published; there is no offline or paid fallback.

See [API setup](docs/api-setup.md) and [current status](docs/status.md).

## HackerRank

The user has written approval from HackerRank Support for AI-assisted public practice on their personal account, subject to normal usage limits and the exclusions in `AGENTS.md`. `hackerrank-practice.yml` is configured for 02:00 and 14:00 Asia/Kolkata. It chooses a not-yet-accepted curated public task, asks free-tier AI models for a solution and independent review, verifies both implementations in the isolated Docker runner, then uses the standard HackerRank page UI. It publishes only after a visible Accepted result. It stops on CAPTCHA/security checks and does not call private endpoints. No public Community submission API is available according to the support email. See `docs/api-setup.md` for the required session setup and current limits.

Manual practice record: on 2026-12-11, account `amalaraj020` solved [Solve Me First](https://www.hackerrank.com/challenges/solve-me-first/problem) in C++11. HackerRank displayed the solved confirmation and awarded 1 point. This confirms a successful challenge submission; it does not verify an ongoing streak. See the [solution](solutions/cpp/2026-12-11-hackerrank-solve-me-first.cpp) and [session report](daily-reports/2026-12-11-hackerrank-solve-me-first.json).

Also on 2026-12-11, [Simple Array Sum](https://www.hackerrank.com/challenges/simple-array-sum/problem) passed the sample and both hidden tests in C++11, displayed “You solved this challenge,” and awarded 10 points. A delayed page response led to a retry, so two Accepted rows appear for this one challenge; both IDs are recorded in the report. This verifies practice activity for that date; a consecutive-day streak is not yet verified.

### Preparing a private browser session

`automation/hackerrank/capture-session.mjs` can create a local Playwright browser state after you sign in manually. It does not submit anything. Install Playwright locally (`npm install --no-save playwright` and `npx playwright install chromium`), then run `node automation/hackerrank/capture-session.mjs`. The generated files are under `.hackarang-private/`, which Git ignores. Add the contents of `HACKERRANK_STORAGE_STATE_B64.txt` directly in GitHub repository Settings → Secrets and variables → Actions as `HACKERRANK_STORAGE_STATE_B64`; never paste the value into chat or commit it. Revoke the session by signing out of HackerRank and replacing/removing that secret.

The scheduled workflow cannot sign into your account until that secret is added. A successful manual submission has been verified, but the cloud workflow has not yet been end-to-end tested with the secret. The curated catalog is finite and must be extended with reviewed public tasks before it runs out. Keep the secret private and remove it if you no longer want cloud submission automation.

## Commit identity

Automation commits as `Raj-max-pixal`. No account password or API key is stored in this repository.

