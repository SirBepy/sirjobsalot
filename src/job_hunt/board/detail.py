"""Everything stored about one job, for the panel a row click opens: the posting text, what was sent, the employer's
mails with their scan results, and the one thing to do next.

Reads only. Whatever no source holds is left empty, and the panel says "not stored": nothing is filled in by guessing.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from urllib.parse import urlsplit

from job_hunt import card, followup, mailscan
from job_hunt.autopick import LINK, role_key
from job_hunt.board import applied, feed, jobs, model, postings
from job_hunt.board.store import Store

DESCRIPTION_LIMIT = 8000
# "### <form or posting address> Company (2026-11-29)"; the company is missing where the address already names it.
ANSWERS_HEADING = re.compile(r"^###\s+<(https?://[^>\s]+)>\s*(.*?)\s*(?:\((20\d\d-\d\d-\d\d)\))?\s*$")
BRUSH_UP = re.compile(r"^(?:- )?Brush up:\s*(\S.*)$")
# An address as a status text writes it: with or without https://, down to a bare host.
STATUS_ADDRESS = re.compile(r"(?<![\w@./-])(?:https?://)?(?:[\w-]{1,63}\.){1,10}[a-z]{2,63}(?::\d+)?(?:/[^\s<>,;()]*)?", re.I)


def answer_entries(log_text: str) -> list[dict]:
    """The "Submitted answers" entries of the vault note (the owner's private apply notes "Log every submission")."""
    out: list[dict] = []
    entry = None
    for line in log_text.splitlines():
        heading = ANSWERS_HEADING.match(line)
        if heading:
            entry = {"url": heading[1], "company": heading[2], "date": heading[3], "lines": []}
            out.append(entry)
        elif line.startswith(("#", "|")):  # another section, or table rows appended below the answers
            entry = None
        elif entry is not None and line.strip():
            entry["lines"].append(line.strip())
    return out


def _clauses(text: str) -> list[str]:
    """Splits "a; b (c; d); e" on the semicolons that are not inside brackets or quotes."""
    out, start, depth, quoted = [], 0, 0, False
    for i, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif char == "(":
            depth += 1
        elif char == ")":
            depth = max(depth - 1, 0)
        elif char == ";" and not depth and not quoted:
            out.append(text[start:i])
            start = i + 1
    return [part.strip() for part in [*out, text[start:]] if part.strip()]


def answer_fields(lines: list[str]) -> list[dict]:
    """[{"label", "text"}]: a quoted answer keeps its question as the label, a compact line is split into its clauses."""
    out = []
    for line in lines:
        body = line[2:] if line.startswith("- ") else line
        quoted = re.match(r'^([^:"]{2,120}):\s*"(.*)"\.?$', body)
        if quoted:
            out.append({"label": quoted[1].strip(), "text": quoted[2]})
        else:
            out += [{"label": None, "text": part.rstrip(".")} for part in _clauses(body)]
    return out


def _belongs(job: dict, others: set[str], links: set[str], company: str, role: str) -> bool:
    """Whether something naming these posting links, company and role is about `job`: its own link first, else company
    plus role when the links point at no other job."""
    if links & set(job["links"]):
        return True
    return not links & others and role_key(company, role) == role_key(job["company"], job["role"])


def _rows(log_text: str) -> list[dict]:
    out = []
    for line in log_text.splitlines():
        cells = applied.split_row(line)
        if cells is not None:
            row = dict(zip(applied.COLUMNS, cells))
            row["links"] = {card.normalize_url(u) for u in LINK.findall(row["posting"])}
            out.append(row)
    return out


def _place(address: str) -> tuple[str, str, str]:
    """(host, path, query), to tell whether two addresses name the same form; a closing "/apply" does not matter.
    Raises ValueError for an address that cannot be read."""
    parts = urlsplit(card.normalize_url(address if "://" in address else "https://" + address))
    return parts.netloc, parts.path.removesuffix("/apply"), parts.query


def _named(status: str) -> set[tuple[str, str, str]]:
    out = set()
    for found in STATUS_ADDRESS.findall(status):
        try:
            out.add(_place(found.rstrip(".:")))
        except ValueError:
            pass  # an address nobody can read names no form
    return out


def _answers(log_text: str, job: dict, others: set[str], mine: list[dict], rows: list[dict]) -> tuple[list[dict], list[str]]:
    """(entries, brush_up): what was sent, and apart from it the entries' "Brush up:" lines, which were never sent."""
    out, brush = [], []
    named = [(r, _named(r["status"])) for r in rows]
    for entry in answer_entries(log_text):
        try:
            link, place = card.normalize_url(entry["url"]), _place(entry["url"])
        except ValueError:
            continue  # a heading with a malformed address belongs to no job
        found = link in job["links"]
        if not found and link not in others:
            # Older entries are headed by the employer's form, which the job's row names only inside its status text:
            # the same address, or its bare host when no other row names that host.
            naming = [(r, places) for r, places in named if any(p[0] == place[0] for p in places)]
            found = any(r in mine and place in places for r, places in naming) \
                or (len(naming) == 1 and naming[0][0] in mine and (place[0], "", "") in naming[0][1])
        if found:
            sent = []
            for line in entry["lines"]:
                note = BRUSH_UP.match(line)
                if note:
                    brush.append(note[1])
                else:
                    sent.append(line)
            if sent:
                out.append({"url": entry["url"], "date": entry["date"], "fields": answer_fields(sent)})
    return out, list(dict.fromkeys(brush))


def _sent(log_text: str, job: dict, others: set[str]) -> dict:
    rows = _rows(log_text)
    mine = [r for r in rows if _belongs(job, others, r["links"], r["company"], r["role"])]
    handled = [r for r in mine if not r["status"].startswith("Picked")]
    # A sent row says the most; without one the latest handling of the posting speaks.
    best = next((r for r in handled if r["status"].startswith("Applied")), handled[-1] if handled else None)
    answers, brush_up = _answers(log_text, job, others, mine, rows)
    return {
        "note": applied.MAIL_SUFFIX.split(best["status"])[0].strip() if best else None,
        "cv": best["cv"] if best and best["cv"] not in ("", "-") else None,
        "answers": answers,
        "brush_up": brush_up,
    }


def _posting(paths: feed.Paths, store: Store, job: dict, saved: dict) -> dict:
    """{"text", "source"}: the text kept at apply time, else the scan's cached response, else a portal snippet."""
    links = set(job["links"])
    kept = (saved.get(u) for u in sorted(links))
    text = next((s["text"] for s in kept if isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"]), None)
    if text:
        return {"text": text[:DESCRIPTION_LIMIT], "source": "saved when the form was sent", "cut": len(text) > DESCRIPTION_LIMIT}
    text = postings.description(paths.engine_data / "cache" / "http", links)
    if text:
        return {"text": text[:DESCRIPTION_LIMIT], "source": "from the job board's listing", "cut": len(text) > DESCRIPTION_LIMIT}
    found = [(i["url"], i["snippet"]) for i in model.parse_portal_items(paths.portal_items)[0]]
    found += [((d.get("item") or {}).get("url"), (d.get("item") or {}).get("snippet")) for d in store.decisions]
    for url, snippet in found:
        if isinstance(url, str) and isinstance(snippet, str) and snippet.strip() and card.normalize_url(url) in links:
            return {"text": snippet.strip(), "source": "a short extract, not the whole posting", "cut": False}
    return {"text": None, "source": None, "cut": False}


def _mails(data: dict, job: dict, others: set[str], today: date, problems: list[str]) -> list[dict]:
    out = []
    for key, mail in data["mails"].items():
        try:
            links = {card.normalize_url(mail["posting"])} if mail.get("posting") else set()
            if not _belongs(job, others, links, mail["company"], mail.get("role") or ""):
                continue
            result = mail.get("scan") or mailscan.scan(mail, today)
            gmail = mail.get("gmail_link") or ""
            action = mail.get("action")
            if action is not None and not isinstance(action.get("summary"), str):
                raise ValueError("an action without a summary")
            # The next step reads these, for every job at once: an odd one must cost its own mail, not the page.
            if any(not isinstance(r.get("level"), str) or not isinstance(r.get("text"), str) for r in result["reasons"]):
                raise ValueError("an odd scan reason")
            if result["action"] is not None and not isinstance(result["action"], dict):
                raise ValueError("an odd scanned link")
            out.append({
                "id": str(mail["id"]), "received": str(mail["received"]), "from": str(mail["from"]),
                "subject": str(mail["subject"]), "text": str(mail.get("text") or ""), "truncated": bool(mail.get("truncated")),
                "gmail_link": gmail if gmail.startswith("https://mail.google.com/") else None,
                "state": mail.get("state"), "action": action,
                "attachments": [a.get("name") for a in mail.get("attachments") or []],
                "scan": {k: result[k] for k in ("verdict", "reasons", "links", "action", "notes", "checked_on", "looked_up")},
            })
        except (KeyError, TypeError, AttributeError, ValueError):
            problems.append(f"stored mail {key}: missing or odd fields; run the mail check again for it")
    out.sort(key=lambda m: m["received"], reverse=True)
    return out


def _day(value: str | None) -> str:
    """An ISO date the way the board writes days ("4 Dec"); anything else is shown as it is."""
    try:
        day = date.fromisoformat((value or "")[:10])
    except ValueError:
        return value or "an unknown day"
    return f"{day.day} {day:%b}"


NOT_SCAM = ("fine", "careful")  # any other verdict, a likely scam or one nobody knows, gets no button


def next_step(job: dict, mails: list[dict], draft: dict | None) -> dict | None:
    """The one thing the owner can do for this job. {"kind", "title", "detail", "due", "link", "button", "mail_link",
    "verdict", "reasons"}; None when nothing is pending and nothing is waited for. "button" words the link when the
    kind's own word would be wrong."""
    def step(kind: str, title: str, detail: str = "", **more) -> dict:
        return {"kind": kind, "title": title, "detail": detail, "due": None, "link": None, "button": None,
                "mail_link": None, "verdict": None, "reasons": [], **more}

    def from_mail(kind: str, title: str, mail: dict, detail: str, **more) -> dict:
        result = mail["scan"]
        return step(kind, title, detail, mail_link=mail["gmail_link"], verdict=result["verdict"],
                    reasons=[r for r in result["reasons"] if r["level"] != "info"], **more)

    def answer(since: str | None) -> dict:
        """The stored reply draft as the step's button, unless it was written before what it would answer."""
        if not draft or str(draft.get("created") or "")[:10] < (since or "")[:10]:
            return {}
        link = _plain_link(draft["link"])
        return {"link": link, "button": "Open the reply draft"} if link else {}

    def reply_to(mail: dict) -> dict:
        """The stored draft for this mail; a likely scam is offered no reply either."""
        return answer(mail["received"]) if mail["scan"]["verdict"] in NOT_SCAM else {}

    if job["outcome"] == "waiting":
        return step("finish", "Finish the form", job["reason"], link=_plain_link(job["url"]))
    if job["outcome"] == "check":
        return step("check", "Check this one", job["reason"], link=_plain_link(job["url"]))
    if job["outcome"] != "applied":
        return None
    newest = mails[0] if mails else None
    if job["reply"] == "negative" or (newest and newest["state"] == "negative"):
        when = job["reply_date"] or (newest["received"][:10] if newest else None)
        return step("none", "Nothing to do", f"They said no{f' on {_day(when)}' if when else ''}.")
    asking = next((m for m in mails if m.get("action")), None)
    if asking:
        action = asking["action"]
        link = _verified_link(asking)
        asked = {"link": link} if link else reply_to(asking)
        return from_mail("mail", action["summary"], asking, f"Asked in their mail of {_day(asking['received'])}.",
                         due=action.get("due"), **asked)
    if job["reply"] in ("info", "positive") or (newest and newest["state"] in ("info", "positive")):
        if newest:
            return from_mail("read", "Read the reply and answer it", newest, f"Their mail of {_day(newest['received'])}.",
                             **reply_to(newest))
        return step("read", "Read the reply and answer it", f"A reply came on {_day(job['reply_date'])}; "
                    "its text is not stored, so find it in Gmail.", **answer(job["reply_date"]))
    if job["followed_up"]:
        return step("wait", "Waiting for their reply", f"Followed up on {_day(job['followed_up'])}.")
    if job["reply"] == "unchecked":
        return step("wait", "Waiting for their reply", "The mail check has not looked at this one yet.")
    if newest:
        return step("wait", "Waiting for their reply", f"Nothing asked of you in the mail of {_day(newest['received'])}.")
    return step("wait", "Waiting for their reply", f"Sent {_day(job['date'])}.")


def _verified_link(mail: dict) -> dict | None:
    """The link a mail asks the owner to press, as a button: only once Claude recorded how it verified it safe (the owner,
    2026-12-06), and never on a likely scam."""
    link = mail["scan"]["action"]
    checked = str(mail["action"].get("checked") or "").strip()
    if not link or not checked or any(v not in NOT_SCAM for v in (mail["scan"]["verdict"], link.get("verdict"))):
        return None
    return {**link, "checked": checked}


def _plain_link(url: str | None) -> dict | None:
    """A link of our own (the posting, a draft): shown with its host, nothing to scan."""
    if not url or not mailscan.web_link(url):
        return None
    return {"url": url, "host": mailscan.split_url(url)[1], "verdict": None, "reasons": []}


def build(paths: feed.Paths, store: Store, now: datetime, log_text: str, job_id: str) -> dict | None:
    """The detail of one job of `jobs.build`, or None when no job has that id."""
    found, _ = jobs.build(paths, store, now, log_text)
    job = next((j for j in found if j["id"] == job_id), None)
    if job is None:
        return None
    others = {u for j in found if j is not job for u in j["links"]} - set(job["links"])
    data, problems = _followup(paths)
    mails, step = _mails_and_step(data, job, others, now.date(), problems)
    return {
        "id": job_id,
        "posting": _posting(paths, store, job, data["postings"]),
        "sent": _sent(log_text, job, others),
        "mails": mails,
        "next": step,
        "problems": problems,
    }


def _followup(paths: feed.Paths) -> tuple[dict, list[str]]:
    try:
        return followup.load(paths.followup), []
    except model.BoardDataError as exc:
        return {s: {} for s in followup.SECTIONS}, [str(exc)]


def _mails_and_step(data: dict, job: dict, others: set[str], today: date, problems: list[str]) -> tuple[list[dict], dict | None]:
    mails = _mails(data, job, others, today, problems)
    drafts = [data["drafts"][u] for u in job["links"] if u in data["drafts"]]
    draft = next((d for d in drafts if isinstance(d, dict) and isinstance(d.get("link"), str)), None)
    if drafts and not draft:
        problems.append("a stored reply draft has no link; run the mail check again for it")
    return mails, next_step(job, mails, draft)
