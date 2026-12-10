"""Archiving a job: it leaves the lists, stays away on later runs, and can be brought back."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from job_hunt import autopick
from job_hunt.board import detail, feed, jobs
from job_hunt.board.model import BoardDataError
from job_hunt.board.store import Store
from test_board_jobs import HEAD, row, shortlisted
from test_board_server import JSON, call, served  # noqa: F401  (served is a fixture)
from test_board_support import NOW, make_root, names


def listed(paths, log: str = HEAD) -> dict:
    found, problems = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert problems == []
    return {j["company"]: j for j in found}


def put_away(paths, job: dict, archived: bool = True) -> None:
    Store.load(paths.state).set_archived(set(job["archive_keys"]), archived, NOW.date())


def test_an_archived_job_stays_archived_after_a_restart_and_restore_brings_it_back(tmp_path):
    paths = make_root(tmp_path)
    before = listed(paths)["Delta"]
    assert before["archived"] is False and before["board_id"]
    put_away(paths, before)
    away = listed(paths)["Delta"]  # a fresh Store reads the file, as after a restart
    assert (away["archived"], away["archived_on"], away["board_id"]) == (True, NOW.date().isoformat(), None)
    assert "Delta" not in json.dumps(feed.public_board(feed.build_board(paths, Store.load(paths.state), NOW)))
    put_away(paths, away, archived=False)
    back = listed(paths)["Delta"]
    assert back["archived"] is False and back["board_id"] == before["board_id"]


def test_a_repost_under_a_new_link_and_a_later_log_line_stay_archived(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    shortlisted(paths, "Zeta", "Frontend Engineer", "https://x.test/1")
    put_away(paths, listed(paths)["Zeta"])
    shortlisted(paths, "Zeta", "Frontend Engineer", "https://x.test/2")
    assert listed(paths)["Zeta"]["archived"]
    logged = HEAD + row("Zeta", "Frontend Engineer", "https://x.test/9", "Blocked: closed")
    assert listed(paths, logged)["Zeta"]["archived"]


def test_a_job_known_only_from_the_log_with_no_link_can_be_archived(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    log = HEAD + "| 2026-11-18 | Zeta | Dev | Remote | - | Remotive | - | - | Blocked: closed |\n"
    put_away(paths, listed(paths, log)["Zeta"])
    assert listed(paths, log)["Zeta"]["archived"]


def test_archiving_one_job_leaves_the_others_even_on_a_shared_page(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    log = HEAD + row("Zeta", "Frontend", "https://x.test/careers", "Applied (employer form, 2026-11-19)") \
        + row("Zeta", "Backend", "https://x.test/careers", "Applied (employer form, 2026-11-19)")
    found, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    put_away(paths, next(j for j in found if j["role"] == "Frontend"))
    after, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert {j["role"]: j["archived"] for j in after} == {"Frontend": True, "Backend": False}


@pytest.mark.parametrize("first, second, older", [
    ("-", "-", "Blocked: needs a US address (2026-11-10)"),
    ("<https://x.test/1>", "-", "Blocked: needs a US address (2026-11-10)"),
    ("<https://x.test/careers>", "<https://x.test/careers>", "Applied (employer form, 2026-11-10)"),
])
def test_two_lines_for_the_same_role_are_archived_one_at_a_time(tmp_path, first, second, older):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    line = "| {} | Zeta | Dev | Remote | - | Remotive | {} | - | {} |\n"
    log = HEAD + line.format("2026-11-18", first, "Applied (employer form, 2026-11-19)") + line.format("2026-11-10", second, older)
    for day in ("2026-11-19", "2026-11-10"):
        found, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
        assert len(found) == 2
        put_away(paths, next(j for j in found if j["date"] == day))
        after, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
        assert {j["date"]: j["archived"] for j in after} == {d: d == day for d in ("2026-11-19", "2026-11-10")}
        put_away(paths, next(j for j in after if j["date"] == day), archived=False)
        assert Store.load(paths.state).archived == []


def test_an_archived_application_does_not_take_the_next_one_for_the_same_role_with_it(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    line = "| {} | Zeta | Dev | Remote | - | Remotive | - | - | {} |\n"
    first = HEAD + line.format("2026-11-10", "Applied (employer form, 2026-11-10)")
    found, _ = jobs.build(paths, Store.load(paths.state), NOW, first)
    put_away(paths, found[0])
    log = first + line.format("2026-11-12", "Applied (employer form, 2026-11-15)")
    after, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert {j["date"]: j["archived"] for j in after} == {"2026-11-10": True, "2026-11-15": False}
    put_away(paths, next(j for j in after if j["date"] == "2026-11-15"))
    after, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert [j["archived"] for j in after] == [True, True]


def test_a_link_another_job_gives_later_does_not_bring_an_archived_job_back(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    log = HEAD + row("Zeta", "Dev", "https://x.test/1", "Applied (employer form, 2026-11-19)") \
        + "| 2026-11-10 | Zeta | Dev | Remote | - | Remotive | <https://x.test/2> | - | Blocked: needs a US address (2026-11-10) |\n"
    found, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    put_away(paths, next(j for j in found if j["outcome"] == "blocked"))
    log += row("Other", "Lead", "https://x.test/2", "Applied (employer form, 2026-11-19)")
    after, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert {(j["company"], j["outcome"]): j["archived"] for j in after}[("Zeta", "blocked")] is True
    assert sum(j["archived"] for j in after) == 1


def test_archiving_keeps_the_decision_joe_made_before(tmp_path):
    paths = make_root(tmp_path)
    store = Store.load(paths.state)
    item = next(i for i in feed.all_items(feed.build_board(paths, store, NOW)) if i.get("company") == "Delta")
    store.decide(item, "later", NOW.date())
    put_away(paths, listed(paths)["Delta"])
    put_away(paths, listed(paths)["Delta"], archived=False)
    assert listed(paths)["Delta"]["reason"] == "You marked it Later on the board"


def test_claude_does_not_pick_an_archived_job(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    shortlisted(paths, "Zeta", "Frontend Engineer", "https://x.test/1")
    paths.vault_log.write_text(HEAD, encoding="utf-8")
    Store.load(paths.state).save()
    today = NOW.date() - timedelta(days=1)  # the shortlist is dated the 18th
    assert [j["company"] for j in autopick.pick(paths, today)["candidates"]] == ["Zeta"]
    put_away(paths, listed(paths)["Zeta"])
    out = autopick.pick(paths, today)
    assert out["candidates"] == [] and out["skipped"][0]["reason"] == "the owner archived it on the board"


def test_a_decisions_file_from_before_archiving_still_loads_and_an_odd_list_stops_the_board(tmp_path):
    path = tmp_path / "board-state.json"
    path.write_text(json.dumps({"version": 1, "decisions": [], "first_seen": {}}), encoding="utf-8")
    assert Store.load(path).archived == []
    path.write_text(json.dumps({"version": 1, "decisions": [], "archived": ["x"]}), encoding="utf-8")
    with pytest.raises(BoardDataError, match="archived"):
        Store.load(path)


def test_a_failed_save_archives_nothing(tmp_path, monkeypatch):
    store = Store(tmp_path / "board-state.json")
    monkeypatch.setattr(Store, "save", lambda self: (_ for _ in ()).throw(OSError("locked")))
    with pytest.raises(OSError):
        store.set_archived({"url:https://x.test"}, True, NOW.date())
    assert store.archived == []


def test_archive_over_http_records_and_restores(served):  # noqa: F811
    _, paths, url = served
    paths.vault_log.write_text(HEAD, encoding="utf-8")
    jobs_of = lambda: {j["company"]: j for j in json.loads(call(url + "/api/applied")[1])["jobs"]}
    delta = jobs_of()["Delta"]
    named = {k: delta[k] for k in ("id", "company", "role", "date")}
    assert call(url + "/api/archive", {**named, "date": "2001-01-01", "archived": True}, JSON)[0] == 404
    assert call(url + "/api/archive", {**named, "role": "Another role", "archived": True}, JSON)[0] == 404
    status, body = call(url + "/api/archive", {**named, "archived": True}, JSON)
    assert status == 200 and json.loads(body) == {"ok": True, "archived": True}
    assert jobs_of()["Delta"]["archived"] and Store.load(paths.state).archived
    assert call(url + "/api/archive", {**named, "archived": False}, JSON)[0] == 200
    assert not jobs_of()["Delta"]["archived"] and Store.load(paths.state).archived == []
    assert "Delta" in json.dumps(json.loads(call(url + "/api/board")[1]), ensure_ascii=False)


def test_archive_over_http_refuses_bad_requests(served):  # noqa: F811
    _, paths, url = served
    paths.vault_log.write_text(HEAD, encoding="utf-8")
    gone = {"id": "i" + "0" * 12, "company": "Zeta", "role": "Dev", "date": "2026-11-19", "archived": True}
    assert call(url + "/api/archive", gone, JSON)[0] == 404
    assert call(url + "/api/archive", {**gone, "archived": "yes"}, JSON)[0] == 400
    assert call(url + "/api/archive", {**gone, "id": "../x"}, JSON)[0] == 400
    assert call(url + "/api/archive", {"id": gone["id"], "archived": True}, JSON)[0] == 400
    assert call(url + "/api/archive", gone, {**JSON, "Origin": "http://evil.example"})[0] == 403
    assert not paths.state.exists() or Store.load(paths.state).archived == []
