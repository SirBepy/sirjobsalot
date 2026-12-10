"""The profile the board shows from the home folder, and the endpoints behind the first-run screen and the Profile page.
Every name and number here is made up (Alex Example, the template's fake person)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from job_hunt import home as homes
from job_hunt.board import feed, profile
from job_hunt.board.server import BoardServer
from job_hunt.board.store import Store
from test_board_support import NOW, make_root

JSON = {"Content-Type": "application/json"}
FORM = "# Form answers\n\n## Pay\nFloor 40 USD an hour.\n\n## Years of experience\nExampleLang 3\n\n## Other\nx\n"


def make_home(tmp_path: Path, onboarded: bool | None = False) -> Path:
    """A home from the real templates (fake person). `onboarded` None removes profile.toml, as a migrated home has none."""
    where = tmp_path / "home"
    homes.init(where, activate=True)
    if onboarded is None:
        (where / "profile.toml").unlink()
    elif onboarded:
        text = (where / "profile.toml").read_text(encoding="utf-8")
        text = text.replace("onboarded = false", "onboarded = true").replace("floor_amount = 0 ", "floor_amount = 40000 ")
        text = text.replace('period = "hour"', 'period = "year"')
        (where / "profile.toml").write_text(text, encoding="utf-8")
        (where / "notes" / "form-answers.md").write_text(FORM, encoding="utf-8")
    return where


def paths_for(tmp_path: Path, where: Path | None) -> feed.Paths:
    base = make_root(tmp_path)
    return feed.Paths(base.root, base.vault_log, where)


# --- state -------------------------------------------------------------------------------------------------------

def test_a_home_waiting_for_its_interview_is_empty_and_shows_no_template_values(tmp_path):
    built = profile.build(paths_for(tmp_path, make_home(tmp_path)))
    assert built["state"] == "empty"
    assert built["pay"]["set"] is False
    assert built["stack"]["filled"] is False  # ExampleLang and friends are the template's, not the person's
    assert built["pay_note"] == "" and built["years_note"] == ""  # the template note's sections are the fake person's
    assert [n["template"] for n in built["notes"]] == [True, True]
    assert built["home"]["active"] and built["home"]["exists"]


def test_an_onboarded_home_is_ready_and_carries_the_pay_floor_and_the_form_answers_sections(tmp_path):
    built = profile.build(paths_for(tmp_path, make_home(tmp_path, onboarded=True)))
    assert built["state"] == "ready"
    assert built["pay"] == {"set": True, "amount": "40,000", "currency": "USD", "period": "year",
                            "default_expected": "", "states_current_pay": False}
    assert built["pay_note"] == "Floor 40 USD an hour."
    assert built["years_note"] == "ExampleLang 3"
    assert built["notes"][1]["lines"] == 10 and built["notes"][1]["template"] is False


def test_a_copied_home_with_no_profile_file_is_ready_not_empty(tmp_path):
    built = profile.build(paths_for(tmp_path, make_home(tmp_path, onboarded=None)))
    assert built["state"] == "ready" and built["pay"] is None


def test_a_setup_without_a_home_reads_its_vault_notes_as_legacy(tmp_path):
    paths = paths_for(tmp_path, None)
    assert profile.build(paths)["state"] == "empty"  # no home and no applications note: a new person
    paths.vault_log.write_text("| a |\n", encoding="utf-8")
    (paths.vault_log.parent / "Job Hunt - Form Answers.md").write_text(FORM, encoding="utf-8")
    built = profile.build(paths)
    assert built["state"] == "legacy" and built["home"]["active"] is False
    assert built["pay_note"] == "Floor 40 USD an hour." and built["stack"] is None
    cv = built["notes"][0]
    assert cv["exists"] is False and cv["path"].endswith("Job Hunt - Master CV.md")


def test_a_home_made_after_the_server_started_is_shown_with_a_restart_note(tmp_path, monkeypatch):
    where = make_home(tmp_path)
    monkeypatch.setenv("JOB_HUNT_HOME", str(where))
    paths = paths_for(tmp_path, None)
    built = profile.build(paths)
    assert built["home"]["active"] and built["home"]["restart"] and built["state"] == "empty"
    paths.home = where  # the server was restarted: it reads the home itself now
    assert profile.build(paths)["home"]["restart"] is False


def test_a_note_the_person_wrote_makes_a_template_profile_ready(tmp_path):
    where = make_home(tmp_path)  # init left onboarded = false; a migrate then copied a real CV in
    (where / "notes" / "cv.md").write_text("# Sam Sample\n\nBuilt things.\n", encoding="utf-8")
    assert profile.build(paths_for(tmp_path, where))["state"] == "ready"


def test_a_legacy_setup_whose_log_moved_is_still_legacy_while_a_vault_note_exists(tmp_path):
    paths = paths_for(tmp_path, None)
    (paths.vault_log.parent / "Job Hunt - Master CV.md").write_text("# Sam Sample\n", encoding="utf-8")
    assert not paths.vault_log.exists()
    assert profile.build(paths)["state"] == "legacy"


def test_a_note_in_another_encoding_is_reported_not_a_crash(tmp_path):
    where = make_home(tmp_path, onboarded=True)
    (where / "notes" / "cv.md").write_bytes("Zašto\n".encode("cp1250"))
    built = profile.build(paths_for(tmp_path, where))
    assert built["notes"][0]["exists"] is False
    assert any("could not be read as text" in p for p in built["problems"])


def test_a_toml_table_of_the_wrong_shape_is_ignored_not_a_crash(tmp_path):
    where = make_home(tmp_path, onboarded=True)
    (where / "stack.toml").write_text('levels = "core"\nroles = [1]\nwork = 3\nyears = []\nmeta = "x"\n', encoding="utf-8")
    (where / "profile.toml").write_text('pay = "lots"\nmeta = 1\n', encoding="utf-8")
    built = profile.build(paths_for(tmp_path, where))
    assert built["stack"]["filled"] is False and built["pay"]["set"] is False


def test_a_broken_profile_file_is_reported_and_does_not_stop_the_page(tmp_path):
    where = make_home(tmp_path, onboarded=True)
    (where / "profile.toml").write_text("[pay\nbroken", encoding="utf-8")
    built = profile.build(paths_for(tmp_path, where))
    assert built["state"] == "ready" and any("profile.toml" in p for p in built["problems"])


def test_onboarding_sentence_names_the_file_and_the_checkout(tmp_path):
    paths = paths_for(tmp_path, make_home(tmp_path))
    built = profile.build(paths)
    assert built["onboarding"]["sentence"] == f"Read ONBOARDING.md in {paths.root.resolve()} and interview me."


def test_sections_stop_at_the_next_heading_of_the_same_level_and_are_found_at_two_or_three_hashes():
    text = "## Pay\nA\n### Detail\nB\n## Next\nC\n"
    assert profile.section(text, "pay") == "A\n### Detail\nB"
    assert profile.section("### Pay\nonly\n", "Pay") == "only"
    assert profile.section(text, "Missing") == ""


# --- endpoints ----------------------------------------------------------------------------------------------------

@pytest.fixture
def served(tmp_path):
    paths = paths_for(tmp_path, make_home(tmp_path, onboarded=True))
    opened: list[Path] = []
    server = BoardServer(0, paths, Store.load(paths.state), clock=lambda: NOW, opener=opened.append)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, paths, opened, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def call(url, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_profile_endpoint_serves_the_build(served):
    _, _, _, url = served
    status, body = call(url + "/api/profile")
    assert status == 200 and json.loads(body)["pay"]["amount"] == "40,000"


def test_the_profile_page_and_its_script_are_served(served):
    _, _, _, url = served
    status, html = call(url + "/profile")
    assert status == 200 and b'data-page="profile"' in html and b"https://" not in html
    assert call(url + "/home.js")[0] == 200


def test_health_says_where_the_data_lives(served):
    server, paths, _, url = served
    health = json.loads(call(url + "/api/health")[1])
    assert health["home"] == str(paths.home) and health["home_active"] is True and health["home_restart"] is False


def test_health_without_a_home_names_where_it_would_be(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_HUNT_HOME", str(tmp_path / "nowhere"))
    paths = paths_for(tmp_path, None)
    server = BoardServer(0, paths, Store.load(paths.state), clock=lambda: NOW, opener=lambda p: None)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        health = json.loads(call(f"http://127.0.0.1:{server.server_address[1]}/api/health")[1])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert health["home"] == str(tmp_path / "nowhere") and health["home_active"] is False


def test_edit_opens_the_note_through_the_opener_and_nothing_else(served):
    _, paths, opened, url = served
    status, body = call(url + "/api/open", {"what": "cv"}, JSON)
    assert status == 200 and json.loads(body)["ok"] is True
    assert opened == [paths.home / "notes" / "cv.md"]
    assert call(url + "/api/open", {"what": "home"}, JSON)[0] == 200 and opened[-1] == paths.home


def test_edit_refuses_a_path_or_an_unknown_key(served):
    _, _, opened, url = served
    for what in ("../../secret.txt", str(Path("C:/Windows/notepad.exe")), "platforms/../cv", 7):
        assert call(url + "/api/open", {"what": what}, JSON)[0] in (400, 404)
    assert call(url + "/api/open", {"other": "cv"}, JSON)[0] == 400
    assert opened == []


def test_edit_says_so_when_the_file_is_not_there_yet(served):
    _, paths, opened, url = served
    (paths.home / "stack.toml").unlink()
    status, body = call(url + "/api/open", {"what": "stack"}, JSON)
    assert status == 404 and "not there yet" in json.loads(body)["error"] and opened == []


def test_edit_that_the_system_cannot_open_names_the_file(served):
    server, paths, _, url = served

    def fail(path):
        raise OSError("no program is set for this file")

    server.opener = fail
    status, body = call(url + "/api/open", {"what": "cv"}, JSON)
    error = json.loads(body)["error"]
    assert status == 500 and "no program" in error and str(paths.home / "notes" / "cv.md") in error


def test_open_is_a_post_with_json_from_our_own_page_only(served):
    _, _, opened, url = served
    assert call(url + "/api/open", {"what": "cv"})[0] == 403  # no JSON content type
    assert call(url + "/api/open", {"what": "cv"}, {**JSON, "Origin": "http://evil.test"})[0] == 403
    assert call(url + "/api/open", {"what": "cv"}, {**JSON, "Host": "evil.test"})[0] == 403
    assert opened == []
