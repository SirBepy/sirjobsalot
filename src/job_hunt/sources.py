"""Reads career-ops scan output (career-data/data/) into Posting records."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from pathlib import Path

from job_hunt.rank import Posting

# Column order of scan-history.tsv, from vendor/career-ops/lib/scan-history-columns.mjs.
# The file is positional and its own header can be stale, so this order is the authority.
HISTORY_COLUMNS = [
    "url", "first_seen", "portal", "title", "company", "status", "location", "fingerprint",
    "posted_at", "trust_score", "trust_flags", "normalized_company", "requisition_id",
    "language", "listing_key", "closes_at",
]


def _unescape(cell: str) -> str:
    # Mirrors unescapeFormulaCell: career-ops prefixes a quote to cells that start like a spreadsheet formula.
    return re.sub(r"^'(?='*[=+\-@])", "", cell)


def _parse_date(value: str) -> date | None:
    value = value.strip()
    if not value:
        return None
    try:
        if value.isdigit() and len(value) != 8:
            stamp = int(value)
            # Providers report epoch seconds or milliseconds.
            if stamp > 10**11:
                stamp //= 1000
            parsed = datetime.fromtimestamp(stamp, tz=timezone.utc).date()
        else:
            # Covers "2026-11-12", "2026-11-12T08:00:00Z" and the compact "20261112".
            parsed = date.fromisoformat(value[:10] if "-" in value else value[:8])
    except (ValueError, OverflowError, OSError):
        return None
    # A date outside this window is a parsing accident, not a posting date.
    return parsed if 2000 <= parsed.year <= 2100 else None


def read_history(path: Path, first_seen: date) -> list[Posting]:
    """Postings the scanner added on the given day."""
    if not path.exists():
        return []
    postings = []
    # split("\n"), not splitlines(): a title may hold U+2028 or a form feed, which splitlines() would cut a row on.
    for line in path.read_text(encoding="utf-8").split("\n"):
        cells = [_unescape(c) for c in line.rstrip("\r").split("\t")]
        row = dict(zip(HISTORY_COLUMNS, cells))
        if row.get("url") in (None, "", "url"):
            continue
        if row.get("status") != "added" or row.get("first_seen") != first_seen.isoformat():
            continue
        postings.append(Posting(
            url=row["url"],
            company=row.get("company", ""),
            title=row.get("title", ""),
            location=row.get("location", ""),
            portal=row.get("portal", ""),
            posted=_parse_date(row.get("posted_at", "")),
        ))
    return postings


def read_compensation(path: Path) -> dict[str, str]:
    """URL to compensation text from the unchecked lines of data/pipeline.md (its 5th column)."""
    if not path.exists():
        return {}
    comp = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("- [ ] "):
            continue
        cells = [c.strip() for c in line[6:].split(" | ")]
        # Labeled segments ("posted: 2026-11-10", "yrs: 5+") ride after the positional cells; the URL's "https:" has no space.
        positional = [c for c in cells if not re.match(r"^[a-z]+: ", c)]
        if len(positional) >= 5 and positional[4]:
            comp[positional[0]] = positional[4]
    return comp
