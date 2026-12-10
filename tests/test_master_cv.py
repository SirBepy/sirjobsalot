import re
from pathlib import Path

import pytest

from job_hunt import master_cv
from job_hunt.master_cv import MasterCvError, build, generate

SAMPLE = Path(__file__).parent / "fixtures" / "master_cv_sample.md"


def sample_text() -> str:
    return SAMPLE.read_text(encoding="utf-8")


def plain(text: str) -> str:
    return master_cv._plain(text)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def assert_only_note_facts(note: str, cv: str) -> None:
    """Every sentence of every cv.md bullet is a passage of the note (the generator adds no statement of its own).
    Cleaning only removes text, so it is checked sentence by sentence against the note as written and against the
    note with the removable clauses cut out."""
    written = _norm(plain(note))
    trimmed = plain(note)
    for clause in master_cv.CLAUSE_STRIPS:
        trimmed = clause.sub("", trimmed)
    for phrase in master_cv.DROP_PHRASES:
        trimmed = trimmed.replace(phrase, "")
    trimmed = _norm(trimmed)
    for line in cv.splitlines():
        if not line.startswith("- "):
            continue
        fact = re.sub(r"^\*\*[^*]+:\*\* ", "", line[2:])
        for sentence in re.split(r"(?<=[.!?])\s+", fact):
            s = _norm(sentence).rstrip(".")
            assert s in written or s in trimmed, "not in the note: %r (line %r)" % (sentence, line)


def test_contact_block_comes_from_the_contact_bullet():
    cv = build(sample_text())
    assert "# CV -- Alex Example" in cv
    assert "**Location:** Lakeside, Freedonia" in cv
    assert "**Email:** alex.example@example.com" in cv
    assert "**Phone:** +000 11 222 3333" in cv
    assert "**GitHub:** github.com/alexexample" in cv
    assert "**LinkedIn:** linkedin.com/in/alex-example" in cv
    # The note says the CV header moved to the new domain.
    assert "**Portfolio:** alexexample.dev" in cv


def test_portfolio_falls_back_to_the_site_in_the_contact_list():
    note = sample_text().replace(", uses alexexample.dev,", ",")
    assert "**Portfolio:** alexexample.example.org" in build(note)


def test_recent_roles_keep_their_dates_and_bullets():
    cv = build(sample_text())
    assert "### Brightwater Labs\n\nNov 2023 - present\n\n- Fleet routing platform with live dispatch." in cv
    assert "### Quillfeather Studios\n\nabout Feb - Jul 2023" in cv


def test_older_roles_are_split_into_title_dates_and_location():
    cv = build(sample_text())
    assert ("### Tidepool Software -- remote\n\n**Backend Developer**\nAug 2018 - Jan 2021\n\n"
            "- Led migrations with the platform team\n- Owned the billing service") in cv
    assert "### Lumen Works -- Porto\n\n**Android Developer**" in cv
    # No location field: the title still lands on its own line.
    assert "### Papertrail Ventures\n\n**Support Engineer**\nMar 2014 - Aug 2016" in cv


def test_free_form_older_line_is_kept_whole():
    cv = build(sample_text())
    assert "### Earlier roles\n\n- Earlier: Lab assistant (Oct 2012 - Feb 2014), Print shop (Jun - Aug 2011)" in cv


def test_wiki_links_become_plain_text_everywhere():
    cv = build(sample_text())
    assert "[[" not in cv
    assert "### Side project at Lumen Works" in cv
    assert "Everything on the old CV before Tidepool Software is accurate." in cv


def test_project_decision_lines_are_not_facts_and_are_left_out():
    cv = build(sample_text())
    assert "orbit_racer" in cv and "pocket_kiln" in cv
    assert "Wombat" not in cv


def test_builder_rules_and_open_items_do_not_reach_cv_md():
    cv = build(sample_text())
    assert "Max 2 pages" not in cv
    assert "Target level and minimum rate" not in cv
    assert "chess" not in cv  # hobbies are off the CV


def test_skills_education_languages_competitions():
    cv = build(sample_text())
    assert "- **Mobile:** Ionic, Capacitor" in cv
    assert "- **Games:** Unity, C#" in cv
    assert "CV Skills panel" not in cv
    assert "- B.Sc. in Marine Biology, Example University" in cv
    assert "- **Languages:** English and Portuguese native, Dutch conversational" in cv
    assert "- **Soft skills:** coaching, planning. Backed by: running a study group." in cv
    assert "- Attended 2 hackathons and 4 game jams." in cv


def test_additional_facts_sections_are_passed_through():
    cv = build(sample_text())
    assert "## Additional facts" in cv
    assert "### Confirmed by the owner\n" in cv
    assert "- Brightwater tests: 910 unit and widget tests across the 2 apps." in cv


def test_the_client_work_table_is_not_copied():
    # It repeats the role sections with commit counts and rows the owner left off the CV.
    cv = build(sample_text())
    assert "Client work" not in cv
    assert "| " not in cv


def test_withdrawn_claims_and_writing_rules_stay_out_but_their_replacement_stays_in():
    cv = build(sample_text())
    # Superseded: the replaced claim goes, the replacement stays.
    assert "Works alongside a colleague" not in cv
    assert "- the owner confirmed he is the sole frontend developer (\"solo dev\"). Commit check: 250 of 280 commits are his." in cv
    for leaked in ("Superseded", "accurate phrase", "must never", "not on file yet", "Mention only", "Project hunt",
                   "the owner's own CV text", "not backed", "dropped", "Never write", "Do not write", "640k", "live API"):
        assert leaked not in cv, leaked
    assert "- Orbit Racer is unreleased." in cv
    # One fixture sentence per commentary pattern in master_cv.META: each must be removed by its own alternative.
    assert "- Commentary stays out.\n" in cv
    # An abbreviation does not end a sentence, so the text after "e.g." is kept with the rest.
    assert "- Built reports (e.g. gym chains) with exports." in cv
    assert "ground up" not in cv
    # The fact next to a stripped instruction stays.
    assert "- Neither suite runs in CI." in cv
    assert "- Booking app: chat and calendar." in cv
    assert "- Led migrations with the platform team\n- Owned the billing service\n" in cv
    assert "- Lanternfish: unreleased, target March 2029." in cv


def test_an_indented_or_wrapped_bullet_is_refused_instead_of_cut_short():
    note = sample_text().replace("- Mobile: Ionic, Capacitor.", "- Mobile: Ionic, Capacitor.\n  - nested: Swift")
    with pytest.raises(MasterCvError, match="indented"):
        build(note)
    # A bullet wrapped onto a column-0 line would lose its second half just the same.
    wrapped = sample_text().replace("- Mobile: Ionic, Capacitor.", "- Mobile: Ionic,\nCapacitor.")
    with pytest.raises(MasterCvError, match="wrapped"):
        build(wrapped)


def test_the_unconfirmed_skills_flag_is_carried_over_word_for_word():
    cv = build(sample_text())
    assert "Note flag: from the old CV, [CONFIRM] he is comfortable being interviewed on each" in cv


def test_clean_fact_edge_cases():
    # Capitalised rules are caught, an abbreviation does not cut a sentence, a pure-commentary bullet vanishes.
    assert master_cv.clean_fact("Never write 'x'. Do not write y. Fact stays.") == "Fact stays."
    assert master_cv.clean_fact("Built X (e.g. never write Y here) for users.") is None
    assert master_cv.clean_fact("Built X (e.g. Y) for users. Never write Z.") == "Built X (e.g. Y) for users."
    assert master_cv.clean_fact("Used tools (e.g. React) daily. Superseded 1: Used more.") == "Used more."
    assert master_cv.clean_fact("Do not write anything.") is None
    assert master_cv.clean_fact("Fact one. Tidepool also had a search stack and an admin dashboard") == "Fact one."


def test_the_email_does_not_swallow_the_sentence_period():
    c = master_cv.parse_contact("- Alex Example, Town, Land. a@b.com. site.dev, x.org.")
    assert c["email"] == "a@b.com"


def test_output_adds_no_fact_that_is_not_in_the_note():
    note = sample_text()
    assert_only_note_facts(note, build(note))


@pytest.mark.parametrize("heading", [
    "Contact", "Role facts by client", "Selected projects", "Skills (", "Languages, soft skills",
    "Competitions", "Confirmed by the owner", "Repo-checked facts",
])
def test_a_missing_section_stops_the_run(heading):
    note = sample_text().replace("## " + heading, "## Renamed " + heading, 1)
    with pytest.raises(MasterCvError, match="no section"):
        build(note)


def test_a_note_without_an_education_line_stops_the_run():
    note = sample_text().replace("- B.Sc. in Marine Biology", "- Studied biology")
    with pytest.raises(MasterCvError, match="B.Sc."):
        build(note)


def test_a_contact_bullet_without_an_email_stops_the_run():
    note = sample_text().replace("alex.example@example.com", "no email on file")
    with pytest.raises(MasterCvError, match="email"):
        build(note)


def test_generate_writes_the_file_atomically_and_is_deterministic(tmp_path):
    out = tmp_path / "career-data" / "cv.md"
    generate(SAMPLE, out)
    first = out.read_text(encoding="utf-8")
    generate(SAMPLE, out)
    assert out.read_text(encoding="utf-8") == first
    assert first.startswith("<!-- Generated by")
    assert not list(out.parent.glob("*.tmp"))


def test_main_reports_a_bad_note_on_stderr_and_writes_nothing(tmp_path, capsys):
    bad = tmp_path / "note.md"
    bad.write_text("# nothing useful\n", encoding="utf-8")
    out = tmp_path / "cv.md"
    assert master_cv.main(["--note", str(bad), "--out", str(out)]) == 1
    assert "not written" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.skipif(not master_cv.DEFAULT_NOTE.exists(), reason="no master CV note in this home")
def test_a_real_master_cv_note_builds_and_adds_nothing_of_its_own():
    note = master_cv.DEFAULT_NOTE.read_text(encoding="utf-8")
    cv = build(note)
    assert_only_note_facts(note, cv)
    assert "[[" not in cv
    # The note's own commentary must not reach the evidence file.
    for line in cv.splitlines():
        assert not master_cv.META.search(line), line
    # An independent list, so a pattern missing from META cannot hide its own leak.
    for leaked in ("ground up", "Superseded", "Never write", "Do not write", "one line at most", "Kept as the owner said it",
                   "listed instead", "not on file yet", "accurate phrase", "must never", "Mention only"):
        assert leaked not in cv, leaked

