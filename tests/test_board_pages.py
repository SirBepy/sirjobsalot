"""The page's own logic (timer wording, rows, filters, blocks, escaping), run under node so the real files are tested."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parents[1] / "src" / "job_hunt" / "board" / "static"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

SCRIPT = """
const load = (n) => require(process.argv[1] + '/' + n + '.js');
const [T, K, W, A, P, J, C, D, R, N] = ['timer', 'cards', 'when', 'applied', 'platforms', 'jobs', 'comps', 'detail', 'archive', 'needs'].map(load);
const [kind, p] = [process.argv[2], JSON.parse(process.argv[3])];
const now = new Date(p.now || '2026-11-19T12:00:00Z');
const f = { ...J.NONE, ...(p.filters || {}) };
const out = {
  timer: () => T.text(p.item, now),
  url: () => K.safeUrl(p.url),
  span: () => W.span(p.item),
  week: () => W.isoWeek(new Date(p.date)),
  when: () => W.whenLine(p.item, now),
  series: () => A.series(p.entries, p.end, p.n),
  counts: () => A.counts(p.entries, p.today),
  apps: () => A.cell(p.entries, p.today),
  select: () => J.select(p.jobs, f).map((j) => j.company),
  tabs: () => J.tabCounts(p.jobs, f),
  summary: () => J.summary(p.key, J.options(p.jobs, f, p.key)),
  toggle: () => J.toggle(p.sel, p.value, p.offered),
  chosen: () => p.values.map((v) => J.chosen(p.sel, v)),
  clean: () => J.clean(f),
  emptynote: () => J.emptyNote(f, p.jobs),
  needfilters: () => [0, 1, 2].map((i) => J.needFilter(i)),
  head: () => J.head(p.job),
  rowclass: () => J.rowClass(p.job),
  overlay: () => {
    const put = R.create(), out = [], read = () => [{ id: 'a', archived: false }];
    const before = put.begin();
    const first = put.want('a', true, '2026-11-19');
    let jobs = read(); put.arrived(before, jobs); out.push(jobs[0].archived); // asked before the click
    put.saved('a', first);
    const after = put.begin();
    jobs = read(); put.arrived(after, jobs); out.push(jobs[0].archived); // asked after the save: the server speaks
    jobs = read(); out.push(put.arrived(before, jobs)); // an older answer arriving late is dropped
    const lost = put.want('a', true, '2026-11-19'); put.failed('a', lost);
    jobs = read(); put.lay(jobs); out.push(jobs[0].archived);
    // Archive then Undo before the first save answers: neither its success nor its failure speaks for the Undo.
    const slow = put.want('a', true, '2026-11-19'); put.want('a', false, '2026-11-19'); put.saved('a', slow);
    jobs = [{ id: 'a', archived: true }]; put.arrived(put.begin(), jobs); out.push(jobs[0].archived);
    out.push(put.failed('a', slow)); jobs = [{ id: 'a', archived: true }]; put.lay(jobs); out.push(jobs[0].archived);
    // Both saves fail: the page falls back to what the server holds, not to the opposite of the last click.
    const both = R.create(), one = both.want('a', true, 'd', false), two = both.want('a', false, 'd', true);
    both.failed('a', one); out.push(both.failed('a', two).archived);
    const half = R.create(), sent = half.want('a', true, 'd', false), back = half.want('a', false, 'd', true);
    half.saved('a', sent); out.push(half.failed('a', back).archived); // only the first reached the server
    return out;
  },
  options: () => J.options(p.jobs, f, p.key),
  needs: () => J.needsCell(p.jobs),
  needlists: () => [0, 1, 2].map((i) => J.select(p.jobs, J.needFilter(i)).map((j) => j.company)),
  row: () => J.row(p.job, p.platforms || []),
  jobpane: () => J.pane(p.job, p.platforms || []),
  next: () => D.next(p.step),
  brush: () => D.brush(p.list),
  mail: () => D.mail(p.mail),
  mailhead: () => D.mailHead(p.job, p.mails),
  sent: () => D.sent(p.job, p.sent),
  posting: () => D.posting(p.posting),
  platpane: () => P.pane(p.platforms, p.jobs),
  platcell: () => P.cell(p.platforms),
  lists: () => { const l = C.lists(p.board); return { open: l.open.map((i) => i.name), picked: l.picked.map((i) => i.name), rejected: l.rejected.map((i) => i.name), banned: l.banned, notes: l.notes }; },
  compcell: () => C.cell(p.board, now),
  comprow: () => C.row(p.item, now),
  attention: () => N.lists(p.items.map(N.shape), p.sort),
  attentionrow: () => N.row(N.shape(p.item)),
  failedtick: () => {
    // the owner un-ticks a done line and the save fails: the overlay covers it, then it goes back.
    const ticks = R.create(), item = N.shape(p.item);
    const click = ticks.want(item.id, false, 'd', item.archived);
    ticks.lay([item]);
    N.putBack(item, ticks.failed(item.id, click).archived);
    return [N.row(item), N.row({ ...item, archived_on: null }), N.empty(true), N.empty(false)];
  },
}[kind]();
process.stdout.write(JSON.stringify(out));
"""


def run(kind: str, **payload):
    done = subprocess.run([NODE, "-e", SCRIPT, str(STATIC), kind, json.dumps(payload)], capture_output=True, text=True,
                          encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", html)).strip()


def jam(**kw):
    return {"kind": "jam", "start": "2026-11-19T20:41:07Z", "end": "2026-11-22T19:00:00Z", **kw}


def test_upcoming_item_counts_down_in_hours_minutes_seconds():
    assert run("timer", item=jam()) == "Starts in 08h 41m 07s"


def test_live_item_with_days_left_shows_days_hours_minutes():
    assert run("timer", item=jam(start="2026-11-13T10:00:00Z", end="2026-11-22T19:07:00Z")) == "Live, ends in 3d 07h 07m"


def test_ended_item_and_grant_deadline_wording():
    assert run("timer", item=jam(start="2026-11-01T10:00:00Z", end="2026-11-05T10:00:00Z")) == "Ended"
    assert run("timer", item={"kind": "grant", "end": "2026-11-20T12:00:00Z"}) == "Deadline in 1d 00h 00m"


def test_undated_item_says_dates_not_a_number():
    assert run("timer", item={"kind": "hackathon", "start": None, "end": None}) == "Dates"


def test_javascript_links_are_replaced():
    assert run("url", url="javascript:alert(1)") == "#"
    assert run("url", url="https://itch.io/jam/x") == "https://itch.io/jam/x"


def test_card_dates_name_weekday_and_iso_week_for_start_and_end():
    # Local midnight-free noon times so the weekday holds in any timezone the test runs in.
    span = run("span", item=jam(start="2026-12-04T12:00:00", end="2026-12-06T12:00:00"))
    assert [label for label, _ in span] == ["Starts", "Ends"]
    assert span[0][1].startswith("Fri 4 Dec, week 49") and span[1][1].startswith("Sun 6 Dec, week 49")


def test_grant_card_shows_only_its_deadline_and_undated_items_show_none():
    grant = run("span", item={"kind": "grant", "end": "2026-12-04T12:00:00"})
    assert len(grant) == 1 and grant[0][0] == "Deadline" and "week 49" in grant[0][1]
    assert run("span", item={"kind": "hackathon", "start": None, "end": None}) == []


def test_iso_week_matches_the_calendar_across_a_year_boundary():
    assert run("week", date="2026-12-04T12:00:00") == 49
    assert run("week", date="2027-01-01T12:00:00") == 53
    assert run("week", date="2026-12-31T12:00:00") == 53


def test_detail_sentence_says_starts_in_n_days_and_ends_in_n_days():
    item = jam(start="2026-12-01T12:00:00", end="2026-12-04T12:00:00")
    line = run("when", item=item, now="2026-11-19T12:00:00")
    assert "Starts in <b>12 days</b>" in line and "ends in <b>15 days</b>" in line and "3 days in total" in line


# Competitions

def comp(name="Jam", **kw):
    return {"id": name, "name": name, "kind": "jam", "prize_state": "prize", "prize": "$10", "prize_items": ["$10"], "prize_note": None,
            "ai_rule": "allowed", "ai_quote": "AI is fine", "eligibility": "Open", "in_person": False, "city": None, "host": "Host",
            "start": "2026-11-20T12:00:00Z", "end": "2026-12-20T12:00:00Z", "note": None, "url": "https://itch.io/jam/x",
            "source": "itch.io", "checked_on": "2026-11-19", "decision": None, "new_today": False, **kw}


def board(tabs=(), decided=()):
    return {"areas": [{"key": "comp", "tabs": [{"key": "jam", "label": "Game jams", "items": list(items), "notes": list(notes)}
                                               for items, notes in tabs]}], "decided": list(decided)}


def line(**kw):
    return run("comprow", item=comp(**kw)).split('<div class="fold">')[0]


def test_online_event_carries_no_location_tag_and_in_person_is_tagged_with_its_city():
    assert "In person" not in line() and "Online" not in line()
    assert "In person, Zadar" in line(in_person=True, city="Zadar")


def test_no_prize_and_unknown_prize_differ_and_unknown_is_flagged():
    none = line(prize_state="none", prize=None)
    unknown = line(prize_state="unknown", prize=None)
    assert "No prize" in none and "check the page" not in none
    assert "Prize unknown, check the page" in unknown and "not checked yet" not in unknown.lower()


def test_each_ai_rule_is_named_and_unknown_is_flagged():
    labels = {r: line(ai_rule=r) for r in ("allowed", "encouraged", "banned", "unknown")}
    assert "AI allowed" in labels["allowed"] and "AI encouraged" in labels["encouraged"] and "AI banned" in labels["banned"]
    assert "AI rule unknown, check the page" in labels["unknown"]


def test_missing_eligibility_is_flagged_without_opening_the_competition():
    assert "Eligibility not stated, check the page" in line(eligibility=None)


def test_competition_text_from_a_data_file_is_escaped_and_its_link_checked():
    html = run("comprow", item=comp(name="<b>Evil</b>", prize="<img src=x onerror=alert(1)>", prize_items=["<img src=y>"],
                                    ai_quote="<script>x</script>", url="javascript:alert(1)"))
    assert "<img" not in html and "<script" not in html and "<b>Evil</b>" not in html and "javascript:" not in html
    assert "&lt;img" in html


def test_an_open_competition_keeps_its_buttons_and_an_answered_one_only_says_the_answer():
    assert 'data-s="apply"' in run("comprow", item=comp())
    picked = run("comprow", item=comp(decision="apply"))
    assert "You picked this one." in picked and "data-s=" not in picked


def test_the_competition_line_marks_a_close_end_and_the_detail_holds_calendar_and_timer():
    near = line(end="2026-11-22T12:00:00Z")
    assert 'class="due soon"' in near and "ends 22 Nov" in near
    assert 'class="due"' in line()
    html = run("comprow", item=comp(end="2026-11-22T12:00:00Z"))
    assert 'class="cals"' in html and 'class="tv" data-id="Jam"' in html and "Who may join" in html


def months(**kw):
    html = run("comprow", item=comp(**kw), now="2026-12-04T12:00:00")
    return re.findall(r"<h4>([^<]+)</h4>", html)


def test_the_calendar_keeps_the_event_in_view_however_far_off_or_long_running():
    soon = months(start="2027-01-10T12:00:00", end="2027-01-12T12:00:00")
    assert soon == ["December 2026", "January 2027"]
    far = months(start="2027-04-10T12:00:00", end="2027-04-12T12:00:00")
    assert far == ["April 2027"]
    long_running = months(start="2026-07-01T12:00:00", end="2027-03-01T12:00:00")
    assert long_running == ["December 2026", "January 2027", "February 2027"]


def test_the_countdown_carries_the_wording_it_was_drawn_with_so_the_page_sees_when_it_changes():
    assert 'class="tv" data-id="Jam" data-label="Starts in"' in run("comprow", item=comp(), now="2026-11-19T12:00:00Z")


def test_competitions_from_every_kind_are_listed_once_prizes_first_then_by_date():
    data = board(
        tabs=[([comp("Late prize", start="2026-12-10T12:00:00Z"), comp("Free", prize_state="none")], ["2 hidden: they ended"]),
              ([comp("Unsure", prize_state="unknown", ai_rule="banned"), comp("Early prize", start="2026-11-20T12:00:00Z")], [])],
        decided=[comp("Yes", decision="apply"), comp("No", decision="reject")],
    )
    got = run("lists", board=data)
    assert got["open"] == ["Early prize", "Late prize", "Unsure", "Free"]
    assert got["picked"] == ["Yes"] and got["rejected"] == ["No"] and got["banned"] == 1
    assert got["notes"] == ["Game jams: 2 hidden: they ended"]


def test_the_competition_block_counts_only_what_still_waits_and_names_the_next_deadline():
    data = board(tabs=[([comp("Far"), comp("Near", end="2026-11-22T12:00:00Z", ai_rule="banned")], [])],
                 decided=[comp("Yes", decision="apply"), comp("No", decision="reject"), comp("Nope", decision="reject")])
    said = text(run("compcell", board=data))
    assert "2 waiting for your decision" in said and "Next deadline in 3 days Near" in said
    assert "1 bans AI. 1 you picked, 2 rejected" in said


# Applications

ENTRIES = [
    {"date": "2026-11-24", "company": "Kimchi", "found_on": "LinkedIn", "through": "LinkedIn Easy Apply"},
    {"date": "2026-11-27", "company": "Initech", "found_on": "Himalayas", "through": "Employer site"},
    {"date": "2026-11-27", "company": "Globex", "found_on": "We Work Remotely", "through": "Employer site"},
    {"date": "2026-11-27", "company": "GemPool", "found_on": "LinkedIn", "through": "LinkedIn Easy Apply"},
    {"date": "2026-11-27", "company": "Hooli", "found_on": "LinkedIn", "through": "LinkedIn Easy Apply"},
    {"date": "2026-10-01", "company": "Old", "found_on": "Remote OK", "through": "Employer site"},
]


def test_applications_are_counted_per_day_and_channel():
    s = run("series", entries=ENTRIES, end="2026-11-27", n=5)
    assert s["labels"] == ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"]
    assert s["keys"] == ["LinkedIn", "Employer site"]
    assert s["lines"]["LinkedIn"] == [0, 1, 0, 0, 2]
    assert s["lines"]["Employer site"] == [0, 0, 0, 0, 2]
    assert s["total"] == [0, 1, 0, 0, 4]


def test_a_channel_keeps_its_place_whichever_is_busier_and_an_unnamed_route_is_other():
    entries = [{"date": "2026-11-27", "through": t} for t in ("Carrier pigeon", "Proxify", "Toptal", "Toptal", None)]
    s = run("series", entries=entries, end="2026-11-27", n=1)
    assert s["keys"] == ["Toptal", "Proxify", "Other"] and s["lines"]["Other"] == [2]


def test_applied_range_crosses_a_month_boundary_and_drops_older_days():
    s = run("series", entries=ENTRIES, end="2026-12-02", n=10)
    assert s["labels"][0] == "2026-11-23" and s["labels"][-1] == "2026-12-02"
    assert sum(s["total"]) == 5  # the October row is outside the range


def test_applied_counters_use_the_iso_week_from_monday():
    # 2026-11-27 is a Friday, so the week runs from Monday 23 November.
    assert run("counts", entries=ENTRIES, today="2026-11-27") == {"today": 4, "week": 5, "all": 6}
    assert run("counts", entries=ENTRIES, today="2026-11-30") == {"today": 0, "week": 0, "all": 6}


def test_the_applications_block_draws_fourteen_days_with_a_tooltip_per_day():
    html = run("apps", entries=ENTRIES, today="2026-11-28")
    assert html.count('class="bar"') == 14
    assert 'data-tip="27 Nov: 4 sent (2 LinkedIn, 2 Employer site)"' in html and 'data-tip="26 Nov: 0 sent"' in html
    assert "Applications per day: 5 in the last 14 days" in html and "<em>4</em>" in html
    assert "5 this week, none today" in text(html) and "15 Nov" in html and "22 Nov" in html and "Today" in html
    # The first channel is written last, so it stands on the baseline.
    day = html.split('data-tip="27 Nov')[1].split('<div class="bar"')[0]
    assert day.index("#199e70") < day.index("#3987e5")


def test_the_applications_block_stays_whole_with_nothing_sent():
    html = run("apps", entries=[], today="2026-11-28")
    assert "None in the last 14 days" in html and "NaN" not in html and "<em>" not in html


# Jobs

def job(company, **kw):
    return {"id": company, "company": company, "role": "Dev", "url": "https://x.test", "site": "LinkedIn", "sites": ["LinkedIn"],
            "location": "", "pay": "", "date": "2026-11-27", "outcome": "applied", "reason": "", "through": "Employer site",
            "reply": "waiting", "reply_date": None, "followed_up": None, "levels": [], "tech": [],
            "board_id": None, "decision": None, "archived": False, "archived_on": None, **kw}


def left(company, outcome, **kw):
    return job(company, outcome=outcome, through=None, reply=None, **kw)


REPLIED = [job("Quiet"), job("No Reply", date="2026-10-01"), job("Nope", reply="negative"), job("Ask", reply="info")]
MIXED = REPLIED + [
    left("Blockco", "blocked", reason="needs a US address", sites=["Himalayas"], levels=["Senior"], tech=["React", "TypeScript"]),
    left("Skipco", "skipped", reason="Outside your stack: Java", tech=["Java"]),
    left("Formco", "waiting", reason="Form filled"),
    left("Checkco", "check", reason="Unclear region", sites=["Himalayas", "LinkedIn"]),
]


def test_the_list_keeps_the_server_order_so_the_newest_is_first():
    assert run("select", jobs=REPLIED) == ["Quiet", "No Reply", "Nope", "Ask"]


def only(*values):
    return {"only": True, "list": list(values)}


def without(*values):
    return {"only": False, "list": list(values)}


def test_the_list_holds_applied_not_applied_or_archived_never_two():
    jobs = MIXED + [job("Away", archived=True), left("Gone", "skipped", archived=True)]
    assert run("select", jobs=jobs) == ["Quiet", "No Reply", "Nope", "Ask"]
    assert run("select", jobs=jobs, filters={"view": "not"}) == ["Blockco", "Skipco", "Formco", "Checkco"]
    assert run("select", jobs=jobs, filters={"view": "archived"}) == ["Away", "Gone"]
    assert run("tabs", jobs=jobs) == {"applied": 4, "not": 4, "archived": 2}
    assert run("tabs", jobs=jobs, filters={"site": only("Himalayas")}) == {"applied": 0, "not": 2, "archived": 0}


def test_every_drop_down_starts_with_everything_selected():
    for key in ("status", "site", "level", "tech"):
        got = run("options", jobs=MIXED, filters={"view": "not"}, key=key)
        assert got and all(o["on"] for o in got), key
    assert run("clean") is True and run("clean", filters={"view": "not"}) is True
    assert run("clean", filters={"site": only("LinkedIn")}) is False


def test_several_values_can_be_picked_at_once_and_filters_combine():
    select = lambda **f: run("select", jobs=MIXED, filters={"view": "not", **f})
    assert select(status=only("blocked", "check")) == ["Blockco", "Checkco"]
    assert select(status=without("blocked", "check")) == ["Skipco", "Formco"]
    assert select(site=only("Himalayas"), tech=only("React"), level=only("Senior")) == ["Blockco"]
    assert select(site=only("LinkedIn"), tech=only("React")) == []
    assert select(site=only("LinkedIn")) == ["Skipco", "Formco", "Checkco"]  # a job found on two sites answers to both
    assert select(level=only("unknown")) == ["Skipco", "Formco", "Checkco"]
    assert select(tech=without("Java")) == ["Blockco", "Formco", "Checkco"]
    assert select(tech=only()) == []
    assert select(q="us address") == ["Blockco"]
    assert run("select", jobs=MIXED, filters={"status": only("waiting")}) == ["Quiet", "No Reply"]  # old or new alike
    assert run("select", jobs=MIXED, filters={"status": only("info", "negative")}) == ["Nope", "Ask"]
    assert run("select", jobs=MIXED, filters={"q": "employer ask"}) == ["Ask"]


def test_unchecking_and_checking_walks_back_to_everything():
    offered = ["a", "b", "c"]
    one = run("toggle", sel=None, value="a", offered=offered)
    assert one == without("a") and run("toggle", sel=one, value="a", offered=offered) is None
    assert run("toggle", sel=only("a"), value="b", offered=offered) == only("a", "b")
    assert run("toggle", sel=only("a", "b"), value="c", offered=offered) is None


def test_a_value_that_appears_later_is_selected_after_unchecking_and_left_out_after_only():
    assert run("chosen", sel=without("a"), values=["a", "new"]) == [False, True]
    assert run("chosen", sel=only("a"), values=["a", "new"]) == [True, False]


def test_the_status_drop_down_offers_what_the_tab_holds_with_counts():
    sent = run("options", jobs=MIXED, key="status")
    assert [(o["value"], o["count"]) for o in sent] == [("info", 1), ("negative", 1), ("waiting", 2)]
    unsent = run("options", jobs=MIXED, filters={"view": "not", "site": only("Himalayas")}, key="status")
    assert [o["label"] for o in unsent] == ["Check", "Blocked"]
    kept = run("options", jobs=MIXED, filters={"view": "not", "site": only("Himalayas"), "status": without("skipped")}, key="status")
    assert {"value": "skipped", "label": "Skipped", "count": 0, "on": False} in kept


def test_drop_down_choices_carry_counts_list_unknown_last_and_never_an_all_entry():
    got = run("options", jobs=MIXED, filters={"view": "not"}, key="tech")
    assert [o["value"] for o in got] == ["Java", "React", "TypeScript", "unknown"]
    assert got[-1]["count"] == 2
    kept = run("options", jobs=MIXED, filters={"view": "not", "site": only("Himalayas"), "tech": only("Java")}, key="tech")
    assert {"value": "Java", "label": "Java", "count": 0, "on": True} in kept  # a picked value never vanishes
    assert not [o for o in got if o["label"].startswith(("All", "Any"))]


def test_a_closed_drop_down_says_what_is_left():
    said = lambda sel: run("summary", jobs=MIXED, filters={"view": "not", "tech": sel}, key="tech")
    assert said(None) == "Technology" and said(only("Java")) == "Java"
    assert said(without("Java")) == "Technology: 3 of 4" and said(only()) == "Technology: none"


def test_a_row_not_applied_to_says_why_and_every_row_offers_archive_or_restore():
    blocked = run("row", job=left("Blockco", "blocked", reason="needs a <b>US</b> address"))
    assert '<div class="because">needs a &lt;b&gt;US&lt;/b&gt; address</div>' in blocked
    assert 'data-archive="Blockco" data-to="1"' in blocked and ">Archive</button>" in blocked
    assert run("rowclass", job=left("B", "skipped")) == "row no"
    sent = run("row", job=job("Sent"))
    assert 'class="because"' not in sent and 'data-archive="Sent"' in sent and run("rowclass", job=job("Sent")) == "row"
    away = run("row", job=job("Away", archived=True))
    assert 'data-to="0"' in away and ">Restore</button>" in away
    assert "Archived 19 Nov, out of the lists" in text(run("head", job=job("Away", archived=True, archived_on="2026-11-19")))


def test_a_read_that_started_before_the_save_never_undoes_the_click():
    assert run("overlay") == [True, False, False, False, False, None, False, False, True]


def test_needs_you_counts_exactly_what_each_line_then_lists():
    jobs = MIXED + [job("Yay", reply="positive")]
    html = run("needs", jobs=jobs)
    assert [text(x) for x in re.findall(r"<button.*?</button>", html)] == [
        "2 replies to read", "1 form waiting on you", "1 to check"]
    assert run("needlists", jobs=jobs) == [["Ask", "Yay"], ["Formco"], ["Checkco"]]


def test_a_needs_you_line_with_nothing_behind_it_cannot_be_clicked():
    assert run("needs", jobs=[job("Quiet", date="2026-10-01")]).count("disabled") == 3


def test_a_row_names_its_status_in_words_and_escapes_the_log_text():
    evil = left("<b>Evil</b>", "blocked", reason="<img src=x onerror=alert(1)>", url="javascript:alert(1)", sites=["<i>x</i>"])
    html = run("row", job=evil)
    assert "<img" not in html and "<b>Evil</b>" not in html and "javascript:" not in html and "<i>x</i>" not in html
    assert "Blocked" in html and '<div class="tech"></div>' in html and "data-s=" not in html  # unknown stays empty, never guessed
    assert "Waiting for reply" in run("row", job=job("A", date="2026-10-01"))
    assert "Rejected" in run("row", job=job("A", reply="negative"))
    assert "React, Dart, Go +2" in run("row", job=job("A", tech=["React", "Dart", "Go", "Rust", "Java"]))


PLATFORMS = [
    {"name": "LinkedIn", "group": "profile", "link": "https://www.linkedin.com/in/someone", "opens": "your profile", "note": "", "icon": "/icons/linkedin.com.png"},
    {"name": "Remote OK", "group": "feed", "link": "https://remoteok.com", "opens": "the site", "note": "Read by the scanner", "icon": ""},
    {"name": "Fiverr", "group": "planned", "link": "", "opens": "the site", "note": "No account yet", "icon": ""},
    {"name": "GitHub", "group": "own", "link": "https://github.com/x", "opens": "your page", "note": "", "icon": ""},
]


def test_a_row_icon_names_its_platform_and_opens_the_profile_or_the_site():
    html = run("row", job=job("A", sites=["LinkedIn", "RemoteOK"]), platforms=PLATFORMS)
    assert 'href="https://www.linkedin.com/in/someone"' in html and 'data-tip="LinkedIn: opens your profile"' in html
    assert 'href="https://remoteok.com"' in html and 'data-tip="RemoteOK: opens the site"' in html
    assert '<img src="/icons/linkedin.com.png"' in html


def test_a_site_without_a_page_in_the_note_opens_the_posting_and_extra_sites_are_counted():
    html = run("row", job=job("A", sites=["Somewhere", "LinkedIn", "Remote OK"]), platforms=PLATFORMS)
    assert 'data-tip="Somewhere: opens the posting"' in html and 'href="https://x.test"' in html
    assert "+2" in html and 'data-tip="Also found on LinkedIn, Remote OK"' in html
    # Reachable and named without a mouse.
    assert 'role="img" tabindex="0" data-tip="Also found on LinkedIn, Remote OK" aria-label="Also found on LinkedIn, Remote OK"' in html
    bare = run("row", job=job("A", sites=["Somewhere"], url=None), platforms=PLATFORMS)
    assert 'role="img" tabindex="0" data-tip="Somewhere" aria-label="Somewhere"' in bare


def test_the_job_pane_says_why_it_was_not_applied_to_and_steers_only_an_open_one():
    shut = run("jobpane", job=left("Blockco", "blocked", reason="needs a US address"), platforms=PLATFORMS)
    assert "Why not applied" in shut and "needs a US address" in shut and "data-s=" not in shut and "unknown" in shut
    still = run("jobpane", job=left("Open", "queued", board_id="i1", decision="later"), platforms=PLATFORMS)
    assert 'data-s="reject"' in still and "marked Later" in still and "nothing is sent" in still
    sent = run("jobpane", job=job("Sent", reply="negative", reply_date="2026-11-30"), platforms=PLATFORMS)
    assert "Sent through" in sent and "Rejected, sent 27 Nov" in sent and "Newest mail" in sent and "30 Nov" in sent
    said = text(run("jobpane", job=job("Zorbco"), platforms=PLATFORMS))  # the company is named once, up with the title
    assert said.count("Zorbco") == 1 and said.index("Zorbco") < said.index("Sent through")


def test_the_platforms_pane_groups_profiles_apart_from_the_rest_and_counts_jobs():
    jobs = [job("A"), left("B", "skipped", sites=["LinkedIn", "RemoteOK"])]
    html = run("platpane", platforms=PLATFORMS, jobs=jobs)
    said = text(html)
    order = ["Job platforms with your profile", "Your own pages", "Planned, no account yet", "Sends us jobs, no profile"]
    assert [said.index(t) for t in order] == sorted(said.index(t) for t in order)
    assert "2 found 1 applied" in said and "1 found 0 applied" in said
    assert "<div class=\"pl\">" in html  # a platform with no link is not a link


def test_the_platform_block_counts_profiles_and_a_missing_note_says_what_to_add():
    said = text(run("platcell", platforms=PLATFORMS))
    assert "1 job platforms with your profile" in said and "1 more sends jobs, 1 planned" in said
    empty = text(run("platcell", platforms=[]))
    assert "Job Hunt - Platforms" in empty and "0 job platforms with your profile" in empty


def test_a_board_with_nothing_on_it_says_so_instead_of_counting_zeros():
    assert "Nothing sent yet" in text(run("apps", entries=[], today="2026-11-28"))
    assert "this week" not in text(run("apps", entries=[], today="2026-11-28"))
    assert "No competitions found yet." in text(run("compcell", board=board(tabs=[([], [])])))
    assert "0 you picked" in text(run("compcell", board=board(tabs=[([comp("Far")], [])])))


@pytest.mark.parametrize("filters, view, title", [
    ({}, "applied", "No jobs yet"),
    ({"view": "not"}, "not", "No jobs yet"),
])
def test_an_empty_list_with_no_jobs_at_all_says_how_the_board_fills(filters, view, title):
    assert run("emptynote", jobs=[], filters=filters)[0] == title


def test_an_empty_tab_says_what_lands_there_and_a_filter_that_hides_everything_says_how_to_undo_it():
    jobs = [job("Sent")]
    assert run("emptynote", jobs=jobs, filters={"view": "not"})[0] == "Nothing skipped"
    assert run("emptynote", jobs=jobs, filters={"view": "archived"})[0] == "Nothing is archived"
    assert run("emptynote", jobs=[left("Skipped", "skipped")], filters={"view": "applied"})[0] == "Nothing sent yet"
    assert run("emptynote", jobs=jobs, filters={"view": "applied", "q": "zzz"}) == ["No jobs match", "Clear the search or pick another filter."]


def test_the_page_has_a_welcome_a_skip_link_and_an_alerting_problem_box():
    html = (Path(__file__).parent.parent / "src" / "job_hunt" / "board" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'id="welcome"' in html and 'href="#jobs"' in html and 'id="problems" role="alert"' in html


def test_what_to_brush_up_on_is_listed_and_escaped():
    html = run("brush", list=["Micro-frontends: <b>one</b> app from parts"])
    assert "Brush up before they call" in html and "&lt;b&gt;one" in html and "<b>" not in html
    assert run("brush", list=[]) == ""


def test_the_page_has_one_to_do_list_and_no_next_steps_section():
    page = (Path(__file__).parent.parent / "src" / "job_hunt" / "board" / "static")
    html = (page / "index.html").read_text(encoding="utf-8")
    assert 'id="needsyou"' in html and 'id="steps"' not in html and "steps.js" not in html
    assert not (page / "steps.js").exists()


def a_step(**over):
    base = {"kind": "mail", "title": "Verify your account", "detail": "Asked in their mail.", "due": None, "verdict": "fine",
            "mail_link": "https://mail.google.com/mail/u/0/#all/1", "reasons": [],
            "link": {"url": "https://acme.test/go", "host": "acme.test", "verdict": "fine", "reasons": []}}
    return {**base, **over}


def test_a_fine_next_step_is_one_button_that_names_where_it_goes():
    html = run("next", step=a_step(due="2026-11-21"))
    assert '<a class="act" href="https://acme.test/go" target="_blank" rel="noopener noreferrer">' in html
    assert "data-gate" not in html
    assert "Looks fine" in html and "Goes to acme.test" in text(html) and "By 21 Nov" in text(html)


def test_a_checked_link_says_how_claude_checked_it():
    link = {"url": "https://acme.test/go", "host": "acme.test", "verdict": "fine", "reasons": [], "checked": "<b>named</b> on the posting"}
    html = run("next", step=a_step(link=link))
    assert "Claude checked it: <b>named</b> on the posting" in text(html).replace("&lt;", "<").replace("&gt;", ">")
    assert "<b>named</b>" not in html


@pytest.mark.parametrize("verdict, said", [("fine", "No verified link, so there is no button."),
                                           ("scam", "Press no link in that mail.")])
def test_a_step_without_a_verified_link_never_sends_joe_into_the_mail_for_one(verdict, said):
    html = run("next", step=a_step(link=None, verdict=verdict))
    assert said in text(html) and "use the mail" not in html and 'class="act' not in html


@pytest.mark.parametrize("where", ["mail", "link"])
def test_a_likely_scam_step_shows_the_warning_before_any_link_can_be_pressed(where):
    bad = [{"level": "high", "code": "ip", "text": "Points at a bare number address"}]
    step = a_step()
    if where == "mail":
        step.update(verdict="scam", reasons=bad)
    else:
        step["link"].update(verdict="scam", reasons=bad)
    html = run("next", step=step)
    assert "Likely scam" in html and "Points at a bare number address" in html and "data-gate" in html
    # The only way to the address sits inside the folded, inert warning.
    before, after = html.split('<div class="fold" inert>')
    assert "acme.test/go" not in before and "acme.test/go" in after and "This looks like a scam" in after


def test_a_verdict_the_page_does_not_know_is_treated_as_a_scam():
    assert "data-gate" in run("next", step=a_step(verdict="safe??"))


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "file:///c:/x"])
def test_a_link_that_is_not_a_web_page_gets_no_button(url):
    html = run("next", step=a_step(link={"url": url, "host": "", "verdict": "scam", "reasons": []}, verdict="scam"))
    assert url not in html and "no button" in html


def test_a_quiet_step_has_no_button():
    html = run("next", step=a_step(kind="none", title="Nothing to do", detail="They said no.", link=None, verdict=None))
    assert "<a " not in html and "Nothing to do" in html and "Looks fine" not in html


def test_mail_content_is_escaped_and_never_becomes_a_link_or_an_image():
    nasty = '<img src=https://evil.test/p.png><a href="https://evil.test">click</a><script>x()</script>'
    link = {"url": 'https://evil.test/"><script>', "host": "evil.test", "label": None, "verdict": "scam", "reasons": []}
    mail = {"id": "m", "received": "2026-11-12", "from": f'"{nasty}" <a@evil.test>', "subject": nasty, "text": nasty,
            "truncated": False, "gmail_link": "https://evil.test/gmail", "state": "info", "action": None,
            "attachments": [nasty], "scan": {"verdict": "scam", "links": [link], "action": None, "looked_up": True,
                                             "notes": [nasty], "checked_on": "2026-11-19",
                                             "reasons": [{"level": "high", "code": "x", "text": nasty}]}}
    html = run("mail", mail=mail)
    assert not re.search(r"<(img|script|a)\b", html)  # the mail's own tags arrive as text only
    assert "&lt;img" in html and "Likely scam" in html
    mail["gmail_link"] = "https://mail.google.com/mail/u/0/#all/1"
    assert re.findall(r"<a [^>]*>", run("mail", mail=mail)) == [
        '<a class="link" href="https://mail.google.com/mail/u/0/#all/1" target="_blank" rel="noopener noreferrer">']


def test_missing_data_is_said_to_be_not_stored():
    sent = run("sent", job=job("A"), sent={"note": None, "cv": None, "answers": []})
    assert "CV not stored" in text(sent) and "Answers and cover letter: not stored." in text(sent)
    assert "No mail text is stored" in run("mailhead", job=job("A"), mails=[])
    assert run("sent", job=left("B", "skipped"), sent={"note": None, "cv": None, "answers": []}) == ""
    assert run("posting", posting={"text": None, "source": None, "cut": False}) == ""


def test_sent_answers_keep_their_questions():
    fields = [{"label": None, "text": "Location Zagreb"}, {"label": None, "text": "Notice 2 weeks"}, {"label": "Why us", "text": "Because."}]
    html = run("sent", job=job("A"), sent={"note": "Applied", "cv": "light", "answers": [{"url": "https://x.test", "date": "2026-11-19", "fields": fields}]})
    assert html.count("<ul") == 1 and html.count("<li>") == 2 and "<small>Why us</small><p>Because.</p>" in html


# Needs you

def need(key, **kw):
    return {"id": key, "title": f"Do {key}", "detail": None, "url": None, "link_label": None, "caution": None,
            "added_on": "2026-12-06", "done_on": None, **kw}


def test_open_needs_keep_their_order_with_five_shown_and_done_ones_latest_first():
    items = [need("old", done_on="2026-12-01"), *[need(f"n{i}") for i in range(7)], need("new", done_on="2026-12-05")]
    lists = run("attention", items=items)
    assert [line["id"] for line in lists["top"]] == ["n0", "n1", "n2", "n3", "n4"]
    assert [line["id"] for line in lists["rest"]] == ["n5", "n6"]
    assert [line["id"] for line in lists["done"]] == ["new", "old"]


def _open_order(sort, items):
    lists = run("attention", items=items, sort=sort)
    return [line["id"] for line in lists["top"] + lists["rest"]]


def test_needs_sort_quickest_first_by_default_ties_newest_and_unestimated_last():
    items = [need("none-old", added_on="2026-12-01"), need("ten", minutes=10, added_on="2026-12-02"),
             need("five-old", minutes=5, added_on="2026-12-01"), need("five-new", minutes=5, added_on="2026-12-05"),
             need("none-new", added_on="2026-12-04"), need("ticked", minutes=1, done_on="2026-12-05")]
    expected = ["five-new", "five-old", "ten", "none-new", "none-old"]
    assert _open_order(None, items) == expected == _open_order("quick", items)
    assert [line["id"] for line in run("attention", items=items, sort="quick")["done"]] == ["ticked"]


def test_needs_sort_newest_first_ignores_minutes_and_keeps_ticked_ones_out_of_the_open_lines():
    items = [need("a", minutes=1, added_on="2026-12-01"), need("b", added_on="2026-12-05"), need("c", minutes=9, added_on="2026-12-03")]
    assert _open_order("new", items) == ["b", "c", "a"]


def test_a_need_with_minutes_says_so_on_its_line():
    assert "Do a ~15 min - Call" in text(run("attentionrow", item=need("a", minutes=15, detail="Call")))
    assert "min" not in text(run("attentionrow", item=need("a")))


def test_a_need_shows_what_to_do_its_warning_its_link_and_a_tick():
    html = run("attentionrow", item=need("chat", detail="Take the chat", url="https://mail.test/x", link_label="Open mail",
                                         caution="The link host differs from the sender."))
    assert 'data-tick="chat" data-to="1" aria-label="Mark done: Do chat"' in html
    assert 'href="https://mail.test/x" target="_blank" rel="noopener noreferrer"' in html
    assert "Do chat Take the chat Be careful. The link host differs from the sender. Open mail" in text(html)


def test_a_done_need_offers_only_to_come_back():
    html = run("attentionrow", item=need("chat", detail="Take the chat", url="https://mail.test/x", caution="x", done_on="2026-12-05"))
    assert 'data-to="0" aria-label="Not done: Do chat"' in html
    assert "<a " not in html and text(html) == "Do chat Done 5 Dec"


def test_a_failed_untick_goes_back_to_done_and_can_still_be_drawn():
    back, undated, broken, fine = run("failedtick", item=need("chat", done_on="2026-12-05"))
    assert text(back) == "Do chat Done 5 Dec" and text(undated) == "Do chat Done"
    assert "mistake" in broken and fine.startswith("Nothing needs you right now.")


def test_a_need_is_escaped_and_never_links_to_a_script():
    html = run("attentionrow", item=need("x", title='<img src=x onerror=alert(1)>', url="javascript:alert(1)"))
    assert "<img" not in html and 'href="#"' in html and "javascript:" not in html


def test_every_icon_the_page_names_has_a_rule_in_the_vendored_stylesheet():
    # The font is a subset: a class without a rule draws nothing, and a new rule needs the font subset again.
    used = set()
    for path in [*STATIC.glob("*.js"), STATIC / "index.html"]:
        used |= set(re.findall(r"\bph-[a-z]+(?:-[a-z]+)*", path.read_text(encoding="utf-8")))
    defined = set(re.findall(r"\.(ph-[a-z-]+):before", (STATIC / "vendor" / "phosphor.css").read_text(encoding="utf-8")))
    assert "ph-magnifying-glass" in used
    assert used - defined == set()


def test_the_page_loads_every_script_it_ships():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert sorted(re.findall(r'<script src="/([a-z]+\.js)">', html)) == sorted(p.name for p in STATIC.glob("*.js"))
