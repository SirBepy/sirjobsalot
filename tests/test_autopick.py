import json
from datetime import date

import pytest

from job_hunt import card
from job_hunt.autopick import main, pick
from job_hunt.board.feed import Paths

TODAY = date(2026, 12, 4)


def job(title, company, url, score=100):
    return {"title": title, "company": company, "location": "Europe", "score": score, "rank": 1,
            "sources": [{"name": "Himalayas", "url": url}]}


def row(company, role, url, status):
    return f"| 2026-12-01 | {company} | {role} | Europe | - | Himalayas | <{url}> | - | {status} |"


@pytest.fixture
def paths(tmp_path):
    p = Paths(tmp_path, tmp_path / "Applications.md")
    p.shortlists.mkdir()
    p.data.mkdir(parents=True)
    p.state.write_text(json.dumps({"version": 1, "decisions": [], "first_seen": {}}), encoding="utf-8")
    p.vault_log.write_text(card.LOG_HEADER, encoding="utf-8")
    return p


def shortlist(paths, *jobs):
    (paths.shortlists / f"{TODAY.isoformat()}.json").write_text(json.dumps(list(jobs)), encoding="utf-8")


def decide(paths, **statuses):
    entries = [{"keys": ["url:" + url], "status": status, "item": {}} for status, url in statuses.items()]
    paths.state.write_text(json.dumps({"decisions": entries}), encoding="utf-8")


def reasons(result):
    return {s["company"]: s["reason"] for s in result["skipped"]}


def test_stack_fit_jobs_are_candidates_without_any_apply_press_and_others_are_skipped(paths):
    shortlist(paths, job("Senior Flutter Developer", "Fits", "https://a.com/1"),
              job("Senior Java Engineer", "Java Co", "https://a.com/2"))
    result = pick(paths, TODAY)
    assert [c["company"] for c in result["candidates"]] == ["Fits"]
    assert reasons(result) == {"Java Co": "Java is outside the stack"}


def test_board_reject_and_later_are_never_picked_and_apply_goes_first(paths):
    shortlist(paths, job("Flutter Developer", "Top", "https://a.com/top", score=200),
              job("React Developer", "No", "https://a.com/no"),
              job("React Developer", "Wait", "https://a.com/wait"),
              job("Full Stack Developer", "Wanted", "https://a.com/yes", score=10))
    decide(paths, reject="https://a.com/no", later="https://a.com/wait", apply="https://a.com/yes")
    result = pick(paths, TODAY)
    assert [(c["company"], c["joe_picked"]) for c in result["candidates"]] == [("Wanted", True), ("Top", False)]
    assert set(reasons(result)) == {"No", "Wait"}


@pytest.mark.parametrize("status", [
    "Applied (employer form, Claude submitted 2026-12-01)",
    "Filled: external form open for the owner",
    "Check: needs a salary",
    "Blocked: Greece only",
])
def test_a_handled_job_is_not_picked_again_by_url_or_by_company_and_role(paths, status):
    long_title = "Senior React Developer " + "x" * 130
    shortlist(paths, job("React Developer", "Same Url", "https://www.a.com/1/?utm_source=api"),
              job(long_title, "Same Role", "https://other.com/new"))
    paths.vault_log.write_text("\n".join([
        card.LOG_HEADER.rstrip(),
        row("Renamed", "Other title", "https://a.com/1", status),
        row("Same Role", long_title[:120], "https://a.com/old", status),
    ]), encoding="utf-8")
    result = pick(paths, TODAY)
    assert result["candidates"] == []
    assert all(r.startswith("already in the log") for r in reasons(result).values())


def test_the_employer_link_in_a_status_counts_as_the_same_job(paths):
    shortlist(paths, job("React Developer", "Board Name", "https://employer.com/jobs/7"))
    paths.vault_log.write_text(card.LOG_HEADER + row(
        "Other", "Role", "https://a.com/1", "Applied (employer form <https://employer.com/jobs/7>)"), encoding="utf-8")
    assert pick(paths, TODAY)["candidates"] == []


def test_a_row_that_is_only_picked_stays_a_candidate(paths):
    shortlist(paths, job("React Developer", "Picked Co", "https://a.com/1"))
    paths.vault_log.write_text(card.LOG_HEADER + row(
        "Picked Co", "React Developer", "https://a.com/1", "Picked (external apply)"), encoding="utf-8")
    assert [c["company"] for c in pick(paths, TODAY)["candidates"]] == ["Picked Co"]


def test_portal_finds_go_through_the_same_rules(paths):
    paths.portal_items.write_text(json.dumps([
        {"source": "proxify", "title": "Senior Frontend Engineer", "company": "Client", "url": "https://p.com/?role=a"},
        {"source": "toptal", "title": "Front-end developers for multimodal bug-fix task review", "company": "Tasks",
         "url": "https://t.com/job/1"},
    ]), encoding="utf-8")
    result = pick(paths, TODAY)
    assert [c["source"] for c in result["candidates"]] == ["Proxify"]
    assert reasons(result) == {"Tasks": "AI training or task-review work"}


@pytest.mark.parametrize("held", ["logged", "rejected"])
def test_the_same_role_under_another_boards_link_is_held_too(paths, held):
    both = job("React Developer", "Board Name", "https://a.com/1")
    both["sources"].append({"name": "Remotive", "url": "https://b.com/2"})
    shortlist(paths, job("Frontend Developer", "Other Spelling", "https://b.com/2"), both)
    if held == "logged":
        paths.vault_log.write_text(card.LOG_HEADER + row("X", "Y", "https://a.com/1", "Applied"), encoding="utf-8")
    else:
        decide(paths, reject="https://a.com/1")
    assert pick(paths, TODAY)["candidates"] == []


def test_an_old_portal_find_is_dropped_unless_joe_pressed_apply(paths):
    paths.portal_items.write_text(json.dumps([
        {"source": "toptal", "title": "React Developer", "company": name, "url": f"https://t.com/job/{name}",
         "found_at": found} for name, found in
        [("Old", "2026-11-01T10:00:00+01:00"), ("Wanted", "2026-11-01T10:00:00+01:00"),
         ("Fresh", "2026-12-03T10:00:00+01:00")]
    ]), encoding="utf-8")
    decide(paths, apply="https://t.com/job/Wanted")
    result = pick(paths, TODAY)
    assert [c["company"] for c in result["candidates"]] == ["Wanted", "Fresh"]
    assert reasons(result) == {"Old": "portal find older than 7 days"}


@pytest.mark.parametrize("missing", ["state", "vault_log"])
def test_it_refuses_to_pick_without_the_decisions_or_the_log(paths, missing, capsys):
    shortlist(paths, job("React Developer", "Fits", "https://a.com/1"))
    getattr(paths, missing).unlink()
    code = main(["--root", str(paths.root), "--vault-log", str(paths.vault_log), "--date", TODAY.isoformat()])
    out = capsys.readouterr()
    assert code == 1 and out.out == "" and "main checkout" in out.err


def test_cli_filters_by_source_and_limits(paths, capsys):
    shortlist(paths, job("React Developer", "A", "https://weworkremotely.com/remote-jobs/a"),
              job("React Developer", "B", "https://weworkremotely.com/remote-jobs/b"),
              job("React Developer", "C", "https://himalayas.app/c"))
    code = main(["--root", str(paths.root), "--vault-log", str(paths.vault_log), "--date", TODAY.isoformat(),
                 "--source", "weworkremotely.com", "--limit", "1"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and [c["company"] for c in out["candidates"]] == ["A"]


def candidates_file(paths, *items):
    path = paths.root / "candidates.json"
    path.write_text(json.dumps(list(items)), encoding="utf-8")
    return path


def test_a_candidates_file_is_judged_alone_with_the_same_rules(paths):
    shortlist(paths, job("React Developer", "Feed Co", "https://a.com/feed"),
              job("React Developer", "Rejected Co", "https://a.com/no"))
    decide(paths, reject="https://a.com/no")
    paths.vault_log.write_text(card.LOG_HEADER + row("Sent Co", "Flutter Developer", "https://a.com/x", "Applied"),
                               encoding="utf-8")
    found = [{"title": t, "company": c, "url": f"https://justjoin.it/job-offer/{n}"} for n, (t, c) in enumerate(
        [("Flutter Developer", "New Co"), ("Flutter Developer", "Sent Co"), ("React Developer", "Rejected Co"),
         ("Java Developer", "Java Co")])]
    result = pick(paths, TODAY, candidates_file=candidates_file(paths, *found))
    assert [(c["company"], c["source"]) for c in result["candidates"]] == [("New Co", "justjoin.it")]
    assert set(reasons(result)) == {"Sent Co", "Rejected Co", "Java Co"}


@pytest.mark.parametrize("bad", [{"title": "React Developer", "url": "https://justjoin.it/job-offer/1"}, "text",
                                 {"title": "React Developer", "company": "A", "url": "justjoin.it/job-offer/1"}])
def test_a_candidate_without_title_company_and_url_stops_the_run(paths, bad, capsys):
    path = candidates_file(paths, bad)
    code = main(["--root", str(paths.root), "--vault-log", str(paths.vault_log), "--candidates", str(path)])
    out = capsys.readouterr()
    assert code == 1 and out.out == "" and "title, company and url" in out.err
