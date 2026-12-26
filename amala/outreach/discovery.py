"""Prospect discovery from PUBLIC data (OpenStreetMap via Overpass), website analysis and contact verification.

Rules enforced here: an email is only ever taken from public data (an OSM tag the business/community published, or the business's own
website); nothing is guessed or pattern-generated; robots.txt is honoured; the contact must pass syntax + MX verification and the evidence is stored.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser

from ..research.sources import UA
from .compliance import EMAIL_RE

FREEMAIL = {"gmail.com", "yahoo.com", "yahoo.in", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com", "rediffmail.com", "icloud.com", "proton.me", "protonmail.com", "aol.com"}
CHAT_WIDGETS = ("intercom", "drift.com", "tawk.to", "crisp.chat", "zendesk", "tidio", "livechat", "hs-scripts", "freshchat", "olark", "chatbot")
BOOKING = ("calendly", "booksy", "opentable", "resy.com", "square.site", "fresha", "setmore", "acuity", "reserve", "book now", "book online", "book a table", "order online")


def http_get(url: str, timeout: int = 20, max_bytes: int = 400_000, headers: dict | None = None) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.5", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(max_bytes), resp.geturl()


def overpass_query(cfg: dict, city: dict, key: str, value: str, limit: int) -> str:
    r = cfg["radius_m"]
    around = f'(around:{r},{city["lat"]},{city["lon"]})'
    return (f'[out:json][timeout:60];(nwr{around}["{key}"="{value}"]["name"]["email"];nwr{around}["{key}"="{value}"]["name"]["contact:email"];);'
            f'out tags center {limit};')


def parse_overpass(data: dict, kind: str, city: dict, category: str) -> list[dict]:
    out = []
    for el in data.get("elements", []):
        t = el.get("tags", {})
        raw_email = (t.get("email") or t.get("contact:email") or "").split(";")[0].strip().lower()
        name = (t.get("name") or "").strip()
        if not name or not EMAIL_RE.match(raw_email):
            continue
        site = (t.get("website") or t.get("contact:website") or t.get("url") or "").strip()
        if site and not site.startswith("http"):
            site = "http://" + site
        addr = ", ".join(x for x in [(t.get("addr:housenumber", "") + " " + t.get("addr:street", "")).strip(), t.get("addr:city", ""), t.get("addr:postcode", "")] if x)
        ref = f"{el['type']}/{el['id']}"
        out.append({"kind": kind, "name": name[:120], "country": city["country"], "location": city["name"], "website": site or None, "category": category,
                    "source": "osm", "source_ref": ref, "email": raw_email,
                    "email_evidence": f"published in OpenStreetMap {ref} (public data, ODbL)",
                    "facts": {"address": addr or None, "phone": (t.get("phone") or t.get("contact:phone") or "").strip() or None,
                              "opening_hours": t.get("opening_hours"), "cuisine": t.get("cuisine"), "description": (t.get("description") or "")[:300] or None,
                              "osm": ref, "category": category}})
    return out


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""; self.meta = {}; self.headings = []; self.text = []; self.scripts = []; self.links = []; self.tags = set(); self.forms = 0
        self._in = None; self.emails = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs); self.tags.add(tag)
        if tag in ("title", "h1", "h2", "script", "style", "noscript"):
            self._in = tag
        if tag == "meta" and a.get("name"):
            self.meta[a["name"].lower()] = a.get("content", "")
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"])
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if a["href"].lower().startswith("mailto:"):
                self.emails.add(a["href"][7:].split("?")[0].strip().lower())
        if tag == "form":
            self.forms += 1

    def handle_endtag(self, tag):
        if tag == self._in:
            self._in = None

    def handle_data(self, data):
        d = data.strip()
        if not d:
            return
        if self._in == "title":
            self.title += d
        elif self._in in ("h1", "h2") and len(self.headings) < 12:
            self.headings.append(d[:120])
        elif self._in not in ("script", "style", "noscript"):
            self.text.append(d)


def robots_allows(url: str, get=http_get) -> bool:
    p = urllib.parse.urlsplit(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        body, _ = get(f"{p.scheme}://{p.netloc}/robots.txt", 10, 100_000)
        rp.parse(body.decode("utf-8", "replace").splitlines())
    except urllib.error.HTTPError as exc:
        return exc.code not in (401, 403)      # 404 etc.: no restrictions published
    except Exception:  # noqa: BLE001
        return True
    return rp.can_fetch(UA, url) or rp.can_fetch("*", url)


def analyze_site(url: str, now: dt.datetime, get=http_get) -> dict:
    """Facts about the homepage only (one page, polite). Every `signal` is something we actually observed."""
    res = {"url": url, "reachable": False, "https": url.startswith("https://"), "signals": []}
    try:
        if not robots_allows(url, get):
            res["robots_blocked"] = True
            return res
        body, final = get(url, 20, 400_000)
    except Exception as exc:  # noqa: BLE001
        res["error"] = type(exc).__name__
        return res
    html = body.decode("utf-8", "replace")
    pg = _Page()
    try:
        pg.feed(html)
    except Exception:  # noqa: BLE001
        pass
    low = html.lower()
    res.update(reachable=True, final_url=final, https=final.startswith("https://"), title=pg.title[:140], description=pg.meta.get("description", "")[:300],
               headings=pg.headings[:8], text_sample=" ".join(pg.text)[:900], emails=sorted(pg.emails)[:3])
    sig = res["signals"]
    if not res["https"]:
        sig.append(("no_https", "the site is served over plain HTTP"))
    if "viewport" not in pg.meta:
        sig.append(("not_mobile_friendly", "no responsive viewport tag found on the homepage"))
    if not pg.meta.get("description"):
        sig.append(("no_meta_description", "no meta description (affects how it appears in search results)"))
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)[^0-9]{0,20}((?:19|20)\d{2})", low)]
    if years and max(years) <= now.year - 3:
        sig.append(("stale_copyright", f"footer copyright year is {max(years)}"))
    if {"font", "marquee", "frameset", "center", "blink"} & pg.tags or re.search(r"swfobject|\.swf\b", low):
        sig.append(("legacy_markup", "uses legacy HTML (font/marquee/frames/Flash) that modern browsers treat as obsolete"))
    jq = re.search(r"jquery[-.]?(?:min[-.])?(\d+)\.(\d+)", " ".join(pg.scripts).lower())
    if jq and (int(jq.group(1)), int(jq.group(2))) < (3, 0):
        sig.append(("old_jquery", f"loads jQuery {jq.group(1)}.{jq.group(2)}, which has known vulnerabilities"))
    if pg.forms == 0 and not pg.emails:
        sig.append(("no_contact_form", "no contact form or mailto link found on the homepage"))
    if not any(w in low for w in BOOKING):
        sig.append(("no_online_booking", "no online booking/ordering feature detected on the homepage"))
    if not any(w in " ".join(pg.scripts).lower() for w in CHAT_WIDGETS):
        sig.append(("no_chat_assistant", "no chat/assistant widget detected on the homepage"))
    return res


def domain_of(url_or_email: str) -> str:
    if "@" in url_or_email and "//" not in url_or_email:
        return url_or_email.rsplit("@", 1)[-1].lower()
    return (urllib.parse.urlsplit(url_or_email).hostname or "").lower().removeprefix("www.")


def _same_org(a: str, b: str) -> bool:
    ta, tb = a.split("."), b.split(".")
    return a == b or a.endswith("." + b) or b.endswith("." + a) or ".".join(ta[-2:]) == ".".join(tb[-2:])


def has_mail_dns(domain: str, get=http_get) -> bool:
    """MX (or, per RFC 5321, A) record exists, via DNS-over-HTTPS. Does not contact the mail server."""
    for typ in ("MX", "A"):
        try:
            body, _ = get(f"https://cloudflare-dns.com/dns-query?name={urllib.parse.quote(domain)}&type={typ}", 10, 50_000, {"Accept": "application/dns-json"})
            ans = json.loads(body).get("Answer", [])
            if any(a.get("type") in (15, 1) for a in ans):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


ROLE_INBOXES = {"hr", "careers", "career", "jobs", "job", "recruitment", "recruiting", "talent", "feedback", "support", "helpdesk",
                "noreply", "no-reply", "donotreply", "abuse", "privacy", "legal", "billing", "accounts", "postmaster", "webmaster"}


def verify_contact(p: dict, analysis: dict | None, get=http_get) -> tuple[bool, str]:
    """Returns (verified, reason). Verified = published publicly + syntax + mail DNS + sensible relation to the business."""
    email = p["email"]
    dom = domain_of(email)
    if not EMAIL_RE.match(email):
        return False, "invalid syntax"
    if p.get("website") and dom not in FREEMAIL and not _same_org(dom, domain_of(p["website"])):
        site_emails = (analysis or {}).get("emails", [])
        if email not in site_emails:
            return False, f"email domain {dom} differs from website domain and is not on the site"
    if p["kind"] == "company" and dom in FREEMAIL:
        return False, "company outreach requires a business-domain address"
    if email.split("@", 1)[0] in ROLE_INBOXES:
        return False, "role inbox (HR, support, feedback) does not reach a decision maker"
    if p.get("website") and analysis is not None and not analysis.get("reachable") and _same_org(dom, domain_of(p["website"])):
        return False, "website on the same domain does not load, so its inbox is likely dead"
    if not has_mail_dns(dom, get):
        return False, "domain has no mail DNS records"
    ev = p["email_evidence"] + (" and confirmed on the business's own website" if email in (analysis or {}).get("emails", []) else "")
    p["email_evidence"] = ev
    return True, "ok"


def opportunities(p: dict, analysis: dict | None) -> list[dict]:
    """Deterministic, evidence-backed improvement opportunities. The email writer may only use these."""
    out = []
    if not p.get("website"):
        out.append({"id": "no_website", "text": "no website is listed for the business in public records", "evidence": p["email_evidence"]})
    elif analysis and not analysis.get("reachable"):
        out.append({"id": "site_unreachable", "text": "the listed website could not be loaded when we checked", "evidence": f"{analysis.get('error', 'request failed')} at check time"})
    elif analysis:
        want = ("no_https", "not_mobile_friendly", "stale_copyright", "legacy_markup", "old_jquery", "no_online_booking", "no_contact_form", "no_chat_assistant", "no_meta_description")
        for sid, text in analysis["signals"]:
            if sid in want:
                out.append({"id": sid, "text": text, "evidence": f"homepage check of {analysis['url']}"})
    return out


def qualifies(p: dict, ops: list[dict], analysis: dict | None) -> tuple[bool, str]:
    if p["kind"] == "local":
        strong = {"no_website", "site_unreachable", "not_mobile_friendly", "no_https", "stale_copyright", "legacy_markup", "old_jquery"}
        return (any(o["id"] in strong for o in ops), "needs a (new) website") if any(o["id"] in strong for o in ops) else (False, "website looks adequate")
    # company: needs a reachable site to build a relevant concept and at least 2 evidence-backed gaps
    if not analysis or not analysis.get("reachable"):
        return False, "no analysable website"
    return (len(ops) >= 2, "at least two evidence-backed gaps" if len(ops) >= 2 else "too few evidence-backed gaps")


def next_search(store, cfg: dict, kind: str) -> tuple[dict, str, str]:
    cats = cfg["local_categories"] if kind == "local" else cfg["company_categories"]
    cursor = store.get_meta(f"cursor:{kind}", 0)
    cities = cfg["cities"]
    combo = cursor % (len(cities) * len(cats))
    store.set_meta(f"cursor:{kind}", cursor + 1)
    return cities[combo % len(cities)], cats[combo // len(cities) % len(cats)][0], cats[combo // len(cities) % len(cats)][1]


def fetch_candidates(cfg: dict, kind: str, city: dict, key: str, value: str, post=None) -> list[dict]:
    q = overpass_query(cfg, city, key, value, cfg["max_candidates_per_run"])
    if post:
        data = post(q)
    else:
        errors = []
        data = None
        for url in [cfg["overpass_url"], *cfg.get("overpass_mirrors", [])]:
            try:
                req = urllib.request.Request(url, urllib.parse.urlencode({"data": q}).encode(),
                                             {"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"})
                with urllib.request.urlopen(req, timeout=90) as resp:
                    data = json.loads(resp.read().decode())
                break
            except urllib.error.HTTPError as exc:
                errors.append(f"{urllib.parse.urlparse(url).hostname}:HTTP{exc.code}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{urllib.parse.urlparse(url).hostname}:{type(exc).__name__}")
        if data is None:
            raise RuntimeError("overpass unavailable: " + ", ".join(errors))
    return parse_overpass(data, kind, city, f"{key}={value}")
