"""Input files: what is accepted, and that every rejection says which item and what to fix."""

from __future__ import annotations

import json

from job_hunt.board import model
from job_hunt.board.cli import SEED

GOOD = {"name": "Jam", "kind": "jam", "url": "https://itch.io/jam/x", "start": "2026-12-01T10:00:00Z", "end": "2026-12-02T10:00:00Z",
        "source": "itch.io", "checked_on": "2026-11-19"}


def parse(tmp_path, entries):
    f = tmp_path / "competitions.json"
    f.write_text(json.dumps(entries), encoding="utf-8")
    return model.parse_competitions(f)


def test_missing_files_are_empty_without_a_problem(tmp_path):
    assert model.parse_competitions(tmp_path / "nope.json") == ([], [])
    assert model.parse_portal_items(tmp_path / "nope.json") == ([], [])


def test_unknown_kind_is_a_readable_problem_naming_the_item(tmp_path):
    items, problems = parse(tmp_path, [{**GOOD, "kind": "jem"}])
    assert items == []
    assert problems == ["competitions.json item 1 (Jam): 'kind' must be one of hackathon, jam, grant, got 'jem'"]


def test_date_without_timezone_is_refused_with_the_fix(tmp_path):
    items, problems = parse(tmp_path, [{**GOOD, "start": "2026-12-01T10:00:00"}])
    assert items == []
    assert "'start' needs a timezone (+01:00 or Z)" in problems[0]


def test_bad_date_text_is_refused_with_an_example(tmp_path):
    _, problems = parse(tmp_path, [{**GOOD, "end": "next friday"}])
    assert "'end' must be an ISO date and time like 2026-12-04T18:00:00+01:00, got 'next friday'" in problems[0]


def test_missing_required_fields_are_all_listed(tmp_path):
    _, problems = parse(tmp_path, [{"kind": "jam"}])
    for field in ("'name' is missing", "'url' is missing", "'source' is missing", "'checked_on' is missing"):
        assert field in problems[0]


def test_javascript_url_is_refused(tmp_path):
    items, problems = parse(tmp_path, [{**GOOD, "url": "javascript:alert(1)"}])
    assert items == [] and "'url' must be an http:// or https:// link with a host" in problems[0]


def test_grant_without_a_deadline_is_refused(tmp_path):
    _, problems = parse(tmp_path, [{**GOOD, "kind": "grant", "start": None, "end": None}])
    assert "a grant needs 'end' (its deadline)" in problems[0]


def test_one_bad_item_does_not_hide_the_good_ones(tmp_path):
    items, problems = parse(tmp_path, [{**GOOD, "kind": "jem"}, {**GOOD, "name": "Fine Jam"}])
    assert [i["name"] for i in items] == ["Fine Jam"] and len(problems) == 1


def test_wrong_ai_rule_and_non_bool_flags_are_named(tmp_path):
    _, problems = parse(tmp_path, [{**GOOD, "ai_rule": "maybe", "in_person": "yes"}])
    assert "'ai_rule' must be one of allowed, encouraged, banned, unknown, got 'maybe'" in problems[0]
    assert "'in_person' must be true or false, got 'yes'" in problems[0]


def test_unreadable_json_is_one_problem_not_a_crash(tmp_path):
    f = tmp_path / "competitions.json"
    f.write_text("[{oops", encoding="utf-8")
    items, problems = model.parse_competitions(f)
    assert items == [] and len(problems) == 1 and "is unreadable" in problems[0] and "competitions.json" in problems[0]


def test_top_level_object_is_a_problem(tmp_path):
    f = tmp_path / "competitions.json"
    f.write_text('{"name": "x"}', encoding="utf-8")
    assert "must be a JSON list of items" in model.parse_competitions(f)[1][0]


def test_prize_none_words_are_no_prize_and_anything_else_is_a_prize(tmp_path):
    items, _ = parse(tmp_path, [{**GOOD, "prize": "None"}, {**GOOD, "name": "B", "url": "https://x.example/b", "prize": "A Steam key"},
                                {**GOOD, "name": "C", "url": "https://x.example/c"},
                                {**GOOD, "name": "D", "url": "https://x.example/d", "prize": "No cash prize."},
                                {**GOOD, "name": "E", "url": "https://x.example/e", "prize_items": ["A laptop"]}])
    assert [i["prize_state"] for i in items] == ["none", "prize", "unknown", "none", "prize"]
    assert items[4]["prize"] == "A laptop"


def test_link_without_a_host_is_refused(tmp_path):
    items, problems = parse(tmp_path, [{**GOOD, "url": "https://"}, {**GOOD, "url": "http://bad host/x"}])
    assert items == [] and len(problems) == 2


def test_portal_item_with_an_unknown_source_is_named(tmp_path):
    f = tmp_path / "portal-items.json"
    f.write_text(json.dumps([{"source": "upwork", "title": "T", "company": "C", "url": "https://x.example/1"}]), encoding="utf-8")
    items, problems = model.parse_portal_items(f)
    assert items == [] and "'source' must be one of toptal, proxify, got 'upwork'" in problems[0]


def test_committed_seed_is_valid_and_has_real_prizes_and_rules():
    items, problems = model.parse_competitions(SEED)
    assert problems == []
    assert {i["ai_rule"] for i in items if i["kind"] == "jam"} == {"allowed", "encouraged", "banned"}
    assert any(i["kind"] == "grant" for i in items)
    assert any(i["eligible"] is False for i in items)  # the age-limited Harvest jam shows the hidden note on first run
    # Every non-unknown AI rule carries the quote it was read from.
    assert all(i["ai_quote"] for i in items if i["ai_rule"] != "unknown")
