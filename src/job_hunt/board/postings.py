"""Seniority and technologies, read only from posting data: titles, portal snippets (technologies only) and the board
responses the scan cached under career-data/data/cache/http.

Nothing is guessed: a posting whose data names no level or technology gets an empty list, which the board shows as
"unknown".
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from job_hunt import card

LEVELS = [
    ("Junior", r"\b(intern(ship)?|junior|jr|graduate|trainee|apprentice|entry[ -]level)\b"),
    ("Mid", r"\b(mid(?![ -]?market)([ -]?level)?|middle|intermediate|medior)\b"),
    ("Senior", r"\b(senior|sr)\b"),
    ("Lead", r"\blead\b(?![ -]?gen)"),
    ("Staff+", r"\b(staff(?![ -]?augment)|principal|architect)\b"),
    ("Manager+", r"\b(manager|director|head|vp|vice president)\b"),
]
LEVEL_NAMES = [name for name, _ in LEVELS]
SENIORITY_FIELD = {"entry-level": "Junior", "mid-level": "Mid", "senior": "Senior", "manager": "Manager+",
                   "director": "Manager+", "executive": "Manager+"}

# (name, pattern for a title or tag, pattern for long posting text). Long text is matched case-sensitively and only on
# spellings that are not also English words there ("go", "node", "react quickly").
_TECH = [
    ("React", r"\breact(\.?js)?\b(?![ -]?native)", r"\bReact(\.js|JS)?\b(?![ -]?[Nn]ative)"),
    ("React Native", r"\breact[ -]?native\b", r"\bReact[ -]?Native\b"),
    ("Next.js", r"\bnext[. ]?js\b", r"\bNext\.?[Jj][Ss]\b"),
    ("TypeScript", r"\btypescript\b", r"\bTypeScript\b"),
    ("JavaScript", r"\bjavascript\b|(?<!node )(?<!next )(?<!react )(?<![.\-])\bjs\b", r"\bJavaScript\b"),
    ("Node.js", r"\bnode([. ]?js)?\b|\bnest[.]?js\b", r"\bNode\.?[Jj][Ss]\b|\bNest\.?JS\b"),
    ("Flutter", r"\bflutter\b", r"\bFlutter\b"),
    ("Dart", r"\bdart\b", r"\bDart\b"),
    ("Angular", r"\bangular(\.?js)?\b", r"\bAngular(JS)?\b"),
    ("Vue", r"\b(vue(\.?js)?|nuxt(\.?js)?)\b", r"\b(Vue(\.js)?|VueJS|Nuxt)\b"),
    ("Svelte", r"\bsvelte(kit)?\b", r"\bSvelte(Kit)?\b"),
    ("Java", r"\bjava\b(?![ -]?script)|\bspring boot\b", r"\bJava\b(?![ -]?[Ss]cript)"),
    ("Kotlin", r"\bkotlin\b", r"\bKotlin\b"),
    ("Swift", r"\bswift(ui)?\b", r"\bSwift(UI)?\b"),
    ("iOS", r"\bios\b", r"\biOS\b"),
    ("Android", r"\bandroid\b", r"\bAndroid\b"),
    ("Python", r"\b(python|django|fastapi)\b", r"\b(Python|Django|FastAPI)\b"),
    ("Go", r"\bgolang\b|[(/]\s*go\b(?!-)|\bgo\s*(?=/|developer\b|engineer\b)|[,|–-]\s*go\s*\)?\s*$", r"\bGolang\b"),
    ("Ruby", r"\b(ruby|rails)\b", r"\bRuby\b"),
    ("PHP", r"\b(php|laravel|symfony)\b", r"\b(PHP|Laravel|Symfony)\b"),
    ("Rust", r"\brust\b", r"\bRust\b"),
    ("C# / .NET", r"\bc#|(?<!\w)\.net\b|\basp\.net\b|\bdotnet\b", r"\bC#|(?<!\w)\.NET\b|\bASP\.NET\b"),
    ("C++", r"\bc\+\+", r"\bC\+\+"),
    ("GraphQL", r"\bgraphql\b", r"\bGraphQL\b"),
    ("PostgreSQL", r"\bpostgres(ql)?\b", r"\bPostgre(s|SQL)\b"),
    ("Supabase", r"\bsupabase\b", r"\bSupabase\b"),
    ("Firebase", r"\bfirebase\b", r"\bFirebase\b"),
    ("AWS", r"\baws\b", r"\bAWS\b"),
    ("Docker", r"\bdocker\b", r"\bDocker\b"),
    ("Kubernetes", r"\bkubernetes\b", r"\bKubernetes\b"),
    ("Playwright", r"\bplaywright\b", r"\bPlaywright\b"),
    ("Electron", r"\belectron\b", r"\bElectron\b"),
    ("Tauri", r"\btauri\b", r"\bTauri\b"),
    ("Gatsby", r"\bgatsby\b", r"\bGatsby\b"),
    ("Roblox / Luau", r"\b(roblox|luau)\b", r"\b(Roblox|Luau)\b"),
    ("Salesforce", r"\bsalesforce\b", r"\bSalesforce\b"),
    ("WordPress", r"\bwordpress\b", r"\bWordPress\b"),
    ("Shopify", r"\bshopify\b", r"\bShopify\b"),
]
_LOOSE = [(name, re.compile(loose, re.I)) for name, loose, _ in _TECH]
_STRICT = [(name, re.compile(strict)) for name, _, strict in _TECH]
# In prose these also open ordinary sentences ("React to incidents", "Swift onboarding"): opening one before a lowercase
# word proves nothing.
_SENTENCE_OPENER = re.compile(r"(^\s*|[.!?]\s+)(React|Swift|Rust|Dart|Electron)(?= [a-z])")


def levels_of(title: str, fields: list[str] = ()) -> list[str]:
    """The level the title names, else what the board's own seniority field says. Prose is not read: "a mid-sized
    company" or "mentor entry-level developers" says nothing about the job."""
    found = [name for name, pattern in LEVELS if re.search(pattern, title, re.I)]
    if not found:
        found = [SENIORITY_FIELD[f.casefold()] for f in fields if f.casefold() in SENIORITY_FIELD]
    return sorted(set(found), key=LEVEL_NAMES.index)


def tech_of(short: list[str], long: list[str] = (), named: list[str] = ()) -> list[str]:
    """Technologies named in titles and tags (`short`) or in prose such as snippets and posting text (`long`), plus the
    ones already `named` by an earlier reading, in list order."""
    found = set(named)
    found |= {name for text in short for name, pattern in _LOOSE if pattern.search(text)}
    prose = [_SENTENCE_OPENER.sub(r"\1", text) for text in long]
    found |= {name for text in prose for name, pattern in _STRICT if pattern.search(text)}
    return [name for name, _, _ in _TECH if name in found]


# --- the scan's cached board responses ---------------------------------------------------------------------------

_URL_FIELDS = ("absolute_url", "url", "applicationLink", "guid", "hostedUrl", "jobUrl", "apply_url", "applyUrl")
_TEXT_FIELDS = ("description", "content", "descriptionPlain", "additionalPlain", "openingPlain", "excerpt", "story_text")
_parsed: dict[Path, tuple[tuple, dict]] = {}  # per file: parsing 46 MB again on every page load would be felt


def _plain(text: str) -> str:
    return re.sub(r"<[^>]*>", " ", html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", text)))


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _rss(body: str) -> dict:
    out = {}
    for item in re.findall(r"<item>(.*?)</item>", body, re.S):
        link = re.search(r"<link>(.*?)</link>", item, re.S)
        if not link:
            continue
        text = re.findall(r"<description>(.*?)</description>", item, re.S)
        tags = re.findall(r"<(?:category|skills)>(.*?)</(?:category|skills)>", item, re.S)
        out[card.normalize_url(_plain(link.group(1)).strip())] = (text, tags, [])
    return out


def _listing(data) -> dict:
    if isinstance(data, dict):
        data = data.get("jobs") or data.get("hits") or []
    out = {}
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        urls = {item[k] for k in _URL_FIELDS if isinstance(item.get(k), str) and item[k].startswith("http")}
        if not urls:
            continue
        text = [item[k] for k in _TEXT_FIELDS if isinstance(item.get(k), str)]
        posting = (text, _strings(item.get("tags")), _strings(item.get("seniority")))
        out.update({card.normalize_url(u): posting for u in urls})
    return out


def _read_response(path: Path) -> dict:
    try:
        body = json.loads(path.read_text(encoding="utf-8"))["body"]
        return _rss(body) if body.lstrip().startswith("<") else _listing(json.loads(body))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}  # the cache is an extra source: an odd file only leaves those postings "unknown"


def _responses(folder: Path):
    """(postings, findings) of every cached response, parsed again only when its file changed."""
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        try:
            stat = path.stat()
        except OSError:
            continue
        sig = (stat.st_mtime_ns, stat.st_size)
        if _parsed.get(path, (None,))[0] != sig:
            _parsed[path] = (sig, _read_response(path), {})
        yield _parsed[path][1], _parsed[path][2]


_BLOCK_EDGE = re.compile(r"<(/?)(script|style)\b", re.I)


def _without_blocks(text: str) -> str:
    """`text` without its script and style elements, in one pass: a lazy pattern takes seconds on many unclosed ones."""
    out, kept, opened = [], 0, None
    for edge in _BLOCK_EDGE.finditer(text):
        closing, tag = edge[1], edge[2].lower()
        if not closing and opened is None:
            opened = (edge.start(), tag)
        elif closing and opened and opened[1] == tag:
            end = text.find(">", edge.end())
            if end < 0:
                break
            out.append(text[kept:opened[0]])
            kept, opened = end + 1, None
    return " ".join([*out, text[kept:]])


def readable(text: str) -> str:
    """Posting HTML (sometimes escaped HTML) as plain text that keeps its paragraphs and list lines."""
    text = _without_blocks(html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", text)))
    text = re.sub(r"<li\b[^<>]*>", "\n- ", text, flags=re.I)
    text = re.sub(r"<(br|/p|/div|/h[1-6]|/ul|/ol|/tr)\b[^<>]*>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^<>]*>", "", text)).replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def description(folder: Path, wanted: set[str]) -> str | None:
    """The fullest posting text the cached responses hold for any of the `wanted` addresses."""
    best = ""
    for raw, _ in _responses(folder):
        for url in wanted & raw.keys():
            text = "\n\n".join(filter(None, (readable(t) for t in raw[url][0])))
            best = max(best, text, key=len)
    return best or None


def cached_postings(folder: Path, wanted: set[str]) -> dict:
    """{normalized url: {"tech", "seniority"}} for the `wanted` postings found in the cached responses."""
    out: dict = {}
    for raw, findings in _responses(folder):
        for url in wanted & raw.keys():
            # Matching every technology against thousands of postings takes seconds, so only the wanted ones are read.
            if url not in findings:
                text, tags, seniority = raw[url]
                # A tag that is the bare word "go" names the language; in a title or prose the word proves nothing.
                go = ["Go"] if any(_plain(t).strip().casefold() == "go" for t in tags) else []
                findings[url] = (tech_of([_plain(t) for t in tags], [_plain(t) for t in text], go), seniority)
            tech, seniority = findings[url]
            seen = out.get(url, {"tech": [], "seniority": []})
            out[url] = {"tech": sorted(set(seen["tech"]) | set(tech)),
                        "seniority": sorted(set(seen["seniority"]) | set(seniority))}
    return out
