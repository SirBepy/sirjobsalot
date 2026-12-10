"""One self-contained static HTML page of the job-hunt stats, for Conductor's preview panel.

Built from the same data as `--summary` and the board's page: `feed.summary_lines` for the 3 board lines,
`applied.counts_line` for the application line, `applied.reply_counts` for the big numbers, `needs.load` for what
waits on the owner and `jobs.build` for the jobs that were not applied to. No scripts, no external files.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from html import escape
from pathlib import Path

from job_hunt.board import applied, feed, jobs

NEWEST_ROWS = 10
WHY_CHARS = 120
NOT_APPLIED = {"waiting": "waiting on you", "check": "to check", "blocked": "blocked", "closed": "position closed",
               "skipped": "skipped",
               "queued": "not yet", "other": "other"}
PUSH_SCRIPT = Path.home() / ".claude" / "skills" / "preview" / "push_html.py"
SLUG, TITLE = "job-dashboard", "Job hunt"

# Dot colour per reply state; "unchecked" is grey so a row nobody has mail-checked yet is not read as "waiting".
DOT = {"waiting": "#8b93a1", "positive": "#3fb950", "negative": "#f85149", "info": "#d29922", "unchecked": "#4b5260"}

CSS = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;padding:14px;background:#0f1218;color:#e6e9ef;font:14px/1.45 system-ui,sans-serif}
h1{font-size:17px;margin:0 0 2px}
h2{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:#8b93a1;margin:22px 0 8px}
.stamp{color:#8b93a1;font-size:12px}
.counts{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin-top:12px}
.count{background:#171c26;border:1px solid #232a38;border-radius:8px;padding:10px 12px}
.count b{display:block;font-size:28px;line-height:1.1}
.count span{font-size:12px;color:#8b93a1}
.split{font-size:12px;color:#8b93a1;margin-top:3px}
.lines{margin:0;padding:0;list-style:none}
.lines li{padding:5px 0;border-bottom:1px solid #1d2331}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;color:#8b93a1;font-weight:500;font-size:11px;padding:4px 6px 4px 0}
td{padding:6px 6px 6px 0;border-top:1px solid #1d2331;vertical-align:top}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px}
.need{margin:0;padding:0;list-style:none}
.need li{padding:6px 0;border-bottom:1px solid #1d2331}
.tag{font-size:11px;color:#8b93a1}
.empty{color:#8b93a1}
"""


def _count(n: int, label: str, extra: str = "") -> str:
    sub = f'<div class="split">{escape(extra)}</div>' if extra else ""
    return f'<div class="count"><b>{n}</b><span>{escape(label)}</span>{sub}</div>'


def _clip(text: str) -> str:
    return text if len(text) <= WHY_CHARS else text[:WHY_CHARS - 3].rstrip() + "..."


def _needs(items: list[dict]) -> str:
    """The board's "Needs you" list, the open items only and without their links: this page opens nothing."""
    out = []
    for item in items:
        if item["done_on"]:
            continue
        detail = f'<div class="tag">{escape(_clip(item["detail"]))}</div>' if item["detail"] else ""
        out.append(f'<li><b>{escape(item["title"])}</b>{detail}</li>')
    return f'<ul class="need">{"".join(out)}</ul>' if out else '<p class="empty">Nothing waiting on you.</p>'


def _not_applied(found: list[dict]) -> str:
    """The newest jobs something stood in the way of. Jobs merely not handled yet are only counted."""
    passed = [j for j in found if not j["archived"] and j["outcome"] not in ("applied", "queued")][:NEWEST_ROWS]
    if not passed:
        return '<p class="empty">Nothing was passed over.</p>'
    rows = "".join(
        f'<tr><td>{escape(j["date"])}</td><td>{escape(j["company"])}</td><td>{escape(j["role"])}</td>'
        f'<td>{escape(NOT_APPLIED[j["outcome"]])}: {escape(_clip(j["reason"]))}</td></tr>'
        for j in passed)
    return f'<table><tr><th>Date</th><th>Company</th><th>Role</th><th>Why</th></tr>{rows}</table>'


def render(board: dict, entries: list[dict], found: list[dict], needs_items: list[dict], now: datetime,
           problems: list[str] | None = None) -> str:
    """`found` is every job from `jobs.build`, applied or not; `needs_items` is `needs.load`."""
    counts = applied.reply_counts(entries)
    by = jobs.outcome_counts(found)
    lines = [*feed.summary_lines(board, now), applied.counts_line(entries)]
    cards = "".join([
        _count(counts["applied"], "applied"),
        _count(by["not_applied"], "not applied", ", ".join(f"{by[o]} {label}" for o, label in NOT_APPLIED.items() if by[o])),
        _count(counts["waiting"], "waiting for a reply"),
        _count(counts["answered"], "answered", f"{counts['positive']} positive, {counts['negative']} negative, {counts['info']} info"),
    ])
    rows = "".join(
        f'<tr><td>{escape(e["date"])}</td><td>{escape(e["company"])}</td><td>{escape(e["role"])}</td>'
        f'<td>{escape(e["through"])}</td>'
        f'<td><span class="dot" style="background:{DOT[e["reply"]]}"></span>{escape(e["reply"])}</td></tr>'
        for e in list(reversed(entries))[:NEWEST_ROWS])
    table = (f'<table><tr><th>Sent</th><th>Company</th><th>Role</th><th>Through</th><th>Reply</th></tr>{rows}</table>'
             if rows else '<p class="empty">No applications yet.</p>')
    warn = "".join(f'<p class="empty">problem: {escape(p)}</p>' for p in problems or [])
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="preview-template" content="bare">'
        f"<title>{TITLE}</title><style>{CSS}</style></head><body>"
        f'<h1>Job hunt</h1><div class="stamp">Generated {escape(now.strftime("%Y-%m-%d %H:%M"))}</div>'
        f'<div class="counts">{cards}</div>'
        f'<h2>Today</h2><ul class="lines">{"".join(f"<li>{escape(l)}</li>" for l in lines)}</ul>'
        f"<h2>Needs the owner</h2>{_needs(needs_items)}"
        f"<h2>Newest applications</h2>{table}"
        f"<h2>Newest not applied</h2>{_not_applied(found)}{warn}"
        "</body></html>")


def push(html_path: Path) -> int:
    """Hands the page to the preview skill's pusher. The panel scopes a push to the chat that runs it
    (CLAUDE_CODE_SESSION_ID), so only the main job-hunt chat may call this."""
    cmd = [sys.executable, str(PUSH_SCRIPT), str(html_path), "--slug", SLUG, "--title", TITLE]
    return subprocess.run(cmd).returncode
