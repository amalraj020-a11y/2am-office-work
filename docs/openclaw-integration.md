# OpenClaw integration status

OpenClaw is the local project assistant. The GitHub Actions workflows provide the PC-off schedule at 02:00 and 14:00 Asia/Kolkata; OpenClaw does not need to stay running for those jobs.

Project-specific instructions are kept in this repository. No global OpenClaw configuration, agent profile, or local schedule was changed for this integration. The local model service was unavailable during inspection, so scheduled generation uses configured free API providers and stops if none are available.

No cloud-host credentials, instance identifiers, network rules, or access details are stored in this repository. The HackerRank submission workflow uses GitHub-hosted runners and its private session secret; it never relies on a local browser being open.

