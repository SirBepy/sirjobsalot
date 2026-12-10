"""The "Needs you" list: things only the owner can do, which a run adds and removes and the owner ticks off on the board.

One JSON file under career-data/data/ (gitignored: it holds personal links), items in the order to do them. The list
order is the file order. An entry with a mistake is reported and left in the file untouched; a file that cannot be read
at all is never written over. A link goes on the list only after it was verified safe (the owner, 2026-12-06), so adding one
says how.

Usage:
    python -m job_hunt.board.needs add ID --title "..." [--detail "..."] [--caution "..."]
        [--url URL --checked "how it was verified safe" [--link-label "..."]] [--minutes N]
    python -m job_hunt.board.needs remove ID
    python -m job_hunt.board.needs list
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from job_hunt import card
from job_hunt.board.feed import Paths
from job_hunt.board.model import BoardDataError, valid_link

NEED_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")
TEXT_FIELDS = ("detail", "url", "link_label", "caution", "checked", "added_on", "done_on")


def _read(path: Path) -> list:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BoardDataError(f"needs-you file {path} is unreadable ({exc}); fix or delete it") from exc
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise BoardDataError(f"needs-you file {path} has no 'items' list; fix or delete it")
    return data["items"]


LOCK_WAIT = 10.0  # seconds


@contextmanager
def _locked(path: Path):
    """Held around every read-modify-write: a run's command and the board's tick are two processes on one file. The
    system drops the lock when its holder dies, so none is ever left behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "ab") as handle:
        if os.name != "nt":
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield
            return
        import msvcrt
        end = time.monotonic() + LOCK_WAIT
        while True:
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.02)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _write(path: Path, items: list) -> None:
    text = json.dumps({"version": 1, "items": items}, indent=2, ensure_ascii=False)
    for attempt in range(20):
        try:
            return card.write_atomic(path, text)
        except PermissionError:  # Windows refuses to replace a file while someone is reading it
            if attempt == 19:
                raise
            time.sleep(0.05)


def _problem(entry) -> str | None:
    if not isinstance(entry, dict):
        return "must be an object"
    if not isinstance(entry.get("id"), str) or not NEED_ID.fullmatch(entry["id"]):
        return "'id' must be lower-case letters, digits and dashes, 60 at most"
    if not isinstance(entry.get("title"), str) or not entry["title"].strip():
        return "'title' is missing"
    for key in TEXT_FIELDS:
        if entry.get(key) is not None and not isinstance(entry[key], str):
            return f"'{key}' must be text"
    if entry.get("url") and not valid_link(entry["url"]):
        return f"'url' must be an http:// or https:// link with a host, got {entry['url']!r}"
    minutes = entry.get("minutes")
    if minutes is not None and (isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 1):
        return f"'minutes' must be a whole number of minutes, 1 or more, got {minutes!r}"
    return None


def load(path: Path) -> tuple[list[dict], list[str]]:
    """The usable items in file order, open and done, and what was skipped."""
    try:
        raw = _read(path)
    except BoardDataError as exc:
        return [], [str(exc)]
    items, problems, seen = [], [], set()
    for number, entry in enumerate(raw, 1):
        wrong = _problem(entry)
        if wrong is None and entry["id"] in seen:
            wrong = f"id {entry['id']!r} is used twice"
        if wrong:
            problems.append(f"{path.name} item {number}: {wrong}")
            continue
        seen.add(entry["id"])
        item = {"id": entry["id"], "title": entry["title"].strip(), **{k: entry.get(k) or None for k in TEXT_FIELDS},
                "minutes": entry.get("minutes")}
        if item["url"] and not (item["checked"] or "").strip():  # the item stays, its link is not offered
            problems.append(f"{path.name} item {number}: its link has no 'checked' note, so it is not shown")
            item.update(url=None, link_label=None)
        items.append(item)
    return items, problems


def _same(entry, need_id: str) -> bool:
    return isinstance(entry, dict) and entry.get("id") == need_id


def add(path: Path, need_id: str, today: date, **fields: str | int | None) -> str:
    """Adds an item at the end, or rewrites the fields given on the one with this id. A tick is never undone here, so a
    run that adds the same thing again does not bring back what the owner already did."""
    if fields.get("url") and not (fields.get("checked") or "").strip():
        raise BoardDataError("a link needs --checked: how it was verified safe, from sources outside whatever gave it")
    with _locked(path):
        items = _read(path)
        found = next((e for e in items if _same(e, need_id)), None)
        entry = dict(found) if found else {"id": need_id, "added_on": today.isoformat(), "done_on": None}
        entry.update({k: (v or None) for k, v in fields.items() if v is not None and k != "minutes"})
        if fields.get("minutes") is not None:  # kept as given so a 0 is refused, not read as "clear it"
            entry["minutes"] = fields["minutes"]
        if found and fields.get("url") and fields["url"] != found.get("url") and fields.get("link_label") is None:
            entry["link_label"] = None  # the old words may name the old address
        if fields.get("url") == "":  # what was said about the link leaves with it
            entry.update(checked=None, link_label=None)
        elif fields.get("checked") is not None and entry.get("url") and not str(entry.get("checked") or "").strip():
            raise BoardDataError("the link on this item stays, so its --checked cannot be emptied; --url '' takes both off")
        wrong = _problem(entry)
        if wrong:
            raise BoardDataError(wrong)
        if found:
            items[items.index(found)] = entry
        else:
            items.append(entry)
        _write(path, items)
        return "updated" if found else "added"


def remove(path: Path, need_id: str) -> bool:
    with _locked(path):
        items = _read(path)
        kept = [e for e in items if not _same(e, need_id)]
        if len(kept) == len(items):
            return False
        _write(path, kept)
        return True


def set_done(path: Path, need_id: str, done: bool, today: date) -> bool:
    with _locked(path):
        items = _read(path)
        hits = [e for e in items if _same(e, need_id)]
        if not hits:
            return False
        for entry in hits:
            entry["done_on"] = today.isoformat() if done else None
        _write(path, items)
        return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=card.ROOT, help="repo folder holding career-data/")
    sub = ap.add_subparsers(dest="command", required=True)
    new = sub.add_parser("add", help="add an item, or change the one with this id (a tick stays)")
    new.add_argument("id")
    new.add_argument("--title")
    new.add_argument("--detail", help="what exactly the owner has to do; '' clears it")
    new.add_argument("--url", help="where to do it; '' clears it")
    new.add_argument("--link-label", help="words on the link (default: Open)")
    new.add_argument("--caution", help="what to watch out for when doing it; '' clears it")
    new.add_argument("--checked", help="how the link was verified safe; required with --url")
    new.add_argument("--minutes", type=int, help="a realistic estimate of how long the owner needs, in minutes; kept when left out")
    sub.add_parser("remove", help="take an item off the list").add_argument("id")
    sub.add_parser("list", help="print every item, open ones first")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    path = Paths.current(args.root).needs
    try:
        if args.command == "add":
            done = add(path, args.id, date.today(), title=args.title, detail=args.detail, url=args.url,
                       link_label=args.link_label, caution=args.caution, checked=args.checked,
                       minutes=args.minutes)
            print(f"{done}: {args.id}")
        elif args.command == "remove":
            if not remove(path, args.id):
                print(f"error: no item {args.id!r}", file=sys.stderr)
                return 1
            print(f"removed: {args.id}")
        else:
            items, problems = load(path)
            for item in sorted(items, key=lambda i: bool(i["done_on"])):
                state = f"done {item['done_on']}" if item["done_on"] else "open"
                print(f"{item['id']}  [{state}]  {item['title']}")
            for problem in problems:
                print(f"problem: {problem}", file=sys.stderr)
    except (BoardDataError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
