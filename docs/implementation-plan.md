# Implementation plan

## Phase 1: inspect infrastructure

- OpenClaw CLI installed, version 2026.7.1-2; project instructions and configuration are isolated in the OpenClaw workspace subfolder `hackerrang-ai`.
- AWS CLI installed, but `aws sts get-caller-identity` returned `NoCredentials`; AWS resources and existing schedules are not inspectable in this session.
- Ollama installed, but `localhost:11434` is not responding.
- GitHub user permission for `Raj-max-pixal` is `push: true`, and the Codex GitHub App is installed on `amalraj020-a11y` with repository access.
- The project scaffold is in the OpenClaw workspace and its first GitHub commit is verified as authored by `Raj-max-pixal`. No root OpenClaw config or scheduler has been changed.

## Implementation sequence

1. Initial scaffold is verified at commit `595c9e7813fa5c8dd67987ad84e2a1689f32f141`, preserving LICENSE and the README note `2am work`; subsequent commits should use the repository-local identity.
2. Restore read-only AWS access and inspect the existing 10/11/12 AM jobs, scheduler, logs, and cost safeguards. Reuse only the relevant host/job.
3. Implement an idempotent coordinator with an atomic lock, resumable run IDs, quota checks, and structured logs.
4. Add a free-quota Google AI Studio adapter and a second independent model adapter. Keep DeepSeek disabled unless free access is confirmed; use Ollama only on a reachable host.
5. Add original challenge selection, constrained solution schema, isolated execution, tests, independent review, complexity notes, and verified-only publication.
6. Schedule 02:00/14:00 Asia/Kolkata after verifying AWS or GitHub Actions free quotas and session deduplication.
7. Synchronize verified artifacts with repository-local `Raj-max-pixal` commit identity and least-privilege GitHub credentials; verify the remote commit.
8. Build a dashboard from actual run records and separately marked, user-confirmed HackerRank evidence.
9. Run unit/end-to-end checks on a harmless original challenge.
10. Enable production only after provider secrets and free quotas are confirmed.

## Cost and platform rules

- No paid APIs, upgrades, payment method, or billable AWS resources without explicit approval.
- HackerRank Support approval supplied by the user permits AI-assisted public practice on their personal account only. A scheduled UI-based workflow and local session-capture helper are implemented, but the workflow is not operational until its Actions secret is configured and a hosted end-to-end run proves visible acceptance. Never bypass authentication, CAPTCHA, security controls, or rate limits; exclude assessments, certifications, interviews, and competitions; record only verifiable accepted activity.
- Generated code is untrusted; it must execute with time/resource limits and no secrets before publication.
- Free quotas can change or run out. ₹0 is a target, not a guarantee of always-on service.






