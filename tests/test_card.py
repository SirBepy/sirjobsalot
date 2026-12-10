import json
import sys
from datetime import date

import pytest

from job_hunt import card
from job_hunt.card import CardError, SeenStore, append_to_log, job_keys, load_candidates, normalize_url, parse_ticked, pick


def job(title="Senior React Developer", company="Acme", url="https://remotive.com/jobs/1", score=100, day="2026-11-12", rank=1, **extra):
    return {"title": title, "company": company, "score": score, "date": day, "rank": rank,
            "location": "Europe", "compensation": "", "sources": [{"name": "Remotive", "url": url}], **extra}


def store(tmp_path):
    return SeenStore(tmp_path / "seen.json")


# --- URL and key identity ---------------------------------------------------------------------------------------

def test_normalize_url_ignores_tracking_case_fragment_and_trailing_slash():
    a = "https://WWW.Example.com/jobs/1/?utm_source=hn&ref=x#apply"
    assert normalize_url(a) == normalize_url("https://example.com/jobs/1")


def test_normalize_url_keeps_a_query_that_identifies_the_job():
    # Hacker News posts are told apart only by ?id=.
    assert normalize_url("https://news.ycombinator.com/item?id=1") != normalize_url("https://news.ycombinator.com/item?id=2")


def test_job_keys_match_on_company_and_title_across_different_urls():
    a = job(url="https://remotive.com/jobs/1")
    b = job(url="https://weworkremotely.com/other", title="  senior react   DEVELOPER ", company="ACME")
    assert job_keys(a) & job_keys(b)


def test_job_keys_do_not_match_two_roles_at_one_company():
    a = job(title="React Developer", url="https://x.com/1")
    b = job(title="Flutter Developer", url="https://x.com/2")
    assert not job_keys(a) & job_keys(b)


# --- seen store -------------------------------------------------------------------------------------------------

def test_a_shown_job_is_seen_whether_or_not_it_was_ticked(tmp_path):
    s = store(tmp_path)
    s.add(job(url="https://x.com/1", title="A"), date(2026, 11, 12), ticked=False)
    s.add(job(url="https://x.com/2", title="B"), date(2026, 11, 12), ticked=True)
    assert s.is_seen(job(url="https://x.com/1", title="A"))
    assert s.is_seen(job(url="https://x.com/2", title="B"))
    assert not s.is_seen(job(url="https://x.com/3", title="C"))


def test_seen_store_survives_a_save_and_load(tmp_path):
    s = store(tmp_path)
    s.add(job(), date(2026, 11, 12), ticked=True)
    s.save()
    assert SeenStore.load(s.path).is_seen(job())


def test_a_missing_seen_file_means_nothing_seen(tmp_path):
    assert SeenStore.load(tmp_path / "none.json").entries == []


def test_a_corrupt_seen_file_stops_instead_of_resetting(tmp_path):
    p = tmp_path / "seen.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(CardError, match="unreadable"):
        SeenStore.load(p)


# --- pick -------------------------------------------------------------------------------------------------------

def test_pick_takes_the_highest_scores_first(tmp_path):
    jobs = [job(title=f"J{i}", url=f"https://x.com/{i}", score=i) for i in range(10)]
    got = pick(jobs, store(tmp_path), size=3)
    assert [j["score"] for j in got] == [9, 8, 7]


def test_pick_skips_jobs_already_shown(tmp_path):
    s = store(tmp_path)
    s.add(job(title="J9", url="https://x.com/9"), date(2026, 11, 11), ticked=False)
    jobs = [job(title=f"J{i}", url=f"https://x.com/{i}", score=i) for i in range(10)]
    assert [j["title"] for j in pick(jobs, s, size=2)] == ["J8", "J7"]


def test_pick_skips_a_job_reposted_under_a_new_url(tmp_path):
    s = store(tmp_path)
    s.add(job(url="https://x.com/old"), date(2026, 11, 11), ticked=False)
    assert pick([job(url="https://other.com/new", score=500)], s) == []


def test_pick_never_shows_one_job_twice_on_the_same_card(tmp_path):
    dup_a = job(url="https://x.com/1", score=100, day="2026-11-12")
    dup_b = job(url="https://x.com/1", score=100, day="2026-11-11")
    assert len(pick([dup_a, dup_b], store(tmp_path))) == 1


def test_pick_ties_go_to_the_newer_shortlist_then_the_better_rank(tmp_path):
    old = job(title="Old", url="https://x.com/o", day="2026-11-10", rank=1)
    new_low = job(title="NewLow", url="https://x.com/nl", day="2026-11-12", rank=4)
    new_top = job(title="NewTop", url="https://x.com/nt", day="2026-11-12", rank=2)
    assert [j["title"] for j in pick([old, new_low, new_top], store(tmp_path))] == ["NewTop", "NewLow", "Old"]


def test_pick_reranks_older_shortlists_by_the_current_title_tiers(tmp_path):
    # Scored when React put any title in the top tier; today's rules rank a full-stack title below frontend.
    stale = job(title="Full Stack Engineer (React)", url="https://x.com/fs", score=115)
    frontend = job(title="Frontend Engineer", url="https://x.com/fe", score=100)
    assert [j["title"] for j in pick([stale, frontend], store(tmp_path))] == ["Frontend Engineer", "Full Stack Engineer (React)"]


def test_pick_returns_fewer_when_fewer_remain(tmp_path):
    assert len(pick([job()], store(tmp_path), size=5)) == 1


# --- candidates window ------------------------------------------------------------------------------------------

def write_list(folder, day, jobs):
    (folder / f"{day}.json").write_text(json.dumps(jobs), encoding="utf-8")


def test_candidates_cover_the_last_seven_days_including_today(tmp_path):
    write_list(tmp_path, "2026-11-14", [job(title="today")])
    write_list(tmp_path, "2026-11-08", [job(title="edge", url="https://x.com/e")])  # 6 days back: inside
    write_list(tmp_path, "2026-11-07", [job(title="old", url="https://x.com/o")])  # 7 days back: outside
    got = load_candidates(date(2026, 11, 14), days=7, shortlists=tmp_path)
    assert sorted(j["title"] for j in got) == ["edge", "today"]


def test_candidates_tolerate_days_without_a_shortlist(tmp_path):
    assert load_candidates(date(2026, 11, 14), shortlists=tmp_path) == []


# --- applications log -------------------------------------------------------------------------------------------

def test_append_creates_the_log_with_a_header_and_one_row(tmp_path):
    log = tmp_path / "Job Hunt - Applications.md"
    assert append_to_log([job(company="Zephyr", title="Senior React")], date(2026, 11, 14), log) == 1
    text = log.read_text(encoding="utf-8")
    assert "| Picked | Company | Role |" in text
    assert "| 2026-11-14 | Zephyr | Senior React | Europe | - | Remotive | <https://remotive.com/jobs/1> | - | Picked |" in text


def test_append_adds_below_existing_rows_and_keeps_them(tmp_path):
    log = tmp_path / "log.md"
    append_to_log([job(url="https://x.com/1", title="A")], date(2026, 11, 13), log)
    append_to_log([job(url="https://x.com/2", title="B")], date(2026, 11, 14), log)
    rows = [l for l in log.read_text(encoding="utf-8").splitlines() if l.endswith("| Picked |")]
    assert len(rows) == 2 and "| A |" in rows[0] and "| B |" in rows[1]


def test_append_does_not_log_the_same_posting_twice(tmp_path):
    log = tmp_path / "log.md"
    assert append_to_log([job()], date(2026, 11, 13), log) == 1
    assert append_to_log([job(url="https://remotive.com/jobs/1/?utm_source=x")], date(2026, 11, 14), log) == 0


def test_append_does_not_confuse_a_url_that_is_a_prefix_of_another(tmp_path):
    log = tmp_path / "log.md"
    append_to_log([job(url="https://x.com/jobs/12", title="A")], date(2026, 11, 13), log)
    assert append_to_log([job(url="https://x.com/jobs/1", title="B")], date(2026, 11, 14), log) == 1


def test_append_keeps_a_pipe_in_a_title_from_breaking_the_table(tmp_path):
    log = tmp_path / "log.md"
    append_to_log([job(title="Umbrella | Senior | REMOTE")], date(2026, 11, 14), log)
    row = [l for l in log.read_text(encoding="utf-8").splitlines() if "Umbrella" in l][0]
    assert row.count("|") == 10


def test_append_cuts_a_country_list_location_short(tmp_path):
    log = tmp_path / "log.md"
    append_to_log([job(location=", ".join(f"Country{i}" for i in range(80)))], date(2026, 11, 14), log)
    row = [l for l in log.read_text(encoding="utf-8").splitlines() if l.endswith("| Picked |")][0]
    assert "Country79" not in row and "... |" in row and len(row) < 400


def test_new_rows_join_the_table_even_when_the_log_ends_with_blank_lines(tmp_path):
    log = tmp_path / "log.md"
    append_to_log([job(url="https://x.com/1", title="A")], date(2026, 11, 13), log)
    log.write_text(log.read_text(encoding="utf-8") + " \n\n", encoding="utf-8")
    append_to_log([job(url="https://x.com/2", title="B")], date(2026, 11, 14), log)
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[-1].startswith("| 2026-11-14") and lines[-2].startswith("| 2026-11-13")


def test_an_lf_log_stays_lf_and_a_crlf_log_stays_crlf(tmp_path):
    lf, crlf = tmp_path / "lf.md", tmp_path / "crlf.md"
    for p in (lf, crlf):
        append_to_log([job(url="https://x.com/1", title="A")], date(2026, 11, 13), p)
    crlf.write_bytes(crlf.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    for p in (lf, crlf):
        append_to_log([job(url="https://x.com/2", title="B")], date(2026, 11, 14), p)
    assert b"\r" not in lf.read_bytes()
    raw = crlf.read_bytes()
    assert raw.count(b"\r\n") == raw.count(b"\n")


def test_pick_prints_utf8_even_when_stdout_is_a_cp1250_pipe(workspace, monkeypatch):
    import io
    write_list(workspace / "shortlists", "2026-11-14", [job(location="Finland, Åland Islands")])
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1250"))
    assert card.main(["pick", "--date", "2026-11-14"]) == 0
    sys.stdout.flush()
    assert "Åland".encode("utf-8") in raw.getvalue()


def test_append_with_nothing_ticked_leaves_the_log_alone(tmp_path):
    log = tmp_path / "log.md"
    assert append_to_log([], date(2026, 11, 14), log) == 0
    assert not log.exists()


# --- ticked parsing ---------------------------------------------------------------------------------------------

def test_parse_ticked_accepts_numbers_and_none():
    assert parse_ticked("3, 1,3", 5) == [1, 3]
    assert parse_ticked("none", 5) == []


@pytest.mark.parametrize("bad", ["0", "6", "a", "1,9", ""])
def test_parse_ticked_rejects_bad_input(bad):
    with pytest.raises(CardError):
        parse_ticked(bad, 5)


# --- pick then done, end to end ---------------------------------------------------------------------------------

@pytest.fixture
def workspace(tmp_path, monkeypatch):
    shortlists = tmp_path / "shortlists"
    shortlists.mkdir()
    state = tmp_path / "state"
    monkeypatch.setattr(card, "SHORTLISTS", shortlists)
    monkeypatch.setattr(card, "STATE_DIR", state)
    monkeypatch.setattr(card, "SEEN_FILE", state / "seen-jobs.json")
    monkeypatch.setattr(card, "PENDING_FILE", state / "card-pending.json")
    return tmp_path


def test_ticked_jobs_reach_the_log_and_no_shown_job_returns(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job(title=f"J{i}", url=f"https://x.com/{i}", score=100 - i) for i in range(8)])
    log = workspace / "log.md"

    assert card.main(["pick", "--date", "2026-11-14", "--size", "3"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert [j["title"] for j in first] == ["J0", "J1", "J2"]
    assert card.main(["done", "--card", first[0]["card"], "--ticked", "1,3", "--log", str(log)]) == 0
    capsys.readouterr()

    text = log.read_text(encoding="utf-8")
    assert "| J0 |" in text and "| J2 |" in text and "| J1 |" not in text

    assert card.main(["pick", "--date", "2026-11-14", "--size", "3"]) == 0
    second = json.loads(capsys.readouterr().out)
    assert [j["title"] for j in second] == ["J3", "J4", "J5"]  # J1 was shown but not ticked: still gone


def test_an_unanswered_card_comes_back_the_next_day(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job(title="J0", url="https://x.com/0")])
    card.main(["pick", "--date", "2026-11-14"])
    capsys.readouterr()
    # No `done`: the owner never answered.
    card.main(["pick", "--date", "2026-11-15"])
    assert [j["title"] for j in json.loads(capsys.readouterr().out)] == ["J0"]


def test_done_without_a_pending_card_fails(workspace, capsys):
    assert card.main(["done", "--card", "x", "--ticked", "none"]) == 1
    assert "no pending card" in capsys.readouterr().err


def cid(workspace):
    return json.loads((workspace / "state" / "card-pending.json").read_text(encoding="utf-8"))["card"]


def test_a_late_answer_to_an_older_card_is_not_applied_to_a_newer_one(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job(title="A", url="https://x.com/a", score=5)])
    card.main(["pick", "--date", "2026-11-14"])
    old = cid(workspace)
    write_list(workspace / "shortlists", "2026-11-15", [job(title="X", url="https://x.com/x", score=50, day="2026-11-15")])
    card.main(["pick", "--date", "2026-11-15"])
    capsys.readouterr()
    log = workspace / "log.md"
    assert card.main(["done", "--card", old, "--ticked", "1", "--log", str(log)]) == 1
    assert "not the pending card" in capsys.readouterr().err
    assert not log.exists() and not (workspace / "state" / "seen-jobs.json").exists()


def test_the_same_jobs_in_another_order_are_another_card():
    a, b = job(title="X", url="https://x.com/x"), job(title="Y", url="https://x.com/y")
    assert card.card_id_for(date(2026, 11, 14), [a, b]) != card.card_id_for(date(2026, 11, 14), [b, a])
    assert card.card_id_for(date(2026, 11, 14), [a, b]) == card.card_id_for(date(2026, 11, 14), [a, b])


def test_a_refused_done_leaves_the_newer_pending_card_untouched(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job(title="A", url="https://x.com/a", score=5)])
    card.main(["pick", "--date", "2026-11-14"])
    old = cid(workspace)
    card.main(["pick", "--date", "2026-11-15"])
    pending = workspace / "state" / "card-pending.json"
    before = pending.read_text(encoding="utf-8")
    assert card.main(["done", "--card", old, "--ticked", "1", "--log", str(workspace / "log.md")]) == 1
    assert pending.read_text(encoding="utf-8") == before


def test_done_with_a_bad_tick_changes_nothing(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job()])
    card.main(["pick", "--date", "2026-11-14"])
    capsys.readouterr()
    assert card.main(["done", "--card", cid(workspace), "--ticked", "4", "--log", str(workspace / "log.md")]) == 1
    assert not (workspace / "state" / "seen-jobs.json").exists()
    assert (workspace / "state" / "card-pending.json").exists()


# --- failure paths ----------------------------------------------------------------------------------------------

def test_a_malformed_source_url_does_not_crash_the_pick(tmp_path):
    bad = job(url="https://[bad/jobs/1", title="Bad")
    assert pick([bad], store(tmp_path))[0]["title"] == "Bad"


def test_the_company_title_key_catches_a_repost_that_differs_only_in_url_form(tmp_path):
    s = store(tmp_path)
    s.add(job(url="http://x.com/1"), date(2026, 11, 12), ticked=False)
    assert s.is_seen(job(url="https://other.com/9"))


def test_the_url_key_alone_catches_a_repost_with_a_new_title(tmp_path):
    s = store(tmp_path)
    s.add(job(title="Old title", url="https://x.com/1"), date(2026, 11, 12), ticked=False)
    assert s.is_seen(job(title="New title", company="Other", url="https://x.com/1/"))


def test_size_below_one_is_refused(tmp_path):
    with pytest.raises(CardError, match="size"):
        pick([job()], store(tmp_path), size=0)


def test_a_corrupt_shortlist_stops_with_a_clear_error(tmp_path):
    (tmp_path / "2026-11-14.json").write_text("{half", encoding="utf-8")
    with pytest.raises(CardError, match="shortlist"):
        load_candidates(date(2026, 11, 14), shortlists=tmp_path)


def test_a_url_with_angle_brackets_or_tabs_is_encoded_and_still_deduped(tmp_path):
    log = tmp_path / "log.md"
    weird = job(url="https://x.com/a\tb>c|d e")
    assert append_to_log([weird], date(2026, 11, 14), log) == 1
    assert "<https://x.com/a%09b%3Ec%7Cd%20e>" in log.read_text(encoding="utf-8")
    assert append_to_log([weird], date(2026, 11, 15), log) == 0


def test_non_ascii_whitespace_in_a_url_is_encoded_as_utf8(tmp_path):
    log = tmp_path / "log.md"
    append_to_log([job(url="https://x.com/a b")], date(2026, 11, 14), log)
    assert "<https://x.com/a%C2%A0b>" in log.read_text(encoding="utf-8")


def test_an_uppercase_scheme_is_still_found_when_deduping_the_log(tmp_path):
    log = tmp_path / "log.md"
    assert append_to_log([job(url="HTTPS://x.com/a")], date(2026, 11, 14), log) == 1
    assert append_to_log([job(url="HTTPS://x.com/a")], date(2026, 11, 15), log) == 0


def test_carriage_returns_in_a_cell_do_not_leak_into_the_row(tmp_path):
    log = tmp_path / "log.md"
    append_to_log([job(company="Ac\r\nme")], date(2026, 11, 14), log)
    assert "Ac me" in log.read_text(encoding="utf-8")


def test_a_failing_log_write_marks_nothing_shown(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job()])
    card.main(["pick", "--date", "2026-11-14"])
    capsys.readouterr()
    missing_folder = workspace / "no-such-folder" / "log.md"
    assert card.main(["done", "--card", cid(workspace), "--ticked", "1", "--log", str(missing_folder)]) == 1
    assert not (workspace / "state" / "seen-jobs.json").exists()
    assert (workspace / "state" / "card-pending.json").exists()


def test_done_twice_does_nothing_the_second_time(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job()])
    log = workspace / "log.md"
    card.main(["pick", "--date", "2026-11-14"])
    card_id = cid(workspace)
    assert card.main(["done", "--card", card_id, "--ticked", "1", "--log", str(log)]) == 0
    capsys.readouterr()
    assert card.main(["done", "--card", card_id, "--ticked", "1", "--log", str(log)]) == 1
    assert "no pending card" in capsys.readouterr().err
    assert log.read_text(encoding="utf-8").count("2026-11-14 |") == 1


def test_pick_twice_before_done_gives_the_same_card(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job(title=f"J{i}", url=f"https://x.com/{i}", score=9 - i) for i in range(3)])
    card.main(["pick", "--date", "2026-11-14", "--size", "2"])
    first = json.loads(capsys.readouterr().out)
    card.main(["pick", "--date", "2026-11-14", "--size", "2"])
    assert json.loads(capsys.readouterr().out) == first


def test_ticked_flag_is_recorded_in_the_seen_store(workspace, capsys):
    write_list(workspace / "shortlists", "2026-11-14", [job(title=f"J{i}", url=f"https://x.com/{i}", score=9 - i) for i in range(2)])
    card.main(["pick", "--date", "2026-11-14"])
    capsys.readouterr()
    card.main(["done", "--card", cid(workspace), "--ticked", "2", "--log", str(workspace / "log.md")])
    entries = json.loads((workspace / "state" / "seen-jobs.json").read_text(encoding="utf-8"))["jobs"]
    assert {e["title"]: e["ticked"] for e in entries} == {"J0": False, "J1": True}


def test_a_shortlist_jobs_own_date_wins_over_the_file_name(tmp_path):
    write_list(tmp_path, "2026-11-14", [job(day="2026-11-13")])
    assert load_candidates(date(2026, 11, 14), shortlists=tmp_path)[0]["date"] == "2026-11-13"
