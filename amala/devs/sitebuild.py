"""MultiMax website generation: docs/site/ is rebuilt each night from verified facts only (built apps, verified research digests). No invented claims."""
from __future__ import annotations

import html as H
import json
import re
from pathlib import Path

from ..outreach.prototype import BANNED, _V

CSS = ("*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1d2330;background:#fff}"
       "header,main,footer{max-width:960px;margin:0 auto;padding:20px}header{border-bottom:1px solid #e3e6ee}nav a{margin-right:16px}a{color:#1a56db}"
       ".card{border:1px solid #e3e6ee;border-radius:10px;padding:14px;margin:10px 0}h1{margin:.2em 0}.muted{color:#5b6475;font-size:14px}"
       "@media(max-width:600px){body{font-size:15px}}")


def e(s) -> str:
    return H.escape(str(s), quote=True)


def load_apps(root: Path) -> list[dict]:
    p = root / "docs/apps/index.json"
    return json.loads(p.read_text()).get("apps", []) if p.exists() else []


def load_digests(root: Path, limit: int = 6) -> list[dict]:
    p = root / "research/index.json"
    if not p.exists():
        return []
    ent = list(json.loads(p.read_text()).get("entries", {}).values())
    ent = [x for x in ent if str(x.get("url", "")).startswith("https://") and x.get("title")]
    ent.sort(key=lambda x: x.get("first_seen", ""), reverse=True)
    return ent[:limit]


def render(apps: list[dict], digests: list[dict], base_url: str) -> str:
    app_html = "".join(f'<div class="card"><h3><a href="../apps/{e(a["slug"])}/">{e(a["name"])}</a></h3><p>{e(a["tagline"])}</p>'
                       f'<p class="muted">Concept prototype, built {e(a["built_on"])}. Experimental.</p></div>' for a in apps[-12:]) or \
               "<p>No prototypes published yet. New ones appear here after each build.</p>"
    dig_html = "".join(f'<li><a href="{e(d["url"])}" rel="noopener noreferrer">{e(d["title"][:110])}</a> <span class="muted">({e(d.get("first_seen", ""))})</span></li>' for d in digests) or \
               "<li>The research desk has not published a digest yet.</li>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="description" content="MultiMax builds websites and software prototypes and publishes what it learns.">
<title>MultiMax - websites, software prototypes and research notes</title><link rel="canonical" href="{e(base_url)}"><style>{CSS}</style></head>
<body><header><h1>MultiMax</h1><p>Websites and software prototypes for small businesses, built and tested before we ever ask for your time.</p>
<nav aria-label="Sections"><a href="#apps">Prototypes</a><a href="#research">Research notes</a><a href="#about">About</a></nav></header>
<main><section id="apps"><h2>Prototypes</h2>{app_html}</section>
<section id="research"><h2>Research notes</h2><p>Links we found worth reading, collected automatically and checked to be reachable.</p><ul>{dig_html}</ul></section>
<section id="about"><h2>About</h2><p>MultiMax is a small team supported by an AI assistant named Amala. Prototypes on this site are experiments and are labelled as such.</p>
<p><a href="https://github.com/amalraj020-a11y">MultiMax on GitHub</a></p></section></main>
<footer class="muted">Generated automatically from published prototypes and verified research links.</footer></body></html>
"""


def check_site(page: str, root: Path, apps: list[dict]) -> dict:
    v = _V(); v.feed(page)
    own = _V(); own.feed(re.sub(r"(?s)<(ul|div class=\"card\").*?</\1>", "", page)); visible = " ".join(own.text)   # third-party titles are not our claims
    internal = re.findall(r'href="(\.\./apps/[^"]+)"', page)
    t = {"doctype_lang": page.lstrip().lower().startswith("<!doctype html") and bool(v.lang), "title_description": "title" in v.tags and bool(v.meta.get("description")),
         "viewport": "viewport" in v.meta, "single_h1": v.h1 == 1, "no_scripts": not v.scripts, "images_have_alt": v.imgs_without_alt == 0,
         "no_unverified_claims": not BANNED.search(visible), "no_email_addresses": not re.search(r"[\w.+-]+@[\w-]+\.\w+", page),
         "internal_links_exist": all((root / "docs/site" / l).resolve().joinpath("index.html").exists() or (root / "docs/site" / l).resolve().exists() for l in internal)}
    t["passed"] = all(t.values())
    return t
