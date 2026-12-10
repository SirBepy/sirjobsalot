"""The platform list from the vault note, the sites each job was found on, and the competitions already answered."""

from __future__ import annotations

import json

from job_hunt.board import feed, jobs, model, platforms
from job_hunt.board.store import Store
from test_board_support import NOW, make_root, names, tab_items

NOTE = """# Job Hunt - Platforms

| Platform | Group | Link | Opens | Note |
| --- | --- | --- | --- | --- |
| [[LinkedIn]] | profile | <https://www.linkedin.com/in/someone> | your profile | Edited |
| Toptal | profile | <https://talent.toptal.com/portal> | your portal | - |
| GitHub | own | <https://github.com/someone> | your profile | - |
| Remote OK | feed | <https://remoteok.com> | - | Daily scan |
| [[Notes/Hacker News\\|Hacker News]] | feed | <https://news.ycombinator.com> | the site | - |
| Devpost | out | - | - | Terms ban scripts |
"""
HEAD = "| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"


def note(tmp_path, text: str = NOTE):
    path = tmp_path / platforms.NOTE_NAME
    path.write_text(text, encoding="utf-8")
    return path


def test_the_note_is_read_in_order_with_wiki_links_and_empty_cells_stripped(tmp_path):
    found, problems = platforms.load(note(tmp_path))
    assert problems == []
    assert [p["name"] for p in found] == ["LinkedIn", "Toptal", "GitHub", "Remote OK", "Hacker News", "Devpost"]
    assert found[0] == {"name": "LinkedIn", "group": "profile", "link": "https://www.linkedin.com/in/someone",
                        "opens": "your profile", "note": "Edited", "icon": "/icons/linkedin.com.png"}
    assert (found[3]["opens"], found[1]["note"]) == ("the site", "")
    assert (found[5]["link"], found[5]["icon"]) == ("", "")
    assert found[1]["icon"] == "/icons/toptal.com.png"  # the portal's "talent." host shows the platform's icon


def test_every_vendored_icon_is_a_small_image(tmp_path):
    files = list(platforms.ICONS.iterdir())
    assert files
    for f in files:
        raw = f.read_bytes()
        assert raw.startswith(b"\x89PNG" if f.suffix == ".png" else b"\xff\xd8\xff") and len(raw) < 20_000, f.name


def test_a_bad_row_is_reported_and_never_becomes_a_link(tmp_path):
    rows = "| Bad | nope | - | - | - |\n| Evil | out | <javascript:alert(1)> | - | - |\n| Short | out |\n| Devpost | out | - | - | - |\n"
    found, problems = platforms.load(note(tmp_path, NOTE + rows))
    assert [p["name"] for p in found][-2:] == ["Devpost", "Evil"]
    assert found[-1]["link"] == ""
    assert len(problems) == 4
    assert "group must be one of" in problems[0] and "http://" in problems[1] and "5 cells" in problems[2] and "twice" in problems[3]


def test_a_missing_note_is_an_empty_list(tmp_path):
    assert platforms.load(tmp_path / platforms.NOTE_NAME) == ([], [])


def test_a_job_lists_every_site_that_has_it(tmp_path):
    registry = platforms.load(note(tmp_path))[0]
    links = ["https://linkedin.com/jobs/view/1", "https://boards.greenhouse.io/acme/1", "https://github.com/acme/jobs",
             "https://news.ycombinator.com/item?id=1"]
    assert platforms.found_on(["RemoteOK", "Unknown", "Remote OK"], links, registry) == ["Remote OK", "LinkedIn", "Hacker News"]
    assert platforms.found_on(["Unknown"], [], registry) == ["Unknown"]


def test_a_shortlist_naming_two_sources_gives_the_job_both(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    note(paths.vault_log.parent)
    paths.shortlists.mkdir(parents=True, exist_ok=True)
    listed = [{"title": "Dev", "company": "Zeta",
               "sources": [{"name": "Himalayas", "url": "https://himalayas.app/jobs/1"}, {"name": "RemoteOK", "url": "https://x.test/1"}]}]
    (paths.shortlists / "2026-11-18.json").write_text(json.dumps(listed), encoding="utf-8")
    log = HEAD + "| 2026-11-18 | Zeta | Dev | Remote | - | LinkedIn | <https://linkedin.com/jobs/view/1> | - | Blocked: closed |\n"
    [job], _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert job["site"] == "LinkedIn" and job["sites"] == ["LinkedIn", "Himalayas", "Remote OK"]


def test_two_log_lines_for_one_posting_keep_both_sites(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    row = "| 2026-11-18 | Zeta | Dev | Remote | - | {} | <https://x.test/1> | - | {} |\n"
    log = HEAD + row.format("Himalayas", "Picked") + row.format("LinkedIn", "Blocked: closed")
    [job], _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert job["sites"] == ["LinkedIn", "Himalayas"]


def test_competitions_already_answered_are_listed_apart_and_cannot_be_acted_on(tmp_path):
    paths = make_root(tmp_path)
    store = Store.load(paths.state)
    first = feed.build_board(paths, store, NOW)
    jam = next(i for i in tab_items(first, "jam") if i["name"] == "Credits Jam")
    raw = {i["name"]: i for i in model.parse_competitions(paths.competitions)[0]}
    store.decide(raw["Credits Jam"], "reject", NOW.date())
    board = feed.build_board(paths, store, NOW)
    assert [(i["name"], i["decision"]) for i in board["decided"]] == [("Credits Jam", "reject")]
    assert "Credits Jam" not in names(board, "jam")
    assert feed.find_item(board, jam["id"]) is None
    assert all("_keys" not in i for i in feed.public_board(board)["decided"])


def test_an_ended_or_ineligible_competition_is_not_listed_as_answered(tmp_path):
    paths = make_root(tmp_path)
    listed = json.loads(paths.competitions.read_text(encoding="utf-8"))
    entries = listed["items"] if isinstance(listed, dict) else listed
    entry = dict(next(e for e in entries if e["name"] == "Credits Jam"))
    entries += [{**entry, "name": "Old Jam", "url": "https://x.test/old", "start": "2026-01-01T00:00:00Z", "end": "2026-01-02T00:00:00Z"},
                {**entry, "name": "Closed Jam", "url": "https://x.test/closed", "eligible": False}]
    paths.competitions.write_text(json.dumps(listed), encoding="utf-8")
    store = Store.load(paths.state)
    first = feed.build_board(paths, store, NOW)
    raw = {i["name"]: i for i in model.parse_competitions(paths.competitions)[0]}
    for name in ("Old Jam", "Closed Jam"):
        store.decide(raw[name], "apply", NOW.date())
    assert feed.build_board(paths, store, NOW)["decided"] == []
    assert first["decided"] == []
