"""Morning card: picks the next jobs to show the owner, remembers what was shown, logs what he ticks.

Usage:
    uv run job-hunt-card pick [--size 5] [--days 7] [--date YYYY-MM-DD]
    uv run job-hunt-card done --card ID --ticked 1,3   # ID is the `card` field pick printed; "none" for no ticks

`pick` reads the last few shortlists (shortlists/*.json), drops every job already shown on an earlier card and prints
the top ones as JSON. Nothing is marked shown yet: a card the owner never answered comes back the next day.
`done` marks all picked jobs as shown (ticked or not, they never come back) and appends the ticked ones to the
vault applications log.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from job_hunt import home
from job_hunt.rank import title_tier

ROOT = Path(__file__).resolve().parents[2]
# Each path is the person's home folder when one is active (job_hunt.home), else the repo and vault path used before.
SHORTLISTS = home.shortlists_dir(ROOT)
STATE_DIR = home.data_dir(ROOT)  # gitignored machine state
SEEN_FILE = STATE_DIR / "seen-jobs.json"
PENDING_FILE = STATE_DIR / "card-pending.json"
DEFAULT_LOG = home.note_path("applications", home.home_dir() / "notes" / "applications.md")

CARD_SIZE = 5
WINDOW_DAYS = 7  # older postings are often closed already

# Tracking parameters that make one posting look like many URLs.
_TRACKING = {"ref", "source", "src", "gclid", "fbclid", "mc_cid", "mc_eid"}


class CardError(Exception):
    pass


def write_atomic(path: Path, text: str, newline: str = "\n") -> None:
    """Write via a temp file in the same folder so a crash never leaves the vault log or seen store truncated.

    `text` uses "\\n"; `newline` is what lands on disk (bytes, so Windows does not translate it a second time)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(text.replace("\n", newline).encode("utf-8"))
    os.replace(tmp, path)


def read_json(path: Path, what: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CardError(f"{what} {path} is unreadable ({exc}); fix or delete it") from exc


def normalize_url(url: str) -> str:
    """Same posting, same string: lower-case host, no www, no fragment, no tracking params, no trailing slash."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip().casefold()  # malformed (e.g. "https://[bad"): still a stable identity, never a crash
    host = parts.netloc.lower().removeprefix("www.")
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in _TRACKING]
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), host, path, urlencode(query), ""))


def _fold(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def job_keys(job: dict) -> set[str]:
    """Every identity a posting can be recognised by: each source URL, and company plus title.

    The company+title key catches the same role re-posted under a new URL or on another board."""
    keys = {"url:" + normalize_url(s["url"]) for s in job.get("sources", []) if s.get("url")}
    if job.get("company") and job.get("title"):
        keys.add(f"ct:{_fold(job['company'])}|{_fold(job['title'])}")
    return keys


@dataclass
class SeenStore:
    path: Path
    entries: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path | None = None) -> "SeenStore":
        path = path or SEEN_FILE  # looked up per call so tests can point SEEN_FILE elsewhere
        if not path.exists():
            return cls(path)
        data = read_json(path, "seen-jobs file")  # an empty start would re-show every old job, so a bad file stops the run
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise CardError(f"seen-jobs file {path} has no 'jobs' list; fix or delete it")
        return cls(path, data["jobs"])

    def keys(self) -> set[str]:
        return {k for e in self.entries for k in e["keys"]}

    def is_seen(self, job: dict) -> bool:
        return bool(job_keys(job) & self.keys())

    def add(self, job: dict, shown: date, ticked: bool) -> None:
        self.entries.append({
            "keys": sorted(job_keys(job)),
            "company": job.get("company", ""),
            "title": job.get("title", ""),
            "shown": shown.isoformat(),
            "ticked": ticked,
        })

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.path, json.dumps({"version": 1, "jobs": self.entries}, indent=2, ensure_ascii=False))


def load_candidates(today: date, days: int = WINDOW_DAYS, shortlists: Path | None = None) -> list[dict]:
    """Jobs from the shortlists of the last `days` days (today included), each tagged with its shortlist date."""
    shortlists = shortlists or SHORTLISTS  # looked up per call so tests can point SHORTLISTS elsewhere
    jobs: list[dict] = []
    for offset in range(days):
        day = today - timedelta(days=offset)
        f = shortlists / f"{day.isoformat()}.json"
        if not f.exists():
            continue
        listed = read_json(f, "shortlist")
        if not isinstance(listed, list):
            raise CardError(f"shortlist {f} is not a list; fix or delete it")
        for job in listed:
            jobs.append({**job, "date": job.get("date") or day.isoformat()})
    return jobs


def pick(candidates: list[dict], seen: SeenStore, size: int = CARD_SIZE) -> list[dict]:
    """Top `size` unseen jobs by title tier, then score; ties go to the newer shortlist, then the better rank.

    The tier is worked out again from the title because a shortlist up to a week old was scored under the
    ranking rules of its own day."""
    if size < 1:
        raise CardError("--size must be at least 1")
    ordered = sorted(candidates, key=lambda j: (title_tier(j.get("title", "")), -j.get("score", 0), _neg_date(j), j.get("rank", 0)))
    seen_keys = seen.keys()
    taken: set[str] = set()
    chosen: list[dict] = []
    for job in ordered:
        keys = job_keys(job)
        if keys & seen_keys or keys & taken:
            continue
        chosen.append(job)
        taken |= keys
        if len(chosen) == size:
            break
    return chosen


def _neg_date(job: dict) -> int:
    return -date.fromisoformat(job["date"]).toordinal()


# --- applications log ------------------------------------------------------------------------------------------

LOG_HEADER = """---
tags: [job-hunt]
---

# Job Hunt - Applications

Jobs the owner ticked on the morning card. Written by `job-hunt-card done` in the job-hunt repo; the later steps (CV variant,
form filling, Submit) update the Status column by hand or by their own tools.

| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
"""


def _cell(text: str, limit: int | None = None) -> str:
    text = re.sub(r"\s+", " ", text.replace("|", "/")).strip()
    if limit and len(text) > limit:
        text = text[: limit - 3].rstrip(", ") + "..."  # Himalayas lists every country; the posting link has the full list
    return text or "-"


def _first_url(job: dict) -> str:
    sources = job.get("sources") or []
    if not sources:
        return ""
    # Anything that would end the <...> link or split the table row is percent-encoded.
    return re.sub(r"[\s|<>]", lambda m: quote(m.group(), safe=""),sources[0]["url"].strip())


def log_row(job: dict, picked: date) -> str:
    sources = job.get("sources") or []
    source = _cell(sources[0]["name"]) if sources else "-"
    url = _first_url(job)
    posting = f"<{url}>" if url else "-"
    return (f"| {picked.isoformat()} | {_cell(job.get('company', ''))[:60]} | {_cell(job.get('title', ''))[:120]} "
            f"| {_cell(job.get('location', ''), 60)} | {_cell(job.get('compensation', ''))} | {source} | {posting} | - | Picked |")


def append_to_log(jobs: list[dict], picked: date, log: Path = DEFAULT_LOG) -> int:
    """Appends one row per job not yet in the log (matched by posting URL). Returns how many rows were added."""
    if not jobs:
        return 0
    # Keep the note's own line endings: Obsidian and the vault's git see a whole-file change otherwise.
    newline = "\r\n" if log.exists() and b"\r\n" in log.read_bytes() else "\n"
    text = log.read_text(encoding="utf-8") if log.exists() else LOG_HEADER
    # Whole-URL match, not substring: one URL being a prefix of another must not hide a job.
    logged = {normalize_url(m) for m in re.findall(r"(?i)<(https?://[^>\s]+)>", text)}
    rows = []
    for job in jobs:
        url = _first_url(job)
        if url and normalize_url(url) in logged:
            continue
        rows.append(log_row(job, picked))
    if not rows:
        return 0
    text = text.rstrip() + "\n"  # a trailing blank line would cut the new rows off from the table
    write_atomic(log, text + "\n".join(rows) + "\n", newline)
    return len(rows)


# --- commands --------------------------------------------------------------------------------------------------

def parse_ticked(raw: str, count: int) -> list[int]:
    # An empty value is an error, not "none": a scripting slip with an empty variable must not mark the whole card shown.
    if raw.strip().lower() in {"none", "-"}:
        return []
    try:
        numbers = sorted({int(p) for p in raw.replace(" ", "").split(",") if p})
    except ValueError as exc:
        raise CardError(f"--ticked wants numbers like 1,3 or 'none', got {raw!r}") from exc
    if not numbers:
        raise CardError(f"--ticked wants numbers like 1,3 or 'none', got {raw!r}")
    bad = [n for n in numbers if not 1 <= n <= count]
    if bad:
        raise CardError(f"--ticked {bad} is outside the card's 1..{count}")
    return numbers


def card_id_for(today: date, jobs: list[dict]) -> str:
    """Names one card. `done` must quote it: a chat still waiting on yesterday's card must not be applied to today's."""
    # Ordered: `--ticked` counts positions, so the same jobs in another order are a different card.
    parts = [f"{n}:{','.join(sorted(job_keys(j)))}" for n, j in enumerate(jobs, 1)]
    digest = hashlib.sha1("\n".join(parts).encode("utf-8")).hexdigest()[:6]
    return f"{today.isoformat()}-{digest}"


def cmd_pick(today: date, size: int, days: int) -> int:
    seen = SeenStore.load()
    chosen = pick(load_candidates(today, days), seen, size)
    card_id = card_id_for(today, chosen)
    for n, job in enumerate(chosen, 1):
        job["n"] = n
        job["card"] = card_id
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    write_atomic(PENDING_FILE, json.dumps({"date": today.isoformat(), "card": card_id, "jobs": chosen}, indent=2, ensure_ascii=False))
    print(json.dumps(chosen, indent=2, ensure_ascii=False))
    if not chosen:
        print(f"no unseen jobs in the last {days} days of shortlists", file=sys.stderr)
    return 0


def cmd_done(ticked_raw: str, card: str, log: Path) -> int:
    if not PENDING_FILE.exists():
        raise CardError("no pending card: run `job-hunt-card pick` first")
    pending = read_json(PENDING_FILE, "pending card")
    if not isinstance(pending, dict) or pending.get("card") != card:
        current = pending.get("card") if isinstance(pending, dict) else None
        raise CardError(f"card {card!r} is not the pending card ({current!r}): a newer `pick` replaced it, nothing was changed")
    try:
        shown = date.fromisoformat(pending["date"])
        jobs = pending["jobs"]
    except (KeyError, TypeError, ValueError) as exc:
        raise CardError(f"pending card {PENDING_FILE} is malformed ({exc}); run `job-hunt-card pick` again") from exc
    ticked = parse_ticked(ticked_raw, len(jobs))
    seen = SeenStore.load()
    for job in jobs:
        seen.add(job, shown, job["n"] in ticked)
    # Log first: if it fails nothing is marked shown, so the same card comes back instead of losing a tick.
    added = append_to_log([j for j in jobs if j["n"] in ticked], shown, log)
    seen.save()
    PENDING_FILE.unlink()
    print(f"{len(jobs)} marked shown, {len(ticked)} ticked, {added} added to {log}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick", help="print the next jobs for the card")
    p.add_argument("--size", type=int, default=CARD_SIZE)
    p.add_argument("--days", type=int, default=WINDOW_DAYS)
    p.add_argument("--date", type=date.fromisoformat, default=date.today())
    d = sub.add_parser("done", help="record the answer: mark the card shown, log the ticked jobs")
    d.add_argument("--card", required=True, help="the `card` id printed by pick")
    d.add_argument("--ticked", required=True, help="card numbers, comma separated, or 'none'")
    d.add_argument("--log", type=Path, default=DEFAULT_LOG)
    # Piped stdout on Windows is cp1250 here: a location like "Åland Islands" would crash the print after the pending
    # card was written. The chat reads this output, so it is always UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "pick":
            return cmd_pick(args.date, args.size, args.days)
        return cmd_done(args.ticked, args.card, args.log)
    except (CardError, OSError) as exc:  # OSError: vault folder missing or locked; nothing is marked shown then
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
