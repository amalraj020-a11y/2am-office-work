"""23:00 IST MultiMax website development (GitHub account: amalraj020-a11y).

Rebuilds docs/site/ (the MultiMax website on GitHub Pages) from verified inputs only: prototypes published by app_dev and research links verified by the
3 AM department. The page is validated (structure, accessibility basics, no scripts, no emails, no unverifiable claims, internal links exist) before it is
committed; after a commit, the next run verifies the live URL answers HTTP 200.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from ..devs import sitebuild
from ..outreach import discovery
from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult

HTTP_GET = discovery.http_get   # replaceable in tests


class Department(BaseDepartment):
    def run(self, ctx: DeptContext) -> DeptResult:
        cfg = json.loads((ctx.repo / "config" / "outreach.json").read_text())
        base = cfg["demo"]["base_url"].replace("/demos/", "/site/")
        apps, digests = sitebuild.load_apps(ctx.repo), sitebuild.load_digests(ctx.repo)
        page = sitebuild.render(apps, digests, base)
        tests = sitebuild.check_site(page, ctx.repo, apps)
        if not tests["passed"]:
            bad = [k for k, v in tests.items() if k != "passed" and not v]
            return DeptResult("FAILED", f"Generated site failed checks ({', '.join(bad)}); nothing committed.", {"failed_checks": bad})
        site = ctx.repo / "docs/site"
        existing = (site / "index.html").read_text() if (site / "index.html").exists() else None
        live = self.live_status(base)
        details = {"apps_listed": min(len(apps), 12), "digests_listed": len(digests), "live_http": live}
        if existing == page:
            return DeptResult("COMPLETED", f"Site already up to date ({details['apps_listed']} prototypes, {details['digests_listed']} research links); live check: {live}.", {**details, "changed": False})
        if ctx.dry_run:
            return DeptResult("COMPLETED", "[dry-run] site built and validated, not written.", {**details, "changed": True})
        site.mkdir(parents=True, exist_ok=True)
        (site / "index.html").write_text(page, encoding="utf-8")
        (site / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n", encoding="utf-8")
        (site / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{base}</loc></url></urlset>\n', encoding="utf-8")
        paths = ["docs/site/index.html", "docs/site/robots.txt", "docs/site/sitemap.xml"]
        return DeptResult("COMPLETED", f"Site rebuilt and validated ({details['apps_listed']} prototypes, {details['digests_listed']} research links); live URL last answered: {live}.",
                          {**details, "changed": True}, commits=[{"account": ctx.cfg.departments[ctx.dept.id].github_account, "paths": paths,
                                                                 "message": f"web_dev: rebuild MultiMax site ({to_ist(ctx.slot_time).date().isoformat()})"}])

    def live_status(self, base: str) -> str:
        try:
            HTTP_GET(base, 15, 5000)
            return "HTTP 200"
        except Exception as exc:  # noqa: BLE001
            return f"HTTP {getattr(exc, 'code', type(exc).__name__)}"
