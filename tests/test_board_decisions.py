"""Apply, Later and Reject: persistence, the vault row, and that decided items stay decided."""

from __future__ import annotations

import json

import pytest

from job_hunt import card
from job_hunt.board import actions, feed
from job_hunt.board.model import BoardDataError
from job_hunt.board.store import Store
from test_board_support import NOW, board_of, make_root, names, tab_items

TODAY = NOW.date()


def item(board, key, name):
    return next(i for i in tab_items(board, key) if i["name"] == name)


def decide(paths, name, key, status):
    store = Store.load(paths.state)
    it = item(board_of(paths, store), key, name)
    actions.decide(paths, store, it, status, TODAY)
    return it


def test_reject_never_returns_even_after_a_restart(tmp_path):
    paths = make_root(tmp_path)
    decide(paths, "Credits Jam", "jam", "reject")
    assert "Credits Jam" not in names(board_of(paths, Store.load(paths.state)), "jam")


def test_later_stays_on_the_board_with_its_label_across_restarts(tmp_path):
    paths = make_root(tmp_path)
    decide(paths, "Credits Jam", "jam", "later")
    again = item(board_of(paths, Store.load(paths.state)), "jam", "Credits Jam")
    assert again["decision"] == "later"


def test_later_job_keeps_its_card_after_it_leaves_the_shortlist_window(tmp_path):
    paths = make_root(tmp_path)
    decide(paths, "Data Engineer", "boards", "later")
    (tmp_path / "shortlists" / "2026-11-19.json").unlink()
    gone = item(board_of(paths, Store.load(paths.state)), "boards", "Data Engineer")
    assert gone["decision"] == "later" and gone["company"] == "Gamma"


def test_later_can_become_apply_and_then_leaves(tmp_path):
    paths = make_root(tmp_path)
    decide(paths, "Credits Jam", "jam", "later")
    decide(paths, "Credits Jam", "jam", "apply")
    assert "Credits Jam" not in names(board_of(paths, Store.load(paths.state)), "jam")


def test_apply_appends_a_vault_row_in_the_card_format_with_status_picked(tmp_path):
    paths = make_root(tmp_path)
    decide(paths, "Frontend Engineer", "boards", "apply")
    text = paths.vault_log.read_text(encoding="utf-8")
    expected = card.log_row({"company": "Delta", "title": "Frontend Engineer", "location": "Worldwide", "compensation": "",
                             "sources": [{"name": "Remote OK", "url": "https://remoteok.com/jobs/fe-3"}]}, TODAY)
    assert expected in text.splitlines()
    assert text.splitlines()[-1].endswith("| - | Picked |")
    assert text.startswith(card.LOG_HEADER)  # a fresh note gets the same header `done` writes


def test_apply_on_a_competition_writes_place_prize_and_link(tmp_path):
    paths = make_root(tmp_path)
    decide(paths, "Zadar Hack", "hack", "apply")
    row = paths.vault_log.read_text(encoding="utf-8").splitlines()[-1]
    assert row == ("| 2026-11-19 | organiser site | Zadar Hack | In person, Zadar | EUR 10,000 | organiser site "
                   "| <https://example.org/zadar> | - | Picked |")


def test_apply_twice_adds_one_row(tmp_path):
    paths = make_root(tmp_path)
    store = Store.load(paths.state)
    it = item(board_of(paths, store), "jam", "Credits Jam")
    assert actions.decide(paths, store, it, "apply", TODAY) == "added to the Applications log"
    assert actions.decide(paths, store, it, "apply", TODAY) == "already in the Applications log"
    assert sum("Credits Jam" in line for line in paths.vault_log.read_text(encoding="utf-8").splitlines()) == 1


def test_apply_keeps_the_vault_notes_line_endings(tmp_path):
    paths = make_root(tmp_path)
    paths.vault_log.write_bytes(card.LOG_HEADER.replace("\n", "\r\n").encode("utf-8"))
    decide(paths, "Credits Jam", "jam", "apply")
    raw = paths.vault_log.read_bytes()
    assert raw.count(b"\r\n") == raw.count(b"\n")


def test_apply_with_an_unwritable_vault_records_nothing(tmp_path):
    paths = make_root(tmp_path)
    paths.vault_log.mkdir()  # a folder where the note should be: the append fails
    store = Store.load(paths.state)
    it = item(board_of(paths, store), "jam", "Credits Jam")
    with pytest.raises(OSError):
        actions.decide(paths, store, it, "apply", TODAY)
    assert "Credits Jam" in names(board_of(paths, Store.load(paths.state)), "jam")


def test_job_decided_here_does_not_come_back_on_the_old_card(tmp_path):
    paths = make_root(tmp_path)
    decide(paths, "Data Engineer", "boards", "reject")
    seen = card.SeenStore.load(paths.seen)
    assert seen.is_seen({"company": "Gamma", "title": "Data Engineer", "sources": [{"url": "https://himalayas.app/jobs/data-2"}]})


def test_decisions_file_is_plain_json_and_leaves_no_temp_file(tmp_path):
    paths = make_root(tmp_path)
    decide(paths, "Credits Jam", "jam", "reject")
    data = json.loads(paths.state.read_text(encoding="utf-8"))
    assert data["decisions"][0]["status"] == "reject" and data["decisions"][0]["decided_on"] == "2026-11-19"
    assert not list(paths.state.parent.glob("*.tmp"))


def test_unreadable_decisions_file_stops_the_board_instead_of_starting_empty(tmp_path):
    paths = make_root(tmp_path)
    paths.state.write_text("{not json", encoding="utf-8")
    with pytest.raises(BoardDataError, match="decisions file .* is unreadable"):
        Store.load(paths.state)


def test_wrong_status_is_refused(tmp_path):
    paths = make_root(tmp_path)
    store = Store.load(paths.state)
    it = item(board_of(paths, store), "jam", "Credits Jam")
    with pytest.raises(BoardDataError, match="status must be one of apply, later, reject"):
        actions.decide(paths, store, it, "maybe", TODAY)


def test_item_ids_are_stable_between_builds(tmp_path):
    paths = make_root(tmp_path)
    first = [i["id"] for i in feed.all_items(board_of(paths))]
    assert first == [i["id"] for i in feed.all_items(board_of(paths))] and len(set(first)) == len(first)


def test_a_rejected_posting_stays_gone_when_a_later_on_another_url_shares_a_key(tmp_path):
    store = Store.load(tmp_path / "state.json")
    store.decide({"_keys": {"url:a"}, "job": True, "name": "X"}, "reject", TODAY)
    store.decide({"_keys": {"url:b", "ct:same"}, "job": True, "name": "Y"}, "later", TODAY)
    # The same job listed on two boards: one URL rejected, the other URL carrying the company+title key that Later holds.
    assert store.status({"url:a", "ct:same"}) == "reject"
