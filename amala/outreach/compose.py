"""Proposal email generation. Personalisation comes from evidence collected about the business; the AI may only rephrase that evidence,
and its output is validated. If the AI is unavailable or fails validation, a deterministic template (same facts) is used instead.
Every email states who sent it, that it was prepared by an AI assistant, how the address was found, and how to opt out."""
from __future__ import annotations

import html as H
import re

from ..sandbox import parse_json_object

CLAIMS = re.compile(r"(?i)\b(guarantee[sd]?|free of charge|100%|risk[- ]free|act now|limited time|urgent|as discussed|our (?:clients|customers)|we(?:'ve| have) (?:worked|helped|built for)|"
                    r"partner(?:ed|s)? with|award|certified|case stud(?:y|ies)|results? (?:of|in)|\d+\s*%|\bRE:|\bFW:|!!)")
SYSTEM = ("You write one short, honest, personalised business outreach note on behalf of MultiMax (a small software, AI and website development team). "
          "Use ONLY the supplied observations; do not add facts, numbers, results, clients, partnerships, deadlines, prices or flattery. Return exactly one JSON object: "
          "{\"subject\": str (max 60 chars, plain, no exclamation marks, no 'Re:'), \"observation\": str (max 220 chars: what we noticed, referencing the observations), "
          "\"offer\": str (max 200 chars: what the attached concept demonstrates)}. No markdown fences.")


def _ok(s, limit) -> bool:
    return isinstance(s, str) and 8 <= len(s) <= limit and not CLAIMS.search(s) and not re.search(r"https?://|www\.|@|\d", s) and s.strip() == s


def _signature(sender: dict) -> tuple[str, str]:
    text = f"{sender['name']}, AI assistant at {sender['company']}\n{sender['signature_role']}\n{sender['website']}\n{sender['postal_address']}"
    html = (f"<p style=\"margin:0\">{H.escape(sender['name'])}, AI assistant at {H.escape(sender['company'])}<br>{H.escape(sender['signature_role'])}<br>"
            f"<a href=\"{H.escape(sender['website'])}\">{H.escape(sender['website'])}</a><br>{H.escape(sender['postal_address'])}</p>")
    return text, html


def _how_found(p: dict) -> str:
    return f"We contacted you once because {p['email_evidence']}."


def _greeting(p: dict) -> str:
    return f"Hello {p['contact_name'].split()[0]}," if p.get("contact_name") else f"Hello {p['name']} team,"


def initial_email(p: dict, ops: list[dict], demo_url: str, cfg: dict, chain=None) -> dict:
    sender = cfg["sender"]
    obs_text = "; ".join(o["text"] for o in ops[:2])
    ai = None
    if chain is not None:
        try:
            data = parse_json_object(chain.complete([{"role": "system", "content": SYSTEM}, {"role": "user", "content": json_dump({
                "business": p["name"], "type": p["category"].split("=")[-1].replace("_", " "), "observations": [o["text"] for o in ops[:3]], "demo_kind":
                "a one-page website concept" if p["kind"] == "local" else "an interactive improvement concept"})}]))
            if _ok(data.get("subject"), 60) and _ok(data.get("observation"), 220) and _ok(data.get("offer"), 200):
                ai = data
        except Exception:  # noqa: BLE001
            ai = None
    short = p["name"] if len(p["name"]) <= 38 else p["name"][:35] + "..."
    subject = ai["subject"] if ai else (f"A website concept for {short}" if p["kind"] == "local" else f"An improvement idea for {short}")
    observation = ai["observation"] if ai else f"While looking at {p['name']} we noticed: {obs_text}."
    offer = ai["offer"] if ai else ("To show what is possible, we prepared a one-page concept using only publicly available information about your business."
                                    if p["kind"] == "local" else "To show what is possible, we prepared a short interactive concept based on what we noticed.")
    sig_t, sig_h = _signature(sender)
    reply_hint = "If this is not relevant, simply reply \"unsubscribe\" and we will not contact you again."
    text = (f"{_greeting(p)}\n\n{observation}\n\n{offer}\nConcept (illustrative, no obligation): {demo_url}\n\n"
            f"If it is useful, reply to this email and we can talk about building it properly.\n\n{sig_t}\n\n--\n{_how_found(p)} {reply_hint}\n")
    html = (f"<div style=\"font-family:system-ui,Arial,sans-serif;font-size:15px;line-height:1.55;color:#1d2330\"><p>{H.escape(_greeting(p))}</p><p>{H.escape(observation)}</p>"
            f"<p>{H.escape(offer)}<br>Concept (illustrative, no obligation): <a href=\"{H.escape(demo_url)}\">{H.escape(demo_url)}</a></p>"
            f"<p>If it is useful, reply to this email and we can talk about building it properly.</p>{sig_h}"
            f"<hr style=\"border:none;border-top:1px solid #dfe3ea\"><p style=\"font-size:12px;color:#5b6475\">{H.escape(_how_found(p))} {H.escape(reply_hint)}</p></div>")
    return {"subject": subject, "text": text, "html": html, "generation": "ai" if ai else "template"}


def followup_email(p: dict, seq: int, demo_url: str, first_subject: str, cfg: dict) -> dict:
    sender, final = cfg["sender"], seq >= cfg["rules"]["max_followups"]
    body = (f"I am following up once more about the concept we prepared for {p['name']}: {demo_url}\nThis is our last note; we will not contact you again unless you reply."
            if final else f"I wanted to check whether you had a chance to look at the concept we prepared for {p['name']}: {demo_url}\nNo reply is needed if it is not relevant.")
    sig_t, sig_h = _signature(sender)
    reply_hint = "Reply \"unsubscribe\" at any time and we will stop immediately."
    text = f"{_greeting(p)}\n\n{body}\n\n{sig_t}\n\n--\n{_how_found(p)} {reply_hint}\n"
    html = (f"<div style=\"font-family:system-ui,Arial,sans-serif;font-size:15px;line-height:1.55\"><p>{H.escape(_greeting(p))}</p><p>{H.escape(body).replace(chr(10), '<br>')}</p>{sig_h}"
            f"<hr style=\"border:none;border-top:1px solid #dfe3ea\"><p style=\"font-size:12px;color:#5b6475\">{H.escape(_how_found(p))} {H.escape(reply_hint)}</p></div>")
    return {"subject": f"Following up: {first_subject}"[:90], "text": text, "html": html, "generation": "template"}


def json_dump(o) -> str:
    import json
    return json.dumps(o, ensure_ascii=False)
