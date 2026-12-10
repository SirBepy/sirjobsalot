import json
from pathlib import Path

import pytest

from job_hunt import home
from job_hunt.board import feed


def _setup_legacy(tmp_path: Path):
    """A fake vault and a fake checkout with some data, all made up."""
    vault = tmp_path / "vault"
    root = tmp_path / "repo"
    (vault).mkdir()
    (root / "career-data" / "data").mkdir(parents=True)
    (root / "shortlists").mkdir()
    (vault / "Job Hunt - Master CV.md").write_text("# CV\nfake line\n", encoding="utf-8")
    (vault / "Job Hunt - Applications.md").write_text("| a | b |\n| 1 | 2 |\n", encoding="utf-8")
    (root / "career-data" / "data" / "needs-you.json").write_text(json.dumps([{"id": "x"}, {"id": "y"}]), encoding="utf-8")
    (root / "career-data" / "data" / "seen-jobs.json").write_text(json.dumps({"a": 1, "b": 2, "c": 3}), encoding="utf-8")
    (root / "career-data" / "data" / "scan-history.tsv").write_text("engine file\n", encoding="utf-8")
    (root / "shortlists" / "2026-01-01.json").write_text("[]", encoding="utf-8")
    (root / "shortlists" / "2026-01-01.md").write_text("# list\n", encoding="utf-8")
    return vault, root


def _snapshot(*folders: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for f in folders for p in sorted(f.rglob("*")) if p.is_file()}


# --- resolution ------------------------------------------------------------------------------------------------

def test_env_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_HUNT_HOME", str(tmp_path / "mine"))
    assert home.home_dir() == tmp_path / "mine"


def test_default_home_per_platform(tmp_path, monkeypatch):
    monkeypatch.delenv("JOB_HUNT_HOME")
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(home, "_is_windows", lambda: True)
    assert home.home_dir() == tmp_path / "appdata" / "JobHunt"
    monkeypatch.setattr(home, "_is_windows", lambda: False)
    assert home.home_dir() == Path.home() / ".job-hunt"


def test_no_marker_means_legacy_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_HUNT_HOME", str(tmp_path / "h"))
    (tmp_path / "h").mkdir()  # exists, but not marked: still legacy
    root = tmp_path / "repo"
    legacy_note = tmp_path / "vault" / "Job Hunt - Master CV.md"
    assert home.active_home() is None
    assert home.data_dir(root) == root / "career-data" / "data"
    assert home.shortlists_dir(root) == root / "shortlists"
    assert home.note_path("cv", legacy_note) == legacy_note


def test_marked_home_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_HUNT_HOME", str(tmp_path / "h"))
    home.init(tmp_path / "h", activate=True)
    root = tmp_path / "repo"
    assert home.active_home() == tmp_path / "h"
    assert home.data_dir(root) == tmp_path / "h" / "data"
    assert home.shortlists_dir(root) == tmp_path / "h" / "shortlists"
    assert home.note_path("applications", Path("legacy.md")) == tmp_path / "h" / "notes" / "applications.md"


def test_module_defaults_follow_the_environment():
    # conftest.py points the home at a folder with no marker, so the old paths hold.
    from job_hunt import card, daily, master_cv
    assert card.SHORTLISTS == card.ROOT / "shortlists"
    assert card.STATE_DIR == card.ROOT / "career-data" / "data"
    assert card.DEFAULT_LOG.name == "applications.md"
    assert daily.OUT == daily.ROOT / "shortlists"
    assert master_cv.DEFAULT_NOTE.name == "cv.md"


def test_paths_without_home_are_the_old_ones(tmp_path):
    p = feed.Paths(tmp_path, tmp_path / "vault" / "Job Hunt - Applications.md")
    assert p.data == tmp_path / "career-data" / "data"
    assert p.engine_data == p.data
    assert p.shortlists == tmp_path / "shortlists"
    assert p.platforms_note == tmp_path / "vault" / "Job Hunt - Platforms.md"
    assert p.needs == p.data / "needs-you.json"


def test_paths_with_home(tmp_path):
    h = tmp_path / "h"
    p = feed.Paths(tmp_path / "repo", h / "notes" / "applications.md", h)
    assert p.data == h / "data"
    assert p.engine_data == tmp_path / "repo" / "career-data" / "data"  # scanner output never moves
    assert p.shortlists == h / "shortlists"
    assert p.platforms_note == h / "notes" / "platforms.md"
    assert p.needs == h / "data" / "needs-you.json"


def test_paths_current_uses_active_home(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_HUNT_HOME", str(tmp_path / "h"))
    assert feed.Paths.current(tmp_path / "repo").home is None
    home.init(tmp_path / "h", activate=True)
    p = feed.Paths.current(tmp_path / "repo")
    assert p.home == tmp_path / "h"
    assert p.state == tmp_path / "h" / "data" / "board-state.json"


# --- init ------------------------------------------------------------------------------------------------------

def test_init_creates_layout_and_never_overwrites(tmp_path):
    h = tmp_path / "h"
    wrote = home.init(h, activate=True)
    for name in ("profile.toml", "stack.toml", "notes/cv.md", "notes/form-answers.md", "notes/applications.md",
                 "notes/platforms.md", home.MARKER):
        assert (h / name).is_file(), name
        assert name in wrote
    for sub in ("data", "shortlists"):
        assert (h / sub).is_dir()
    (h / "notes" / "cv.md").write_text("mine", encoding="utf-8")
    assert home.init(h) == []
    assert (h / "notes" / "cv.md").read_text(encoding="utf-8") == "mine"


def test_init_never_activates_without_the_flag(tmp_path, monkeypatch):
    """A plain init on a machine with a running setup must leave the tools on their older paths."""
    h = tmp_path / "h"
    monkeypatch.setenv("JOB_HUNT_HOME", str(h))
    wrote = home.init(h)
    assert home.MARKER not in wrote and not (h / home.MARKER).exists()
    assert home.active_home() is None
    root = tmp_path / "repo"
    assert home.data_dir(root) == root / "career-data" / "data"
    assert home.shortlists_dir(root) == root / "shortlists"
    legacy = tmp_path / "vault" / "Job Hunt - Master CV.md"
    assert home.note_path("cv", legacy) == legacy
    assert feed.Paths.current(root).home is None
    # a second plain init, and the CLI without the flag, stay inactive too
    home.init(h)
    assert home.main(["--home", str(h), "init"]) == 0
    assert home.active_home() is None


def test_init_activate_flag_writes_the_marker(tmp_path, monkeypatch, capsys):
    h = tmp_path / "h"
    monkeypatch.setenv("JOB_HUNT_HOME", str(h))
    assert home.main(["--home", str(h), "init", "--activate"]) == 0
    assert home.active_home() == h
    assert "not in use yet" not in capsys.readouterr().out


def test_init_without_activate_says_it_is_not_in_use(tmp_path, capsys):
    assert home.main(["--home", str(tmp_path / "h"), "init"]) == 0
    assert "not in use yet" in capsys.readouterr().out


def test_init_activate_on_a_home_that_already_exists_adds_the_marker(tmp_path):
    h = tmp_path / "h"
    home.init(h)
    assert home.init(h, activate=True) == [home.MARKER]


def test_applications_template_carries_no_rows_that_land_in_the_real_log(tmp_path):
    """The log the board reads must start empty: a template row would count as a sent application."""
    from job_hunt.board import applied
    h = tmp_path / "h"
    home.init(h)
    text = (h / "notes" / "applications.md").read_text(encoding="utf-8")
    assert applied.parse(text) == []
    assert not [ln for ln in text.splitlines() if applied.split_row(ln)]
    assert "Example Co" not in text and "jobs.example.com" not in text
    # FRIEND-APPLY.md refuses a home whose files hold "Example" or "example.com": an untouched log must pass that check
    assert "example" not in text.lower()
    assert not any(p.name.startswith("Applications.sample") for p in h.rglob("*"))  # the worked sample is not copied


def test_applications_template_still_takes_appended_rows(tmp_path):
    """card.append_to_log adds rows at the end of the file, so the table must be the last thing in it."""
    from job_hunt import card
    from job_hunt.board import applied
    from datetime import date
    h = tmp_path / "h"
    home.init(h)
    log = h / "notes" / "applications.md"
    job = {"company": "Acme", "title": "Dev", "location": "Remote", "compensation": "", "sources": [{"name": "x", "url": "https://acme.test/1"}]}
    assert card.append_to_log([job], date(2026, 1, 2), log) == 1
    rows = [ln for ln in log.read_text(encoding="utf-8").splitlines() if applied.split_row(ln)]
    assert len(rows) == 1 and rows[0].startswith("| 2026-01-02 | Acme")


def test_init_platforms_starter_parses_empty(tmp_path):
    from job_hunt.board import platforms
    home.init(tmp_path / "h")
    assert platforms.load(tmp_path / "h" / "notes" / "platforms.md") == ([], [])


def test_init_command(tmp_path, capsys):
    assert home.main(["--home", str(tmp_path / "h"), "init"]) == 0
    assert (tmp_path / "h" / "profile.toml").is_file()
    assert "wrote:" in capsys.readouterr().out


# --- migrate ---------------------------------------------------------------------------------------------------

def test_migrate_copies_and_leaves_sources_untouched(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    before = _snapshot(vault, root)
    h = tmp_path / "h"
    items = home.migrate(h, vault, root)
    assert _snapshot(vault, root) == before
    assert (h / "notes" / "cv.md").read_text(encoding="utf-8") == "# CV\nfake line\n"
    assert json.loads((h / "data" / "needs-you.json").read_text(encoding="utf-8")) == [{"id": "x"}, {"id": "y"}]
    assert (h / "shortlists" / "2026-01-01.json").is_file() and (h / "shortlists" / "2026-01-01.md").is_file()
    assert not (h / "data" / "scan-history.tsv").exists()  # engine output stays put
    by = {i.label: i for i in items}
    assert by["data needs-you.json"].status == "copied" and by["data needs-you.json"].detail == "2 entries"
    assert by["data seen-jobs.json"].detail == "3 entries"
    assert by["note platforms"].status == "absent"
    assert not (h / home.MARKER).exists()  # copying alone never switches the tools over


def test_migrate_is_idempotent(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    h = tmp_path / "h"
    home.migrate(h, vault, root)
    again = home.migrate(h, vault, root)
    assert {i.status for i in again} <= {"same", "absent"}


def test_migrate_keeps_a_changed_copy_unless_update(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    h = tmp_path / "h"
    home.migrate(h, vault, root)
    (vault / "Job Hunt - Master CV.md").write_text("# CV\nnewer\n", encoding="utf-8")
    kept = {i.label: i.status for i in home.migrate(h, vault, root)}
    assert kept["note cv"] == "differs"
    assert "fake line" in (h / "notes" / "cv.md").read_text(encoding="utf-8")
    updated = {i.label: i.status for i in home.migrate(h, vault, root, update=True)}
    assert updated["note cv"] == "updated"
    assert "newer" in (h / "notes" / "cv.md").read_text(encoding="utf-8")


def test_migrate_dry_run_writes_nothing(tmp_path, capsys):
    vault, root = _setup_legacy(tmp_path)
    h = tmp_path / "h"
    code = home.main(["--home", str(h), "migrate", "--from-vault", str(vault), "--root", str(root), "--dry-run"])
    assert code == 0
    assert not h.exists()
    assert "would be copied" in capsys.readouterr().out


def test_migrate_activate_writes_marker(tmp_path, monkeypatch):
    vault, root = _setup_legacy(tmp_path)
    h = tmp_path / "h"
    monkeypatch.setenv("JOB_HUNT_HOME", str(h))
    home.migrate(h, vault, root, activate=True)
    assert home.active_home() == h


def test_migrate_refuses_home_inside_a_source(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    with pytest.raises(SystemExit):
        home.migrate(vault / "home", vault, root)
    with pytest.raises(SystemExit):
        home.migrate(root / "shortlists" / "h", vault, root)


def test_the_worked_sample_exists_but_is_never_read_as_a_log():
    from job_hunt.board import applied
    sample = (home.TEMPLATES / "notes" / "Applications.sample.md").read_text(encoding="utf-8")
    assert len([ln for ln in sample.splitlines() if applied.split_row(ln)]) == 3  # the rows live here, not in the template
    assert home.NOTES["applications"][2] == "Applications.md"


def test_migrate_dry_run_on_an_existing_home_changes_nothing(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    h = tmp_path / "h"
    home.migrate(h, vault, root)
    (vault / "Job Hunt - Master CV.md").write_text("# CV\nnewer\n", encoding="utf-8")
    before = _snapshot(vault, root, h)
    items = home.migrate(h, vault, root, dry_run=True, update=True, activate=True)
    assert _snapshot(vault, root, h) == before
    assert {i.label: i.status for i in items}["note cv"] == "updated"
    assert not (h / home.MARKER).exists()  # a dry run never activates


def test_migrate_never_deletes_what_the_home_already_holds(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    h = tmp_path / "h"
    home.migrate(h, vault, root)
    (h / "notes" / "extra.md").write_text("mine", encoding="utf-8")
    (vault / "Job Hunt - Master CV.md").unlink()
    home.migrate(h, vault, root, update=True)
    assert (h / "notes" / "extra.md").read_text(encoding="utf-8") == "mine"
    assert (h / "notes" / "cv.md").is_file()  # a source that vanished leaves its copy alone


def test_migrate_missing_vault_is_an_error(tmp_path):
    _vault, root = _setup_legacy(tmp_path)
    with pytest.raises(SystemExit):
        home.migrate(tmp_path / "h", tmp_path / "nope", root)


def test_board_reads_what_migrate_copied(tmp_path):
    """After migrating and activating, Paths built on the home see the same needs list."""
    from job_hunt.board import needs
    vault, root = _setup_legacy(tmp_path)
    (root / "career-data" / "data" / "needs-you.json").write_text(
        json.dumps({"items": [{"id": "n1", "title": "Do a thing", "detail": "", "url": "", "link_label": "", "caution": "",
                               "checked": "", "minutes": 5, "added_on": "2026-01-01", "done_on": ""}]}), encoding="utf-8")
    h = tmp_path / "h"
    home.migrate(h, vault, root)
    old = needs.load(feed.Paths(root).needs)
    new = needs.load(feed.Paths(root, home=h).needs)
    assert old == new and len(new[0]) == 1


def test_activate_refused_while_a_file_differs_or_a_key_note_is_missing(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    h = tmp_path / "h"
    home.migrate(h, vault, root)
    (vault / "Job Hunt - Master CV.md").write_text("changed", encoding="utf-8")
    with pytest.raises(SystemExit, match="differs"):
        home.migrate(h, vault, root, activate=True)
    assert not (h / home.MARKER).exists()
    (vault / "Job Hunt - Applications.md").unlink()
    with pytest.raises(SystemExit, match="missing"):
        home.migrate(tmp_path / "h2", vault, root, activate=True)


def test_update_refused_on_an_active_home(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    h = tmp_path / "h"
    home.migrate(h, vault, root, activate=True)
    with pytest.raises(SystemExit, match="in use"):
        home.migrate(h, vault, root, update=True)


def test_non_utf8_note_copies_and_verifies(tmp_path):
    vault, root = _setup_legacy(tmp_path)
    raw = b"# CV" + bytes([10, 255, 254]) + b" odd" + bytes([10])  # 0xFF 0xFE is not valid UTF-8
    (vault / "Job Hunt - Master CV.md").write_bytes(raw)
    h = tmp_path / "h"
    home.migrate(h, vault, root)
    assert (h / "notes" / "cv.md").read_bytes() == raw
    assert not list(h.rglob("*.tmp"))
