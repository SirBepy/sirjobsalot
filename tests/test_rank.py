from datetime import date

import pytest

from job_hunt.daily import to_json
from job_hunt.linkedin import rank_candidates
from job_hunt.rank import Posting, eu_member_remote, location_verdict, rank, source_name, stack_skip, title_tier

TODAY = date(2026, 11, 12)


def p(title, location="Remote", portal="himalayas-api", company="Acme", url=None, posted=None):
    return Posting(url=url or f"https://example.com/{company}/{title}", company=company, title=title,
                   location=location, portal=portal, posted=posted)


# --- filtering -------------------------------------------------------------

@pytest.mark.parametrize("title", [
    "Junior React Developer",
    "Frontend Intern",
    "Software Engineering Internship",
    "Graduate Flutter Engineer",
    "Unity Developer",
    "Jr. Full Stack Engineer",
    "Web Developer (U.S. Based, Remote Contractor)",
    "Senior Software Engineer LATAM",
    "I'm Jane, a Full-Stack Engineer looking for work",
])
def test_drops_excluded_titles(title):
    assert rank([p(title, location="Worldwide")], TODAY) == []


def test_internal_tools_is_not_an_intern_role():
    assert len(rank([p("Internal Tools React Engineer", location="Worldwide")], TODAY)) == 1


@pytest.mark.parametrize("location", [
    "Remote, US only", "USA", "Remote - Germany", "LATAM", "Canada", "Hyderabad; Remote", "Remote - Seattle",
])
def test_drops_locations_that_shut_out_croatia(location):
    assert rank([p("React Engineer", location=location)], TODAY) == []


@pytest.mark.parametrize("location", [
    "Worldwide", "Remote (Europe)", "EMEA", "LATAM, Europe, USA, Canada, APAC", "Croatia", "Anywhere in the World",
    "REMOTE (CET)",
])
def test_keeps_locations_that_admit_croatia(location):
    keep, clear = location_verdict(p("React Engineer", location=location))
    assert keep and clear


def test_source_names_credit_each_board_by_its_own_name():
    # career-ops records the provider as "<id>-api"; the boards' terms want their own name shown.
    assert source_name("remoteok-api") == "Remote OK"
    assert source_name("weworkremotely-api") == "We Work Remotely"
    assert source_name("hackernews-api") == "Hacker News"


def test_unclear_remote_board_location_is_kept_but_marked_unclear():
    keep, clear = location_verdict(p("React Engineer", location="N/A", portal="remoteok-api"))
    assert keep and not clear


def test_office_job_on_an_ats_board_is_dropped():
    # A Greenhouse posting with a bare city and no remote wording is an office role.
    assert rank([p("Frontend Engineer", location="Amsterdam", portal="greenhouse-api")], TODAY) == []


def test_onsite_or_hybrid_without_remote_is_dropped():
    hn = p("UMH / Product Engineer / Full-time / ONSITE (part remote)", location="Product Engineer", portal="hackernews-api")
    hybrid_home = p("React Engineer", location="Zagreb, Croatia (Hybrid)", portal="greenhouse-api")
    assert rank([hn, hybrid_home, p("React Engineer", location="Hybrid - Zagreb")], TODAY) == []


def test_office_job_in_croatia_is_still_an_office_job():
    assert rank([p("React Engineer", location="Zagreb, Croatia", portal="greenhouse-api")], TODAY) == []


def test_hacker_news_location_is_read_from_the_header_line():
    # career-ops stores the HN header as the title and a city as the location.
    hn = p("eventfirst | Senior Full-Stack Engineer | Berlin, Germany | REMOTE (CET) | Full-time",
           location="Berlin, Germany", portal="hackernews-api")
    keep, clear = location_verdict(hn)
    assert keep and clear


@pytest.mark.parametrize("location", ["Remote - Anywhere in the US", "Anywhere, USA", "Remote (U.S.)", "Remote, U.S. only"])
def test_anywhere_narrowed_to_the_us_is_dropped(location):
    assert rank([p("React Engineer", location=location, portal="greenhouse-api")], TODAY) == []


@pytest.mark.parametrize("location", ["Worldwide except US", "Anywhere (excluding US)", "Remote, EMEA (no US)", "Remote (Zagreb or US)"])
def test_exclusion_clauses_and_home_city_keep_the_posting(location):
    keep, clear = location_verdict(p("React Engineer", location=location, portal="greenhouse-api"))
    assert keep and clear


@pytest.mark.parametrize("title", [
    "Acme | Frontend | Remote (Europe, LATAM)",
    "Acme | React | Remote (EU, APAC)",
    "Boston Dynamics | React Engineer | Remote",
    "Acme | React | Remote | Join us",
])
def test_hacker_news_headers_that_admit_croatia_are_kept(title):
    assert len(rank([p(title, location="", portal="hackernews-api")], TODAY)) == 1


def test_location_in_the_title_is_used_when_the_field_is_empty():
    us = p("Frontend Engineer, React (Contract) - Remote US", location="", portal="remoteok-api")
    eu = p("Mobile Engineer (Flutter) | Remote | Europe", location="", portal="remoteok-api")
    assert location_verdict(us) == (False, False)
    assert location_verdict(eu) == (True, True)


def test_en_dash_separates_the_title_location():
    assert location_verdict(p("React Engineer – Remote US", location="", portal="lever-api")) == (False, False)


@pytest.mark.parametrize("location", ["Remote - Not EU, US only", "Remote US not Europe"])
def test_negated_europe_is_not_cover(location):
    assert location_verdict(p("React Engineer", location=location, portal="greenhouse-api")) == (False, False)


def test_hacker_news_company_named_remote_is_not_remote_wording():
    hn = p("Remote | React Engineer | Zagreb", location="", portal="hackernews-api")
    assert location_verdict(hn) == (False, False)


def test_missing_fields_do_not_crash():
    blank = Posting(url="https://x/1", company=None, title=None, location=None, portal=None)
    assert rank([blank], TODAY) == []


def test_future_posting_date_gets_no_recency_bonus():
    future = rank([p("React Engineer", location="Europe", posted=date(2026, 12, 1))], TODAY)[0]
    assert "posted in last 3 days" not in future.reasons


def test_hybrid_app_in_a_title_is_not_a_work_mode():
    assert len(rank([p("Hybrid Mobile Developer (Flutter)", location="", portal="remotive-api")], TODAY)) == 1


def test_smart_contract_is_not_a_contract_role():
    assert "contract" not in rank([p("Smart Contract Engineer", location="Europe")], TODAY)[0].reasons


def test_based_in_the_us_title_is_dropped():
    assert rank([p("React Engineer - Based in US", location="Remote")], TODAY) == []


def test_onsite_option_next_to_a_covering_region_is_kept():
    assert len(rank([p("React Engineer", location="Remote (Europe) or onsite Berlin")], TODAY)) == 1


def test_remote_word_keeps_an_ats_posting():
    keep, clear = location_verdict(p("Frontend Engineer", location="Remote", portal="greenhouse-api"))
    assert keep and not clear


# --- ranking ---------------------------------------------------------------

def test_tiers_follow_joes_priority():
    assert title_tier("Senior Flutter Engineer") == 1
    assert title_tier("React Native Developer") == 1
    assert title_tier("Full Stack Engineer") == 2
    assert title_tier("Roblox Scripter") == 3
    assert title_tier("Software Engineer, Payments") == 4
    assert title_tier("Senior Backend Developer (Node.js / Nest.js)") == 4
    assert title_tier("Full Stack Engineer (Backend-leaning)") == 2
    assert title_tier("Flutter Engineer (Backend)") == 1
    assert title_tier("React Developer, Backend for Frontend") == 1
    assert title_tier("ReactJS Developer") == 1
    assert title_tier("Senior Angular Developer") == 1
    assert title_tier("AngularJS Developer") == 4
    assert title_tier("Senior Rust Engineer") == 1
    assert title_tier("Tauri Developer") == 1
    assert title_tier("Full Stack Rust Developer") == 2
    assert title_tier("Front-end / Back-end Developer") == 2
    assert title_tier("Roblox Backend Engineer") == 3


def test_frontend_and_mobile_titles_rank_with_react_and_flutter():
    assert title_tier("Senior Frontend Engineer") == 1
    assert title_tier("Front-End Developer (Vue)") == 1
    assert title_tier("Mobile Engineer (iOS)") == 1


def test_full_stack_title_naming_react_ranks_as_full_stack():
    assert title_tier("Senior Full Stack Engineer (.NET/React) - AI Services") == 2
    assert title_tier("Fullstack Flutter Developer") == 2


def test_every_frontend_job_ranks_above_every_full_stack_job():
    postings = [
        p("Full Stack Engineer (React) - Contract", company="FS", location="Worldwide", posted=TODAY),
        p("Frontend Engineer", company="FE", location="Remote"),
    ]
    assert [r.posting.company for r in rank(postings, TODAY)] == ["FE", "FS"]


def test_order_is_flutter_react_then_fullstack_then_roblox_then_other():
    postings = [
        p("Software Engineer", company="D", location="Worldwide"),
        p("Roblox Developer", company="C", location="Worldwide"),
        p("Full-Stack Engineer", company="B", location="Worldwide"),
        p("Flutter Developer", company="A", location="Worldwide"),
    ]
    assert [r.posting.company for r in rank(postings, TODAY)] == ["A", "B", "C", "D"]


def test_clear_location_ranks_above_unclear_within_a_tier():
    clear = p("React Engineer", company="Clear", location="Europe")
    unclear = p("React Engineer", company="Unclear", location="Remote")
    assert [r.posting.company for r in rank([unclear, clear], TODAY)] == ["Clear", "Unclear"]


def test_contract_and_recent_postings_get_a_bonus():
    plain = rank([p("React Engineer", location="Europe")], TODAY)[0].score
    contract = rank([p("React Engineer (Contract)", location="Europe")], TODAY)[0].score
    recent = rank([p("React Engineer", location="Europe", posted=date(2026, 11, 10))], TODAY)[0].score
    old = rank([p("React Engineer", location="Europe", posted=date(2026, 10, 1))], TODAY)[0].score
    assert contract > plain
    assert recent > old == plain


def test_limit_caps_the_shortlist():
    postings = [p(f"React Engineer {i}", company=f"C{i}", location="Europe") for i in range(10)]
    assert len(rank(postings, TODAY, limit=3)) == 3


# --- stack fit: what Claude may pick by itself ------------------------------

@pytest.mark.parametrize("title", [
    "Senior Flutter Developer",
    "Flutter Developer (iOS/Android)",
    "Senior Mobile Developer",
    "Senior Frontend Engineer (React/TypeScript)",
    "Frontend Engineer, Data Platform",
    "Front-End Engineer, UX/UI",
    "Senior Full Stack Engineer",
    "Full-Stack Developer (Node.js, JavaScript, TypeScript)",
    "Lead Front-End Engineer, Whitelabel",
    "Lead / Senior Frontend Developer",
    "Senior/Staff Software Engineer",
    "Roblox Scripter",
    "(English C1) Senior Full Stack Developer",
    "Software Engineer, Go-to-Market",
    "Senior Angular Developer",
    "Frontend Developer (Angular / TypeScript)",
    "Angular Developer, Data Platform",
    "Angular / Node.js Developer",
    "Senior Full Stack Developer (Angular, JavaScript)",
    "Senior Rust Engineer",
    "Software Engineer (Rust, TypeScript, React)",
    "Senior Backend Engineer (Rust)",
    "Rust Engineer, Data Platform",
    "Tauri Desktop Developer",
    "Rust / Node.js Developer",
    "Angular 17 Developer",
    "Frontend Engineer, Crypto",
])
def test_stack_fit_titles_pass(title):
    assert stack_skip(title) is None


@pytest.mark.parametrize("title, why", [
    ("Staff Software Engineer", "level"),
    ("Principal Software Engineer, Core Pricing", "level"),
    ("Frontend Engineering Supervisor", "level"),
    ("Senior Front-End Developer (German-speaking)", "language"),
    ("Fullstack-Developer (100% Remote) – Deutsch fließend", "language"),
    ("Front-end developers for multimodal bug-fix task review", "task-review"),
    ("Mobile App Developer - Remote (AI training tasks)", "task-review"),
    ("Frontend Engineer - AI Coding Expert", "task-review"),
    ("Senior Software Engineer (Java) - US Remote", "Java"),
    ("Senior Full-Stack Engineer (Python/Java + React)", "Java"),
    ("Senior Full Stack Engineer (.NET/React)", ".NET"),
    ("Frontend Developer (Vue.js / TypeScript)", "Vue"),
    ("Senior Full Stack Developer (Go/React)", "Go"),
    ("Senior PHP/React Fullstack Engineer", "PHP"),
    ("Rust Blockchain Engineer", "Web3"),
    ("Senior Rust / C++ Engineer", "C++"),
    ("Embedded Rust Engineer", "outside"),
    ("Rust Firmware Developer", "outside"),
    ("Senior Rust Engineer (IoT / Microcontrollers)", "outside"),
    ("Rust Security Engineer", "outside"),
    ("Rust DevOps Engineer", "outside"),
    ("Site Reliability Engineer, Rust", "outside"),
    ("Data Engineer (Rust)", "outside"),
    ("Machine Learning Engineer (Rust)", "outside"),
    ("Product Designer, Rust Team", "outside"),
    ("Rust Solana Developer", "Web3"),
    ("Rust DeFi Engineer", "Web3"),
    ("Rust Web 3 Engineer", "Web3"),
    ("Rust Smart-Contract Engineer", "Web3"),
    ("Node.js Backend Developer (Rust a plus)", "backend"),
    ("Backend Engineer, nice to have: Rust", "backend"),
    ("Angular 1.x Developer", "AngularJS"),
    ("Angular 1 Developer", "AngularJS"),
    ("Angular/Spring Developer", "Java"),
    ("Angular + J2EE Developer", "Java"),
    ("Senior React Native Developer", "React Native"),
    ("Software Engineer - Mobile iOS", "native"),
    ("Senior Mobile Software Engineer, Quality Engineering", "testing"),
    ("Senior Software Engineer, Data Platform", "outside"),
    ("SEO Full Stack Engineer", "outside"),
    ("Senior Software Engineer, Backend", "backend"),
    ("Software Engineer (NodeJS)", "Node.js"),
    ("Software Engineer in Test", "testing"),
    ("Senior Software Engineer, Go", "Go"),
    ("Senior Backend Engineer, Mobile", "backend"),
    ("Senior Software Engineer - Backend (React team)", "backend"),
    ("React Developer - German required", "language"),
    ("Front-end Developer (m/f/d) German", "language"),
    ("AngularJS Developer", "AngularJS"),
    ("Frontend Developer (Angular.js)", "AngularJS"),
    ("Senior Angular JS Engineer", "AngularJS"),
    ("Full Stack Developer (Java/Angular)", "Java"),
    ("Senior .NET / Angular Developer", ".NET"),
])
def test_stack_fit_skips_what_joe_could_not_do_without_ai(title, why):
    assert why in stack_skip(title)


def test_stack_skip_marks_a_posting_without_dropping_it_from_the_shortlist():
    ranked = rank([p("Senior Java Engineer", location="Europe")], TODAY)
    assert len(ranked) == 1 and "Java" in ranked[0].stack_skip
    assert to_json(TODAY, ranked)[0]["stack_skip"] == ranked[0].stack_skip


def test_linkedin_candidates_carry_the_stack_mark():
    kept, _ = rank_candidates([{"title": "Senior React Native Developer", "location": "Remote (Europe)"}], TODAY)
    assert "React Native" in kept[0]["stack_skip"]


# --- dedupe ----------------------------------------------------------------

def test_same_role_on_two_boards_merges_and_credits_both():
    a = p("Senior React Engineer", company="Acme Inc", location="Europe", portal="himalayas-api", url="https://himalayas.app/x")
    b = p("Senior React Engineer (Remote)", company="Acme", location="Remote", portal="remotive-api", url="https://remotive.com/y")
    ranked = rank([b, a], TODAY)
    assert len(ranked) == 1
    assert ranked[0].location_clear  # the better-scoring copy wins
    assert {name for name, _ in ranked[0].posting.sources} == {"Himalayas", "Remotive"}


def test_same_url_is_counted_once():
    a = p("React Engineer", url="https://x.com/1", location="Europe")
    assert len(rank([a, a], TODAY)) == 1
    assert len(rank([a, a], TODAY)[0].posting.sources) == 1


def test_different_roles_at_one_company_stay_separate():
    a = p("React Engineer", company="Acme", location="Europe")
    b = p("Flutter Engineer", company="Acme", location="Europe")
    assert len(rank([a, b], TODAY)) == 2


def test_bracketed_stack_or_team_keeps_roles_apart():
    a = p("Software Engineer (Flutter)", company="Acme", location="Europe")
    b = p("Software Engineer (Backend)", company="Acme", location="Europe")
    assert len(rank([a, b], TODAY)) == 2


def test_team_in_brackets_keeps_roles_apart_but_location_brackets_merge():
    growth = p("Frontend Engineer (Austin Growth)", company="Acme", location="Europe", url="https://a/1")
    plain = p("Frontend Engineer", company="Acme", location="Europe", url="https://a/2")
    remote = p("Frontend Engineer (Remote, Europe)", company="Acme", location="Europe", url="https://a/3")
    assert len(rank([growth, plain, remote], TODAY)) == 2


def test_roles_without_a_company_are_not_merged():
    a = p("React Engineer", company="", location="Europe", url="https://x.com/1")
    b = p("React Engineer", company="", location="Europe", url="https://y.com/2")
    assert len(rank([a, b], TODAY)) == 2


def test_merge_keeps_pay_from_the_lower_scoring_copy():
    a = p("React Engineer", company="Acme", location="Remote", portal="remotive-api", url="https://r/1")
    a.compensation = "€80k"
    b = p("React Engineer", company="Acme", location="Europe", portal="himalayas-api", url="https://h/2")
    ranked = rank([a, b], TODAY)
    assert len(ranked) == 1 and ranked[0].location_clear and ranked[0].posting.compensation == "€80k"


@pytest.mark.parametrize("label, expected", [
    ("Spain (Remote)", True),
    ("Ireland (Remote)", True),
    ("Romania (Remote)", True),
    ("Czech Republic (Remote)", True),
    ("Croatia (Remote)", True),
    ("United Kingdom (Remote)", False),  # outside the EU
    ("United States (Remote)", False),
    ("Spain and UK (Remote)", False),  # a non-EU place named next to the EU one
    ("Lisbon, Portugal (Hybrid)", False),  # not remote
    ("Germany", False),  # no remote wording
    ("Remote", False),  # no EU country named
])
def test_eu_member_remote_marks_one_eu_country_remote_labels(label, expected):
    assert eu_member_remote(label) is expected
