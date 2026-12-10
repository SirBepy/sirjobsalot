"""The HTTP layer, against a real server on a free loopback port."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from job_hunt.board import feed
from job_hunt.board.server import BoardServer
from job_hunt.board.store import Store
from test_board_support import NOW, make_root, names, tab_items


@pytest.fixture
def served(tmp_path):
    paths = make_root(tmp_path)
    server = BoardServer(0, paths, Store.load(paths.state), clock=lambda: NOW)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, paths, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def call(url, body=None, headers=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


JSON = {"Content-Type": "application/json"}


def test_server_binds_loopback_only(served):
    server, _, _ = served
    assert server.server_address[0] == "127.0.0.1"


def test_page_and_assets_are_served_locally(served):
    _, _, url = served
    status, html = call(url + "/")
    assert status == 200 and b"/app.js" in html
    # No CDN or external font at runtime.
    assert b"http://" not in html and b"https://" not in html
    for asset in ("/app.js", "/cards.js", "/timer.js", "/when.js", "/applied.js", "/platforms.js", "/jobs.js", "/detail.js", "/comps.js", "/ui.js",
                  "/table.js", "/multi.js", "/archive.js", "/needs.js", "/pane.js", "/board.css", "/vendor/phosphor.css", "/vendor/Phosphor.woff2", "/fonts/Inter-400.ttf",
                  "/icons/linkedin.com.png"):
        assert call(url + asset)[0] == 200, asset


def test_favicon_request_is_answered_quietly(served):
    _, _, url = served
    assert call(url + "/favicon.ico")[0] == 204


def test_static_paths_cannot_escape_the_static_folder(served):
    _, _, url = served
    assert call(url + "/..%2f..%2fcli.py")[0] == 404
    assert call(url + "/../cli.py")[0] == 404


def test_board_api_returns_the_ordered_board_without_internal_fields(served):
    _, _, url = served
    status, body = call(url + "/api/board")
    board = json.loads(body)
    assert status == 200 and names(board, "jam")[0] == "Early Cash Jam"
    assert all("_keys" not in i for i in feed.all_items(board))


def test_decision_persists_and_survives_a_server_restart(served):
    server, paths, url = served
    jam = next(i for i in tab_items(json.loads(call(url + "/api/board")[1]), "jam") if i["name"] == "Credits Jam")
    status, body = call(url + "/api/decision", {"id": jam["id"], "status": "reject"}, JSON)
    assert status == 200 and json.loads(body)["ok"] is True
    assert "Credits Jam" not in names(json.loads(call(url + "/api/board")[1]), "jam")
    assert "Credits Jam" not in names(feed.build_board(paths, Store.load(paths.state), NOW), "jam")  # a fresh process reads the file


def test_applied_api_reads_the_vault_note_fresh_on_each_request(served):
    _, paths, url = served
    head = "| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
    paths.vault_log.write_text(head + "| 2026-11-19 | Acme | Dev | Remote | - | Himalayas | <https://x.test> | - | Applied (employer form, 2026-11-19) |\n", encoding="utf-8")
    status, body = call(url + "/api/applied")
    assert status == 200
    out = json.loads(body)
    assert out["entries"] == [{"date": "2026-11-19", "company": "Acme", "role": "Dev", "found_on": "Himalayas", "through": "Employer site",
                               "reply": "unchecked", "reply_date": None, "followed_up": None}]
    assert out["counts"]["applied"] == 1 and out["counts"]["unchecked"] == 1
    with paths.vault_log.open("a", encoding="utf-8") as f:
        f.write("| 2026-11-19 | Beta | Dev | Remote | - | LinkedIn | <https://x.test/2> | - | Applied (Easy Apply, 2026-11-19) |\n")
    assert len(json.loads(call(url + "/api/applied")[1])["entries"]) == 2


def test_applied_api_asks_nothing_about_a_silent_application_however_old(served):
    _, paths, url = served  # the served clock is 2026-11-19
    head = "| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
    paths.vault_log.write_text(
        head + "| 2026-10-01 | Old | Dev | Remote | - | LinkedIn | <https://x.test> | - | Applied (Easy Apply, 2026-10-01); Reply: waiting 2026-10-01 |\n",
        encoding="utf-8")
    body = call(url + "/api/applied")[1]
    out = json.loads(body)
    assert out["counts"]["waiting"] == 1 and "steps" not in out
    assert "follow" not in json.dumps({"counts": out["counts"]})


def test_applied_api_lists_every_job_and_a_rejection_turns_its_row_into_not_applied_with_the_reason(served):
    _, paths, url = served
    head = "| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
    paths.vault_log.write_text(head + "| 2026-11-19 | Acme | Dev | Remote | - | Himalayas | <https://x.test> | - | Applied (employer form, 2026-11-19) |\n", encoding="utf-8")
    jobs_of = lambda: {(j["company"], j["role"]): j for j in json.loads(call(url + "/api/applied")[1])["jobs"]}
    before = jobs_of()
    assert before["Acme", "Dev"]["outcome"] == "applied" and before["Delta", "Frontend Engineer"]["outcome"] == "queued"
    assert call(url + "/api/decision", {"id": before["Delta", "Frontend Engineer"]["board_id"], "status": "reject"}, JSON)[0] == 200
    delta = jobs_of()["Delta", "Frontend Engineer"]
    assert (delta["outcome"], delta["reason"], delta["board_id"]) == ("skipped", "You rejected it on the board", None)


def test_job_api_serves_one_job_and_refuses_anything_else(served):
    _, paths, url = served
    head = "| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
    paths.vault_log.write_text(head + "| 2026-11-19 | Acme | Dev | Remote | - | Himalayas | <https://x.test> | - | Applied (employer form, 2026-11-19) |\n", encoding="utf-8")
    job = next(j for j in json.loads(call(url + "/api/applied")[1])["jobs"] if j["company"] == "Acme")
    status, body = call(url + "/api/job?id=" + job["id"])
    assert status == 200 and json.loads(body)["next"]["kind"] == "wait"
    assert call(url + "/api/job?id=" + "i" + "0" * 12)[0] == 404
    assert call(url + "/api/job?id=../x")[0] == 400 and call(url + "/api/job")[0] == 400
    with paths.vault_log.open("a", encoding="utf-8") as f:
        f.write("| 2026-11-19 | Formco | Dev | Remote | - | LinkedIn | <https://x.test/f> | - | Filled: press Submit |\n")
    out = json.loads(call(url + "/api/applied")[1])
    ids = {j["company"]: j["id"] for j in out["jobs"]}
    assert "steps" not in out and json.loads(call(url + "/api/job?id=" + ids["Formco"])[1])["next"]["title"] == "Finish the form"
    assert call(url + "/api/job?id=" + job["id"], headers={"Host": "evil.example"})[0] == 403


def test_applied_api_reports_a_missing_vault_note(served):
    _, _, url = served
    status, body = call(url + "/api/applied")
    assert status == 500 and "applications log is missing" in json.loads(body)["error"]


def test_apply_over_http_appends_to_the_tmp_vault_note(served):
    _, paths, url = served
    jam = next(i for i in tab_items(json.loads(call(url + "/api/board")[1]), "jam") if i["name"] == "Credits Jam")
    status, body = call(url + "/api/decision", {"id": jam["id"], "status": "apply"}, JSON)
    assert status == 200 and json.loads(body)["note"] == "added to the Applications log"
    assert "Credits Jam" in paths.vault_log.read_text(encoding="utf-8")


def test_a_foreign_host_header_is_refused(served):
    _, _, url = served
    assert call(url + "/api/board", headers={"Host": "evil.example"})[0] == 403


def test_a_cross_site_post_is_refused(served):
    _, _, url = served
    jam_id = "i" + "0" * 12
    assert call(url + "/api/decision", {"id": jam_id, "status": "reject"}, {**JSON, "Origin": "http://evil.example"})[0] == 403
    assert call(url + "/api/decision", {"id": jam_id, "status": "reject"}, {"Content-Type": "text/plain"})[0] == 403


def raw_post(url, head, body=b""):
    import socket
    port = int(url.rsplit(":", 1)[1])
    with socket.create_connection(("127.0.0.1", port), timeout=15) as s:
        s.sendall(f"POST /api/decision HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{head}\r\n".encode() + body)
        return s.recv(4096).split(b" ", 2)[1]


def test_a_refused_post_with_a_large_body_still_gets_its_403(served):
    _, _, url = served
    body = b"x" * 5000
    assert raw_post(url, f"Content-Type: text/plain\r\nContent-Length: {len(body)}\r\n", body) == b"403"


def test_a_refused_post_with_a_negative_length_does_not_hang(served):
    _, _, url = served
    assert raw_post(url, "Content-Type: text/plain\r\nContent-Length: -1\r\n") == b"403"


def test_unknown_item_and_bad_body_give_clear_errors(served):
    _, _, url = served
    status, body = call(url + "/api/decision", {"id": "i" + "0" * 12, "status": "reject"}, JSON)
    assert status == 404 and "no longer on the board" in json.loads(body)["error"]
    status, body = call(url + "/api/decision", {"id": "x", "status": "reject"}, JSON)
    assert status == 400 and "body must be JSON" in json.loads(body)["error"]


def test_bad_status_is_rejected_without_recording(served):
    _, paths, url = served
    jam = tab_items(json.loads(call(url + "/api/board")[1]), "jam")[0]
    status, body = call(url + "/api/decision", {"id": jam["id"], "status": "maybe"}, JSON)
    assert status == 400 and "body must be JSON" in json.loads(body)["error"]
    assert not paths.state.exists() or json.loads(paths.state.read_text(encoding="utf-8"))["decisions"] == []


def test_foreign_host_on_a_post_is_refused(served):
    _, _, url = served
    assert call(url + "/api/decision", {"id": "i" + "0" * 12, "status": "reject"}, {**JSON, "Host": "evil.example"})[0] == 403


def test_two_simultaneous_applies_all_land(served):
    _, paths, url = served
    jams = {i["name"]: i["id"] for i in tab_items(json.loads(call(url + "/api/board")[1]), "jam")}
    results = []
    threads = [threading.Thread(target=lambda n=n: results.append(call(url + "/api/decision", {"id": jams[n], "status": "apply"}, JSON)[0]))
               for n in ("Credits Jam", "Early Cash Jam", "No Prize Jam", "Unknown Prize Jam")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert results == [200] * 4
    rows = paths.vault_log.read_text(encoding="utf-8").splitlines()
    assert sum(r.endswith("| - | Picked |") for r in rows) == 4
