"""Lists the jobs Claude may pick by itself from the local shortlists and the Toptal and Proxify finds.

the owner's private apply notes has Claude pick and send without the owner pressing Apply. This command takes out what must never go out: titles
outside his stack (`rank.stack_skip`), jobs he marked Reject or Later or archived on the board, and jobs the vault
applications log already shows as handled. A listed job is only a candidate: its posting still goes through the submit gate.

Run it in the main checkout (its inputs are gitignored). It never touches the network and writes nothing.

    uv run python -m job_hunt.autopick [--source weworkremotely.com] [--days 7] [--limit 20]
    uv run python -m job_hunt.autopick --candidates .scratch/justjoin-candidates.json

`--candidates` judges only the jobs in that file (a list of `{"title", "company", "url", "location"}` read from a
site that has no feed, see the owner's private site notes) against the same stack, board and log rules.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from job_hunt import card
from job_hunt.board import applied, model
from job_hunt.board.feed import Paths
from job_hunt.board.model import BoardDataError
from job_hunt.board.store import Store
from job_hunt.rank import is_excluded_title, stack_skip

LINK = re.compile(r"<(https?://[^>\s]+)>", re.I)
HELD = {"reject": "the owner rejected it on the board", "later": "the owner marked it Later on the board",
        "archived": "the owner archived it on the board"}


def role_key(company: str, role: str) -> tuple[str, str]:
    # The same cuts card.log_row makes, so a long title still matches its own row.
    fold = lambda text, limit: " ".join(text.replace("|", "/").split())[:limit].casefold()
    return fold(company, 60), fold(role, 120)


def handled(log_text: str) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """Status of every log row that is past "Picked", keyed by each link in the row and by company plus role."""
    urls: dict[str, str] = {}
    roles: dict[tuple[str, str], str] = {}
    for line in log_text.splitlines():
        cells = applied.split_row(line)
        if cells is None:
            continue
        row = dict(zip(applied.COLUMNS, cells))
        if row["status"].startswith("Picked"):
            continue
        # The status cell can hold a second link, the employer's own form.
        for url in LINK.findall(line):
            urls[card.normalize_url(url)] = row["status"]
        roles[role_key(row["company"], row["role"])] = row["status"]
    return urls, roles


def _portal_jobs(paths: Paths, today: date) -> tuple[list[dict], list[str]]:
    items, problems = model.parse_portal_items(paths.portal_items)
    jobs = []
    for item in items:
        try:
            found = date.fromisoformat(item["found_on"] or "").isoformat()
        except ValueError:
            found = today.isoformat()
        jobs.append({"title": item["name"], "company": item["company"], "location": item["location"] or "",
                     "compensation": item["pay"] or "", "sources": [{"name": item["host"], "url": item["url"]}],
                     "date": found, "portal": True})
    return jobs, problems


def _held(jobs: list[dict], store: Store, urls: dict, roles: dict) -> dict[str, str]:
    """Why each identity may not be picked: what the owner held back or the log handled, spread to every entry sharing a key.

    One role shows up under several boards' links and spellings, and only one of them may be on record."""
    held: dict[str, str] = {}
    free = []
    for job in jobs:
        keys = card.job_keys(job)
        links = [s["url"] for s in job.get("sources", []) if s.get("url")]
        logged = next((urls[u] for u in map(card.normalize_url, links) if u in urls), None)
        logged = logged or roles.get(role_key(job.get("company") or "", job.get("title") or ""))
        status = store.status(keys)
        if store.archived_on(keys) is not None:
            status = "archived"
        why = HELD.get(status) or (f"already in the log: {logged}" if logged else None)
        if why:
            held.update(dict.fromkeys(keys, why))
        else:
            free.append(keys)
    spreading = True
    while spreading:
        spreading = False
        for keys in free:
            why = next((held[k] for k in keys if k in held), None)
            if why and not keys <= held.keys():
                held.update(dict.fromkeys(keys - held.keys(), why))
                spreading = True
    return held


def _file_jobs(path: Path, today: date) -> list[dict]:
    items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise ValueError(f"{path} must hold a JSON list")
    jobs = []
    for item in items:
        # Company is required too: without it a role already logged under another link would look new.
        if not isinstance(item, dict) or not all(
                isinstance(item.get(k), str) and item[k].strip() for k in ("title", "company", "url")):
            raise ValueError(f"every entry of {path} needs a title, company and url")
        parts = urlsplit(item["url"])
        # Without a full address the link never matches the log's own, and a send cannot be undone.
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"every entry of {path} needs a title, company and url (a full web address)")
        host = parts.hostname
        jobs.append({"title": item["title"], "company": item["company"], "location": item.get("location") or "",
                     "sources": [{"name": host.removeprefix("www."), "url": item["url"]}], "date": today.isoformat()})
    return jobs


def pick(paths: Paths, today: date, days: int = card.WINDOW_DAYS, source: str = "",
         candidates_file: Path | None = None) -> dict:
    # Both files are required: without them a rejected or already sent job would look new, and a send cannot be undone.
    for needed in (paths.state, paths.vault_log):
        if not needed.is_file():
            raise FileNotFoundError(f"{needed} is missing; run this in the main checkout")
    store = Store.load(paths.state)
    urls, roles = handled(paths.vault_log.read_text(encoding="utf-8"))
    portal, problems = _portal_jobs(paths, today)
    jobs = card.load_candidates(today, days, paths.shortlists) + portal
    extra = _file_jobs(candidates_file, today) if candidates_file else []
    # Held spreads over everything, so a role the owner rejected on another board holds the file's copy too.
    held = _held(jobs + extra, store, urls, roles)

    usable, skipped, seen = [], [], set()
    for job in extra if candidates_file else jobs:
        links = [s["url"] for s in job.get("sources", []) if s.get("url")]
        if not links or (source and not any(source.casefold() in u.casefold() for u in links)):
            continue
        keys = card.job_keys(job)
        title, company = job.get("title") or "", job.get("company") or ""
        status = store.status(keys)
        reason = next((held[k] for k in sorted(keys) if k in held), None)
        # Shortlists are read by day; the portal file only grows, so its closed roles would pile up.
        stale = job.get("portal") and (today - date.fromisoformat(job["date"])).days >= days and status != "apply"
        if reason is None and is_excluded_title(title):
            reason = "rejected by rank rules"
        elif reason is None and stale:
            reason = f"portal find older than {days} days"
        elif reason is None:
            reason = stack_skip(title)
        if reason is None:
            usable.append({**job, "joe_picked": status == "apply"})
        elif not keys & seen:
            seen |= keys
            skipped.append({"title": title, "company": company, "url": links[0], "reason": reason})

    ordered = card.pick(usable, card.SeenStore(paths.seen), size=len(usable)) if usable else []
    ordered.sort(key=lambda j: not j["joe_picked"])  # stable: card order holds within each half
    candidates = [{"title": j.get("title", ""), "company": j.get("company", ""), "location": j.get("location", ""),
                   "pay": j.get("compensation", ""), "source": j["sources"][0].get("name", ""),
                   "url": j["sources"][0]["url"], "date": j["date"], "joe_picked": j["joe_picked"]} for j in ordered]
    return {"candidates": candidates, "skipped": skipped, "problems": problems}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", default="", help="keep only jobs with this text in a source link")
    parser.add_argument("--days", type=int, default=card.WINDOW_DAYS, help="how many days of shortlists to read")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--root", type=Path, default=card.ROOT)
    parser.add_argument("--vault-log", type=Path, default=card.DEFAULT_LOG)
    parser.add_argument("--candidates", type=Path, help="judge only the jobs in this JSON file")
    args = parser.parse_args(argv)
    try:
        result = pick(Paths.current(args.root, args.vault_log), args.date, args.days, args.source, args.candidates)
    except (OSError, card.CardError, BoardDataError, KeyError, TypeError, ValueError, AttributeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    result["candidates"] = result["candidates"][: max(args.limit, 0)]
    # ASCII: a piped stdout uses the Windows code page.
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
