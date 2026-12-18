# Outreach system (9 AM / 10 AM / 9 PM / 10 PM) - what you must configure

Code is complete and tested (38 outreach tests incl. real PostgreSQL). **Nothing is sent until every item below is done.** Until then the departments discover, verify, build and test demos, then stay "draft-only" and say so in their result.

## Required before the first real email
| # | What | Where | Why |
|---|------|-------|-----|
| 1 | `AMALA_PRIVATE_STORE` - a **private** PostgreSQL URL (free Neon/Supabase), e.g. `postgresql://user:pass@host/db` | GitHub secret | Prospect names/emails/message history. Never stored on the public `amala-state` branch. |
| 2 | A dedicated mailbox on a **domain you own** (e.g. amala@yourdomain). SMTP+IMAP: `OUTREACH_SMTP_HOST/PORT/USER/PASS`, `OUTREACH_IMAP_HOST/USER/PASS` (variable `OUTREACH_SMTP_SECURITY` = ssl/starttls). Or Resend: `RESEND_API_KEY` (free 100/day, needs verified domain). | GitHub secrets | Sending + reading replies/bounces/opt-outs. Set SPF, DKIM, DMARC on the domain. |
| 3 | `OUTREACH_FROM_EMAIL` (and optional `OUTREACH_REPLY_TO`) | GitHub secrets | Sender identity. |
| 4 | A real **postal address** in `config/outreach.json` -> `sender.postal_address` | repo file | Legally required in commercial email (CAN-SPAM etc.). Sending is blocked while empty. |
| 5 | `AMALA_OUTREACH_MODE=live` | GitHub variable | Explicit go-live switch. |
| 6 | Enable GitHub Pages: Settings -> Pages -> Deploy from branch `main`, folder `/docs` | repo setting | Demo URLs go live at `https://amalraj020-a11y.github.io/2am-office-work/demos/d-xxxx/`; emails are only composed once the URL really answers 200. |

Optional: `AMALA_SCREENSHOTS=1` (variable) to attach a preview PNG. Excel/Drive logging needs your workbook link plus a Google service account or OAuth - not yet provided, not built.

## Safety rules enforced in code
- Public sources only (OpenStreetMap emails the business published). Never guessed addresses. MX/DNS + domain-relation check before a contact is "verified".
- Compliance gate before every send: opt-out list, allowed countries (`config/outreach.json`), daily cap (20), 90-day domain cooldown, follow-ups at 5 and 12 days, max 2, stop on reply/opt-out/bounce.
- Claim-before-send with idempotency key: no duplicates, UNKNOWN outcomes never auto-retried.
- "Accepted" = provider took the message. "Delivered" is only recorded with Resend delivery events or never claimed (SMTP gives acceptance only).
- Cold-email caveats: many ESPs forbid it in their acceptable-use policy; laws differ by country. This is not legal advice - review `allowed_countries`.
