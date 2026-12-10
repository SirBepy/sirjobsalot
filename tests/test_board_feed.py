"""Board rules: ordering, prize handling, eligibility, ended items, new today, summary."""

from __future__ import annotations

import json
from datetime import timedelta

from job_hunt.board import feed
from job_hunt.board.store import Store
from test_board_support import NOW, board_of, make_root, names, tab_items, tab_notes


def test_items_with_a_prize_sort_above_unknown_above_no_prize(tmp_path):
    board = board_of(make_root(tmp_path))
    # Early Cash starts 12-10 and Credits 12-20; the unknown-prize and no-prize jams start earlier but sort below both.
    assert names(board, "jam") == ["Early Cash Jam", "Credits Jam", "Unknown Prize Jam", "No Prize Jam"]


def test_within_a_prize_group_the_earlier_start_comes_first(tmp_path):
    paths = make_root(tmp_path)
    board = board_of(paths)
    starts = [i["start"] for i in tab_items(board, "jam") if i["prize_state"] == "prize"]
    assert starts == sorted(starts)


def test_prize_of_any_kind_counts_as_a_prize(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    items = [
        {"name": n, "kind": "jam", "url": f"https://itch.io/jam/{i}", "start": "2026-12-01T10:00:00Z", "end": "2026-12-02T10:00:00Z",
         "prize": prize, "source": "itch.io", "checked_on": "2026-11-19", "eligibility": "Open"}
        for i, (n, prize) in enumerate([("tokens", "500 tokens"), ("licence", "Unity Pro licence"), ("voucher", "Steam voucher"),
                                        ("credits", "$30 API credits"), ("nothing", "none")])
    ]
    paths.competitions.write_text(json.dumps(items), encoding="utf-8")
    got = {i["name"]: i["prize_state"] for i in tab_items(board_of(paths), "jam")}
    assert got == {"tokens": "prize", "licence": "prize", "voucher": "prize", "credits": "prize", "nothing": "none"}


def test_missing_prize_is_unknown_not_none(tmp_path):
    board = board_of(make_root(tmp_path))
    unknown = next(i for i in tab_items(board, "jam") if i["name"] == "Unknown Prize Jam")
    assert unknown["prize_state"] == "unknown" and unknown["prize"] is None


def test_ineligible_item_is_hidden_with_a_one_line_note(tmp_path):
    board = board_of(make_root(tmp_path))
    assert "Teen Jam" not in names(board, "jam")
    assert "1 hidden: Teen Jam, ages 13 to 18" in tab_notes(board, "jam")


def test_eligibility_not_stated_stays_visible(tmp_path):
    board = board_of(make_root(tmp_path))
    zadar = next(i for i in tab_items(board, "hack") if i["name"] == "Zadar Hack")
    assert zadar["eligibility"] is None and zadar["eligible"] is None


def test_ended_items_leave_the_board_with_a_note(tmp_path):
    board = board_of(make_root(tmp_path))
    assert "Old Jam" not in names(board, "jam")
    assert any(n.startswith("1 ended: Old Jam") for n in tab_notes(board, "jam"))


def test_grant_uses_its_deadline_for_ordering_and_has_no_start(tmp_path):
    board = board_of(make_root(tmp_path))
    grant = tab_items(board, "grant")[0]
    assert grant["start"] is None and grant["end"] == "2027-01-03T12:00:00+01:00"


def test_missing_files_give_empty_tabs_and_no_problem(tmp_path):
    board = board_of(make_root(tmp_path, competitions=False, portal=False, shortlist=False))
    assert all(not t["items"] for a in board["areas"] for t in a["tabs"])
    assert board["problems"] == []


def test_job_boards_follow_card_ranking_order(tmp_path):
    board = board_of(make_root(tmp_path))
    # Both frontend titles (tier 1) before the data role; the higher score first within the tier.
    assert [i["company"] for i in tab_items(board, "boards")] == ["Zephyr", "Delta", "Gamma"]


def test_job_already_shown_on_the_old_card_stays_off_the_board(tmp_path):
    from job_hunt import card
    paths = make_root(tmp_path)
    seen = card.SeenStore.load(paths.seen)
    seen.add({"company": "Gamma", "title": "Data Engineer", "sources": [{"url": "https://himalayas.app/jobs/data-2"}]}, NOW.date(), False)
    seen.save()
    assert [i["company"] for i in tab_items(board_of(paths), "boards")] == ["Zephyr", "Delta"]


def test_portal_items_land_in_their_own_tab_and_dedupe_tracking_params(tmp_path):
    board = board_of(make_root(tmp_path))
    assert names(board, "toptal") == ["Senior React Engineer"]
    assert names(board, "proxify") == ["Flutter Developer"]


def test_new_today_is_the_first_day_the_board_showed_the_item(tmp_path):
    paths = make_root(tmp_path)
    store = Store.load(paths.state)
    first = feed.build_board(paths, store, NOW)
    assert all(i["new_today"] for i in feed.all_items(first))
    tomorrow = feed.build_board(paths, Store.load(paths.state), NOW + timedelta(days=1))
    assert feed.all_items(tomorrow) and not any(i["new_today"] for i in feed.all_items(tomorrow))


def test_summary_is_three_lines_with_counts_new_and_ending_soon(tmp_path):
    paths = make_root(tmp_path)
    paths.competitions.write_text(json.dumps([
        {"name": "Ends Tomorrow", "kind": "jam", "url": "https://itch.io/jam/e", "start": "2026-11-18T10:00:00Z", "end": "2026-11-20T10:00:00Z",
         "prize": "none", "eligibility": "Open", "source": "itch.io", "checked_on": "2026-11-19"},
        {"name": "Ends Later", "kind": "jam", "url": "https://itch.io/jam/l", "start": "2026-11-18T10:00:00Z", "end": "2026-12-20T10:00:00Z",
         "prize": "none", "eligibility": "Open", "source": "itch.io", "checked_on": "2026-11-19"},
    ]), encoding="utf-8")
    board = board_of(paths)
    lines = feed.summary_lines(board, NOW)
    assert lines == [
        "Competitions: 2 on the board (Hackathons 0, Game jams 2, Grants 0)",
        "Jobs: 5 on the board (Job boards 3, Toptal 1, Proxify 1)",
        "7 new today, 1 end within 3 days: Ends Tomorrow",
    ]


def test_public_board_drops_internal_fields(tmp_path):
    public = feed.public_board(board_of(make_root(tmp_path)))
    assert all(not k.startswith("_") for i in feed.all_items(public) for k in i)
    json.dumps(public)  # sets would raise: the page receives this as JSON


def test_malformed_shortlist_entries_become_problems_not_a_crash(tmp_path):
    paths = make_root(tmp_path)
    (tmp_path / "shortlists" / "2026-11-19.json").write_text(json.dumps([
        {"title": None, "company": "A", "score": 1, "sources": [{"url": "https://x.example/1"}]},
        {"title": "T", "company": "B", "score": None, "sources": [{"url": "https://x.example/2"}]},
        {"title": "T", "company": "C", "score": 1, "sources": [{"name": "no url"}]},
        {"title": "T", "company": "D", "score": 1, "sources": [{"url": "javascript:alert(1)"}]},
        {"title": "Frontend Engineer", "company": "Fine", "score": 1, "sources": [{"name": "B", "url": "https://x.example/ok"}]},
    ]), encoding="utf-8")
    board = board_of(paths)
    assert [i["company"] for i in tab_items(board, "boards")] == ["Fine"]
    assert len([p for p in board["problems"] if p.startswith("job boards: skipped a shortlist entry")]) == 4


def test_shortlist_fields_the_page_reads_as_text_are_checked_and_a_missing_source_name_is_tolerated(tmp_path):
    paths = make_root(tmp_path)
    (tmp_path / "shortlists" / "2026-11-19.json").write_text(json.dumps([
        {"title": "Frontend A", "company": "A", "score": 1, "reasons": "text", "sources": [{"url": "https://x.example/a"}]},
        {"title": "Frontend B", "company": "B", "score": 1, "location": ["x"] * 40, "sources": [{"url": "https://x.example/b"}]},
        {"title": "Frontend C", "company": "C", "score": 1, "location": None, "compensation": None, "sources": [{"url": "https://x.example/c"}]},
        {"title": "Frontend D", "company": "D", "score": 1, "sources": [{"url": "https://x.example/d"}, "junk"]},
    ]), encoding="utf-8")
    board = board_of(paths)
    assert [i["company"] for i in tab_items(board, "boards")] == ["C"]
    assert len(board["problems"]) == 3
    from job_hunt.board import actions
    store = Store.load(paths.state)
    nameless = tab_items(feed.build_board(paths, store, NOW), "boards")[0]
    actions.decide(paths, store, nameless, "apply", NOW.date())  # card.log_row needs a source name; it must not raise


def test_a_failed_save_leaves_the_decision_out_of_memory(tmp_path):
    import pytest
    store = Store.load(tmp_path / "state.json")
    (tmp_path / "state.json").mkdir()  # a folder where the file belongs: the atomic write fails
    with pytest.raises(OSError):
        store.decide({"_keys": {"url:a"}, "name": "X"}, "reject", NOW.date())
    assert store.decisions == [] and store.status({"url:a"}) is None


def test_a_shortlist_entry_that_is_not_an_object_is_one_readable_problem(tmp_path):
    paths = make_root(tmp_path)
    (tmp_path / "shortlists" / "2026-11-19.json").write_text(json.dumps(["not an object"]), encoding="utf-8")
    board = board_of(paths)
    assert tab_items(board, "boards") == []
    assert board["problems"] == ["job boards: shortlist is malformed ('str' object is not a mapping)"]
