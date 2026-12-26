"""Proposal email generation. Personalisation comes from evidence collected about the business; the AI may only rephrase that evidence,
and its output is validated. If the AI is unavailable or fails validation, a deterministic template (same facts) is used instead.
Every email states who sent it, that it was prepared by an AI assistant, how the address was found, that the concept is unsolicited
and not official, where the source code is, and how to opt out."""
from __future__ import annotations

import html as H
import re
import urllib.parse

from ..sandbox import parse_json_object

CLAIMS = re.compile(r"(?i)\b(guarantee[sd]?|free of charge|100%|risk[- ]free|act now|limited time|urgent|as discussed|our (?:clients|customers)|we(?:'ve| have) (?:worked|helped|built for)|"
                    r"partner(?:ed|s)? with|award|certified|case stud(?:y|ies)|results? (?:of|in)|\d+\s*%|\bRE:|\bFW:|!!)")
SYSTEM = ("You write one short, honest, personalised business outreach note on behalf of MultiMax (a small software, AI and website development team). "
          "Use ONLY the supplied observations; do not add facts, numbers, results, clients, partnerships, deadlines, prices or flattery. Return exactly one JSON object: "
          "{\"subject\": str (max 60 chars, plain, no exclamation marks, no 'Re:'), \"observation\": str (max 220 chars: what we noticed, referencing the observations), "
          "\"offer\": str (max 200 chars: a lowercase noun phrase naming what the concept shows, e.g. \"your menu, opening hours and contact details\" - NOT a sentence, no leading capital, no full stop)}. No markdown fences.")

# Subjects like "Website not loading" or "Pokeatery website access" read as a security or phishing notice.
ALARM_SUBJECT = re.compile(r"(?i)\b(not loading|loading issue|access|issue|problem|error|broken|down|alert|warning|fix|failed|outage)\b")

SOCIAL = ("facebook.", "instagram.", "twitter.", "x.com", "linkedin.", "tiktok.", "youtube.", "wa.me", "whatsapp.", "justdial.", "yelp.", "tripadvisor.", "zomato.", "swiggy.")


def _ok(s, limit) -> bool:
    return isinstance(s, str) and 8 <= len(s) <= limit and not CLAIMS.search(s) and not re.search(r"https?://|www\.|@|\d", s) and s.strip() == s


def _phrase(s) -> bool:
    """The offer is inlined after 'presenting', so it must read as a noun phrase: no trailing stop, no sentence capital."""
    return isinstance(s, str) and not s.rstrip().endswith(".") and not (s[:1].isupper() and s.split(" ")[0].lower() in
                                                                       {"our", "the", "this", "we", "a", "an", "it", "these", "attached"})


def _host(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower().lstrip("www.")
    except ValueError:
        return ""


def _signature(sender: dict) -> tuple[str, str]:
    text = (f"Kind regards,\n{sender['name']}\n{sender['company']}\n{sender['website']}\n{sender['postal_address']}")
    html = (f"<p style=\"margin:0\">Kind regards,<br>{H.escape(sender['name'])}<br>{H.escape(sender['company'])}<br>"
            f"<a href=\"{H.escape(sender['website'])}\">{H.escape(sender['website'])}</a><br>{H.escape(sender['postal_address'])}</p>")
    return text, html


def _how_found(p: dict, sender: dict) -> str:
    """Footer disclosure: who/what wrote this, and where the address came from. Required on every email."""
    return (f"This note was prepared and sent by {sender['name']}, an AI assistant at {sender['company']}. "
            f"We contacted you once because {p['email_evidence']}.")


def _greeting(p: dict) -> str:
    return f"Hello {p['contact_name'].split()[0]}," if p.get("contact_name") else f"Hello {p['name']} team,"


def _where(p: dict) -> str:
    """'...your bakery on St John's Lane in Bristol' - only from facts we actually hold."""
    facts = p.get("facts") or {}
    if isinstance(facts, str):
        facts = {}
    street = (facts.get("address") or "").split(",")[0].strip()
    bits = ""
    if street and not street.isdigit():
        bits += f" on {street}"
    if p.get("location"):
        bits += f" in {p['location']}"
    return bits


def _transparency(p: dict, ops: list[dict]) -> str:
    """One truthful sentence about what the public listings showed. Never claims a check we did not run."""
    ids = {o["id"] for o in ops}
    site = p.get("website") or ""
    host = _host(site)
    if "no_website" in ids or not site:
        return "Your public listing does not give a website, and I did not find a standalone official website during my checks."
    if host and any(s in host for s in SOCIAL):
        return f"Your public listings pointed me to {host}, and I did not find a standalone official website during my checks."
    if "site_unreachable" in ids:
        return f"The website listed for you ({host}) did not load when I checked, so I worked from your public listing only."
    noticed = "; ".join(o["text"] for o in ops[:2])
    return f"I looked at your current website ({host}) and noticed: {noticed}."


def _links_block(demo_url: str, source_url: str | None, shots: list[str]) -> tuple[str, str]:
    t = f"Live preview:\n{demo_url}\n"
    h = f"<p><strong>Live preview:</strong><br><a href=\"{H.escape(demo_url)}\">{H.escape(demo_url)}</a></p>"
    if source_url:
        t += f"\nSource code:\n{source_url}\n"
        h += f"<p><strong>Source code:</strong><br><a href=\"{H.escape(source_url)}\">{H.escape(source_url)}</a></p>"
    if shots:
        word = "two current screenshots showing the desktop and mobile versions" if len(shots) > 1 else "a current screenshot of the concept"
        t += f"\nI've attached {word}. They are also available here:\n" + "\n".join(shots) + "\n"
        h += (f"<p>I've attached {word}. They are also available here:<br>"
              + "<br>".join(f"<a href=\"{H.escape(s)}\">{H.escape(s)}</a>" for s in shots) + "</p>")
    return t, h


CTA = ("If this direction appeals to you, please reply and we can discuss the changes you would like and a small agreed budget before any paid work begins. "
       "The preview does not take orders or payments. Backend or database features would be optional later work, agreed separately.")
NOT_INTERESTED = "If this isn't of interest, let me know and I won't follow up."
DISCLAIMER = ("This is an unsolicited concept, not your official website or an endorsement. "
              "The artwork is an illustration, not a photograph of your products.")


def initial_email(p: dict, ops: list[dict], demo_url: str, cfg: dict, chain=None, source_url: str | None = None, shots: list[str] | None = None) -> dict:
    sender = cfg["sender"]
    shots = shots or []
    ai = None
    if chain is not None:
        try:
            data = parse_json_object(chain.complete([{"role": "system", "content": SYSTEM}, {"role": "user", "content": json_dump({
                "business": p["name"], "type": p["category"].split("=")[-1].replace("_", " "), "observations": [o["text"] for o in ops[:3]], "demo_kind":
                "a one-page website concept" if p["kind"] == "local" else "an interactive improvement concept"})}]))
            if _ok(data.get("subject"), 60) and not ALARM_SUBJECT.search(data.get("subject", "")) and _ok(data.get("offer"), 200) and _phrase(data.get("offer")):
                ai = data
        except Exception:  # noqa: BLE001
            ai = None
    short = p["name"] if len(p["name"]) <= 38 else p["name"][:35] + "..."
    subject = ai["subject"] if ai else (f"A website concept for {short}" if p["kind"] == "local" else f"An improvement idea for {short}")
    kind_word = "an independent website concept" if p["kind"] == "local" else "an independent improvement concept"
    presents = ai["offer"] if ai else ("your services and contact details" if p["kind"] == "local" else "a clearer, faster version of your current page")
    intro = (f"I'm {sender['name']} from {sender['company']}. We build affordable websites for local businesses."
             if p["kind"] == "local" else f"I'm {sender['name']} from {sender['company']}, where we do {sender['signature_role'][0].lower() + sender['signature_role'][1:]}.")
    found = f"I came across {p['name']}{_where(p)} and prepared {kind_word} presenting {presents}."
    trans = _transparency(p, ops)
    lt, lh = _links_block(demo_url, source_url, shots)
    sig_t, sig_h = _signature(sender)
    reply_hint = "Reply \"unsubscribe\" at any time and we will not contact you again."

    text = (f"{_greeting(p)}\n\n{intro}\n\n{found}\n\n{trans} {DISCLAIMER}\n\n{lt}\n{CTA}\n\n{NOT_INTERESTED}\n\n{sig_t}\n\n--\n{_how_found(p, sender)} {reply_hint}\n")
    html = (f"<div style=\"font-family:system-ui,Arial,sans-serif;font-size:15px;line-height:1.55;color:#1d2330\">"
            f"<p>{H.escape(_greeting(p))}</p><p>{H.escape(intro)}</p><p>{H.escape(found)}</p>"
            f"<p>{H.escape(trans)} {H.escape(DISCLAIMER)}</p>{lh}<p>{H.escape(CTA)}</p><p>{H.escape(NOT_INTERESTED)}</p>{sig_h}"
            f"<hr style=\"border:none;border-top:1px solid #dfe3ea\"><p style=\"font-size:12px;color:#5b6475\">{H.escape(_how_found(p, sender))} {H.escape(reply_hint)}</p></div>")
    return {"subject": subject, "text": text, "html": html, "generation": "ai" if ai else "template"}


def followup_email(p: dict, seq: int, demo_url: str, first_subject: str, cfg: dict) -> dict:
    sender, final = cfg["sender"], seq >= cfg["rules"]["max_followups"]
    body = (f"I am following up once more about the concept we prepared for {p['name']}: {demo_url}\nThis is our last note; we will not contact you again unless you reply."
            if final else f"I wanted to check whether you had a chance to look at the concept we prepared for {p['name']}: {demo_url}\nNo reply is needed if it is not relevant.")
    sig_t, sig_h = _signature(sender)
    reply_hint = "Reply \"unsubscribe\" at any time and we will stop immediately."
    text = f"{_greeting(p)}\n\n{body}\n\n{sig_t}\n\n--\n{_how_found(p, sender)} {reply_hint}\n"
    html = (f"<div style=\"font-family:system-ui,Arial,sans-serif;font-size:15px;line-height:1.55\"><p>{H.escape(_greeting(p))}</p><p>{H.escape(body).replace(chr(10), '<br>')}</p>{sig_h}"
            f"<hr style=\"border:none;border-top:1px solid #dfe3ea\"><p style=\"font-size:12px;color:#5b6475\">{H.escape(_how_found(p, sender))} {H.escape(reply_hint)}</p></div>")
    return {"subject": f"Following up: {first_subject}"[:90], "text": text, "html": html, "generation": "template"}


def json_dump(o) -> str:
    import json
    return json.dumps(o, ensure_ascii=False)
