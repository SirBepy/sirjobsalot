"""The command line: summary preview, first-run seed, startup errors."""

from __future__ import annotations

import json
from datetime import date

from job_hunt.board import cli, needs
from test_board_support import make_root


def test_summary_prints_three_board_lines_and_one_reply_line(tmp_path, capsys):
    paths = make_root(tmp_path)
    paths.vault_log.write_text(
        "| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| 2026-11-24 | Acme | Dev | Remote | - | LinkedIn | <https://x.test> | - | Applied (Easy Apply, 2026-11-24); Reply: negative 2026-11-30 |\n", encoding="utf-8")
    assert cli.main(["--summary", "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 4
    assert lines[0].startswith("Competitions: ") and lines[1].startswith("Jobs: ") and "new today" in lines[2]
    assert lines[3] == "Applied: 1 sent, 0 waiting, 1 answered (0 positive, 1 negative, 0 info)"


def _log(paths):
    paths.vault_log.write_text(
        "| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| 2026-11-01 | Oldco | Dev <b> | Remote | - | LinkedIn | <https://x.test> | - | Applied (Easy Apply, 2026-11-01); Reply: waiting |\n"
        "| 2026-11-24 | Acme | Dev | Remote | - | LinkedIn | <https://x.test> | - | Applied (Easy Apply, 2026-11-24); Reply: info 2026-11-29 |\n"
        "| 2026-11-25 | Beta | Dev | Remote | - | Toptal | <https://x.test> | - | Applied (Toptal, 2026-11-25); Reply: negative 2026-11-30 |\n", encoding="utf-8")


def test_dashboard_html_writes_a_static_page_with_counts_lines_table_and_needs_joe(tmp_path, capsys):
    paths = make_root(tmp_path)
    _log(paths)
    out = tmp_path / "out" / "d.html"
    assert cli.main(["--dashboard-html", str(out), "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "<script" not in page and "http://" not in page.replace("http://www.w3.org", "")
    assert "Generated " in page and "new today" in page
    assert "Applied: 3 sent, 1 waiting, 2 answered (0 positive, 1 negative, 1 info)" in page
    assert "follow-up" not in page.lower()
    table = page.split("Newest applications</h2>")[1]
    assert table.index("Beta") < table.index("Acme") < table.index("Oldco")  # newest first
    assert "Dev &lt;b&gt;" in page  # cell text is escaped
    assert "Nothing waiting on you." in page.split("Needs the owner</h2>")[1].split("Newest applications")[0]  # no needs-you file


def test_dashboard_counts_jobs_not_applied_to_and_says_why(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    _log(paths)
    with paths.vault_log.open("a", encoding="utf-8") as f:
        f.write("| 2026-11-25 | Wallco | Dev | Remote | - | LinkedIn | <https://x.test/w> | - | Blocked: only US residents |\n"
                "| 2026-11-25 | Formco | Dev | Remote | - | LinkedIn | <https://x.test/f> | - | Filled: press Submit |\n"
                "| 2026-11-25 | Laterco | Dev | Remote | - | LinkedIn | <https://x.test/l> | - | Picked |\n")
    out = tmp_path / "d.html"
    assert cli.main(["--dashboard-html", str(out), "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "<b>3</b><span>not applied</span>" in page and "1 waiting on you, 1 blocked, 1 not yet" in page
    passed = page.split("Newest not applied</h2>")[1]
    assert "blocked: only US residents" in passed and "Laterco" not in passed  # not handled yet is only counted
    assert "<b>Formco</b>" not in page.split("Needs the owner</h2>")[1].split("Newest applications")[0]  # only Needs you items are asked


def test_dashboard_lists_the_open_needs_you_items_and_not_the_ticked_ones(tmp_path):
    paths = make_root(tmp_path)
    _log(paths)
    needs.add(paths.needs, "open-one", date(2026, 12, 10), title="Read the Acme posting", detail="Cloudflare hid it")
    needs.add(paths.needs, "done-one", date(2026, 12, 10), title="Old chore")
    needs.set_done(paths.needs, "done-one", True, date(2026, 12, 10))
    out = tmp_path / "d.html"
    assert cli.main(["--dashboard-html", str(out), "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    section = out.read_text(encoding="utf-8").split("Needs the owner</h2>")[1].split("Newest applications")[0]
    assert "Read the Acme posting" in section and "Cloudflare hid it" in section and "Old chore" not in section


def test_dashboard_without_the_vault_note_still_writes_and_names_the_problem(tmp_path):
    paths = make_root(tmp_path)
    out = tmp_path / "d.html"
    assert cli.main(["--dashboard-html", str(out), "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "applications log is missing" in page and "No applications yet." in page


def test_push_runs_the_preview_pusher_with_the_dashboard_slug(tmp_path, monkeypatch):
    paths = make_root(tmp_path)
    _log(paths)
    calls = []
    monkeypatch.setattr(cli.dashboard.subprocess, "run", lambda cmd: calls.append(cmd) or type("R", (), {"returncode": 0})())
    out = tmp_path / "d.html"
    assert cli.main(["--dashboard-html", str(out), "--push", "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    assert calls[0][-4:] == ["--slug", "job-dashboard", "--title", "Job hunt"] and str(out) in calls[0]


def test_push_without_a_dashboard_path_is_a_usage_error(tmp_path):
    import pytest
    with pytest.raises(SystemExit):
        cli.main(["--push", "--root", str(tmp_path)])


def test_summary_without_the_vault_note_keeps_the_board_lines_and_names_the_problem(tmp_path, capsys):
    paths = make_root(tmp_path)
    assert cli.main(["--summary", "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    out = capsys.readouterr()
    assert len(out.out.strip().splitlines()) == 3 and "applications log is missing" in out.err


def test_first_run_seeds_competitions_and_never_overwrites(tmp_path, capsys):
    paths = make_root(tmp_path, competitions=False)
    assert cli.main(["--summary", "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    assert paths.competitions.exists() and json.loads(paths.competitions.read_text(encoding="utf-8"))
    paths.competitions.write_text("[]", encoding="utf-8")  # Claude's own refresh: left alone
    assert cli.seed_competitions(paths) is False
    assert paths.competitions.read_text(encoding="utf-8") == "[]"


def test_summary_reports_data_problems_on_stderr(tmp_path, capsys):
    paths = make_root(tmp_path)
    paths.competitions.write_text(json.dumps([{"name": "X", "kind": "jem"}]), encoding="utf-8")
    assert cli.main(["--summary", "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 0
    assert "problem: competitions.json item 1 (X): 'kind' must be one of hackathon, jam, grant" in capsys.readouterr().err


def test_unreadable_decisions_file_is_an_error_exit(tmp_path, capsys):
    paths = make_root(tmp_path)
    paths.state.write_text("{nope", encoding="utf-8")
    assert cli.main(["--summary", "--root", str(tmp_path), "--vault-log", str(paths.vault_log)]) == 1
    assert "decisions file" in capsys.readouterr().err
