"""Daily job feed: runs the career-ops scanner, then writes the ranked shortlist to shortlists/YYYY-MM-DD.md and .json.

Usage: uv run job-hunt [--no-scan] [--date YYYY-MM-DD] [--limit N]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from job_hunt import home
from job_hunt.rank import Ranked, rank
from job_hunt.sources import read_compensation, read_history

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "vendor" / "career-ops"
DATA_ROOT = ROOT / "career-data"
OUT = home.shortlists_dir(ROOT)


def run_scan() -> None:
    env = dict(os.environ, CAREER_OPS_ROOT=str(DATA_ROOT), CAREER_OPS_NO_ASKS="1")
    # The scanner's own exit code is non-zero when one board fails; one dead board must not cost the whole day.
    try:
        result = subprocess.run(["node", "scan.mjs", "--quiet"], cwd=ENGINE, env=env, timeout=900)
    except subprocess.TimeoutExpired:
        print("scan timed out after 15 minutes; ranking whatever it saved", file=sys.stderr)
        return
    if result.returncode != 0:
        print(f"scan exited {result.returncode}; ranking whatever it saved", file=sys.stderr)


def _cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ").strip()


def to_markdown(day: date, ranked: list[Ranked], scanned: int) -> str:
    lines = [
        f"# Job shortlist {day.isoformat()}",
        "",
        f"{len(ranked)} ranked from {scanned} new postings. Source links go to the original posting, as each board's terms require.",
        "",
        "| # | Score | Role | Company | Location | Pay | Source |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, r in enumerate(ranked, 1):
        p = r.posting
        sources = ", ".join(f"[{_cell(name)}]({url.replace(' ', '%20').replace('(', '%28').replace(')', '%29').replace('|', '%7C')})" for name, url in p.sources)
        title = _cell(p.title)[:120]
        lines.append(f"| {i} | {r.score} | {title} | {_cell(p.company)[:60]} | {_cell(p.location) or '-'} | {_cell(p.compensation) or '-'} | {sources} |")
    return "\n".join(lines) + "\n"


def to_json(day: date, ranked: list[Ranked]) -> list[dict]:
    return [
        {
            "rank": i,
            "score": r.score,
            "tier": r.tier,
            "title": r.posting.title,
            "company": r.posting.company,
            "location": r.posting.location,
            "location_admits_croatia": r.location_clear,
            "compensation": r.posting.compensation,
            "posted": r.posting.posted.isoformat() if r.posting.posted else None,
            "sources": [{"name": name, "url": url} for name, url in r.posting.sources],
            "reasons": r.reasons,
            "stack_skip": r.stack_skip,
            "date": day.isoformat(),
        }
        for i, r in enumerate(ranked, 1)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-scan", action="store_true", help="rank what the scanner already saved")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today(), help="day whose new postings to rank")
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args(argv)

    if not args.no_scan:
        run_scan()
    postings = read_history(DATA_ROOT / "data" / "scan-history.tsv", args.date)
    comp = read_compensation(DATA_ROOT / "data" / "pipeline.md")
    for p in postings:
        p.compensation = comp.get(p.url, "")
    ranked = rank(postings, today=args.date, limit=args.limit)

    OUT.mkdir(parents=True, exist_ok=True)
    md_path = OUT / f"{args.date.isoformat()}.md"
    md_path.write_text(to_markdown(args.date, ranked, len(postings)), encoding="utf-8")
    (OUT / f"{args.date.isoformat()}.json").write_text(json.dumps(to_json(args.date, ranked), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(ranked)} ranked from {len(postings)} new postings -> {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
