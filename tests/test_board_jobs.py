"""The Applied table's data: every job Claude considered, applied or not applied with the reason."""

from __future__ import annotations

import json

import pytest

from job_hunt.board import applied, jobs, postings
from job_hunt.board.store import Store
from test_board_support import NOW, make_root

HEAD = "| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"


def row(company: str, role: str, url: str, status: str, source: str = "Remotive") -> str:
    return f"| 2026-11-18 | {company} | {role} | Remote | - | {source} | <{url}> | - | {status} |\n"


def built(paths, *rows: str) -> dict:
    found, problems = jobs.build(paths, Store.load(paths.state), NOW, HEAD + "".join(rows))
    assert problems == []
    return {j["company"]: j for j in found}


@pytest.mark.parametrize("status, outcome, reason", [
    ("Applied (Easy Apply, 2026-11-19)", "applied", ""),
    ("Picked", "queued", ""),
    ("Blocked: only US residents", "blocked", "only US residents"),
    ("Blocked: stack: Java backend", "skipped", "Outside your stack: Java backend"),
    ("Blocked: closed: the posting says filled", "closed", "Position filled or closed: the posting says filled"),
    ("Blocked: posting closed (checked 2026-11-27)", "closed", "Position filled or closed: posting closed (checked 2026-11-27)"),
    ("Blocked: posting is gone, the site redirects", "closed", "Position filled or closed: posting is gone, the site redirects"),
    ("Blocked: no longer in the Proxify For you list", "closed", "Position filled or closed: no longer in the Proxify For you list"),
    ("Blocked: closed", "closed", "Position filled or closed"),
    ("Blocked: one application per employer, the other role was filled", "blocked", "one application per employer, the other role was filled"),
    ("Blocked: employer posting not found; Remote US", "blocked", "employer posting not found; Remote US"),
    ("Blocked: position closed to non-EU candidates", "blocked", "position closed to non-EU candidates"),
    ("Blocked: no longer open to applicants outside the US", "blocked", "no longer open to applicants outside the US"),
    ("Check: expected salary", "check", "expected salary"),
    ("Filled: the form waits for the owner", "waiting", "the form waits for the owner"),
    ("Gone quiet", "other", "Gone quiet"),
])
def test_each_log_status_becomes_one_outcome_with_its_reason(status, outcome, reason):
    assert jobs.log_outcome(status) == (outcome, reason)


def test_a_logged_job_is_listed_once_however_many_places_found_it(tmp_path):
    paths = make_root(tmp_path)
    found = built(paths, row("Zephyr", "Senior React Developer", "https://remotive.com/jobs/react-1", "Applied (employer form, 2026-11-19)"))
    lemon = found["Zephyr"]
    assert lemon["outcome"] == "applied" and lemon["date"] == "2026-11-19" and lemon["through"] == "Employer site"
    assert lemon["board_id"] is None  # a sent application cannot be steered any more
    assert sorted(found) == ["Acme", "Beta", "Delta", "Gamma", "Zephyr"]


def test_the_applied_rows_are_exactly_the_ones_the_chart_counts(tmp_path):
    paths = make_root(tmp_path)
    log = HEAD + row("A", "Dev", "https://x.test/1", "Applied (Easy Apply, 2026-11-19)") + row("A", "Dev", "https://x.test/1", "Applied (Easy Apply, 2026-11-19)") \
        + row("B", "Dev", "https://x.test/2", "Picked")
    log += row("C", "Jam", "https://x.test/3", "Applied (employer form, 2026-11-19)", source="itch.io")
    found, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert jobs.outcome_counts(found)["applied"] == len(applied.parse(log)) == 3
    assert jobs.outcome_counts(found)["not_applied"] == len(found) - 3


def test_the_row_that_got_furthest_wins_over_an_older_picked_row(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    found = built(paths, row("Zeta", "Dev", "https://x.test/old", "Picked"), row("Zeta", "Dev", "https://x.test/new", "Blocked: needs a US address"))
    assert list(found) == ["Zeta"]
    assert (found["Zeta"]["outcome"], found["Zeta"]["reason"]) == ("blocked", "needs a US address")


@pytest.mark.parametrize("first, second", [
    ("Blocked: captcha (2026-11-18)", "Blocked: stack: Java (2026-11-19)"),
    ("Check: expected salary (2026-11-18)", "Blocked: stack: Java (2026-11-19)"),
    ("Filled: waiting for the owner", "Blocked: stack: Java"),
])
def test_the_latest_handling_of_a_posting_wins(tmp_path, first, second):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    found = built(paths, row("Zeta", "Dev", "https://x.test/1", first), row("Zeta", "Dev", "https://x.test/1", second))
    assert found["Zeta"]["reason"] == "Outside your stack: Java" + (" (2026-11-19)" if "(" in second else "")


@pytest.mark.parametrize("status, day", [
    ("Check: applications close 2027-01-15", "2026-11-18"),
    ("Blocked: permit valid before 2025-03-01", "2026-11-18"),
    ("Blocked: US only (checked 2026-11-19), closes 2027-01-15", "2026-11-19"),
    ("Check (2026-11-18): applications closed 2026-11-19", "2026-11-18"),
])
def test_a_date_the_reason_quotes_is_not_the_day_the_job_was_handled(tmp_path, status, day):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    assert built(paths, row("Zeta", "Dev", "https://x.test/1", status))["Zeta"]["date"] == day


def shortlisted(paths, company: str, title: str, url: str, **more):
    paths.shortlists.mkdir(parents=True, exist_ok=True)
    listed = [{"title": title, "company": company, "sources": [{"name": "Remotive", "url": url}], **more}]
    (paths.shortlists / "2026-11-18.json").write_text(json.dumps(listed), encoding="utf-8")


@pytest.mark.parametrize("other", ["Blocked: closed", "Picked"])
def test_a_general_page_two_rows_mention_does_not_merge_their_jobs(tmp_path, other):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    status = "Blocked: closed, see <https://x.test/careers>"
    rows = [row("Zeta", "Frontend", "https://x.test/1", status), row("Zeta", "Backend", "https://x.test/2", status),
            row("Eta", "Designer", "https://x.test/careers", other)]
    found, _ = jobs.build(paths, Store.load(paths.state), NOW, HEAD + "".join(rows))
    assert sorted((j["company"], j["role"]) for j in found) == [("Eta", "Designer"), ("Zeta", "Backend"), ("Zeta", "Frontend")]


def test_a_found_posting_does_not_join_an_employer_that_only_mentions_its_link(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    shortlisted(paths, "Eta", "Designer", "https://x.test/careers", location="Berlin")
    found = built(paths, row("Zeta", "Dev", "https://x.test/1", "Blocked: closed, see <https://x.test/careers>"))
    assert sorted(found) == ["Eta", "Zeta"] and found["Eta"]["location"] == "Berlin"


def test_a_link_belongs_to_the_job_it_is_the_posting_of_not_to_one_that_mentions_it(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    cache = paths.data / "cache" / "http"
    cache.mkdir(parents=True)
    body = {"jobs": [{"url": "https://x.test/1", "description": "We use TypeScript.", "seniority": ["Senior"]}]}
    (cache / "a.json").write_text(json.dumps({"storedAt": 0, "body": json.dumps(body)}), encoding="utf-8")
    shortlisted(paths, "Zeta", "Frontend", "https://x.test/1", location="Berlin")
    # The lowest line is indexed first and only mentions the other job's posting.
    rows = [row("Zeta", "Frontend", "https://x.test/1", "Blocked: captcha"), row("Zeta", "Frontend", "https://x.test/1", "Blocked: US only"),
            row("Zeta", "Backend", "https://x.test/2", "Blocked: closed, see <https://x.test/1>")]
    found, _ = jobs.build(paths, Store.load(paths.state), NOW, (HEAD + "".join(rows)).replace("| Remote |", "| - |"))
    assert sorted((j["role"], j["location"], j["tech"], j["levels"]) for j in found) == [
        ("Backend", "", [], []), ("Frontend", "Berlin", ["TypeScript"], ["Senior"])]


def test_the_exact_link_is_matched_before_company_and_title(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    # The lower line claims the company-plus-title identity, so only the link leads to the upper one.
    rows = [row("Zeta", "Dev", "https://x.test/1", "Blocked: closed"), row("Zeta", "Dev", "https://x.test/2", "Blocked: US only")]
    shortlisted(paths, "Zeta", "Dev", "https://x.test/1", location="Berlin")
    log = HEAD + "".join(rows).replace("| Remote |", "| - |")
    found, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    assert {j["url"]: j["location"] for j in found} == {"https://x.test/1": "Berlin", "https://x.test/2": ""}


def test_competitions_picked_on_the_board_are_not_jobs(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    found = built(paths, row("itch.io", "Some Jam", "https://example.org/jam", "Picked", source="itch.io"),
                  row("Host", "Credits Jam", "https://itch.io/jam/credits", "Picked", source="Devpost"))
    assert found == {}


def test_unlogged_jobs_say_why_nothing_was_sent(tmp_path):
    paths = make_root(tmp_path)
    found = built(paths)
    assert (found["Delta"]["outcome"], found["Delta"]["reason"]) == ("queued", "Not handled yet: no line in the applications log")
    assert found["Gamma"]["outcome"] == "skipped" and found["Gamma"]["reason"].startswith("Title outside the pick rule: ")
    assert found["Delta"]["board_id"] and found["Delta"]["decision"] is None
    assert not paths.state.exists()  # reading the table never writes the decisions file


def test_seniority_and_technologies_stay_unknown_unless_the_posting_names_them(tmp_path):
    found = built(make_root(tmp_path))
    assert found["Zephyr"]["levels"] == ["Senior"] and found["Zephyr"]["tech"] == ["React"]
    assert found["Delta"]["levels"] == [] and found["Delta"]["tech"] == []
    assert found["Beta"]["tech"] == ["Flutter"]


def test_the_cached_board_response_fills_in_what_the_title_leaves_out(tmp_path):
    paths = make_root(tmp_path)
    cache = paths.data / "cache" / "http"
    cache.mkdir(parents=True)
    body = {"jobs": [{"url": "https://remoteok.com/jobs/fe-3", "description": "<p>We use TypeScript and React. Go the extra mile.</p>", "seniority": ["Mid-level"]}]}
    (cache / "a.json").write_text(json.dumps({"storedAt": 0, "body": json.dumps(body)}), encoding="utf-8")
    (cache / "broken.json").write_text("{nope", encoding="utf-8")
    delta = built(paths)["Delta"]
    assert delta["tech"] == ["React", "TypeScript"] and delta["levels"] == ["Mid"]


@pytest.mark.parametrize("title, levels", [
    ("Senior React Developer", ["Senior"]), ("Lead / Staff Engineer", ["Lead", "Staff+"]), ("Lead Generation Specialist", []),
    ("Mid-market Account Executive", []), ("Junior Developer", ["Junior"]), ("Frontend Engineer", []),
])
def test_levels_come_from_the_words_of_the_title(title, levels):
    assert postings.levels_of(title) == levels


def test_technologies_are_not_read_from_everyday_words():
    assert postings.tech_of(["React Native developer"]) == ["React Native"]
    assert postings.tech_of([], ["We react quickly and go further, one node at a time."]) == []
    assert postings.tech_of([], ["React to incidents. Swift onboarding."]) == []
    assert postings.tech_of([], ["Our stack: React, Swift. We use Rust daily."]) == ["React", "Swift", "Rust"]
    assert postings.tech_of(["Golang / Node.js engineer"]) == ["Node.js", "Go"]


def test_a_portal_snippet_is_read_as_prose(tmp_path):
    paths = make_root(tmp_path, shortlist=False, portal=False)
    item = {"source": "toptal", "title": "Developer", "company": "Zeta", "url": "https://x.test/1", "location": "", "pay": "",
            "posted": "", "snippet": "We react quickly in a mid-sized team. TypeScript.", "found_at": "2026-11-18"}
    paths.portal_items.parent.mkdir(parents=True, exist_ok=True)
    paths.portal_items.write_text(json.dumps([item]), encoding="utf-8")
    zeta = built(paths)["Zeta"]
    assert (zeta["tech"], zeta["levels"]) == (["TypeScript"], [])


@pytest.mark.parametrize("body", [
    json.dumps({"jobs": [{"jobUrl": "https://remoteok.com/jobs/fe-3", "description": "We write Golang."}]}),
    json.dumps({"jobs": [{"url": "https://remoteok.com/jobs/fe-3", "tags": ["go"]}]}),
    "<rss><item><link>https://remoteok.com/jobs/fe-3</link><category><![CDATA[go]]></category></item></rss>",
])
def test_go_named_only_by_the_cached_response_is_kept(tmp_path, body):
    paths = make_root(tmp_path)
    cache = paths.data / "cache" / "http"
    cache.mkdir(parents=True)
    (cache / "a.json").write_text(json.dumps({"storedAt": 0, "body": body}), encoding="utf-8")
    assert built(paths)["Delta"]["tech"] == ["Go"]
