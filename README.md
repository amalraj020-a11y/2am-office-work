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

The workflow creates original local challenges. It does not log in or submit to HackerRank, and local practice does not count toward a HackerRank streak. Activity is recorded only when manually checked or publicly verifiable.

Manual practice record: on 2026-12-11, account `amalaraj020` solved [Solve Me First](https://www.hackerrank.com/challenges/solve-me-first/problem) in C++11. HackerRank displayed the solved confirmation and awarded 1 point. This confirms a successful challenge submission; it does not verify an ongoing streak. See the [solution](solutions/cpp/2026-12-11-hackerrank-solve-me-first.cpp) and [session report](daily-reports/2026-12-11-hackerrank-solve-me-first.json).

## Commit identity

Automation commits as `Raj-max-pixal`. No account password or API key is stored in this repository.
