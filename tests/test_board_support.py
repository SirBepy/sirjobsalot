"""Shared helpers for the board tests: a temp repo root filled from tests/fixtures/board, and a fixed "now"."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

from job_hunt.board import feed
from job_hunt.board.store import Store

FIXTURES = Path(__file__).parent / "fixtures" / "board"
NOW = datetime(2026, 11, 19, 14, 0, tzinfo=timezone.utc)


def make_root(tmp_path: Path, competitions: bool = True, portal: bool = True, shortlist: bool = True) -> feed.Paths:
    data = tmp_path / "career-data" / "data"
    data.mkdir(parents=True)
    if competitions:
        shutil.copy(FIXTURES / "competitions.json", data / "competitions.json")
    if portal:
        shutil.copy(FIXTURES / "portal-items.json", data / "portal-items.json")
    if shortlist:
        (tmp_path / "shortlists").mkdir()
        shutil.copy(FIXTURES / "shortlist.json", tmp_path / "shortlists" / "2026-11-19.json")
    # The vault note lives in tmp_path too: tests never touch the real vault.
    vault = tmp_path / "vault"
    vault.mkdir()
    return feed.Paths(tmp_path, vault / "Job Hunt - Applications.md")


def board_of(paths: feed.Paths, store: Store | None = None, now: datetime = NOW) -> dict:
    return feed.build_board(paths, store or Store.load(paths.state), now)


def tab_items(board: dict, key: str) -> list[dict]:
    for area in board["areas"]:
        for tab in area["tabs"]:
            if tab["key"] == key:
                return tab["items"]
    raise KeyError(key)


def tab_notes(board: dict, key: str) -> list[str]:
    return next(t["notes"] for a in board["areas"] for t in a["tabs"] if t["key"] == key)


def names(board: dict, key: str) -> list[str]:
    return [i["name"] for i in tab_items(board, key)]
