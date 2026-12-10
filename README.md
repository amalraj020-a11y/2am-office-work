# Hackerrang-ai

## Project

Hackarang AI practices one original programming challenge at 02:00 and 14:00 Asia/Kolkata, gets an independent AI review, verifies both implementations in an isolated test sandbox, records evidence, and synchronizes only verified work to GitHub. The GitHub Actions workflow is configured in `.github/workflows/daily-practice.yml`.

## Setup

1. Add repository Actions secrets `GEMINI` and `GROQ` (or their `_API_KEY` aliases) as described in [API setup](docs/api-setup.md). `DEEPSEEK` is used only when its account balance is grant-only, so it cannot spend topped-up funds.
2. Use **Actions → Hackarang daily practice → Run workflow** to try a session, or wait for the next scheduled run.
3. Check run summaries and verified outputs in `solutions/`, `daily-reports/`, and [the dashboard](dashboard/index.html).

Docker runs on GitHub's hosted Ubuntu runner; you do not need to install it locally. The first scheduled run can be delayed by GitHub. Each provider has its own free quota; no paid fallback is configured. A run skips generation if either key is missing or a provider refuses a request. See [current status](docs/status.md).

## HackerRank

Solutions are original local practice work. This system does not log in, submit, or claim a HackerRank streak. Activity and streak status are recorded only when manually checked or publicly verifiable; the profile reference is in `config/accounts.yaml`.

## Commit identity

Automation commits as `Raj-max-pixal` using a GitHub no-reply address. No account password or API key is stored in this repository.
