"""The stored employer mails and what the job panel is told about one job. Every mail and company here is made up."""

from __future__ import annotations

import json
import time
from datetime import date

import pytest

from job_hunt import followup
from job_hunt.board import dashboard, detail, jobs, postings
from job_hunt.board.store import Store
from test_board_support import NOW, make_root

TODAY = NOW.date()
HEAD = ("| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n")
ROWS = (
    "| 2026-11-10 | Acme | Frontend Dev | Remote | - | LinkedIn | <https://x.test/jobs/1> | light | "
    "Applied (Easy Apply, 2026-11-10); Reply: info 2026-11-12 |\n"
    "| 2026-11-10 | Beta | React Dev | Remote | - | Himalayas | <https://x.test/jobs/2> | - | "
    "Applied (employer form apply.beta-careers.test, 2026-11-10); Reply: waiting 2026-11-10 |\n"
    "| 2026-11-18 | Gamma | Web Dev | Remote | - | LinkedIn | <https://x.test/jobs/3> | - | "
    "Applied (Easy Apply, 2026-11-18); Reply: negative 2026-11-19 |\n"
    "| 2026-11-18 | Delta Co | Dev | Remote | - | LinkedIn | <https://x.test/jobs/4> | - | Filled: the owner presses Submit (2026-11-18) |\n"
)
ANSWERS = """
## Submitted answers

### <https://x.test/jobs/1> Acme (2026-11-10)

- Location Zagreb; years "7"; consent (privacy; terms) ticked.
- Why us: "Because; honestly."

### <https://apply.beta-careers.test/form/77/apply> (2026-11-10)

- Notice 2 weeks.

| 2026-11-19 | Echo | Dev | Remote | - | LinkedIn | <https://x.test/jobs/5> | - | Picked |
"""


CHECKED = "acme.test is the site the posting names"


def raw_mail(**over):
    base = {"id": "m1", "company": "Acme", "role": "Frontend Dev", "posting": "https://x.test/jobs/1",
            "company_domains": ["acme.test"], "received": "2026-11-12", "from": "Ana <ana@acme.test>",
            "subject": "Next step", "text": "Please pick a time: https://acme.test/book/9", "state": "info",
            "gmail_link": "https://mail.google.com/mail/u/0/#all/abc",
            "action": {"summary": "Book the intro call", "link": "https://acme.test/book/9", "checked": CHECKED,
                       "due": "2026-11-21"}}
    return {**base, **over}


@pytest.fixture
def paths(tmp_path):
    out = make_root(tmp_path, competitions=False, portal=False, shortlist=False)  # only the rows below are jobs
    out.vault_log.write_text(HEAD + ROWS + ANSWERS, encoding="utf-8")
    return out


def stored(paths, *mails, drafts=()):
    data = followup.load(paths.followup)
    followup.store_batch(data, {"mails": list(mails), "drafts": list(drafts)}, TODAY, fetch=None)
    followup.save(paths.followup, data)
    return data


def job_detail(paths, company):
    log = paths.vault_log.read_text(encoding="utf-8")
    found, _ = jobs.build(paths, Store.load(paths.state), NOW, log)
    job = next(j for j in found if j["company"] == company)
    return detail.build(paths, Store.load(paths.state), NOW, log, job["id"])


def test_a_stored_mail_keeps_its_text_action_and_scan(paths):
    data = stored(paths, raw_mail())
    kept = json.loads(paths.followup.read_text(encoding="utf-8"))["mails"]["m1"]
    assert kept["text"].startswith("Please pick") and kept["scan"]["verdict"] == "fine"
    assert kept["action"]["link"] == "https://acme.test/book/9" and data["mails"].keys() == {"m1"}


def test_storing_the_same_mail_again_replaces_it(paths):
    stored(paths, raw_mail())
    stored(paths, raw_mail(subject="Changed"))
    assert [m["subject"] for m in followup.load(paths.followup)["mails"].values()] == ["Changed"]


@pytest.mark.parametrize("change, said", [
    ({"state": "maybe"}, "state"), ({"received": "last week"}, "received"), ({"subject": ""}, "subject"),
    ({"gmail_link": "https://evil.test/mail"}, "gmail_link"), ({"company_domains": ["https://acme.test/x"]}, "bare domains"),
    ({"action": {"link": "https://acme.test"}}, "summary"),
])
def test_a_bad_entry_is_refused_and_nothing_of_its_batch_is_kept(paths, change, said):
    data = followup.load(paths.followup)
    with pytest.raises(ValueError, match=said):
        followup.store_batch(data, {"mails": [raw_mail(id="good"), raw_mail(**change)]}, TODAY, fetch=None)
    assert data["mails"] == {}


def test_looked_up_domains_are_remembered(paths):
    asked = []

    def fetch(domain):
        asked.append(domain)
        return date(2019, 5, 1) if domain == "acme.test" else None

    data = followup.load(paths.followup)
    followup.store_batch(data, {"mails": [raw_mail(), raw_mail(id="m2")]}, TODAY, fetch)
    followup.rescan(data, TODAY, fetch)
    assert asked == ["acme.test"] and data["domains"]["acme.test"]["registered"] == "2019-05-01"


def test_a_corrupt_store_is_reported_and_not_overwritten(paths, tmp_path):
    paths.followup.write_text("{broken", encoding="utf-8")
    batch = tmp_path / "batch.json"
    batch.write_text(json.dumps({"mails": [raw_mail()]}), encoding="utf-8")
    assert followup.main(["add", str(batch), "--root", str(tmp_path), "--no-lookup"]) == 1
    assert paths.followup.read_text(encoding="utf-8") == "{broken"
    assert any("unreadable" in p for p in job_detail(paths, "Acme")["problems"])


def test_the_command_stores_a_batch_and_prints_each_verdict(paths, tmp_path, capsys):
    batch = tmp_path / "batch.json"
    batch.write_text(json.dumps({"mails": [raw_mail(text="Please pay the processing fee.", action=None)]}), encoding="utf-8")
    assert followup.main(["add", str(batch), "--root", str(tmp_path), "--no-lookup"]) == 0
    assert "LIKELY SCAM: Acme, Next step" in capsys.readouterr().out


def test_the_job_detail_joins_mail_answers_and_the_next_step(paths):
    stored(paths, raw_mail())
    out = job_detail(paths, "Acme")
    assert out["sent"]["note"] == "Applied (Easy Apply, 2026-11-10)" and out["sent"]["cv"] == "light"
    [entry] = out["sent"]["answers"]
    assert [(f["label"], f["text"]) for f in entry["fields"]] == [
        (None, "Location Zagreb"), (None, 'years "7"'), (None, "consent (privacy; terms) ticked"), ("Why us", "Because; honestly.")]
    assert [m["subject"] for m in out["mails"]] == ["Next step"]
    step = out["next"]
    assert (step["kind"], step["title"], step["due"], step["verdict"]) == ("mail", "Book the intro call", "2026-11-21", "fine")
    assert step["link"]["host"] == "acme.test" and step["mail_link"].startswith("https://mail.google.com/")
    assert step["detail"] == "Asked in their mail of 12 Nov."


def test_mail_of_one_job_never_shows_on_another(paths):
    stored(paths, raw_mail())
    assert job_detail(paths, "Beta")["mails"] == []


def test_a_mail_without_a_posting_link_is_matched_by_company_and_role(paths):
    stored(paths, raw_mail(posting="", company="Beta", role="React Dev"))
    assert len(job_detail(paths, "Beta")["mails"]) == 1


def test_answers_headed_by_the_employer_form_find_the_row_that_names_its_host(paths):
    out = job_detail(paths, "Beta")
    assert [f["text"] for e in out["sent"]["answers"] for f in e["fields"]] == ["Notice 2 weeks"]
    assert job_detail(paths, "Gamma")["sent"]["answers"] == []


def test_brush_up_lines_are_listed_apart_from_what_was_sent(paths):
    note = "\n### <https://x.test/jobs/3> Gamma (2026-11-18)\n\n- Brush up: Micro-frontends: one app built from parts; each ships alone.\n"
    log = paths.vault_log.read_text(encoding="utf-8")
    paths.vault_log.write_text(log + note + "- Notice immediately.\n", encoding="utf-8")
    sent = job_detail(paths, "Gamma")["sent"]
    assert sent["brush_up"] == ["Micro-frontends: one app built from parts; each ships alone."]
    assert [f["text"] for e in sent["answers"] for f in e["fields"]] == ["Notice immediately"]
    # An entry holding only the note (a job not sent yet) shows no empty "Submitted answers" block.
    paths.vault_log.write_text(log + note, encoding="utf-8")
    sent = job_detail(paths, "Gamma")["sent"]
    assert sent["answers"] == [] and len(sent["brush_up"]) == 1
    assert job_detail(paths, "Acme")["sent"]["brush_up"] == []


def test_a_corrupt_mail_store_is_named_once_and_the_job_panel_still_opens(paths):
    paths.followup.parent.mkdir(parents=True, exist_ok=True)
    paths.followup.write_text("{nope", encoding="utf-8")
    out = job_detail(paths, "Delta Co")
    assert out["next"]["kind"] == "finish" and len(out["problems"]) == 1


def test_an_odd_stored_scan_costs_its_own_mail_and_the_job_panel_still_opens(paths):
    data = stored(paths, raw_mail())
    data["mails"]["m1"]["scan"]["reasons"] = [{"text": "no level"}]
    followup.save(paths.followup, data)
    out = job_detail(paths, "Acme")
    assert out["mails"] == [] and len(out["problems"]) == 1 and "m1" in out["problems"][0]


def test_the_static_dashboard_lists_only_the_open_needs_you_items():
    items = [{"title": "Open <one>", "detail": "Do it", "done_on": None},
             {"title": "Done one", "detail": "Was done", "done_on": "2026-12-09"}]
    page = dashboard._needs(items)
    assert "Open &lt;one&gt;" in page and "Do it" in page and "Done one" not in page
    assert "Nothing waiting on you" in dashboard._needs([])


def test_a_likely_scam_action_carries_its_verdict_and_reasons_and_never_a_button(paths):
    stored(paths, raw_mail(**{"from": "Acme HR <acme.hr@gmail.com>"}, text="Verify here: http://203.0.113.9/v",
                           action={"summary": "Verify your account", "link": "http://203.0.113.9/v", "checked": "a wrong note"}))
    step = job_detail(paths, "Acme")["next"]
    assert step["verdict"] == "scam" and step["link"] is None
    assert {"free-mail", "ip"} <= {r["code"] for r in step["reasons"]}


@pytest.mark.parametrize("checked, offered", [(CHECKED, True), (None, False), ("   ", False)])
def test_a_mail_link_is_a_button_only_once_claude_recorded_how_it_checked_it(paths, checked, offered):
    stored(paths, raw_mail(action={"summary": "Book the intro call", "link": "https://acme.test/book/9", "checked": checked}))
    step = job_detail(paths, "Acme")["next"]
    assert step["title"] == "Book the intro call" and step["verdict"] == "fine"
    assert (step["link"] and step["link"]["checked"]) == (CHECKED if offered else None)


def test_the_command_names_a_link_still_waiting_to_be_verified(paths):
    unchecked = stored(paths, raw_mail(action={"summary": "Book", "link": "https://acme.test/book/9"}))
    assert "no button: the link has no" in followup.report(list(unchecked["mails"].values()))
    assert "no button" not in followup.report(list(stored(paths, raw_mail())["mails"].values()))


def test_a_verified_link_keeps_the_warning_the_scan_gave_it(paths):
    link = "https://calendly.com/acme/intro"
    stored(paths, raw_mail(text=f"Pick a time: {link}", action={"summary": "Book", "link": link, "checked": CHECKED}))
    step = job_detail(paths, "Acme")["next"]
    assert (step["verdict"], step["link"]["host"], step["link"]["checked"]) == ("careful", "calendly.com", CHECKED)
    assert "unrelated-action" in {r["code"] for r in step["reasons"]}


def test_a_reply_draft_stands_in_for_a_link_nobody_verified(paths):
    stored(paths, raw_mail(action={"summary": "Book", "link": "https://acme.test/book/9"}), drafts=[draft()])
    step = job_detail(paths, "Acme")["next"]
    assert (step["button"], step["link"]["url"]) == ("Open the reply draft", draft()["link"])


def test_nothing_is_invented_for_a_job_with_no_stored_data(paths):
    out = job_detail(paths, "Gamma")
    assert out["posting"] == {"text": None, "source": None, "cut": False}
    assert out["mails"] == [] and out["sent"]["answers"] == [] and out["sent"]["cv"] is None


@pytest.mark.parametrize("company, kind", [("Gamma", "none"), ("Beta", "wait"), ("Delta Co", "finish"), ("Acme", "read"),
                                           ("Echo", None)])
def test_the_next_step_follows_the_job_state(paths, company, kind):
    step = job_detail(paths, company)["next"]
    assert (step and step["kind"]) == kind


def draft(posting=1, company="Acme", role="Frontend Dev", created="2026-11-19"):
    return {"posting": f"https://x.test/jobs/{posting}", "company": company, "role": role, "created": created,
            "link": "http://localhost:5190/to-send/abc"}


def test_a_draft_stored_for_a_silent_job_asks_nothing_of_joe(paths):
    stored(paths, drafts=[draft(2, "Beta", "React Dev")])
    step = job_detail(paths, "Beta")["next"]
    assert (step["kind"], step["link"]) == ("wait", None)


@pytest.mark.parametrize("action, kind", [(None, "read"), ({"summary": "Send your availability"}, "mail")])
def test_a_reply_draft_becomes_the_button_of_the_reply_it_answers(paths, action, kind):
    stored(paths, raw_mail(action=action), drafts=[draft()])
    step = job_detail(paths, "Acme")["next"]
    assert (step["kind"], step["button"], step["link"]["url"]) == (kind, "Open the reply draft", draft()["link"])


@pytest.mark.parametrize("action", [None, {"summary": "Pay the fee", "link": "https://acme.test/book/9", "checked": CHECKED}])
def test_a_likely_scam_is_offered_no_reply_draft_either(paths, action):
    stored(paths, raw_mail(text="Please pay the processing fee.", action=action), drafts=[draft()])
    step = job_detail(paths, "Acme")["next"]
    assert (step["verdict"], step["link"]) == ("scam", None)


def test_a_draft_written_before_the_newest_mail_is_not_offered_as_its_answer(paths):
    stored(paths, raw_mail(action=None), drafts=[draft(created="2026-11-01")])
    step = job_detail(paths, "Acme")["next"]
    assert (step["kind"], step["link"], step["button"]) == ("read", None, None)


def test_the_link_a_mail_asks_for_stays_the_button_over_a_reply_draft(paths):
    stored(paths, raw_mail(), drafts=[draft()])
    step = job_detail(paths, "Acme")["next"]
    assert (step["link"]["host"], step["button"]) == ("acme.test", None)


def test_a_rejection_ends_the_asking_even_when_an_older_mail_asked_for_something(paths):
    stored(paths, raw_mail(), raw_mail(id="m2", received="2026-11-15", state="negative", action=None, subject="No"))
    out = job_detail(paths, "Acme")
    assert out["next"]["kind"] == "none" and [m["subject"] for m in out["mails"]] == ["No", "Next step"]


def test_the_posting_text_saved_at_apply_time_wins_over_the_cached_listing(paths):
    cache = paths.data / "cache" / "http"
    cache.mkdir(parents=True)
    body = json.dumps({"jobs": [{"url": "https://x.test/jobs/1", "description": "&lt;p&gt;Listing text&lt;/p&gt;<ul><li>React &amp;amp; TS</li></ul>"}]})
    (cache / "a.json").write_text(json.dumps({"body": body}), encoding="utf-8")
    out = job_detail(paths, "Acme")["posting"]
    assert out["text"] == "Listing text\n\n- React & TS" and out["source"] == "from the job board's listing"
    data = followup.load(paths.followup)
    followup.save_posting(data, "https://x.test/jobs/1", "Acme", "Frontend Dev", "Saved text", TODAY)
    followup.save(paths.followup, data)
    assert job_detail(paths, "Acme")["posting"]["text"] == "Saved text"


def test_answers_of_a_neighbouring_form_stay_with_their_own_job(paths):
    with paths.vault_log.open("a", encoding="utf-8") as f:
        f.write("| 2026-11-18 | Foxtrot | Dev | Remote | - | Greenhouse | <https://x.test/jobs/6> | - | "
                "Applied (Greenhouse boards.example-ats.test/embed/job?token=111, 2026-11-18) |\n\n"
                "## Submitted answers\n\n### <https://boards.example-ats.test/embed/job?token=999> (2026-11-18)\n- Not theirs\n\n"
                "### <https://boards.example-ats.test/embed/job?token=1112> (2026-11-18)\n- Nor this\n\n"
                "### <https://[bad> Broken (2026-11-18)\n- Nothing\n\n"
                "### <https://boards.example-ats.test/embed/job?token=111> (2026-11-18)\n- Theirs\n")
    out = job_detail(paths, "Foxtrot")
    assert [f["text"] for e in out["sent"]["answers"] for f in e["fields"]] == ["Theirs"]
    assert job_detail(paths, "Acme")["sent"]["answers"]  # a malformed heading breaks no other job


def test_odd_stored_entries_are_reported_and_the_panel_still_opens(paths):
    stored(paths, raw_mail())
    data = followup.load(paths.followup)
    data["postings"]["https://x.test/jobs/1"] = "not an object"
    data["drafts"]["https://x.test/jobs/1"] = {"company": "Acme"}
    data["mails"]["m1"]["action"] = "call them"
    followup.save(paths.followup, data)
    out = job_detail(paths, "Acme")
    assert out["mails"] == [] and out["posting"]["text"] is None and len(out["problems"]) == 2


@pytest.mark.parametrize("text", ["<script " * 10000, "<li " * 20000, "<br " * 20000, "<style>" * 10000])
def test_hostile_posting_markup_is_read_quickly(text):
    started = time.perf_counter()
    postings.readable(text)
    assert time.perf_counter() - started < 1


def test_scripts_are_dropped_and_a_mentioned_tag_keeps_the_text_after_it():
    assert postings.readable("<p>A</p><script>x()</script><style>b{}</STYLE ><p>B</p>").split() == ["A", "B"]
    assert "years of work" in postings.readable("You know &lt;script&gt; tags, 5 years of work")


@pytest.mark.parametrize("bad", [{"role": None, "posting": None}, {"from": "a" * 2000 + " <a@x.test>"},
                                 {"links": [{"url": "https://acme.test", "text": 5}]},
                                 {"action": {"summary": "Open", "link": "acme.test/book"}}])
def test_a_batch_with_an_unusable_link_is_refused_with_a_message(bad):
    with pytest.raises(ValueError):
        followup.clean_mail(raw_mail(**bad))


def test_an_unknown_job_id_has_no_detail(paths):
    log = paths.vault_log.read_text(encoding="utf-8")
    assert detail.build(paths, Store.load(paths.state), NOW, log, "i" + "0" * 12) is None
