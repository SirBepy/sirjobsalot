from datetime import date

from job_hunt.sources import read_compensation, read_history

HEADER = "url\tfirst_seen\tportal\ttitle\tcompany\tstatus\tlocation\tfingerprint\tposted_at"


def test_reads_only_rows_added_on_the_day(tmp_path):
    f = tmp_path / "scan-history.tsv"
    f.write_text("\n".join([
        HEADER,
        "https://a\t2026-11-12\thimalayas-api\tReact Dev\tAcme\tadded\tEurope\tfp\t2026-11-11",
        "https://b\t2026-11-11\thimalayas-api\tOld Dev\tAcme\tadded\tEurope\tfp\t",
        "https://c\t2026-11-12\tremotive-api\tSkipped\tAcme\tskipped_title\tEurope\tfp\t",
        "https://d\t2026-11-12\tremoteok-api\t'=Formula Title\tAcme\tadded\t\tfp\t1794496373",
    ]), encoding="utf-8")
    rows = read_history(f, date(2026, 11, 12))
    assert [r.url for r in rows] == ["https://a", "https://d"]
    assert rows[0].posted == date(2026, 11, 11)
    assert rows[1].title == "=Formula Title"
    assert rows[1].posted is not None


def test_bad_dates_and_odd_line_breaks_do_not_crash_or_leak_rows(tmp_path):
    f = tmp_path / "scan-history.tsv"
    f.write_text("\n".join([
        "https://a\t2026-11-12\tremoteok-api\tReact Dev\tAcme\tadded\tEurope\tfp\t99999999999999999999",
        "https://b\t2026-11-12\tremoteok-api\tFlutter Dev\tAcme\tadded\tEurope\tfp\t20261110",
        "https://c\t2026-11-12\tremoteok-api\tVue Dev\tAcme\tadded\tEurope\tfp\t0",
    ]), encoding="utf-8")
    rows = read_history(f, date(2026, 11, 12))
    assert [r.url for r in rows] == ["https://a", "https://b", "https://c"]
    assert rows[0].posted is None
    assert rows[1].posted == date(2026, 11, 10)
    assert rows[2].posted is None


def test_missing_history_file_is_empty(tmp_path):
    assert read_history(tmp_path / "nope.tsv", date(2026, 11, 12)) == []


def test_compensation_is_the_fifth_positional_cell(tmp_path):
    f = tmp_path / "pipeline.md"
    f.write_text("\n".join([
        "# Pipeline",
        "- [ ] https://a | Acme | React Dev | Europe | €80k-110k | posted: 2026-11-10",
        "- [ ] https://b | Beta | Flutter Dev | Remote",
        "- [x] https://c | Done | Old | Remote | $1",
    ]), encoding="utf-8")
    assert read_compensation(f) == {"https://a": "€80k-110k"}
