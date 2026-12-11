# Start scheduled practice

## Required free-tier secrets

Add the following repository Actions secrets. Gemini and Groq are required; DeepSeek is optional and runs only on grant credits with no topped-up balance:

- `GEMINI` (or `GEMINI_API_KEY`) from Google AI Studio. The workflow uses `gemini-3.8-flash` for challenge and solution generation.
- `GROQ` (or `GROQ_API_KEY`) from Groq. The workflow uses `openai/gpt-oss-20b` for independent review and a second implementation.

`DEEPSEEK` (or `DEEPSEEK_API_KEY`) from DeepSeek. Its model API is usage-priced. The workflow first checks the balance and calls it only when grant balance is positive and topped-up balance is zero; otherwise it skips DeepSeek to protect the ₹0 budget.

In GitHub, open **Settings → Secrets and variables → Actions → New repository secret** for each secret you intend to use. Use free-tier accounts only. Do not enable billing, attach a payment method, or upgrade. If a key or free quota is unavailable, the run stops without publishing; it has no paid fallback.

## Schedule and workflow

The public repository's standard hosted Actions runner is scheduled for `30 20 * * *` UTC (02:00 Asia/Kolkata) and `30 8 * * *` UTC (14:00 Asia/Kolkata). The runner is independent of the local computer. Scheduled starts can be delayed by GitHub load. Use **Actions → Hackarang daily practice → Run workflow** to start a manual morning/afternoon run after adding the secrets.

Generation/review and execution/publication run in separate jobs. The GitHub-hosted Ubuntu runner provides Docker, so you do not need Docker installed on your PC. The two generated implementations are tested in Docker with networking disabled, a read-only source mount, memory/PID limits, and a 20-second process timeout. Only a reviewed bundle whose candidate and independent implementation both pass every test is committed.

## HackerRank

The user supplied written HackerRank Support approval for AI-assisted public practice on their personal account. A separate scheduled workflow, `.github/workflows/hackerrank-practice.yml`, is configured for 02:00 and 14:00 Asia/Kolkata. It uses a curated set of public problem links and summaries, generates and independently reviews a Python solution with free-tier providers, tests candidate and independent implementations in the isolated Docker runner, then uses the standard page UI and requires a visible Accepted result before publishing. It never calls private endpoints and stops if it sees a login challenge, CAPTCHA, or other security gate.

The workflow requires the repository Actions secret `HACKERRANK_STORAGE_STATE_B64`. Create it by running `automation/hackerrank/capture-session.mjs`, signing in manually in its browser, and saving the generated base64 value directly in GitHub Settings → Secrets and variables → Actions. Never send or commit that value. Until the secret exists and the cloud job completes a real accepted submission, the scheduled HackerRank path is configured but not operationally verified. If the session expires, refresh it manually; the workflow must fail closed.

GitHub-hosted Actions can run while the PC is asleep or off, subject to GitHub scheduling delays and available free quotas. The curated task catalog is finite and needs additions as entries are accepted; when it is exhausted the workflow stops instead of repeating a solved task. The HackerRank account did not show a consecutive-day streak counter during today's check, so reports record accepted activity dates without claiming a platform streak length.

Allowed scope: public practice challenges on the user's own account for learning. Excluded: hiring assessments, skill certifications, interviews, live competitions, security-control or rate-limit evasion, scraping, and redistribution of problem statements. If CAPTCHA or another security check appears, stop for the user; never solve or bypass it.

## Current limitations

- The workflow rotates categories, languages, and difficulty choices, but generated content is AI-authored and requires model review plus executable tests; this is not a formal proof of correctness.
- Free API quotas can change or run out. Sessions stop without publishing when no configured free generator and independent reviewer are available.
- GitHub Actions is the scheduler for the cloud-offline-PC requirement. OpenClaw holds the project and project instructions; no global OpenClaw cron or AWS job is modified.
- The profile dashboard is in `dashboard/index.html`. GitHub Pages hosting is not enabled by this workflow.

