"""Builds the board: loads every source, drops decided and ineligible items, orders each tab, flags what is new.

Ranking of job-board items is card.py's own (tier, score, newer shortlist, rank) and its seen-store dedupe, so the
board and the old morning card never disagree about order or about what counts as the same posting.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from job_hunt import card, home as homes
from job_hunt.board import model, platforms
from job_hunt.board.store import Store

AREAS = [
    ("comp", "Competitions", [("hack", "Hackathons"), ("jam", "Game jams"), ("grant", "Grants")]),
    ("jobs", "Jobs", [("boards", "Job boards"), ("toptal", "Toptal"), ("proxify", "Proxify")]),
]
SOON_DAYS = 3
PRIZE_GROUP = {"prize": 0, "unknown": 1, "none": 2}


@dataclass
class Paths:
    root: Path
    vault_log: Path = card.DEFAULT_LOG
    home: Path | None = None  # the person's home folder (job_hunt.home) when one is in use; None keeps the repo paths

    @classmethod
    def current(cls, root: Path, vault_log: Path | None = None) -> "Paths":
        """The paths a command line tool uses: the active home folder if there is one."""
        return cls(root, vault_log or card.DEFAULT_LOG, homes.active_home())

    @property
    def engine_data(self) -> Path:
        """The scanner's own output (scan history, cached board responses): rebuilt by every scan, never in a home."""
        return self.root / "career-data" / "data"

    @property
    def data(self) -> Path:
        return self.home / "data" if self.home else self.engine_data

    @property
    def shortlists(self) -> Path:
        return self.home / "shortlists" if self.home else self.root / "shortlists"

    @property
    def competitions(self) -> Path:
        return self.data / "competitions.json"

    @property
    def portal_items(self) -> Path:
        return self.data / "portal-items.json"

    @property
    def state(self) -> Path:
        return self.data / "board-state.json"

    @property
    def followup(self) -> Path:
        """Employer mails with their scan results, written by job_hunt.followup."""
        return self.data / "followup.json"

    @property
    def needs(self) -> Path:
        """The "Needs you" list (board/needs.py)."""
        return self.data / "needs-you.json"

    @property
    def seen(self) -> Path:
        return self.data / "seen-jobs.json"

    @property
    def platforms_note(self) -> Path:
        """Beside the applications log (a home's notes folder, or the vault): it holds the person's profile links."""
        if self.home:
            return self.home / "notes" / homes.NOTES["platforms"][0]
        return self.vault_log.parent / platforms.NOTE_NAME


def item_id(keys: set[str]) -> str:
    return "i" + hashlib.sha1(sorted(keys)[0].encode("utf-8")).hexdigest()[:12]


def _ts(value: str) -> float:
    return datetime.fromisoformat(value).timestamp()


def competition_sort_key(item: dict) -> tuple:
    """Items with a prize first, then prize unknown, then no prize; each group by date, undated last.

    Unknown sits above "no prize": the page may well have one, and the owner would rather check it than miss it."""
    value = item["end"] if item["kind"] == "grant" else (item["start"] or item["end"])
    return PRIZE_GROUP[item["prize_state"]], _ts(value) if value else math.inf, item["name"].casefold()


def _boards_items(paths: Paths, today: date, problems: list[str]) -> list[dict]:
    try:
        candidates = card.load_candidates(today, shortlists=paths.shortlists)
        # A hand-edited or half-written entry is skipped with a problem; pick() would crash on a null title or score.
        usable = []
        for job in candidates:
            sources = job.get("sources") if isinstance(job, dict) else None
            ok = (isinstance(job.get("title"), str) and isinstance(job.get("company"), str)
                  and isinstance(job.get("score", 0), (int, float)) and isinstance(sources, list) and sources
                  and isinstance(sources[0], dict) and isinstance(sources[0].get("url"), str) and model.valid_link(sources[0]["url"])
                  ) if isinstance(job, dict) else False
            # The page and the Applications row read these as text, so a list or number there is a data problem too.
            ok = ok and all(isinstance(job.get(k) or "", str) for k in ("location", "compensation", "posted")) \
                and isinstance(job.get("reasons") or [], list) and all(isinstance(r, str) for r in job.get("reasons") or [])
            # card.job_keys reads every source, not only the first.
            ok = ok and all(isinstance(s, dict) and isinstance(s.get("url"), str) for s in job["sources"])
            if ok:
                for k in ("location", "compensation", "posted"):
                    if job.get(k) is None:
                        job[k] = ""  # card.log_row calls string methods on these
                for s in job["sources"]:
                    if not isinstance(s.get("name"), str):
                        s["name"] = ""  # card.log_row indexes the name; the board shows "Job board" for it
                usable.append(job)
            else:
                problems.append("job boards: skipped a shortlist entry without a text title, company and a source link "
                                f"({job.get('title') if isinstance(job, dict) else 'not an object'})")
        chosen = card.pick(usable, card.SeenStore.load(paths.seen), size=len(usable)) if usable else []
    except (card.CardError, OSError) as exc:
        problems.append(f"job boards: {exc}")
        return []
    except (KeyError, ValueError, TypeError) as exc:  # card.load_candidates cannot read a shortlist entry that is not an object
        problems.append(f"job boards: shortlist is malformed ({exc})")
        return []
    items = []
    for job in chosen:
        sources = job["sources"]
        item = model.job_item(
            tab="boards", title=job["title"], company=job["company"], url=sources[0]["url"], board=sources[0].get("name") or "Job board",
            location=job.get("location") or None, pay=job.get("compensation") or None, posted=job.get("posted") or None,
            snippet=None, found_on=job.get("date"),
        )
        item["_keys"] = card.job_keys(job)
        item["_job"] = job
        item["reasons"] = job.get("reasons") or []
        items.append(item)
    return items


def _ended(item: dict, now: datetime) -> bool:
    return item["area"] == "comp" and bool(item.get("end")) and _ts(item["end"]) < now.timestamp()


def build_board(paths: Paths, store: Store, now: datetime, record: bool = True) -> dict:
    """The whole board as a dict. `record` stores the day each item was first shown (what "new today" means)."""
    today = now.date()
    problems: list[str] = []
    competitions, p1 = model.parse_competitions(paths.competitions)
    portal, p2 = model.parse_portal_items(paths.portal_items)
    problems += p1 + p2
    live = competitions + portal + _boards_items(paths, today, problems)

    items: list[dict] = []
    decided: list[dict] = []  # competitions the owner already answered: listed for him, no longer actionable
    for item in live:
        if item["job"] and store.archived_on(item["_keys"]) is not None:
            continue
        status = store.status(item["_keys"])
        if status in ("apply", "reject"):
            if item["area"] == "comp" and item.get("eligible") is not False and not _ended(item, now):
                decided.append({**item, "id": item_id(item["_keys"]), "decision": status, "new_today": False})
            continue
        item["decision"] = status
        items.append(item)
    taken = set().union(*(i["_keys"] for i in items)) if items else set()
    for entry in store.decisions:
        if entry["status"] != "later" or set(entry["keys"]) & taken:
            continue
        if store.find(set(entry["keys"])) is not entry:
            continue  # superseded by a newer decision on one of the same keys
        snap = dict(entry["item"])
        snap["_keys"] = set(snap["_keys"])
        if snap.get("job") and store.archived_on(snap["_keys"]) is not None:
            continue
        snap["decision"] = "later"
        items.append(snap)
        taken |= snap["_keys"]

    for item in items:
        item["id"] = item_id(item["_keys"])
    visible = [i for i in items if not _ended(i, now)]
    if record:
        store.note_seen([i["id"] for i in visible], today)
    for item in visible:
        item["new_today"] = store.first_seen.get(item["id"]) == today.isoformat()

    areas = []
    for area_key, label, tabs in AREAS:
        out_tabs = []
        for tab_key, tab_label in tabs:
            tab_items = [i for i in visible if i["tab"] == tab_key]
            notes = []
            hidden = [i for i in tab_items if i.get("eligible") is False]
            if hidden:
                notes.append(f"{len(hidden)} hidden: " + "; ".join(f"{i['name']}, {i.get('eligibility') or 'not eligible'}" for i in hidden))
            ended = [i for i in items if i["tab"] == tab_key and _ended(i, now)]
            if ended:
                notes.append(f"{len(ended)} ended: " + ", ".join(i["name"] for i in ended))
            tab_items = [i for i in tab_items if i.get("eligible") is not False]
            if area_key == "comp":
                tab_items.sort(key=competition_sort_key)
            elif tab_key != "boards":
                tab_items.sort(key=lambda i: i.get("found_on") or "", reverse=True)  # newest portal find first
            out_tabs.append({"key": tab_key, "label": tab_label, "items": tab_items, "notes": notes})
        areas.append({"key": area_key, "label": label, "tabs": out_tabs})
    decided.sort(key=competition_sort_key)
    return {"today": today.isoformat(), "now": now.isoformat(), "problems": problems, "areas": areas, "decided": decided}


def all_items(board: dict) -> list[dict]:
    return [i for a in board["areas"] for t in a["tabs"] for i in t["items"]]


def find_item(board: dict, wanted: str) -> dict | None:
    return next((i for i in all_items(board) if i["id"] == wanted), None)


def public_board(board: dict) -> dict:
    """The board without internal fields (`_keys`, `_job`), as the page receives it."""
    def clean(item: dict) -> dict:
        return {k: v for k, v in item.items() if not k.startswith("_")}
    return {**board, "decided": [clean(i) for i in board["decided"]],
            "areas": [{**a, "tabs": [{**t, "items": [clean(i) for i in t["items"]]} for t in a["tabs"]]} for a in board["areas"]]}


def summary_lines(board: dict, now: datetime) -> list[str]:
    lines = []
    for area in board["areas"]:
        parts = ", ".join(f"{t['label']} {len(t['items'])}" for t in area["tabs"])
        lines.append(f"{area['label']}: {sum(len(t['items']) for t in area['tabs'])} on the board ({parts})")
    items = all_items(board)
    fresh = sum(1 for i in items if i["new_today"])
    soon = [i for i in items if i["area"] == "comp" and i.get("end")
            and now.timestamp() <= _ts(i["end"]) <= (now + timedelta(days=SOON_DAYS)).timestamp()]
    ending = f"{len(soon)} end within {SOON_DAYS} days" + (": " + ", ".join(i["name"] for i in soon[:3]) if soon else "")
    lines.append(f"{fresh} new today, {ending}")
    return lines
