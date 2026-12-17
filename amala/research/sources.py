"""Real-source collectors. Every item comes from a fetched response; nothing is generated here.

Item: {id, title, url, source, trust, category, published (ISO date|None), snippet, meta{...}}
trust: official | primary | publication | community (used for ranking and shown in reports).
Each collector is wrapped by `collect_all`, so one dead source degrades the run but never aborts it, and every source's
outcome is recorded (so a report can never claim coverage that did not happen).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape

UA = "Amala-MultiMax-Research/1.0 (+https://github.com/amalraj020-a11y/2am-office-work)"
TRUST_WEIGHT = {"official": 4, "primary": 3, "publication": 2, "community": 1}
OSS_LICENSES = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "mpl-2.0", "gpl-2.0", "gpl-3.0", "lgpl-3.0",
                "agpl-3.0", "unlicense", "cc0-1.0", "cc-by-4.0", "cc-by-sa-4.0", "bsl-1.0", "0bsd", "zlib", "epl-2.0", "openrail", "gemma"}
_TRACKING = re.compile(r"^(utm_|ref$|fbclid|gclid|source$)")


def fetch(url: str, headers: dict | None = None, timeout: int = 20, max_bytes: int = 4_000_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(max_bytes)


def normalize_url(url: str) -> str:
    p = urllib.parse.urlsplit(url.strip())
    query = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(p.query) if not _TRACKING.match(k)])
    host = p.netloc.lower().removeprefix("www.")
    return urllib.parse.urlunsplit((p.scheme.lower(), host, p.path.rstrip("/") or "/", query, ""))


def item_id(url: str) -> str:
    return "r" + hashlib.sha1(normalize_url(url).encode()).hexdigest()[:10]  # letter-prefixed: never mistaken for a phone number


def clean_text(text: str, limit: int = 700) -> str:
    text = re.sub(r"<[^>]+>", " ", unescape(text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def make_item(title, url, source, trust, category, published=None, snippet="", **meta) -> dict | None:
    title, url = clean_text(title, 220), (url or "").strip()
    if not title or not url.startswith(("http://", "https://")):
        return None
    return {"id": item_id(url), "title": title, "url": normalize_url(url) if "#" in url else url, "source": source, "trust": trust, "category": category,
            "published": published, "snippet": clean_text(snippet), "meta": {k: v for k, v in meta.items() if v not in (None, "", [])}}


def parse_date(text: str | None) -> str | None:
    if not text:
        return None
    text = text.strip()
    try:
        return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(text).date().isoformat()
    except (TypeError, ValueError):
        return None


def within(published: str | None, now: dt.datetime, days: int) -> bool:
    if not published:
        return False
    try:
        return (now.date() - dt.date.fromisoformat(published)).days <= days
    except ValueError:
        return False


def parse_feed(data: bytes, source: str, trust: str, category: str) -> list[dict]:
    head = data[:4000].lower()
    if b"<!doctype" in head or b"<!entity" in head:  # refuse DTDs: no entity-expansion surface from remote XML
        raise ValueError("feed contains a DTD; refused")
    root = ET.fromstring(data)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for e in root.findall(".//item") + root.findall(".//a:entry", ns):
        title = (e.findtext("title") or e.findtext("a:title", namespaces=ns) or "")
        link = e.findtext("link") or ""
        if not link:
            for l in e.findall("a:link", ns):
                if l.get("rel", "alternate") == "alternate" and l.get("href"):
                    link = l.get("href"); break
        date = parse_date(e.findtext("pubDate") or e.findtext("a:published", namespaces=ns) or e.findtext("a:updated", namespaces=ns)
                          or e.findtext("{http://purl.org/dc/elements/1.1/}date"))
        snippet = e.findtext("description") or e.findtext("a:summary", namespaces=ns) or e.findtext("a:content", namespaces=ns) or ""
        it = make_item(title, link, source, trust, category, date, snippet)
        if it:
            out.append(it)
    return out


# ---- collectors: each takes (cfg, now, get) where get(url, headers) -> bytes --------------------------------------------

def c_hn(cfg, now, get, **_):
    since = int((now - dt.timedelta(days=cfg["window_days"])).timestamp())
    out = []
    for cat, q in cfg["hn_queries"].items():
        url = ("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
            {"query": q, "tags": "story", "numericFilters": f"created_at_i>{since},points>{cfg['hn_min_points']}", "hitsPerPage": 12}))
        for h in json.loads(get(url, {})).get("hits", []):
            link = h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"
            it = make_item(h.get("title", ""), link, "Hacker News", "community", cat, parse_date(h.get("created_at")),
                           h.get("story_text") or "", points=h.get("points"), comments=h.get("num_comments"),
                           discussion=f"https://news.ycombinator.com/item?id={h['objectID']}")
            if it:
                out.append(it)
    # Show HN as startup/SaaS-idea signal
    url = ("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
        {"tags": "show_hn", "numericFilters": f"created_at_i>{since},points>{cfg['hn_min_points']}", "hitsPerPage": 15}))
    for h in json.loads(get(url, {})).get("hits", []):
        link = h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"
        it = make_item(h.get("title", ""), link, "Hacker News (Show HN)", "community", "startup", parse_date(h.get("created_at")),
                       h.get("story_text") or "", points=h.get("points"), comments=h.get("num_comments"))
        if it:
            out.append(it)
    return out


def _gh_headers(token):
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def c_github_new(cfg, now, get, token=None, **_):
    since = (now - dt.timedelta(days=cfg["window_days"] * 4)).date().isoformat()  # young repos that are already gaining stars
    out = []
    for topic in cfg["github_topics"]:
        q = f"topic:{topic} created:>{since} stars:>{cfg['github_min_stars']}"
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": 6})
        for r in json.loads(get(url, _gh_headers(token))).get("items", []):
            lic = (r.get("license") or {}).get("spdx_id")
            cat = {"llm": "opensource_models", "ai-agents": "agents", "rag": "ai", "mcp": "agents", "cybersecurity": "cyber",
                   "developer-tools": "devtools", "self-hosted": "opensource", "devops": "cloud"}.get(topic, "opensource")
            it = make_item(r["full_name"] + (": " + r["description"] if r.get("description") else ""), r["html_url"], "GitHub", "primary", cat,
                           parse_date(r.get("created_at")), r.get("description") or "", stars=r.get("stargazers_count"), license=lic,
                           language=r.get("language"), topics=r.get("topics", [])[:6], pushed=parse_date(r.get("pushed_at")))
            if it:
                out.append(it)
    return out


def c_github_releases(cfg, now, get, token=None, **_):
    out = []
    for cat, repos in cfg["release_repos"].items():
        for repo in repos:
            try:
                r = json.loads(get(f"https://api.github.com/repos/{repo}/releases/latest", _gh_headers(token)))
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    continue  # repo without formal releases
                raise
            pub = parse_date(r.get("published_at"))
            if not within(pub, now, cfg["release_window_days"]):
                continue
            it = make_item(f"{repo} {r.get('name') or r.get('tag_name')}", r["html_url"], f"GitHub releases ({repo})", "official", cat, pub,
                           r.get("body") or "", tag=r.get("tag_name"), prerelease=r.get("prerelease"))
            if it:
                out.append(it)
    return out


def c_huggingface(cfg, now, get, **_):
    url = "https://huggingface.co/api/models?" + urllib.parse.urlencode({"sort": "trendingScore", "limit": 20, "full": "false"})
    out = []
    for m in json.loads(get(url, {})):
        mid = m.get("id") or m.get("modelId")
        lic = next((t.split(":", 1)[1] for t in m.get("tags", []) if t.startswith("license:")), None)
        it = make_item(f"{mid} (model)", f"https://huggingface.co/{mid}", "Hugging Face", "primary", "opensource_models",
                       parse_date(m.get("createdAt")), f"Pipeline: {m.get('pipeline_tag')}. Library: {m.get('library_name')}.",
                       likes=m.get("likes"), downloads=m.get("downloads"), license=lic, pipeline=m.get("pipeline_tag"),
                       last_modified=parse_date(m.get("lastModified")))
        if it:
            out.append(it)
    return out


def c_arxiv(cfg, now, get, **_):
    out = []
    for cat, q in cfg["arxiv_queries"].items():
        url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
            {"search_query": q, "sortBy": "submittedDate", "sortOrder": "descending", "max_results": 15})
        for it in parse_feed(get(url, {}), "arXiv", "primary", cat):
            if within(it["published"], now, cfg["window_days"]):
                it["title"] = it["title"] + " (paper)"
                out.append(it)
    return out


def c_feeds(cfg, now, get, record=None, **_):
    out = []
    for f in cfg["feeds"]:
        try:
            items = [i for i in parse_feed(get(f["url"], {}), f["name"], f["trust"], f["category"]) if within(i["published"], now, cfg["window_days"])]
            out += items[:6]
            record and record(f["name"], "OK", len(items[:6]))
        except Exception as exc:  # noqa: BLE001 - one dead feed must not hide the others
            record and record(f["name"], f"ERROR:{type(exc).__name__}", 0)
    return out


def c_cisa_kev(cfg, now, get, **_):
    data = json.loads(get(cfg["cisa_kev_url"], {}))
    out = []
    for v in data.get("vulnerabilities", []):
        added = v.get("dateAdded")
        if within(added, now, cfg["cisa_kev_days"]):
            it = make_item(f"{v['cveID']}: {v.get('vendorProject')} {v.get('product')} - {v.get('vulnerabilityName')}",
                           f"https://nvd.nist.gov/vuln/detail/{v['cveID']}", "CISA KEV", "official", "cyber", added,
                           v.get("shortDescription") or "", required_action=(v.get("requiredAction") or "")[:200],
                           known_ransomware_use=v.get("knownRansomwareCampaignUse"))
            if it:
                out.append(it)
    return out[:10]


def c_devto(cfg, now, get, **_):
    out = []
    for tag in cfg["devto_tags"]:
        for a in json.loads(get(f"https://dev.to/api/articles?tag={tag}&top=7&per_page=8", {})):
            cat = {"ai": "ai", "webdev": "fullstack", "devops": "cloud", "security": "cyber"}.get(tag, "devtools")
            it = make_item(a.get("title", ""), a.get("url", ""), "DEV Community", "community", cat, parse_date(a.get("published_at")),
                           a.get("description") or "", reactions=a.get("public_reactions_count"))
            if it:
                out.append(it)
    return out


COLLECTORS = {"hacker_news": c_hn, "github_new_repos": c_github_new, "github_releases": c_github_releases, "huggingface": c_huggingface,
              "arxiv": c_arxiv, "rss_feeds": c_feeds, "cisa_kev": c_cisa_kev, "devto": c_devto}


def collect_all(cfg, now, get=None, token=None, collectors=None):
    """Returns (items deduplicated by id, source_report). source_report rows: {source, status, items}."""
    get = get or (lambda url, headers=None: fetch(url, headers, cfg["fetch_timeout_s"]))
    report, items, seen = [], [], set()
    for name, fn in (collectors or COLLECTORS).items():
        feed_rows = []
        try:
            got = fn(cfg, now, get, token=token, record=lambda n, s, c: feed_rows.append({"source": n, "status": s, "items": c}))
            report.append({"source": name, "status": "OK", "items": len(got)})
        except Exception as exc:  # noqa: BLE001
            got = []
            report.append({"source": name, "status": f"ERROR:{type(exc).__name__}", "items": 0})
        report += feed_rows
        for it in got:
            if it["id"] not in seen:
                seen.add(it["id"]); items.append(it)
    return items, report
