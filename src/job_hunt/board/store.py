"""Decisions file: what the owner answered for each item, the jobs he archived, and the day the board first showed each item.

One JSON file under career-data/data/ (gitignored machine state), written atomically. An unreadable file stops the
board instead of starting empty: an empty start would bring every rejected item back.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from job_hunt.board.model import BoardDataError
from job_hunt.card import write_atomic

STATUSES = ("apply", "later", "reject")


def _snapshot(item: dict) -> dict:
    """The item as shown, so a Later job still has its card after it drops out of the 7-day shortlist window."""
    return {k: (sorted(v) if isinstance(v, set) else v) for k, v in item.items() if k not in {"decision", "new_today", "id"}}


@dataclass
class Store:
    path: Path
    decisions: list[dict] = field(default_factory=list)
    first_seen: dict[str, str] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    archived: list[dict] = field(default_factory=list)  # [{"keys", "archived_on"}]: jobs the owner put away for good

    @classmethod
    def load(cls, path: Path) -> "Store":
        if not path.exists():
            return cls(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BoardDataError(f"decisions file {path} is unreadable ({exc}); fix or delete it") from exc
        if not isinstance(data, dict) or not isinstance(data.get("decisions"), list) or not isinstance(data.get("first_seen", {}), dict):
            raise BoardDataError(f"decisions file {path} has no 'decisions' list; fix or delete it")
        archived = data.get("archived", [])
        if not isinstance(archived, list) or not all(isinstance(e, dict) and isinstance(e.get("keys"), list) for e in archived):
            raise BoardDataError(f"decisions file {path} has an odd 'archived' list; fix or delete it")
        return cls(path, data["decisions"], data.get("first_seen", {}), archived=archived)

    def find(self, keys: set[str]) -> dict | None:
        for entry in reversed(self.decisions):
            if keys & set(entry["keys"]):
                return entry
        return None

    def status(self, keys: set[str]) -> str | None:
        """Apply and Reject beat Later: the same posting under a second URL must not bring a rejected job back."""
        hits = [e["status"] for e in self.decisions if keys & set(e["keys"])]
        final = [s for s in hits if s in ("apply", "reject")]
        return final[-1] if final else (hits[-1] if hits else None)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.path, json.dumps({"version": 1, "decisions": self.decisions, "first_seen": self.first_seen,
                                            "archived": self.archived}, indent=2, ensure_ascii=False))

    def archived_on(self, keys: set[str]) -> str | None:
        """The day a job answering to any of `keys` was archived, or None when it is not."""
        return next((str(e.get("archived_on") or "") for e in reversed(self.archived) if keys & set(e["keys"])), None)

    def set_archived(self, keys: set[str], archived: bool, today: date) -> None:
        """Archiving is apart from Apply, Later and Reject, so restoring a job brings back exactly what it was."""
        if not keys:
            raise BoardDataError("this job has nothing to recognise it by, so it cannot be archived")
        with self.lock:
            kept = [e for e in self.archived if not (keys & set(e["keys"]))]
            if archived:
                kept.append({"keys": sorted(keys), "archived_on": today.isoformat()})
            previous, self.archived = self.archived, kept
            try:
                self.save()
            except BaseException:
                self.archived = previous
                raise

    def decide(self, item: dict, status: str, today: date) -> None:
        if status not in STATUSES:
            raise BoardDataError(f"status must be one of {', '.join(STATUSES)}, got {status!r}")
        with self.lock:
            kept = [e for e in self.decisions if not (set(item["_keys"]) & set(e["keys"]))]
            kept.append({"keys": sorted(item["_keys"]), "status": status, "decided_on": today.isoformat(), "item": _snapshot(item)})
            # Memory only changes once the file is written, so a failed save cannot hide an item until the next restart.
            previous, self.decisions = self.decisions, kept
            try:
                self.save()
            except BaseException:
                self.decisions = previous
                raise

    def note_seen(self, item_ids: list[str], today: date) -> None:
        with self.lock:
            fresh = [i for i in item_ids if i not in self.first_seen]
            if not fresh:
                return
            for i in fresh:
                self.first_seen[i] = today.isoformat()
            self.save()
