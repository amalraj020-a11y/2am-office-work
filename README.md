🤖 Hackarang AI

Autonomous AI-Powered Coding Practice & Verification System

Hackarang AI is an automated coding practice system that generates programming challenges, develops solutions using AI models, independently reviews implementations, verifies code inside isolated Docker environments, and publishes successfully verified results.

Designed to run automatically through GitHub Actions, Hackarang AI helps maintain a consistent coding practice workflow with minimal manual intervention.

---

✨ Key Features

- 🧠 AI Challenge Generation — Creates original programming challenges for regular practice.
- 💻 Automated Solution Generation — Generates coding solutions using configured AI providers.
- 🔍 Independent AI Review — Uses a separate AI model to review and evaluate generated implementations.
- 🐳 Docker-Based Verification — Executes solutions in isolated Docker environments.
- 🧪 Automated Testing — Validates implementations before publishing.
- 🚀 GitHub Automation — Publishes successfully verified work to the repository.
- 🏆 HackerRank Practice Automation — Supports automated practice on selected public HackerRank challenges.
- ⏰ Scheduled Execution — Runs automatically at 2:00 AM and 2:00 PM IST.

---

⚙️ How It Works

Hackarang AI follows a structured automated pipeline:

1. Challenge Generation — An AI provider creates a programming challenge.
2. Solution Development — AI generates an implementation.
3. Independent Review — Another AI model reviews the implementation and produces an alternative solution.
4. Code Verification — Both implementations are tested in an isolated Docker environment.
5. Validation — The system checks whether the solutions pass the required tests.
6. Publishing — Only successfully verified results are eligible for publication.

       ⏰ Scheduled GitHub Action
                  |
                  ▼
        🧠 AI Challenge Generation
                  |
                  ▼
         💻 Solution Development
                  |
                  ▼
          🔍 Independent Review
                  |
                  ▼
          🐳 Docker Verification
                  |
                  ▼
             🧪 Testing
                  |
           ┌──────┴──────┐
           ▼             ▼
        Success         Failure
           |               |
           ▼               ▼
     🚀 Publish       ❌ Stop Workflow

---

🏆 HackerRank Automation

Hackarang AI also includes a separate HackerRank practice workflow.

Workflow Capabilities

- Selects eligible, curated public coding challenges.
- Generates solutions using configured AI providers.
- Performs independent solution review.
- Verifies implementations before submission.
- Uses the standard HackerRank website interface.
- Checks for a visible Accepted result before recording successful completion.
- Stops when CAPTCHA or security checks require human interaction.

Important: Full scheduled HackerRank submission requires a valid session configuration. The workflow has not yet been verified end-to-end with that configuration.

---

🧠 Supported AI Providers

The project supports configurable AI providers, depending on available API access and configuration.

Provider| Purpose
Google AI Studio / Gemini| AI generation and review
Groq| Fast AI inference
DeepSeek| AI-powered coding assistance
NVIDIA| Supported AI model access
OpenRouter| Access to supported free models
Muse| Supported AI inference
Flint| Supported AI inference

Provider availability depends on API access, model availability, and configured GitHub Secrets.

---

⏰ Automated Schedule

Hackarang AI is configured to execute twice daily.

Session| Time
🌙 Morning practice| 02:00 AM IST
☀️ Afternoon practice| 02:00 PM IST

The scheduled workflows are managed through GitHub Actions.

---

🛠️ Technology Stack

Technology| Usage
Python| Automation and coding workflows
GitHub Actions| Scheduled execution and CI/CD
Docker| Isolated code execution
JavaScript / Node.js| HackerRank browser automation
AI APIs| Challenge generation and solution review
Git| Version control and publishing

---

🔐 Configuration & Setup

Hackarang AI uses GitHub Actions Secrets to securely configure external AI providers and automation credentials.

1. Clone the Repository

git clone https://github.com/amalraj020-a11y/2am-office-work.git
cd 2am-office-work

2. Configure AI Provider Secrets

Open:

GitHub Repository → Settings → Secrets and variables → Actions

Add the provider credentials you intend to use.

Secret| Description
"GEMINI"| Google AI Studio API key
"GROQ"| Groq API key
"DEEPSEEK"| DeepSeek API key
"MUSE"| Muse API credential
"NVIDIA"| NVIDIA API credential
"FLINT"| Flint API credential

Only configure providers supported by the current workflow.

3. Configure HackerRank Session

For HackerRank automation, configure the required GitHub Actions secret:

"HACKERRANK_STORAGE_STATE_B64"

Generate the session configuration locally using the repository's session-capture instructions.

⚠️ Never commit session credentials, cookies, API keys, or authentication files to the repository.

4. Run the Workflow

Navigate to:

GitHub → Actions → Select Workflow → Run workflow

You can also monitor scheduled executions through the Actions tab.

---

📊 Project Status

Component| Status
AI challenge generation| ✅ Verified
Independent AI review| ✅ Verified
Docker-based verification| ✅ Verified
Automated GitHub publishing| ✅ Verified
Scheduled GitHub Actions| ✅ Configured
HackerRank manual practice| ✅ Tested
HackerRank scheduled submission| ⏳ Session setup pending
Full automated HackerRank workflow| ⏳ End-to-end verification pending

Status reflects the latest documented project validation. Successful execution of individual components does not imply that every scheduled workflow is fully operational.

---

💰 Cost & Infrastructure

- 🆓 Designed to use available free AI model access.
- ☁️ Uses GitHub Actions for scheduled automation.
- 🐳 Uses Docker on hosted GitHub Actions runners.
- 💳 No paid cloud hosting is currently required.
- 🔒 No paid API fallback is enabled in the current AI-only workflow.

Actual availability and usage limits depend on the selected provider and GitHub account.

---

📁 Repository Structure

2am-office-work/
│
├── .github/
│   └── workflows/       # Scheduled automation workflows
│
├── automation/          # Automation scripts
│   └── hackerrank/      # HackerRank browser automation
│
├── docs/
│   ├── api-setup.md     # AI provider configuration
│   └── status.md        # Development and verification status
│
├── README.md
└── AGENTS.md

---

🎯 Project Goal

The goal of Hackarang AI is to build a reliable autonomous coding practice environment that combines AI-assisted programming, independent code review, automated testing, and continuous development.

Rather than simply generating code, the system focuses on generating, reviewing, testing, and publishing verified implementations.

---

👨‍💻 Developer

1.Amala Raj

GitHub: "@amalraj020-a11y" (https://github.com/amalraj020-a11y)

Project Repository: "Hackarang AI" (https://github.com/amalraj020-a11y/2am-office-work)

---

⭐ If you find this project interesting, consider starring the repository!

Built to make consistent coding practice smarter, automated, and verifiable.

## Amala scheduler
The 14-department Amala system lives in `amala/` and runs from `.github/workflows/amala-scheduler.yml`. See [docs/amala-architecture.md](docs/amala-architecture.md).
