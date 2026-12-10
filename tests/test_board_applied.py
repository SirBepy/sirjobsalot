"""The Applied view's reading of the vault applications log."""

from __future__ import annotations


import pytest

from job_hunt.board import applied

HEAD = """| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
"""


def row(picked="2026-11-24", company="Acme", role="Dev", source="LinkedIn", status="Applied (Easy Apply)"):
    return f"| {picked} | {company} | {role} | Remote | - | {source} | <https://x.test/1> | light | {status} |\n"


def test_only_applied_rows_count():
    text = HEAD + row(status="Picked") + row(status="Blocked: closed") + row(status="Check: needs the owner") + row()
    assert [e["company"] for e in applied.parse(text)] == ["Acme"]


def test_the_day_is_the_last_date_in_the_status_else_the_picked_day():
    text = HEAD + row(picked="2026-11-20", status="Applied (Claude submitted 2026-11-27)") \
        + row(picked="2026-11-21", company="Beta", status="Applied (Easy Apply)")
    assert [(e["company"], e["date"]) for e in applied.parse(text)] == [("Beta", "2026-11-21"), ("Acme", "2026-11-27")]


def test_an_escaped_pipe_in_a_cell_does_not_shift_the_columns():
    text = HEAD + row(role=r"Senior Software Engineer \| Kimchi Studio", status="Applied (Easy Apply, the owner pressed Submit 2026-11-24)")
    [e] = applied.parse(text)
    assert e["role"] == "Senior Software Engineer | Kimchi Studio"
    assert e["found_on"] == "LinkedIn" and e["through"] == "LinkedIn Easy Apply" and e["date"] == "2026-11-24"


@pytest.mark.parametrize(("source", "status", "through"), [
    ("LinkedIn", "Applied (Easy Apply, Claude submitted 2026-11-27)", "LinkedIn Easy Apply"),
    ("Himalayas", "Applied (employer form jobs.stark.example, 2026-11-27)", "Employer site"),
    ("We Work Remotely", "Applied (Greenhouse job-boards.greenhouse.io, 2026-11-27)", "Employer site"),
    ("Toptal", "Applied (Toptal portal 2026-11-20)", "Toptal"),
    ("Himalayas", "Applied (through Proxify 2026-11-20)", "Proxify"),
    ("LinkedIn", "Applied (external apply on the company site)", "Employer site"),
    ("justjoin.it", "Applied (justjoin.it, Claude submitted 2026-11-27)", "justjoin.it"),
    ("Wellfound", "Applied (Wellfound, Claude submitted 2026-11-27)", "Wellfound"),
    ("justjoin.it", "Applied (employer form jobs.example.com, Claude submitted 2026-11-27)", "Employer site"),
])
def test_where_the_form_was_sent(source, status, through):
    [e] = applied.parse(HEAD + row(source=source, status=status))
    assert e["through"] == through and e["found_on"] == source


def test_lines_outside_the_table_are_ignored():
    text = "# Title\n\nSome prose | with a pipe\n" + HEAD + row() + "\n## Submitted answers\n- Applied: not a row\n"
    assert len(applied.parse(text)) == 1


def test_the_mail_suffix_never_moves_the_day_the_form_was_sent():
    [e] = applied.parse(HEAD + row(status="Applied (Easy Apply, Claude submitted 2026-11-27); Reply: negative 2026-11-30"))
    assert e["date"] == "2026-11-27" and e["reply"] == "negative" and e["reply_date"] == "2026-11-30"


def test_a_semicolon_inside_the_applied_text_is_not_a_mail_suffix():
    [e] = applied.parse(HEAD + row(status="Applied (Easy Apply, submitted 2026-11-26; React years 6)"))
    assert e["date"] == "2026-11-26" and e["reply"] == "unchecked" and e["reply_date"] is None


@pytest.mark.parametrize("state", ["waiting", "positive", "negative", "info"])
def test_each_reply_state_is_read_from_the_status(state):
    [e] = applied.parse(HEAD + row(status=f"Applied (Easy Apply, 2026-11-25); Reply: {state} 2026-11-29"))
    assert e["reply"] == state and e["reply_date"] == "2026-11-29"


def test_an_unknown_reply_word_counts_as_unchecked():
    [e] = applied.parse(HEAD + row(status="Applied (Easy Apply, 2026-11-25); Reply: maybe 2026-11-29"))
    assert e["reply"] == "unchecked"


def test_silence_is_only_waiting_however_old_the_application_is():
    entries = applied.parse(HEAD + row(status="Applied (Easy Apply, 2025-01-02); Reply: waiting"))
    [e] = entries
    assert e["reply"] == "waiting" and e["reply_date"] is None and "followup_due" not in e
    assert "follow" not in applied.counts_line(entries) and "followup_due" not in applied.reply_counts(entries)


def test_the_newest_suffix_wins_when_a_check_appended_instead_of_replacing():
    [e] = applied.parse(HEAD + row(status="Applied (Easy Apply, 2026-11-20); Reply: waiting 2026-11-23; Reply: negative 2026-11-30"))
    assert e["reply"] == "negative" and e["reply_date"] == "2026-11-30"


def test_one_impossible_date_does_not_break_the_whole_log():
    text = HEAD + row(company="Bad", status="Applied (Easy Apply, 2026-02-31); Reply: waiting") + row(company="Good")
    assert [e["company"] for e in applied.parse(text)].count("Good") == 1


def test_followed_up_date_is_kept():
    [e] = applied.parse(HEAD + row(status="Applied (Easy Apply, 2026-11-20); Reply: waiting 2026-11-23; Followed up 2026-11-28"))
    assert e["followed_up"] == "2026-11-28"


def test_reply_counts_split_answered_and_the_summary_line_reads_them():
    text = HEAD + row(company="A", status="Applied (Easy Apply, 2026-11-20); Reply: waiting 2026-11-20") \
        + row(company="B", status="Applied (Easy Apply, 2026-11-27); Reply: waiting 2026-11-27") \
        + row(company="C", status="Applied (Easy Apply, 2026-11-27); Reply: negative 2026-11-30") \
        + row(company="D", status="Applied (Easy Apply, 2026-11-27); Reply: info 2026-11-30") \
        + row(company="E", status="Applied (Easy Apply, 2026-11-27); Reply: positive 2026-11-30") \
        + row(company="F", status="Applied (Easy Apply, 2026-11-27)")
    entries = applied.parse(text)
    assert applied.reply_counts(entries) == {
        "applied": 6, "waiting": 2, "answered": 3, "positive": 1, "negative": 1, "info": 1, "unchecked": 1}
    assert applied.counts_line(entries) == ("Applied: 6 sent, 2 waiting, 3 answered (1 positive, 1 negative, 1 info), "
                                            "1 not mail-checked yet")


def test_a_missing_log_is_an_error_not_an_empty_chart(tmp_path):
    with pytest.raises(FileNotFoundError):
        applied.load(tmp_path / "nope.md")
