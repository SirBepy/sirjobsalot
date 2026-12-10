"""Reads the applications sent so far from the vault log, for the board's Applied view.

A row counts when its Status starts with "Applied". Its day is the last ISO date written in the status text before
any mail suffix (the day the form was sent), else the row's first column (the day it was picked).

The mail check (the owner's private mail notes) appends "; Reply: <waiting|positive|negative|info> <YYYY-MM-DD of the newest mail>" to the
status, and "; Followed up <YYYY-MM-DD>" once a follow-up mail went out. A row without a Reply suffix is "unchecked".
"""

from __future__ import annotations

import re
from pathlib import Path

DATE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
# The mail suffixes carry dates of their own, so the sent day is read from the text before the first of them.
MAIL_SUFFIX = re.compile(r";\s*(?:Reply:|Followed up)")
# The date is optional: a row nothing has arrived for yet is "Reply: waiting" with no mail date to give.
REPLY = re.compile(r";\s*Reply:\s*(waiting|positive|negative|info)(?:\s+(20\d\d-\d\d-\d\d))?")
FOLLOWED_UP = re.compile(r";\s*Followed up\s+(20\d\d-\d\d-\d\d)")
REPLY_STATES = ("waiting", "positive", "negative", "info")
# A cell may hold an escaped pipe ("Senior Engineer \| Studio"), which is text, not a column break.
CELL_SPLIT = re.compile(r"(?<!\\)\|")

COLUMNS = ("picked", "company", "role", "location", "pay", "source", "posting", "cv", "status")


def split_row(line: str) -> list[str] | None:
    """The cells of one markdown table row, or None when the line is not a data row."""
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|")):
        return None
    cells = [c.strip().replace("\\|", "|") for c in CELL_SPLIT.split(s[1:-1])]
    if len(cells) != len(COLUMNS) or not DATE.fullmatch(cells[0]):
        return None
    return cells


def applied_through(source: str, status: str) -> str:
    """Where the form was sent, which is not always where the posting was found (a Himalayas job is sent on the
    employer's own site)."""
    low = f"{source} {status}".lower()
    if "toptal" in low:
        return "Toptal"
    if "proxify" in low:
        return "Proxify"
    if source.strip().lower() == "linkedin" and "easy apply" in status.lower():
        return "LinkedIn Easy Apply"
    for site in ("justjoin.it", "Wellfound"):
        # Only the site's own form: a job found there and sent to the employer says so in its status.
        if status.lower().startswith(f"applied ({site.lower()},"):
            return site
    return "Employer site"


def reply_of(status: str) -> tuple[str, str | None, str | None]:
    """(state, date of the newest mail, follow-up date) from a status text; state is "unchecked" with no suffix."""
    # The last suffix wins, so a check that appended instead of replacing still reads its newest result.
    reply, followed = list(REPLY.finditer(status))[-1:], list(FOLLOWED_UP.finditer(status))[-1:]
    return (reply[0].group(1) if reply else "unchecked", reply[0].group(2) if reply else None,
            followed[0].group(1) if followed else None)


def parse(text: str) -> list[dict]:
    """Applied rows, oldest first. A row nothing has answered is only waiting, however old (the owner, 2026-12-06)."""
    out = []
    for line in text.splitlines():
        cells = split_row(line)
        if cells is None:
            continue
        row = dict(zip(COLUMNS, cells))
        if not row["status"].startswith("Applied"):
            continue
        sent = DATE.findall(MAIL_SUFFIX.split(row["status"])[0])
        day = sent[-1] if sent else row["picked"]
        state, reply_date, followed_up = reply_of(row["status"])
        out.append({
            "date": day,
            "company": row["company"],
            "role": row["role"],
            "found_on": row["source"] or "Unknown",
            "through": applied_through(row["source"], row["status"]),
            "reply": state,
            "reply_date": reply_date,
            "followed_up": followed_up,
        })
    out.sort(key=lambda e: e["date"])
    return out


def reply_counts(entries: list[dict]) -> dict:
    """Totals for the counts strip. "answered" is every reply that is not an automatic receipt."""
    by = {s: sum(1 for e in entries if e["reply"] == s) for s in (*REPLY_STATES, "unchecked")}
    return {
        "applied": len(entries),
        "waiting": by["waiting"],
        "answered": by["positive"] + by["negative"] + by["info"],
        "positive": by["positive"],
        "negative": by["negative"],
        "info": by["info"],
        "unchecked": by["unchecked"],
    }


def counts_line(entries: list[dict]) -> str:
    c = reply_counts(entries)
    unchecked = f", {c['unchecked']} not mail-checked yet" if c["unchecked"] else ""
    return (f"Applied: {c['applied']} sent, {c['waiting']} waiting, {c['answered']} answered "
            f"({c['positive']} positive, {c['negative']} negative, {c['info']} info){unchecked}")


def load(path: Path) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(f"the applications log is missing: {path}")
    return parse(path.read_text(encoding="utf-8"))
