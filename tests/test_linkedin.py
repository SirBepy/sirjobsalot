import json

from job_hunt.linkedin import main, rank_candidates


def item(title, location="Remote", company="Acme", url=None):
    return {"title": title, "company": company, "location": location, "url": url or f"https://x/{title}"}


def test_frontend_flutter_react_rank_above_other_titles_and_bad_locations_drop():
    kept, dropped = rank_candidates(
        [
            item("Senior Data Engineer", "Remote (Worldwide)"),
            item("Senior Flutter Developer", "Remote (Europe)"),
            item("Senior React Engineer", "Zagreb, Croatia"),  # office job: no remote wording
            item("Senior Frontend Engineer", "Remote, United States"),
            item("Junior React Developer", "Remote"),
        ]
    )
    assert [k["title"] for k in kept][0] == "Senior Flutter Developer"
    assert [k["title"] for k in kept] == ["Senior Flutter Developer", "Senior Data Engineer"]
    assert {d["title"] for d in dropped} == {
        "Senior React Engineer",
        "Senior Frontend Engineer",
        "Junior React Developer",
    }
    assert all(d["reason"] == "rejected by rank rules" for d in dropped)


def test_linkedin_is_not_treated_as_a_remote_only_board():
    # LinkedIn lists onsite jobs too, so a bare city must not pass the way it does on a remote-only board.
    kept, dropped = rank_candidates([item("Senior React Developer", "Berlin, Germany")])
    assert kept == [] and len(dropped) == 1


def test_one_eu_country_remote_card_is_kept_unclear_but_non_eu_and_hybrid_still_drop():
    kept, dropped = rank_candidates(
        [
            item("Senior Frontend Engineer", "Spain (Remote)"),
            item("Senior React Developer", "Romania (Remote)"),
            item("Senior Flutter Developer", "United Kingdom (Remote)"),
            item("Senior React Engineer", "Lisbon, Portugal (Hybrid)"),
        ]
    )
    assert {k["title"] for k in kept} == {"Senior Frontend Engineer", "Senior React Developer"}
    assert all(k["location_clear"] is False for k in kept)
    # The card's own label is reported back, not the "Remote" the ranker scored it as.
    assert {k["location"] for k in kept} == {"Spain (Remote)", "Romania (Remote)"}
    assert all("the posting decides" in " ".join(k["reasons"]) for k in kept)
    assert {d["title"] for d in dropped} == {"Senior Flutter Developer", "Senior React Engineer"}


def test_duplicates_are_reported_as_duplicates_not_rule_drops():
    kept, dropped = rank_candidates(
        [
            item("Senior React Developer", "Remote (Europe)", url="https://x/1"),
            item("Senior React Developer (Remote)", "Remote", url="https://x/2"),
        ]
    )
    assert len(kept) == 1
    assert dropped[0]["reason"] == "duplicate of a higher-ranked candidate"


def test_cli_prints_json_and_rejects_a_bad_file(tmp_path, capsys):
    path = tmp_path / "c.json"
    path.write_text(json.dumps([item("Senior Flutter Developer", "Remote (Europe)")]), encoding="utf-8")
    assert main([str(path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["kept"][0]["tier"] == 1
    path.write_text('{"not": "a list"}', encoding="utf-8")
    assert main([str(path)]) == 2
    assert main([str(tmp_path / "missing.json")]) == 2


def test_cli_output_is_ascii_so_a_windows_pipe_cannot_garble_it(tmp_path, capsys):
    # A piped stdout uses the Windows code page; non-ASCII titles must leave as JSON escapes.
    path = tmp_path / "c.json"
    path.write_text(json.dumps([item("Senior Flutter Developer – Zagreč", "Remote (Europe)")]), encoding="utf-8")
    assert main([str(path)]) == 0
    raw = capsys.readouterr().out
    assert raw.isascii()
    assert json.loads(raw)["kept"][0]["title"] == "Senior Flutter Developer – Zagreč"
