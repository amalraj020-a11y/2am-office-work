# Start scheduled practice

## Required free-tier secrets

Add the following repository Actions secrets. Gemini and Groq are required; DeepSeek is optional and runs only on grant credits with no topped-up balance:

- `GEMINI` (or `GEMINI_API_KEY`) from Google AI Studio. The workflow uses `gemini-3.8-flash` for challenge and solution generation.
- `GROQ` (or `GROQ_API_KEY`) from Groq. The workflow uses `openai/gpt-oss-20b` for independent review and a second implementation.

`DEEPSEEK` (or `DEEPSEEK_API_KEY`) from DeepSeek. Its model API is usage-priced. The workflow first checks the balance and calls it only when grant balance is positive and topped-up balance is zero; otherwise it skips DeepSeek to protect the ₹0 budget.

In GitHub, open **Settings → Secrets and variables → Actions → New repository secret** for each secret you intend to use. Use free-tier accounts only. Do not enable billing, attach a payment method, or upgrade. If a key or free quota is unavailable, the run stops without publishing; it has no paid fallback.

## Schedule and workflow

The public repository's standard hosted Actions runner is scheduled for `30 20 * * *` UTC (02:00 Asia/Kolkata) and `30 8 * * *` UTC (14:00 Asia/Kolkata). The runner is independent of the local computer. Scheduled starts can be delayed by GitHub load. Use **Actions → Hackarang daily practice → Run workflow** to start a manual morning/afternoon run after adding the secrets.

Generation/review and execution/publication run in separate jobs. The GitHub-hosted Ubuntu runner provides Docker, so you do not need Docker installed on your PC. The two generated implementations are tested in Docker with networking disabled, a read-only source mount, memory/PID limits, and an 8-second process timeout. Only a reviewed bundle whose candidate and independent implementation both pass every test is committed.

## HackerRank

This version practices original generated challenges locally. It does not sign in, solve assessments/competitions, or submit to HackerRank. Add submissions/streak evidence manually when it can be verified; local sessions are not HackerRank submissions.

## Current limitations

- The workflow rotates categories, languages, and difficulty choices, but generated content is AI-authored and requires model review plus executable tests; this is not a formal proof of correctness.
- Free API quotas can change or run out. The schedule can run while no AI session succeeds until both secrets are configured.
- GitHub Actions is the scheduler for the cloud-offline-PC requirement. OpenClaw holds the project and project instructions; no global OpenClaw cron or AWS job is modified.
- The profile dashboard is in `dashboard/index.html`. GitHub Pages hosting is not enabled by this workflow.
