"""Prototype (demo) generation and testing.

Design: a fixed, reviewed HTML template is filled with VERIFIED facts (public data about the business) plus a few lines of AI-written copy.
The AI never writes markup, so it cannot inject scripts or links; its copy is validated (no numbers, URLs, awards, claims). The finished page
is then tested before it can be published or linked in an email. Pages are noindex and carry a clear "concept demo by MultiMax" banner.
"""
from __future__ import annotations

import hashlib
import html as H
import json
import re
import shutil
import subprocess
import tempfile
import uuid
from html.parser import HTMLParser
from pathlib import Path

from ..sandbox import parse_json_object

BANNED = re.compile(r"(?i)\b(award|certified|accredited|since\s+\d{4}|est\.?\s*\d{4}|\d+\+?\s*years?|testimonial|reviews?|rated|#1|number one|best in|leading|trusted by|guarantee[sd]?|"
                    r"partner(?:ed|s)? with|clients? (?:love|trust)|\d+\s*%)\b|★|http|www\.|@")
COPY_SYSTEM = ("You write short website copy for a small business concept demo. Use ONLY the supplied facts. Never invent history, awards, years, prices, reviews, staff, "
               "menus, numbers, links or contact details. If something is unknown, stay generic. Return exactly one JSON object: {\"tagline\": str (max 70 chars), "
               "\"about\": str (max 280 chars, 2 sentences), \"services\": [3 short generic strings, max 36 chars each], \"cta\": str (max 28 chars)}. No markdown fences.")


def ai_copy(chain, facts: dict, name: str, category: str) -> tuple[dict | None, str]:
    msg = [{"role": "system", "content": COPY_SYSTEM},
           {"role": "user", "content": json.dumps({"business_name": name, "category": category, "facts": {k: v for k, v in facts.items() if v and k in ("cuisine", "description", "opening_hours")}})}]
    try:
        data = parse_json_object(chain.complete(msg))
    except Exception:  # noqa: BLE001 - provider exhaustion or bad output: fall back to neutral copy, never block on copy
        return None, "template"
    ok = (isinstance(data.get("tagline"), str) and isinstance(data.get("about"), str) and isinstance(data.get("cta"), str) and isinstance(data.get("services"), list)
          and len(data["services"]) == 3 and all(isinstance(s, str) for s in data["services"]))
    if not ok or any(BANNED.search(s) or re.search(r"\d", s) for s in [data["tagline"], data["about"], data["cta"], *data["services"]]):
        return None, "template"
    if len(data["tagline"]) > 70 or len(data["about"]) > 280 or len(data["cta"]) > 28 or any(len(s) > 36 for s in data["services"]):
        return None, "template"
    return {k: data[k] for k in ("tagline", "about", "services", "cta")}, "ai"


def neutral_copy(name: str, category: str) -> dict:
    nice = category.split("=")[-1].replace("_", " ")
    return {"tagline": f"{name}: welcome", "about": f"{name} is a local {nice}. This concept shows how a clear, fast, mobile-friendly website could present the business to new customers.",
            "services": ["Information about what you offer", "Opening hours and location", "Easy ways to get in touch"], "cta": "Contact us"}


CSS = """:root{--h:%(hue)d}*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1d2330;background:#fff}
a{color:hsl(var(--h) 60%% 30%%)}header{background:linear-gradient(135deg,hsl(var(--h) 55%% 28%%),hsl(calc(var(--h) + 40) 55%% 38%%));color:#fff;padding:3rem 1.25rem 2.5rem}
.wrap{max-width:62rem;margin:0 auto;padding:0 1.25rem}header .wrap{padding:0}h1{margin:.2em 0;font-size:clamp(1.9rem,5vw,3rem)}.tag{font-size:1.15rem;opacity:.92;margin:0 0 1.25rem}
.btn{display:inline-block;background:#fff;color:#14213d;font-weight:600;padding:.75rem 1.25rem;border-radius:.6rem;text-decoration:none}section{padding:2.2rem 0}
h2{margin:0 0 .8rem;font-size:1.5rem}.grid{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(14rem,1fr))}.card{border:1px solid #dfe3ea;border-radius:.8rem;padding:1rem 1.1rem;background:#f8f9fc}
.note{background:#fff7e0;border-bottom:1px solid #f0d890;padding:.6rem 1.25rem;font-size:.9rem;text-align:center}footer{background:#14213d;color:#d7dcea;padding:1.5rem 0;font-size:.9rem}
footer a{color:#fff}.chat{max-width:26rem;border:1px solid #dfe3ea;border-radius:1rem;overflow:hidden;background:#fff}.chat .log{padding:1rem;min-height:9rem}.chat .msg{margin:.4rem 0;padding:.5rem .8rem;border-radius:.8rem;background:#eef1f7;max-width:90%%}
.chat .me{margin-left:auto;background:hsl(var(--h) 55%% 90%%)}.chat .opts{display:flex;flex-wrap:wrap;gap:.5rem;padding:.8rem;border-top:1px solid #dfe3ea}.chat button{border:1px solid #c9cfdb;background:#fff;border-radius:2rem;padding:.4rem .9rem;cursor:pointer;font:inherit}
@media (max-width:600px){header{padding:2rem 1rem}}"""

BANNER = ('<div class="note" role="note">Concept demo prepared by MultiMax for this business &mdash; not an official site and not affiliated with the business. '
          'Content is illustrative.</div>')
ATTRIBUTION = 'Business details from public data &copy; OpenStreetMap contributors (ODbL).'


def _hue(name: str) -> int:
    return int(hashlib.sha1(name.encode()).hexdigest()[:4], 16) % 360


def render_local(p: dict, copy: dict, sender: dict) -> str:
    e, f = H.escape, p["facts"]
    contact = []
    if f.get("phone"):
        contact.append(f'<p><strong>Phone:</strong> <a href="tel:{e(re.sub(r"[^+0-9]", "", f["phone"]))}">{e(f["phone"])}</a></p>')
    if f.get("address"):
        contact.append(f'<p><strong>Address:</strong> {e(f["address"])}</p>')
    if f.get("opening_hours"):
        contact.append(f'<p><strong>Opening hours:</strong> {e(f["opening_hours"])}</p>')
    if not contact:
        contact.append("<p>Contact details to be confirmed by the owner.</p>")
    services = "".join(f'<div class="card"><h3>{e(s)}</h3></div>' for s in copy["services"])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>{e(p['name'])} - website concept</title><meta name="description" content="{e(copy['tagline'])}"><style>{CSS % {'hue': _hue(p['name'])}}</style></head>
<body>{BANNER}<header><div class="wrap"><h1>{e(p['name'])}</h1><p class="tag">{e(copy['tagline'])}</p><a class="btn" href="#contact">{e(copy['cta'])}</a></div></header>
<main class="wrap"><section id="about"><h2>About</h2><p>{e(copy['about'])}</p></section>
<section id="services"><h2>What to expect</h2><div class="grid">{services}</div><p><em>Photos, menu/price lists and customer details to be provided by the owner.</em></p></section>
<section id="contact"><h2>Visit or contact us</h2>{''.join(contact)}</section></main>
<footer><div class="wrap"><p>Concept by <a href="{e(sender['website'])}">{e(sender['company'])}</a> &middot; {ATTRIBUTION}</p></div></footer></body></html>
"""


def render_company(p: dict, copy: dict, ops: list[dict], sender: dict) -> str:
    e = H.escape
    prop = {"no_chat_assistant": "A chat assistant that answers common questions and routes visitors to the right person.",
            "no_online_booking": "A simple booking / enquiry flow so visitors can act immediately.",
            "no_contact_form": "A clear contact form with automatic acknowledgement.",
            "not_mobile_friendly": "A responsive layout that works on phones.", "no_https": "HTTPS everywhere.",
            "stale_copyright": "A refreshed, maintained site.", "legacy_markup": "Modern, accessible markup.", "old_jquery": "Updated front-end libraries.",
            "no_meta_description": "Search-friendly page descriptions."}
    obs = "".join(f"<li>{e(o['text'])}</li>" for o in ops[:5])
    props = "".join(f"<li>{e(prop[o['id']])}</li>" for o in ops[:5] if o["id"] in prop)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>{e(p['name'])} - improvement concept</title><meta name="description" content="Concept demo"><style>{CSS % {'hue': _hue(p['name'])}}</style></head>
<body>{BANNER}<header><div class="wrap"><h1>{e(p['name'])}</h1><p class="tag">{e(copy['tagline'])}</p><a class="btn" href="#demo">{e(copy['cta'])}</a></div></header>
<main class="wrap"><section id="observed"><h2>What we noticed on your public website</h2><ul>{obs}</ul><p><em>Observations come from a one-time look at your homepage.</em></p></section>
<section id="proposal"><h2>What we would build</h2><ul>{props}</ul><p>{e(copy['about'])}</p></section>
<section id="demo"><h2>Interactive concept: front-desk assistant</h2>
<p>Illustrative only: scripted replies, no live AI or data connection.</p>
<div class="chat" id="chat"><div class="log" id="log" aria-live="polite"><div class="msg">Hello! How can we help today?</div></div>
<div class="opts"><button type="button" data-q="about">What do you do?</button><button type="button" data-q="contact">How do I reach you?</button><button type="button" data-q="quote">I need a quote</button></div></div></section></main>
<footer><div class="wrap"><p>Concept by <a href="{e(sender['website'])}">{e(sender['company'])}</a> &middot; {ATTRIBUTION}</p></div></footer>
<script>
(function(){{var log=document.getElementById('log');var answers={{about:{json.dumps(copy['about'])},contact:"A team member will share the best way to reach us.",quote:"Tell us what you need and we will route it to the right person."}};
document.getElementById('chat').addEventListener('click',function(ev){{var q=ev.target.getAttribute('data-q');if(!q)return;
var m=document.createElement('div');m.className='msg me';m.textContent=ev.target.textContent;log.appendChild(m);
var r=document.createElement('div');r.className='msg';r.textContent=answers[q];log.appendChild(r);}});}})();
</script></body></html>
"""


class _V(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []; self.ids = set(); self.hrefs = []; self.srcs = []; self.imgs_without_alt = 0; self.scripts = []; self._s = False; self.text = []; self.h1 = 0
        self.meta = {}; self.lang = None; self.empty_links = 0; self._a = None; self._style = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs); self.tags.append(tag)
        if a.get("id"): self.ids.add(a["id"])
        if tag == "html": self.lang = a.get("lang")
        if tag == "h1": self.h1 += 1
        if tag == "meta" and a.get("name"): self.meta[a["name"]] = a.get("content", "")
        if tag == "a" and a.get("href"): self.hrefs.append(a["href"]); self._a = ""
        if tag in ("img", "script", "iframe", "link") and (a.get("src") or a.get("href")): self.srcs.append(a.get("src") or a.get("href"))
        if tag == "img" and not a.get("alt"): self.imgs_without_alt += 1
        if tag == "script" and not a.get("src"): self._s = True; self.scripts.append("")
        if tag == "style": self._style = True

    def handle_endtag(self, tag):
        if tag == "script": self._s = False
        if tag == "style": self._style = False
        if tag == "a":
            if self._a is not None and not self._a.strip(): self.empty_links += 1
            self._a = None

    def handle_data(self, d):
        if self._s: self.scripts[-1] += d
        elif self._style: pass
        else:
            self.text.append(d)
            if self._a is not None: self._a += d


FORBIDDEN_JS = re.compile(r"\b(eval|fetch|XMLHttpRequest|WebSocket|localStorage|sessionStorage|document\.cookie|window\.open|importScripts|Function)\b|location\s*[.=]")


def test_demo(html: str, facts: dict, allowed_links: set[str], node: str | None = None) -> dict:
    """Returns {check: True/False/'skipped'} plus 'passed'. These are the checks a demo must pass before it can be published or emailed."""
    v = _V(); v.feed(html)
    visible = " ".join(v.text)
    known = {re.sub(r"\D", "", x) for x in re.split(r"[;,/]", facts.get("phone") or "") if x.strip()}
    known |= {re.sub(r"\D", "", facts.get("phone") or "")}
    addr_digits = re.sub(r"\D", "", str(facts.get("address") or ""))
    nums = re.findall(r"\d[\d\s().+-]{5,}\d", re.sub(r"\d{1,2}[:.]\d{2}\s*[-\u2013]\s*\d{1,2}[:.]\d{2}", " ", visible))   # opening-hour ranges are not phone numbers
    t = {
        "doctype_and_lang": html.lstrip().lower().startswith("<!doctype html") and bool(v.lang),
        "title_and_description": "title" in v.tags and bool(v.meta.get("description")),
        "responsive_viewport": "viewport" in v.meta and "@media" in html,
        "noindex": "noindex" in v.meta.get("robots", ""),
        "single_h1": v.h1 == 1,
        "images_have_alt": v.imgs_without_alt == 0,
        "no_empty_links": v.empty_links == 0,
        "size_under_90kb": len(html.encode()) < 90_000,
        "no_external_resources": all(not s.lower().startswith(("http:", "https:", "//")) for s in v.srcs) and "@import" not in html and not re.search(r"url\(\s*['\"]?https?:", html),
        "links_allowed": all(h.startswith(("#", "tel:")) or h in allowed_links for h in v.hrefs),
        "anchors_resolve": all(h[1:] in v.ids for h in v.hrefs if h.startswith("#") and len(h) > 1),
        "no_email_addresses": not re.search(r"[\w.+-]+@[\w-]+\.\w+", html),
        "only_known_phone_numbers": all(re.sub(r"\D", "", n) in known or re.sub(r"\D", "", n) in addr_digits for n in nums if len(re.sub(r"\D", "", n)) >= 7),
        "no_invented_claims": not BANNED.search(re.sub(r"(?i)(https?://\S+|OpenStreetMap contributors|not affiliated)", "", visible)),
        "script_policy": all(not FORBIDDEN_JS.search(s) for s in v.scripts),
        "banner_present": "Concept demo prepared by MultiMax" in html,
    }
    if v.scripts:
        node = node or shutil.which("node")
        if node:
            ok = True
            for s in v.scripts:
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
                    fh.write(s); name = fh.name
                ok = ok and subprocess.run([node, "--check", name], capture_output=True, timeout=30).returncode == 0
                Path(name).unlink(missing_ok=True)
            t["javascript_syntax"] = ok
        else:
            t["javascript_syntax"] = "skipped"
    t["passed"] = all(v is True or v == "skipped" for k, v in t.items())
    return t


def build_demo(p: dict, ops: list[dict], chain, cfg: dict, out_root: Path, node: str | None = None) -> dict | None:
    """Writes docs/demos/<token>/index.html when (and only when) every test passes. Returns {token,url,path,tests,generation}."""
    sender = cfg["sender"]
    copy, gen = ai_copy(chain, p["facts"], p["name"], p["category"]) if chain else (None, "template")
    copy = copy or neutral_copy(p["name"], p["category"])
    page = render_local(p, copy, sender) if p["kind"] == "local" else render_company(p, copy, ops, sender)
    tests = test_demo(page, p["facts"], {sender["website"]}, node)
    if not tests["passed"] and gen == "ai":   # retry once with neutral copy before giving up
        copy, gen = neutral_copy(p["name"], p["category"]), "template"
        page = render_local(p, copy, sender) if p["kind"] == "local" else render_company(p, copy, ops, sender)
        tests = test_demo(page, p["facts"], {sender["website"]}, node)
    if not tests["passed"]:
        return {"failed": [k for k, v in tests.items() if k != "passed" and v is not True and v != "skipped"]}
    token = "d-" + uuid.uuid4().hex[:10]
    d = out_root / token
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page, encoding="utf-8")
    return {"token": token, "path": f"{cfg['demo']['dir']}/{token}/index.html", "url": f"{cfg['demo']['base_url']}{token}/", "tests": tests, "generation": gen}
