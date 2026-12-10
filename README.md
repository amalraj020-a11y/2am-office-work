# Hackerrang-ai

## Project

Hackarang AI is configured for daily practice sessions at 02:00 and 14:00 Asia/Kolkata. It creates an original challenge, requests an AI review and a second implementation, tests both in an isolated Docker sandbox, and commits only verified work.

## Setup

The repository is now named [2am-office-work](https://github.com/amalraj020-a11y/2am-office-work). The earlier Hackerrang-ai URL redirects to it.

- Required GitHub Actions secrets: `GEMINI` and `GROQ`. The workflow also accepts their `GEMINI_API_KEY` and `GROQ_API_KEY` aliases.
- Optional `DEEPSEEK`/`DEEPSEEK_API_KEY`: used only when the balance check finds free grant credit and zero topped-up balance.
- Manual runs: **Actions → Hackarang daily practice → Run workflow**.
- Docker runs on GitHub's hosted Ubuntu runner; it does not need to be installed on your PC.
- Google and Groq are tried within their available quotas. Provider outages and 429 limits can block a session. There is no paid fallback.

See [API setup](docs/api-setup.md) and [current status](docs/status.md).

## HackerRank

The workflow creates original local challenges. It does not log in or submit to HackerRank, and local practice does not count toward a HackerRank streak. Activity is recorded only when manually checked or publicly verifiable.

## Commit identity

Automation commits as `Raj-max-pixal`. No account password or API key is stored in this repository.
