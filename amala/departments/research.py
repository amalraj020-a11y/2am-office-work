"""3:00 AM IST MultiMax AI Intelligence & Innovation Research (GitHub account: Raj-max-pixal).

collect real sources -> drop already-seen items -> AI analysis (schema-validated, links stripped) -> re-fetch every link ->
rank product ideas -> write dated report + data + index -> queue a commit.

COMPLETED only if the quality gate in config/research.json is met (enough verified items, sources, categories and
evidence-based ideas). Otherwise PARTIALLY_COMPLETED with the exact gaps, or FAILED/BLOCKED when nothing usable exists.
Items enter the dedup index only after being analysed AND link-verified, so a failed run never hides tomorrow's finds.
"""
from __future__ import annotations

import json
import os
from collections import Counter

from ..research import pipeline as P
from ..research import sources as S
from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult

# replaceable in tests
GET = None
LINK_CHECKER = P.check_link
COLLECTORS = None


class Department(BaseDepartment):
    def run(self, ctx: DeptContext) -> DeptResult:
        cfg = json.loads((ctx.repo / "config" / "research.json").read_text())
        date = to_ist(ctx.slot_time).date().isoformat()
        label, n = date, 1
        while (ctx.repo / "research" / "data" / f"{label}.json").exists():  # never overwrite an earlier report of the same day
            n += 1; label = f"{date}-{n}"
        token = os.environ.get("GITHUB_TOKEN")
        items, source_report = S.collect_all(cfg, ctx.now, GET, token, COLLECTORS)
        ok_sources = [r for r in source_report if r["status"] == "OK" and r["items"]]
        ctx.log.info(f"collected {len(items)} items from {len(ok_sources)} working sources",
                     {"sources": source_report})
        if len(items) < 5:
            return DeptResult("FAILED", f"Source collection failed: {len(items)} items from {len(ok_sources)} sources. Nothing analysed or published.",
                              {"sources": source_report})

        index = P.load_index(ctx.repo)
        seen_urls = {S.normalize_url(e["url"]) for e in index["entries"].values()}
        candidates = P.select_candidates(items, set(index["entries"]), seen_urls, cfg)
        if not candidates:
            return DeptResult("SKIPPED", "Every collected item was already covered in earlier reports; no duplicate report was written.",
                              {"collected": len(items), "sources": source_report})

        analysis = P.analyze(ctx.chain, candidates, cfg, ctx.log)
        if not analysis:
            return DeptResult("FAILED", "The AI returned no valid analysis for any candidate; nothing published.",
                              {"candidates": len(candidates), "provider_attempts": ctx.chain.attempts[-6:]})
        analysed_items = [dict(c, analysis=analysis[c["id"]]) for c in candidates if c["id"] in analysis]
        links = P.verify_links(analysed_items, cfg, LINK_CHECKER)
        dead = [a["id"] for a in analysed_items if links.get(a["id"], {}).get("status") != "OK" and links.get(a["id"], {}).get("status") != "BLOCKED_BY_SITE"]
        verified = [a for a in analysed_items if a["id"] not in dead and a["id"] in links]
        ctx.log.info(f"links: {Counter(v['status'] for v in links.values())}; dropped {len(dead)} dead")

        ideas = P.generate_ideas(ctx.chain, verified, cfg, ctx.log) if verified else []
        gaps = P.quality_gate(cfg, verified, ok_sources, ideas)
        if not verified:
            return DeptResult("FAILED", "No analysed item had a reachable source link; nothing published.", {"dead_links": len(dead)})

        used = ctx.chain.used or {}
        provider = f"{used.get('provider')} / {used.get('model')}"
        md = P.render(date, verified, ideas, source_report, links, provider, gaps, len(items))
        data = {"date_ist": date, "job_key": ctx.job_key, "provider": used, "gaps": gaps, "sources": source_report,
                "items": [{k: a[k] for k in ("id", "title", "url", "source", "trust", "category", "published", "meta", "analysis")} | {"link": links.get(a["id"])} for a in verified],
                "ideas": ideas, "dropped_dead_links": dead}
        for a in verified:
            index["entries"][a["id"]] = {"url": a["url"], "title": a["title"][:120], "first_seen": date, "report": date}
        index["reports"] = [r for r in index["reports"] if r["date"] != label] + [
            {"date": label, "items": len(verified), "ideas": len(ideas), "top_idea": ideas[0]["title"] if ideas else "", "complete": not gaps}]
        if ctx.dry_run:
            return DeptResult("COMPLETED" if not gaps else "PARTIALLY_COMPLETED", f"[dry-run] research report built ({len(verified)} items, {len(ideas)} ideas); nothing written.",
                              {"gaps": gaps})
        paths = {f"research/reports/{label}.md": md, f"research/data/{label}.json": json.dumps(data, indent=1, ensure_ascii=False) + "\n",
                 "research/index.json": json.dumps(index, indent=1, ensure_ascii=False) + "\n", "research/INDEX.md": P.render_index(index)}
        for rel, content in paths.items():
            target = ctx.repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        status = "COMPLETED" if not gaps else "PARTIALLY_COMPLETED"
        summary = (f"Research report {label}: {len(verified)} verified items from {len({a['source'] for a in verified})} sources, "
                   f"{len(ideas)} ranked ideas, {len(dead)} dead links dropped." + ("" if not gaps else " Gaps: " + "; ".join(gaps)))
        return DeptResult(status, summary,
                          {"items": len(verified), "ideas": len(ideas), "top_idea": ideas[0]["title"] if ideas else None, "dead_links_dropped": len(dead),
                           "sources": source_report, "gaps": gaps, "report": f"research/reports/{label}.md"},
                          commits=[{"account": ctx.cfg.departments[ctx.dept.id].github_account, "paths": list(paths),
                                    "message": f"Research report {label}: {len(verified)} items, {len(ideas)} ideas ({'complete' if not gaps else 'partial'})"}])
