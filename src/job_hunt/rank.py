"""Filters, dedupes and ranks scanned postings into the owner's daily shortlist.

career-ops does the fetching and its own first-pass filters. This module is the
second gate and the only place ranking happens, so the rules the owner agreed on
(2026-11-12) live here and are covered by tests:

- remote only (onsite and hybrid dropped), and drop a posting whose location shuts out someone living
  in Croatia; a posting with no usable location stays, ranked lower;
- intern, junior, graduate and Unity roles are dropped;
- frontend first (frontend, React, Next.js, Angular, Flutter, mobile, and Rust/Tauri, which the owner made core on
  2026-12-04), then full-stack/web, then Roblox, then any other engineering title; a full-stack title ranks as full
  stack even when it names React (the owner, 2026-11-16: every frontend job before any full-stack one);
- contract and full-time roles both stay, contract gets a small bonus.

`stack_skip` is the separate rule for what Claude may pick and send by itself (the owner's private apply notes "Pick rule"). It never drops a
posting from the shortlist or the board: it only marks it.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

# Boards whose every listing is remote, so a missing location is not evidence of an office job.
# Keys are career-ops provider ids; scan-history.tsv records them as "<id>-api".
REMOTE_ONLY_PORTALS = {"himalayas", "remotive", "remoteok", "weworkremotely"}

# Source names exactly as the boards ask to be credited (each board's terms require a named source plus a link back).
SOURCE_NAMES = {
    "himalayas": "Himalayas",
    "remotive": "Remotive",
    "remoteok": "Remote OK",
    "weworkremotely": "We Work Remotely",
    "hackernews": "Hacker News",
    "greenhouse": "Greenhouse",
    "lever": "Lever",
}

EXCLUDED_TITLE = re.compile(
    r"\b(intern|interns|internship|junior|jr|graduate|grad|trainee|apprentice|apprenticeship|entry[ -]level|working student|unity|unreal)\b",
    re.I,
)

# AngularJS (Angular 1) is a different framework that stays outside the stack; "Angular 17" is not it.
_ANGULARJS_TAIL = r"(?:[ .-]?js\b|[ -]?1(?:\.(?:x|\d))?(?!\d))"
_ANGULARJS = rf"\bangular{_ANGULARJS_TAIL}"
CORE_STACK = re.compile(
    rf"\b(flutter|dart|react|reactjs|react native|next\.?js|angular(?!{_ANGULARJS_TAIL})|rust|tauri)\b", re.I
)
TIERS = [
    (1, re.compile(rf"{CORE_STACK.pattern}|\b(front[ -]?end|mobile)\b", re.I)),
    (2, re.compile(r"\b(full[ -]?stack|web developer|web engineer|javascript|typescript|node\.?js|node)\b", re.I)),
    (3, re.compile(r"\b(roblox|luau)\b", re.I)),
]
OTHER_TIER = 4
TIER_BASE = {1: 100, 2: 70, 3: 50, OTHER_TIER: 30}

# Regions that name Croatia's part of the world. One of these keeps a posting even next to other regions
# ("LATAM, Europe, USA, Canada, APAC").
EUROPE_COVER = re.compile(
    r"\b(croatia|hrvatska|zagreb|europe|european|eastern europe|cee|eu|eea|emea|cet|cest|utc\+0?[0-2])\b",
    re.I,
)
# "Worldwide except US" names the US only to exclude it; the exclusion clause is removed before the place check.
EXCEPT_CLAUSE = re.compile(r"\b(except|excluding|excl\.?|not|no)\b[^,;)|/]*", re.I)
# "Anywhere" words admit Croatia only when no place narrows them ("Anywhere, USA" does not).
GENERIC_COVER = re.compile(r"\b(worldwide|world ?wide|anywhere|global|globally|international)\b", re.I)
REMOTE_WORD = re.compile(r"\b(remote|distributed|work from home|wfh|anywhere|worldwide)\b", re.I)
# "ONSITE (part remote)" is an office job with some home days, not a remote one.
PART_REMOTE = re.compile(r"\b(part|partly|partially|partial)[ -]?remote\b", re.I)

# Places that, named on their own, mean a candidate in Croatia is not eligible.
# "U.S." is matched outside the \b group: a word boundary cannot follow its final dot.
EXCLUDING = re.compile(
    r"(?<![a-z])u\.s\.(a\.)?|\b("
    r"united states|usa|us|us only|us-only|america|americas|amer|north america|latin america|latam|south america|"
    r"canada|mexico|brazil|argentina|colombia|chile|peru|"
    r"united kingdom|uk|england|scotland|ireland|"
    r"germany|deutschland|france|spain|portugal|italy|netherlands|belgium|switzerland|austria|poland|czechia|czech republic|"
    r"romania|bulgaria|hungary|greece|sweden|norway|denmark|finland|estonia|latvia|lithuania|serbia|slovenia|slovakia|ukraine|"
    r"india|pakistan|bangladesh|philippines|vietnam|indonesia|malaysia|singapore|thailand|china|japan|korea|taiwan|hong kong|"
    r"apac|asia|australia|new zealand|anz|africa|nigeria|kenya|south africa|egypt|israel|turkey|uae|dubai|saudi arabia|"
    r"seattle|san francisco|new york|nyc|austin|boston|chicago|denver|los angeles|toronto|london|"
    r"hyderabad|bangalore|bengaluru|pune|chennai|mumbai|delhi|noida|gurgaon"
    r")\b",
    re.I,
)

# EU member states. The owner is an EU citizen, so a remote role labelled with one of them may still admit him.
EU_MEMBER = re.compile(
    r"\b(austria|belgium|bulgaria|croatia|cyprus|czechia|czech republic|denmark|estonia|finland|france|germany|"
    r"deutschland|greece|hungary|ireland|italy|latvia|lithuania|luxembourg|malta|netherlands|poland|portugal|"
    r"romania|slovakia|slovenia|spain|sweden)\b",
    re.I,
)

# Residency limits written into a title, e.g. "Web Developer (U.S. Based, Remote Contractor)" listed as "Anywhere".
TITLE_RESIDENCY = re.compile(
    r"\b(us|u\.s\.|usa|united states|canada|uk|latam|apac|india|americas?)[ -]?(only|based|residents?)\b"
    r"|\bbased in (the )?(us|u\.s\.|usa|united states|canada|uk|latam|india)\b|\b(latam|apac)\b",
    re.I,
)

# Hacker News threads also collect candidates advertising themselves; those are not jobs.
NOT_A_JOB = re.compile(r"^\s*(i'm|i am|my name is|hi,? i)\b", re.I)

# Placeholders boards put in an empty location field.
EMPTY_LOCATION = re.compile(r"^\s*(n/?a|none|unknown|-|tbd)?\s*$", re.I)


# The owner, 2026-12-04, letting Claude send by itself: "pick only things that are in my stack, things that i could even do
# without ai". These read a title only; the owner's private apply notes has Claude judge the posting's must-haves the same way.
# "Senior/Staff" offers the senior level too, so it is cut out before the level check.
_EITHER_LEVEL = re.compile(r"\bsenior\s*(/|or)\s*(staff|principal)\b|\b(staff|principal)\s*(/|or)\s*senior\b")
_ABOVE_LEVEL = re.compile(r"\b(staff|principal|architect|manager|director|head|vp|vice president|supervisor)\b")
_LANGUAGES = r"(german|french|spanish|dutch|polish|portuguese|russian|italian|japanese|mandarin|swedish|nordic)"
_OTHER_LANGUAGE = re.compile(
    rf"\b{_LANGUAGES}[ -]?(speak\w+|fluen\w+|[bc][12]\b|(is )?(required|mandatory|needed|language))"
    rf"|\bfluent (in )?{_LANGUAGES}\b|\bdeutsch\b|\bgerman\s*\)?\s*$"
)
_AI_TASK_WORK = re.compile(
    r"\b(task review\w*|ai train(ing|er)|ai (coding )?(expert|tutor)|annotat\w+|data label\w+|feature review)\b"
)
# Technology the Master CV shows no real hands-on work in (PHP: a short job only).
# Naming one in the title makes it core, also next to React.
_FOREIGN_TECH = [
    # "Spring" alone is an English word; next to "/" or "+" it is the Java framework.
    ("Java", r"\bjava\b(?![ -]?script)|\bspring boot\b|\bj2ee\b|[/+]\s*spring\b|\bspring\s*[/+]"),
    ("C# or .NET", r"\bc#|\.net\b|\bdotnet\b"),
    ("C++", r"\bc\+\+"),
    ("Python", r"\b(python|django|fastapi|flask)\b"),
    # Bare "go" is an English word; only count it where it is written as a language.
    ("Go", r"\bgolang\b|[(/]\s*go\b(?!-)|\bgo\s*(?=/|developer\b|engineer\b)|[,|–-]\s*go\s*\)?\s*$"),
    ("Ruby", r"\b(ruby|rails)\b"),
    ("PHP", r"\b(php|laravel|symfony)\b"),
    ("AngularJS", _ANGULARJS),
    ("Vue or Svelte", r"\b(vue(js)?|nuxt(js)?|svelte(kit)?)\b"),
    ("Scala, Elixir or similar", r"\b(scala|elixir|clojure|haskell|perl|cobol)\b"),
    ("Web3", r"\b(solidity|web ?3|blockchain|smart[ -]contracts?)\b"),
    ("a vendor platform", r"\b(salesforce|sharepoint|sap|wordpress|shopify|magento|drupal|servicenow|oracle|dynamics 365)\b"),
]
_FLUTTER = re.compile(r"\b(flutter|dart)\b")
_REACT_NATIVE = re.compile(r"\breact[ -]?native\b")
_NATIVE_MOBILE = re.compile(r"\b(ios|android|swift|swiftui|kotlin|objective-?c)\b")
_TESTING_ROLE = re.compile(
    r"\b(qa|sdet|tester|quality (engineer\w*|assurance)|test (automation )?engineer|(engineer|developer) in test)\b"
)
_OTHER_ROLE = re.compile(
    r"\b(devops|dev ops|sre|site reliability|infrastructure|data (engineer\w*|scientist|analyst|platform|lakes?)|"
    r"analytics|machine learning|ml engineer|ai engineer|security|embedded|firmware|microcontrollers?|designer|seo|"
    r"(systems|network|support|sales) engineer)\b"
)
# A frontend team inside a data or security product is still frontend work.
_OWN_WORK = re.compile(r"\b(front[ -]?end|flutter|react|angular|mobile)\b")
# Rust is also the language of DevOps, security and data jobs, so it excuses only a product or team name.
_RUST = re.compile(r"\b(rust|tauri)\b")
_RUST_TEAM = re.compile(r"\b(data (platform|lakes?)|analytics)\b")
# Chains and tokens are only read as web3 next to Rust: "Frontend Engineer, Crypto" is still frontend work.
_RUST_WEB3 = re.compile(r"\b(solana|substrate|polkadot|defi|crypto)\b")
_RUST_OPTIONAL = re.compile(
    r"\b(rust|tauri)( is)?( a)? (plus|bonus|nice[ -]to[ -]have)\b|\bnice[ -]to[ -]have:? (rust|tauri)\b"
)
_NODE = re.compile(r"\b(node(\.?js)?|nest(\.?js)?)\b")
_BEYOND_NODE = re.compile(r"\b(front[ -]?end|full[ -]?stack|flutter|react|next\.?js|angular|rust|tauri|mobile)\b")


def stack_skip(title: str) -> str | None:
    """Why Claude must not pick this title by itself, or None when the title passes (the posting still decides)."""
    text = _fold(title)
    if _ABOVE_LEVEL.search(_EITHER_LEVEL.sub(" ", text)):
        return "level above mid or senior"
    if _OTHER_LANGUAGE.search(text):
        return "needs a language the owner does not work in"
    if _AI_TASK_WORK.search(text):
        return "AI training or task-review work"
    for name, pattern in _FOREIGN_TECH:
        if re.search(pattern, text):
            return f"{name} is outside the stack"
    # "Flutter Developer (iOS/Android)" names the targets; without Flutter the native stack is the job.
    if not _FLUTTER.search(text):
        if _REACT_NATIVE.search(text):
            return "React Native is outside the stack"
        if _NATIVE_MOBILE.search(text):
            return "native iOS or Android is outside the stack"
    if _TESTING_ROLE.search(text):
        return "testing role"
    # "Node.js Backend (Rust a plus)" is not a Rust job.
    text = _RUST_OPTIONAL.sub(" ", text)
    rust = _RUST.search(text)
    if rust and _RUST_WEB3.search(text):
        return "Web3 is outside the stack"
    role = _RUST_TEAM.sub(" ", text) if rust else text
    if _OTHER_ROLE.search(role) and not _OWN_WORK.search(text):
        return "kind of role outside the stack"
    # "Backend Engineer, Mobile" and "Backend (React team)" are still backend jobs; a Rust backend is the owner's.
    if BACKEND_ONLY.search(text) and not (FULL_STACK.search(text) or FRONT_END.search(text) or rust):
        return "backend role"
    if _NODE.search(text) and not _BEYOND_NODE.search(text):
        return "Node.js backend role, the Master CV shows 1 year"
    return None


@dataclass
class Posting:
    url: str
    company: str
    title: str
    location: str = ""
    portal: str = ""
    posted: date | None = None
    compensation: str = ""
    sources: list[tuple[str, str]] = field(default_factory=list)

    def __post_init__(self):
        # Provider data can leave a field missing; every rule below expects text.
        for name in ("url", "company", "title", "location", "portal", "compensation"):
            if getattr(self, name) is None:
                setattr(self, name, "")


@dataclass
class Ranked:
    posting: Posting
    score: int
    tier: int
    location_clear: bool
    reasons: list[str]
    stack_skip: str | None = None


def _fold(text: str) -> str:
    # Dashes become "-" before the ASCII fold, which would otherwise delete the separator in "Engineer – Remote US".
    text = re.sub(r"[‐-―−]", "-", text or "")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def provider_id(portal: str) -> str:
    return re.sub(r"-api$", "", portal.strip().lower())


def source_name(portal: str) -> str:
    return SOURCE_NAMES.get(provider_id(portal), portal.strip() or "unknown")


BACKEND_ONLY = re.compile(r"\bback[ -]?end\b", re.I)
FULL_STACK = re.compile(r"\bfull[ -]?stack\b", re.I)
ONSITE = re.compile(r"\b(onsite|on-site|on site|hybrid|in-office|in office)\b", re.I)


FRONT_END = re.compile(r"\bfront[ -]?end\b", re.I)


def title_tier(title: str) -> int:
    tiers = dict(TIERS)
    # Full stack goes first so "Full Stack Engineer (.NET/React)" does not ride React into the frontend tier.
    if FULL_STACK.search(title):
        return 2
    if CORE_STACK.search(title):
        return 1
    if tiers[3].search(title):
        return 3
    # "Backend Developer (Node.js)" matches the web tier on "Node" but is not the frontend/full-stack work the owner
    # ranks high. Checked after Flutter/React and Roblox, so "Flutter Engineer (Backend)" stays a Flutter role.
    # "Front-end / Back-end Developer" is full stack in other words.
    if BACKEND_ONLY.search(title):
        return 2 if FRONT_END.search(title) else OTHER_TIER
    if tiers[1].search(title):
        return 1
    if tiers[2].search(title):
        return 2
    return OTHER_TIER


def is_excluded_title(title: str) -> bool:
    folded = _fold(title)
    # A residency limit next to Europe ("Remote (EMEA & APAC)", "Europe/UK based") still admits Croatia.
    residency = TITLE_RESIDENCY.search(folded) and not EUROPE_COVER.search(folded)
    return bool(EXCLUDED_TITLE.search(folded) or residency or NOT_A_JOB.search(folded))


def _title_location(title: str) -> str:
    """The parts of a title that carry a place: bracket groups and the tail after the last " - " or " | ".

    "Frontend Engineer, React (Contract) - Remote US" gives "(contract) remote us". The role words stay out, so
    "Help us build" or "EU Payments" in a role name is not read as a place.
    """
    groups = " ".join(re.findall(r"\([^)]*\)|\[[^\]]*\]", title))
    parts = re.split(r"\s[-|–]\s", title)
    tail = parts[-1] if len(parts) > 1 else ""
    return f"{groups} {tail}".strip()


def _hn_location_text(title: str) -> str:
    # HN headers read "Company | Role | Location | ...". The company cell is dropped so "Boston Dynamics" is not a place.
    cells = title.split("|")
    return "|".join(cells[1:]) if len(cells) > 1 else title


def location_verdict(posting: Posting) -> tuple[bool, bool]:
    """Returns (keep, clear). clear means the location explicitly admits Croatia."""
    loc = "" if EMPTY_LOCATION.match(posting.location) else _fold(posting.location)
    title = _fold(posting.title)
    remote_board = provider_id(posting.portal) in REMOTE_ONLY_PORTALS
    hn = provider_id(posting.portal) == "hackernews"
    # Where the posting says where it is: HN keeps it in the header line, which career-ops stores as the title;
    # other boards sometimes leave the location empty and put "- Remote US" in the title.
    if hn:
        where = f"{loc} {_hn_location_text(title)}"
    else:
        where = loc or _title_location(title)
    # On HN the title's first cell is the company, and a company called "Remote" says nothing about the job.
    remote_said = REMOTE_WORD.search(PART_REMOTE.sub(" ", where if hn else f"{where} {title}"))
    # Office and hybrid jobs are out unless the posting also offers remote work ("Remote (Europe) or onsite Berlin").
    # Only location text counts: "Hybrid Mobile Developer" in a title is a kind of app, not a work mode.
    if ONSITE.search(where if hn else loc) and not remote_said:
        return False, False
    # An ATS posting with a bare city and no remote wording ("Zagreb, Croatia") is an office job.
    if not (remote_board or remote_said):
        return False, False
    # Exclusion clauses go first, so "Not EU, US only" does not count EU as cover.
    named = EXCEPT_CLAUSE.sub(" ", re.sub(r"\bjoin us\b", " ", where))
    if EUROPE_COVER.search(named):
        return True, True
    if EXCLUDING.search(named):
        return False, False
    if GENERIC_COVER.search(where):
        return True, True
    return True, False


def eu_member_remote(location: str) -> bool:
    """True for a label like "Spain (Remote)": remote in one EU member state, nothing outside the EU named.

    LinkedIn prints one country on most remote cards even when the posting sets no country rule (two employers,
    2026-11-25). The owner decided on 2026-11-26 that such a card is read, not dropped: the posting decides.
    """
    loc = _fold(location)
    if not EU_MEMBER.search(loc) or not REMOTE_WORD.search(loc) or ONSITE.search(loc):
        return False
    return not EXCLUDING.search(EU_MEMBER.sub(" ", loc))


# A bracket group holding only location or work-mode words; "(Flutter)" or "(Payments)" names the role and stays.
_LOCATIONISH = re.compile(
    rf"({REMOTE_WORD.pattern}|{EUROPE_COVER.pattern}|{GENERIC_COVER.pattern}|{EXCLUDING.pattern}|{ONSITE.pattern}"
    r"|\b(full[ -]?time|part[ -]?time|contract|f/m/d|m/f/d|m/w/d)\b)",
    re.I,
)


def _dedupe_key(posting: Posting) -> str:
    title = _fold(posting.title)
    # Boards append the location or "(Remote)" to titles inconsistently; it is not part of the role's identity.
    # A group is dropped only when nothing but location words is in it: "(Austin Growth)" names a team and stays.
    title = re.sub(
        r"\(([^)]*)\)|\[([^\]]*)\]",
        lambda m: " " if not re.sub(r"[^a-z0-9]+", "", _LOCATIONISH.sub(" ", m.group(0))) else m.group(0),
        title,
    )
    title = re.sub(r"\b(remote|fully remote|100% remote)\b", " ", title)
    company = re.sub(r"\b(inc|llc|ltd|gmbh|d\.o\.o|corp|co)\b\.?", " ", _fold(posting.company))
    norm = lambda s: re.sub(r"[^a-z0-9+#]+", " ", s).strip()
    # Without a company name a title alone would merge unrelated employers' roles.
    return f"{norm(company)}|{norm(title)}" if norm(company) else f"url|{posting.url}"


def score(posting: Posting, today: date) -> Ranked | None:
    if is_excluded_title(posting.title):
        return None
    keep, clear = location_verdict(posting)
    if not keep:
        return None
    tier = title_tier(posting.title)
    total = TIER_BASE[tier]
    reasons = [f"tier {tier}"]
    if clear:
        total += 10
        reasons.append("location admits Croatia")
    else:
        reasons.append("location unclear")
    if re.search(r"(?<!smart )\b(contract|contractor|freelance|b2b)\b", posting.title, re.I):
        total += 5
        reasons.append("contract")
    if posting.posted and 0 <= (today - posting.posted).days <= 3:
        total += 5
        reasons.append("posted in last 3 days")
    return Ranked(posting, total, tier, clear, reasons, stack_skip(posting.title))


def rank(postings: list[Posting], today: date, limit: int | None = None) -> list[Ranked]:
    """Drops ineligible postings, merges duplicates across boards, returns best first."""
    best: dict[str, Ranked] = {}
    seen_urls: set[str] = set()
    for posting in postings:
        if posting.url in seen_urls:
            continue
        seen_urls.add(posting.url)
        ranked = score(posting, today)
        if ranked is None:
            continue
        source = (source_name(posting.portal), posting.url)
        key = _dedupe_key(posting)
        current = best.get(key)
        if current is None:
            ranked.posting.sources = [source]
            best[key] = ranked
            continue
        # Same role on several boards: keep the higher-scoring copy, credit every board it came from.
        merged = current.posting.sources + [source]
        pay = current.posting.compensation or posting.compensation
        if ranked.score > current.score:
            best[key] = ranked
        best[key].posting.sources = merged
        best[key].posting.compensation = pay
    ordered = sorted(best.values(), key=lambda r: (-r.score, r.tier, r.posting.company.lower(), r.posting.title.lower()))
    return ordered[:limit] if limit else ordered
