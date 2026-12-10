"""Records the owner's Apply, Later or Reject. Nothing here contacts a site: Apply only writes the vault row and the decision."""

from __future__ import annotations

from datetime import date

from job_hunt import card
from job_hunt.board.feed import Paths
from job_hunt.board.model import BoardDataError
from job_hunt.board.store import STATUSES, Store


def applications_row_source(item: dict) -> dict:
    """The item in the shape card.log_row reads, so a board row and a card row look the same in the vault note."""
    if item.get("_job"):
        return item["_job"]
    if item["job"]:
        return {"company": item["company"], "title": item["name"], "location": item.get("location") or "",
                "compensation": item.get("pay") or "", "sources": [{"name": item["host"], "url": item["url"]}]}
    place = "In person, " + item["city"] if item["in_person"] and item.get("city") else "In person" if item["in_person"] else "Online"
    prize = item["prize"] or ("No prize" if item["prize_state"] == "none" else "Prize unknown")
    return {"company": item.get("host") or item["source"], "title": item["name"], "location": place,
            "compensation": prize, "sources": [{"name": item["source"], "url": item["url"]}]}


def decide(paths: Paths, store: Store, item: dict, status: str, today: date) -> str:
    """Stores the decision; for Apply also appends the vault row first, so a locked vault loses nothing.

    Returns a one-line result for the page."""
    if status not in STATUSES:
        raise BoardDataError(f"status must be one of {', '.join(STATUSES)}, got {status!r}")
    note = ""
    if status == "apply":
        added = card.append_to_log([applications_row_source(item)], today, paths.vault_log)
        note = "added to the Applications log" if added else "already in the Applications log"
    if status in ("apply", "reject") and item.get("_job"):
        # The old morning card reads the same seen store, so a job decided here must not come back on it.
        seen = card.SeenStore.load(paths.seen)
        seen.add(item["_job"], today, ticked=status == "apply")
        seen.save()
    store.decide(item, status, today)
    return note
