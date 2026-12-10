"""Reads and validates the board's input files: competitions.json and portal-items.json.

A bad entry is reported as a readable problem and skipped, so one typo in a file Claude wrote does not blank the
whole board; the board shows every problem in a banner so a skipped entry is never silent.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from job_hunt.card import job_keys, normalize_url

KINDS = {"hackathon": "hack", "jam": "jam", "grant": "grant"}
AI_RULES = ("allowed", "encouraged", "banned", "unknown")
PORTAL_SOURCES = {"toptal": "Toptal", "proxify": "Proxify"}

# The page states there is no prize ("None", "No prize", "No cash prize", "n/a"). Anything else non-empty counts as a
# prize: cash, tokens, credits, licences, vouchers.
NO_PRIZE = re.compile(r"(none|n/a|no( \w+)? prizes?)[.!]?", re.I)


def valid_link(url: str) -> bool:
    """http(s) with a host: it becomes an href, and the page builds a URL object from it."""
    try:
        parts = urlsplit(url)
        return parts.scheme in ("http", "https") and bool(parts.hostname) and " " not in url
    except ValueError:
        return False


class BoardDataError(Exception):
    pass


def _read_list(path: Path, what: str) -> tuple[list, list[str]]:
    """A missing file is an empty tab, not an error. An unreadable one is one problem."""
    if not path.exists():
        return [], []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [], [f"{what} {path.name} is unreadable ({exc}); fix the file or delete it"]
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        data = data["items"]
    if not isinstance(data, list):
        return [], [f"{what} {path.name} must be a JSON list of items, got {type(data).__name__}"]
    return data, []


def _text(entry: dict, field: str, errors: list[str], required: bool = False) -> str | None:
    value = entry.get(field)
    if value is None or value == "":
        if required:
            errors.append(f"'{field}' is missing")
        return None
    if not isinstance(value, str):
        errors.append(f"'{field}' must be text, got {type(value).__name__}")
        return None
    return value.strip() or None


def _url(entry: dict, errors: list[str]) -> str | None:
    url = _text(entry, "url", errors, required=True)
    if url and not valid_link(url):
        # The link is rendered as a clickable href: a javascript: URL in a data file must never reach the page.
        errors.append(f"'url' must be an http:// or https:// link with a host, got {url!r}")
        return None
    return url


def _when(entry: dict, field: str, errors: list[str]) -> str | None:
    value = _text(entry, field, errors)
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        errors.append(f"'{field}' must be an ISO date and time like 2026-12-04T18:00:00+01:00, got {value!r}")
        return None
    if parsed.tzinfo is None:
        errors.append(f"'{field}' needs a timezone (+01:00 or Z), got {value!r}: a jam's hour means nothing without it")
        return None
    return value


def _bool(entry: dict, field: str, errors: list[str]) -> bool | None:
    value = entry.get(field)
    if value is None:
        return None
    if not isinstance(value, bool):
        errors.append(f"'{field}' must be true or false, got {value!r}")
        return None
    return value


def _label(index: int, entry: Any) -> str:
    name = entry.get("name") or entry.get("title") if isinstance(entry, dict) else None
    return f"item {index}" + (f" ({name})" if isinstance(name, str) and name else "")


def parse_competitions(path: Path) -> tuple[list[dict], list[str]]:
    raw, problems = _read_list(path, "competitions file")
    items: list[dict] = []
    for i, entry in enumerate(raw, 1):
        if not isinstance(entry, dict):
            problems.append(f"{path.name} {_label(i, entry)}: must be an object")
            continue
        errors: list[str] = []
        kind = _text(entry, "kind", errors, required=True)
        if kind and kind not in KINDS:
            errors.append(f"'kind' must be one of {', '.join(KINDS)}, got {kind!r}")
            kind = None
        ai_rule = _text(entry, "ai_rule", errors) or "unknown"
        if ai_rule not in AI_RULES:
            errors.append(f"'ai_rule' must be one of {', '.join(AI_RULES)}, got {ai_rule!r}")
            ai_rule = "unknown"
        name = _text(entry, "name", errors, required=True)
        url = _url(entry, errors)
        start, end = _when(entry, "start", errors), _when(entry, "end", errors)
        prize = _text(entry, "prize", errors)
        in_person = _bool(entry, "in_person", errors)
        eligible = _bool(entry, "eligible", errors)
        prize_items = entry.get("prize_items") or []
        if not isinstance(prize_items, list) or not all(isinstance(p, str) for p in prize_items):
            errors.append("'prize_items' must be a list of text lines")
            prize_items = []
        checked_on, source = _text(entry, "checked_on", errors, required=True), _text(entry, "source", errors, required=True)
        if kind == "grant" and not end:
            errors.append("a grant needs 'end' (its deadline)")
        if errors:
            problems.append(f"{path.name} {_label(i, entry)}: " + "; ".join(errors))
            continue
        assert kind and name and url and source and checked_on
        if prize is None and prize_items:
            prize = "; ".join(prize_items)  # the page listed individual prizes but no summary line
        if prize is None:
            prize_state = "unknown"
        elif NO_PRIZE.fullmatch(prize):
            prize_state, prize = "none", None
        else:
            prize_state = "prize"
        items.append({
            "job": False, "area": "comp", "tab": KINDS[kind], "kind": kind, "name": name, "host": _text(entry, "host", []),
            "url": url, "start": start, "end": end,
            "prize": prize, "prize_state": prize_state, "prize_items": prize_items, "prize_note": _text(entry, "prize_note", []),
            "ai_rule": ai_rule, "ai_quote": _text(entry, "ai_quote", []),
            "eligibility": _text(entry, "eligibility", []), "eligible": eligible,
            "in_person": bool(in_person), "city": _text(entry, "city", []),
            "source": source, "checked_on": checked_on, "note": _text(entry, "note", []),
            "_keys": {"url:" + normalize_url(url)},
        })
    return items, problems


def parse_portal_items(path: Path) -> tuple[list[dict], list[str]]:
    raw, problems = _read_list(path, "portal items file")
    items: list[dict] = []
    for i, entry in enumerate(raw, 1):
        if not isinstance(entry, dict):
            problems.append(f"{path.name} {_label(i, entry)}: must be an object")
            continue
        errors: list[str] = []
        source = _text(entry, "source", errors, required=True)
        if source and source.casefold() not in PORTAL_SOURCES:
            errors.append(f"'source' must be one of {', '.join(PORTAL_SOURCES)}, got {source!r}")
            source = None
        title, company = _text(entry, "title", errors, required=True), _text(entry, "company", errors, required=True)
        url = _url(entry, errors)
        if errors:
            problems.append(f"{path.name} {_label(i, entry)}: " + "; ".join(errors))
            continue
        assert source and title and company and url
        tab = source.casefold()
        items.append(job_item(
            tab=tab, title=title, company=company, url=url, board=PORTAL_SOURCES[tab],
            location=_text(entry, "location", []), pay=_text(entry, "pay", []), posted=_text(entry, "posted", []),
            snippet=_text(entry, "snippet", []), found_on=(_text(entry, "found_at", []) or "")[:10] or None,
        ))
    return items, problems


def job_item(*, tab: str, title: str, company: str, url: str, board: str, location: str | None, pay: str | None,
             posted: str | None, snippet: str | None, found_on: str | None) -> dict:
    keys = job_keys({"sources": [{"url": url}], "company": company, "title": title})
    return {
        "job": True, "area": "jobs", "tab": tab, "name": title, "company": company, "host": board, "url": url,
        "location": location, "pay": pay, "posted": posted, "snippet": snippet, "found_on": found_on,
        "_keys": keys,
    }
