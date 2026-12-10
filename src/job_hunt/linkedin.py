"""Ranks LinkedIn candidates Claude read in the owner's own browser, with the same rules as the daily feed (`rank.py`).

the owner's private LinkedIn notes describes the run. Claude writes the candidates it read from the Jobs search results into a JSON file
under `.scratch/` (a list of `{"title", "company", "location", "url"}`), and this command orders them and drops the
ones the rules reject. It never touches the network.

    uv run python -m job_hunt.linkedin .scratch/linkedin-candidates.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from job_hunt.rank import Posting, eu_member_remote, rank, score


def rank_candidates(items: list[dict], today: date | None = None) -> tuple[list[dict], list[dict]]:
    """Returns (kept best first, dropped with a reason). Each item needs `title`; `company`, `location`, `url` help."""
    today = today or date.today()
    postings = []
    labels = {}
    for i, item in enumerate(items):
        url = str(item.get("url") or f"candidate-{i}")
        label = item.get("location") or ""
        labels[url] = label
        # "Spain (Remote)" is ranked as plain remote with an unclear location; the owner's private LinkedIn notes has the posting decide.
        postings.append(
            Posting(
                url=url,
                company=item.get("company") or "",
                title=item.get("title") or "",
                location="Remote" if eu_member_remote(label) else label,
                portal="linkedin",
            )
        )
    ranked = rank(postings, today)
    kept_urls = {r.posting.url for r in ranked}
    kept = [
        {
            "title": r.posting.title,
            "company": r.posting.company,
            "location": labels[r.posting.url],
            "url": r.posting.url,
            "score": r.score,
            "tier": r.tier,
            "location_clear": r.location_clear,
            "stack_skip": r.stack_skip,
            "reasons": r.reasons + (["one EU country on the card, the posting decides"]
                                    if eu_member_remote(labels[r.posting.url]) else []),
        }
        for r in ranked
    ]
    dropped = []
    for posting in postings:
        if posting.url in kept_urls:
            continue
        # A posting rank() merged into a duplicate is not a rule drop; say so instead of blaming the rules.
        reason = "rejected by rank rules" if score(posting, today) is None else "duplicate of a higher-ranked candidate"
        dropped.append({"title": posting.title, "company": posting.company, "url": posting.url, "reason": reason})
    return kept, dropped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rank LinkedIn candidates with the repo's rank rules.")
    parser.add_argument("file", help="JSON list of {title, company, location, url}")
    args = parser.parse_args(argv)
    try:
        items = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {args.file}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        print("the file must hold a JSON list of objects", file=sys.stderr)
        return 2
    kept, dropped = rank_candidates(items)
    print(json.dumps({"kept": kept, "dropped": dropped}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
