"""The "Needs you" list: the file a run writes and the owner ticks, its HTTP side, and how the tray app finds the board."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import date

import pytest

from job_hunt.board import cli, needs
from job_hunt.board.model import BoardDataError
from job_hunt.board.server import BoardServer
from job_hunt.board.store import Store
from test_board_server import JSON, call, served  # noqa: F401  (served is a fixture)
from test_board_support import make_root

TODAY = date(2026, 12, 6)


def put(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 1, "items": items}), encoding="utf-8")


def test_a_missing_file_is_an_empty_list(tmp_path):
    assert needs.load(tmp_path / "needs-you.json") == ([], [])


def test_added_items_keep_their_order_and_removal_takes_one_off(tmp_path):
    path = tmp_path / "data" / "needs-you.json"
    assert needs.add(path, "first", TODAY, title="Send the draft", url="http://localhost:5190/to-send/x",
                     checked="Claude's own mail app") == "added"
    needs.add(path, "second", TODAY, title="Create the alert")
    items, problems = needs.load(path)
    assert [i["id"] for i in items] == ["first", "second"] and not problems
    assert items[0]["added_on"] == "2026-12-06" and items[0]["done_on"] is None
    assert needs.remove(path, "first") is True
    assert needs.remove(path, "first") is False
    assert [i["id"] for i in needs.load(path)[0]] == ["second"]


def test_adding_a_ticked_item_again_rewrites_it_without_bringing_it_back(tmp_path):
    path = tmp_path / "needs-you.json"
    needs.add(path, "alert", TODAY, title="Create the alert", detail="Old words", caution="Check the host")
    assert needs.set_done(path, "alert", True, TODAY) is True
    assert needs.add(path, "alert", date(2026, 12, 7), detail="New words", caution="") == "updated"
    [item] = needs.load(path)[0]
    assert (item["title"], item["detail"], item["caution"]) == ("Create the alert", "New words", None)
    assert (item["added_on"], item["done_on"]) == ("2026-12-06", "2026-12-06")


def test_minutes_are_stored_kept_when_left_out_and_must_be_positive_whole_numbers(tmp_path):
    path = tmp_path / "needs-you.json"
    needs.add(path, "alert", TODAY, title="Subscribe", minutes=5)
    assert needs.load(path)[0][0]["minutes"] == 5
    needs.add(path, "alert", TODAY, detail="New words")
    assert needs.load(path)[0][0]["minutes"] == 5
    needs.add(path, "alert", TODAY, minutes=20)
    assert needs.load(path)[0][0]["minutes"] == 20
    for bad in (0, -3):
        with pytest.raises(BoardDataError):
            needs.add(path, "alert", TODAY, minutes=bad)
    assert needs.load(path)[0][0]["minutes"] == 20
    needs.add(path, "plain", TODAY, title="No estimate")
    assert needs.load(path)[0][1]["minutes"] is None


def test_the_add_command_takes_minutes(tmp_path):
    assert needs.main(["--root", str(tmp_path), "add", "x", "--title", "T", "--minutes", "7"]) == 0
    assert needs.load(needs.Paths(tmp_path).needs)[0][0]["minutes"] == 7


@pytest.mark.parametrize("emptied", ["", "  "])
def test_a_listed_link_never_loses_the_note_that_it_was_checked(tmp_path, emptied):
    path = tmp_path / "needs-you.json"
    needs.add(path, "alert", TODAY, title="Subscribe", url="https://justjoin.it/", link_label="Open it", checked="the site")
    with pytest.raises(BoardDataError):
        needs.add(path, "alert", TODAY, checked=emptied)
    with pytest.raises(BoardDataError):  # a new address needs its own check, the old note does not cover it
        needs.add(path, "alert", TODAY, url="https://unproven.test/")
    assert needs.load(path)[0][0]["checked"] == "the site"
    needs.add(path, "alert", TODAY, url="")
    [item] = needs.load(path)[0]
    assert (item["url"], item["checked"], item["link_label"]) == (None, None, None)


def test_a_link_nobody_checked_is_never_offered_even_when_it_is_in_the_file(tmp_path):
    path = tmp_path / "needs-you.json"
    put(path, [{"id": "old", "title": "From before", "url": "https://unproven.test/", "link_label": "Open it"}])
    [item], [problem] = needs.load(path)
    assert (item["title"], item["url"], item["link_label"]) == ("From before", None, None)
    assert "no 'checked' note" in problem
    assert "unproven.test" in path.read_text(encoding="utf-8")


def test_a_new_address_does_not_keep_the_words_of_the_old_one(tmp_path):
    path = tmp_path / "needs-you.json"
    needs.add(path, "alert", TODAY, title="Go", url="https://justjoin.it/", link_label="Open justjoin", checked="the site")
    needs.add(path, "alert", TODAY, url="https://justjoin.it/", checked="the site again")
    assert needs.load(path)[0][0]["link_label"] == "Open justjoin"
    needs.add(path, "alert", TODAY, url="https://wellfound.com/", checked="the site")
    assert needs.load(path)[0][0]["link_label"] is None


@pytest.mark.parametrize("fields", [{"title": ""}, {"title": "x", "url": "javascript:alert(1)", "checked": "no"}, {},
                                    {"title": "x", "url": "https://unproven.test/"},
                                    {"title": "x", "url": "https://unproven.test/", "checked": "  "}])
def test_a_bad_item_is_refused_and_nothing_is_written(tmp_path, fields):
    path = tmp_path / "needs-you.json"
    with pytest.raises(BoardDataError):
        needs.add(path, "one", TODAY, **fields)
    assert not path.exists()


def test_a_bad_entry_is_reported_skipped_and_left_in_the_file(tmp_path):
    path = tmp_path / "needs-you.json"
    odd = {"id": "odd", "title": "Odd link", "url": "javascript:alert(1)"}
    put(path, [odd, {"id": "ok", "title": "Fine"}, {"id": "ok", "title": "Twice"}])
    items, problems = needs.load(path)
    assert [i["title"] for i in items] == ["Fine"] and len(problems) == 2
    needs.set_done(path, "ok", True, TODAY)
    assert json.loads(path.read_text(encoding="utf-8"))["items"][0] == odd


def test_an_unreadable_file_is_a_problem_and_is_never_written_over(tmp_path):
    path = tmp_path / "needs-you.json"
    path.write_text("{not json", encoding="utf-8")
    items, problems = needs.load(path)
    assert not items and "unreadable" in problems[0]
    with pytest.raises(BoardDataError):
        needs.add(path, "one", TODAY, title="x")
    assert path.read_text(encoding="utf-8") == "{not json"


def test_two_writers_at_once_lose_nothing(tmp_path, monkeypatch):
    path = tmp_path / "needs-you.json"
    needs.add(path, "ticked", TODAY, title="Tick me")
    read_file = needs._read

    def slow(p):  # holds the gap between reading and writing open, where the other writer would slip in
        found = read_file(p)
        time.sleep(0.2)
        return found

    monkeypatch.setattr(needs, "_read", slow)
    writers = [threading.Thread(target=needs.set_done, args=(path, "ticked", True, TODAY)),
               threading.Thread(target=needs.add, args=(path, "new", TODAY), kwargs={"title": "From a run"})]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(timeout=15)
    items = {i["id"]: i for i in needs.load(path)[0]}
    assert items["ticked"]["done_on"] and "new" in items


def test_health_says_when_the_list_has_a_mistake(served):  # noqa: F811
    _, paths, url = served
    assert read(url + "/api/health")[1]["needs_broken"] is False
    paths.needs.parent.mkdir(parents=True, exist_ok=True)
    paths.needs.write_text("{not json", encoding="utf-8")
    assert read(url + "/api/health")[1]["needs_broken"] is True


def test_no_save_can_start_once_the_board_is_stopping(tmp_path, monkeypatch):
    paths = make_root(tmp_path)
    stopped = []
    monkeypatch.setattr(BoardServer, "serve_forever", lambda self: stopped.append(self))
    assert cli.main(["--port", "0", "--root", str(paths.root), "--vault-log", str(paths.vault_log)]) == 0
    assert stopped[0].write_lock.locked()


def test_the_command_a_run_uses_adds_lists_and_removes(tmp_path, capsys):
    root = ["--root", str(tmp_path)]
    link = ["--url", "https://justjoin.it/"]
    assert needs.main(root + ["add", "alert", "--title", "Create the alert", *link]) == 1  # nobody checked the link
    assert needs.main(root + ["add", "alert", "--title", "Create the alert", *link, "--checked", "the site itself"]) == 0
    assert needs.main(root + ["list"]) == 0
    assert "alert  [open]  Create the alert" in capsys.readouterr().out
    assert needs.main(root + ["remove", "alert"]) == 0
    assert needs.main(root + ["remove", "alert"]) == 1
    assert (tmp_path / "career-data" / "data" / "needs-you.json").exists()


def read(url):
    status, body = call(url)
    return status, json.loads(body)


def test_the_board_serves_the_list_and_records_a_tick(served):  # noqa: F811
    _, paths, url = served
    needs.add(paths.needs, "alert", TODAY, title="Create the alert")
    needs.add(paths.needs, "account", TODAY, title="Create the account")
    assert [i["id"] for i in read(url + "/api/needs")[1]["items"]] == ["alert", "account"]
    assert read(url + "/api/health")[1]["needs_open"] == 2
    assert call(url + "/api/needs", {"id": "alert", "done": True}, JSON)[0] == 200
    items = read(url + "/api/needs")[1]["items"]
    assert items[0]["done_on"] and not items[1]["done_on"]
    assert read(url + "/api/health")[1]["needs_open"] == 1
    assert call(url + "/api/needs", {"id": "alert", "done": False}, JSON)[0] == 200
    assert read(url + "/api/health")[1]["needs_open"] == 2


def test_a_tick_is_checked_like_every_other_post(served):  # noqa: F811
    _, paths, url = served
    needs.add(paths.needs, "alert", TODAY, title="Create the alert")
    before = paths.needs.read_text(encoding="utf-8")
    assert call(url + "/api/needs", {"id": "alert", "done": "yes"}, JSON)[0] == 400
    assert call(url + "/api/needs", {"id": "gone", "done": True}, JSON)[0] == 404
    assert call(url + "/api/needs", {"id": "alert", "done": True}, {**JSON, "Origin": "http://evil.example"})[0] == 403
    assert call(url + "/api/needs", {"id": "alert", "done": True}, {"Content-Type": "text/plain"})[0] == 403
    assert paths.needs.read_text(encoding="utf-8") == before


def test_health_names_the_board_its_folder_and_whether_its_code_changed(served):  # noqa: F811
    server, paths, url = served
    status, health = read(url + "/api/health")
    assert status == 200 and health["app"] == "job-hunt-board" and health["stale"] is False
    assert health["root"] == str(paths.root.resolve())
    server.started_stamp -= 1  # as if a file had been rewritten since the start
    assert read(url + "/api/health")[1]["stale"] is True


def test_a_second_board_cannot_take_a_port_that_is_served(served):  # noqa: F811
    server, paths, _ = served
    with pytest.raises(OSError):
        BoardServer(server.server_address[1], paths, Store.load(paths.state))


def test_the_board_stops_when_the_app_holding_its_stdin_goes_away(tmp_path):
    paths = make_root(tmp_path)
    proc = subprocess.Popen(
        [sys.executable, "-m", "job_hunt.board.cli", "--port", "0", "--root", str(paths.root),
         "--vault-log", str(paths.vault_log), "--exit-with-stdin"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        url = proc.stdout.readline().split()[1]
        with urllib.request.urlopen(url + "api/health", timeout=10) as answer:
            assert answer.status == 200
        assert proc.poll() is None
        proc.stdin.close()
        assert proc.wait(timeout=15) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
