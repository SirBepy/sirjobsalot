"""Every job Claude considered, each marked applied or not applied with the reason, for the board's Applied view.

The vault applications log is the record of what happened. Jobs it does not hold yet come from the shortlists, the
portal finds and the owner's board decisions, so a job that was skipped by its title or rejected shows up too. A job the owner
archived stays in the list, marked, so the page can show and restore it. Reads only: nothing here writes a file.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from job_hunt import card
from job_hunt.autopick import LINK, role_key
from job_hunt.board import applied, feed, model, platforms, postings
from job_hunt.board.store import Store
from job_hunt.rank import is_excluded_title, stack_skip

OUTCOMES = ("applied", "waiting", "check", "blocked", "closed", "skipped", "queued", "other")
# When two log rows are one posting: sent beats everything, a bare Picked row loses to everything, and among the other
# handlings the latest wins.
PROGRESS = {"applied": 0, "waiting": 1, "check": 1, "blocked": 1, "closed": 1, "skipped": 1, "other": 1, "queued": 2}
ATS_BOARDS = ("greenhouse", "lever", "ashby")  # the employer's own application system, not a job board
COMPETITION_SOURCES = ("itch.io",)
# A Blocked reason saying the job itself is gone. the owner's private apply notes writes "closed: <reason>"; the rest are older wordings.
# Anchored at the start: "one application per employer, the other role was filled" is not a closed job. Neither is
# "closed to applicants outside the US", which is about who may apply.
CLOSED = re.compile(r"closed(?::\s*|(?=\s*(?:\(|$)))|(?=posting (?:is )?(?:closed|gone|expired|removed|filled)\b(?!\s+(?:to|for|outside)\b)"
                    r"|posting says they are not actively hiring"
                    r"|no longer (?:in the .+? list|listed|accepting applications|open)\b(?!\s+(?:to|for|outside)\b)"
                    r"|(?:the )?(?:position|role) (?:is |was |has been )?(?:filled|closed)\b(?!\s+(?:to|for|outside)\b))", re.I)


def site_name(source: str) -> str:
    """Where a job was found, as one filterable name."""
    name = re.sub(r"\s*\(.*\)\s*$", "", source or "").strip()
    if name.casefold() in ATS_BOARDS:
        return "Employer site"
    return name if name and name != "-" else "Unknown"


def log_outcome(status: str) -> tuple[str, str]:
    """(outcome, reason) for a log row's Status text."""
    head = re.match(r"\w*", status).group(0)
    reason = status[len(head):].lstrip(" :").strip()
    if head == "Applied":
        return "applied", ""
    if head == "Picked":
        return "queued", ""
    if head == "Blocked":
        gone = CLOSED.match(reason)
        if gone:
            said = reason[gone.end():].strip()
            return "closed", "Position filled or closed" + (f": {said}" if said and not said.startswith("(") else f" {said}".rstrip())
        # the owner's private apply notes logs a posting dropped by the pick rule as "Blocked: stack: <reason>": a skip, not a wall.
        if reason.casefold().startswith("stack:"):
            return "skipped", "Outside your stack: " + reason[6:].strip()
        return "blocked", reason or status
    if head in ("Check", "Filled"):
        return ("check" if head == "Check" else "waiting"), reason or status
    return "other", status


def open_outcome(title: str, decision: str | None, picked: bool) -> tuple[str, str]:
    """(outcome, reason) for a job nothing was sent or logged for: the owner's buttons first, then the title rules."""
    if decision == "reject":
        return "skipped", "You rejected it on the board"
    if decision == "later":
        return "skipped", "You marked it Later on the board"
    why = "rejected by the rank rules" if is_excluded_title(title) else stack_skip(title)
    wanted = picked or decision == "apply"
    if why:
        return "skipped", f"Title outside the pick rule: {why}" + (" (picked before it)" if wanted else "")
    if wanted:
        return "queued", "Picked, not sent yet"
    return "queued", "Not handled yet: no line in the applications log"


def _status_date(status: str, picked: str, today: date) -> str:
    """When the row was handled: the last date in its status that can be that, so not a deadline or an older fact the
    reason quotes. Claude stamps a handling in brackets, so a bracketed date beats a bare one."""
    text = applied.MAIL_SUFFIX.split(status)[0]
    stamped = [d for group in re.findall(r"\(([^()]*)\)", text) for d in applied.DATE.findall(group)]
    for found in (stamped, applied.DATE.findall(text)):
        for day in reversed(found):
            if picked <= day <= today.isoformat():
                return day
    return picked


def _record(keys: set[str], own: set[str], company: str, role: str, url: str | None, site: str) -> dict:
    """`keys` are every identity the posting is mentioned with, `own` the links given as the posting itself."""
    return {"keys": set(keys), "own": set(own), "company": company, "role": role, "url": url, "site": site, "location": "", "pay": "",
            "date": "", "outcome": "queued", "reason": "", "logged": False, "through": None, "reply": None,
            "reply_date": None, "followed_up": None, "snippets": [],
            "also": [],  # other sites that listed the same posting
            "rows": set()}  # the log lines it comes from, each by an identity no other line has


def _fill(record: dict, location: str | None, pay: str | None) -> None:
    for field, value in (("location", location), ("pay", pay)):
        if not record[field] and value and value != "-":
            record[field] = value


class _Index:
    """The records so far, findable by any identity of a posting: a link, or company plus role."""

    def __init__(self):
        self.records: list[dict] = []
        self.by_key: dict = {}

    def add(self, record: dict) -> dict:
        self.records.append(record)
        self.claim(record, record["keys"])
        return record

    def claim(self, record: dict, keys: set[str]) -> None:
        record["keys"] |= keys
        for key in (*keys, role_key(record["company"], record["role"])):
            holder = self.by_key.setdefault(key, record)
            # A link belongs to the record it is the posting of, over one that only mentions it.
            if key in record["own"] and key not in holder["own"]:
                self.by_key[key] = record

    def find(self, keys, company: str) -> dict | None:
        # The exact link first, then company plus title. A link another employer's row only mentions (a general page
        # in its status) is not that employer's posting.
        ranked = sorted(keys, key=lambda k: (0 if str(k).startswith("url:") else 1 if str(k).startswith("ct:") else 2, str(k)))
        for key in ranked:
            record = self.by_key.get(key)
            if record is not None and (not str(key).startswith("url:") or key in record["own"] or _same_company(record, company)):
                return record
        return None

    def match(self, row: dict) -> dict | None:
        """The record a log row is another line about, if any."""
        queued = row["outcome"] == "queued"
        for key in sorted(row["keys"]):
            record = self.by_key.get(key)
            if record is None:
                continue
            if _same_company(record, row["company"]) and (key in row["own"] and key in record["own"]
                                                          or role_key(record["company"], record["role"]) == role_key(row["company"], row["role"])):
                return record
            if queued and key in row["own"] and key in record["own"]:  # the same posting, the employer spelled apart
                return record
        # A Picked row is superseded by any handling of the same role, also under another link.
        return self.by_key.get(role_key(row["company"], row["role"])) if queued else None


def _same_company(record: dict, company: str) -> bool:
    return role_key(record["company"], "") == role_key(company, "")


def _log_rows(text: str, today: date, competitions: set[str]) -> list[dict]:
    rows, seen = [], Counter()
    for line in text.splitlines():
        cells = applied.split_row(line)
        if cells is None:
            continue
        row = dict(zip(applied.COLUMNS, cells))
        links = LINK.findall(line)
        keys = {"url:" + card.normalize_url(u) for u in links}
        outcome, reason = log_outcome(row["status"])
        competition = keys & competitions or row["source"].strip().casefold() in COMPETITION_SOURCES
        if competition and outcome != "applied":  # a sent one stays: the counters and the chart count it
            continue  # a competition the owner picked on the board is not a job
        posting = LINK.findall(row["posting"])
        own = {"url:" + card.normalize_url(u) for u in posting}
        record = _record(keys, own, row["company"], row["role"], (posting or links or [None])[0], site_name(row["source"]))
        _fill(record, row["location"], row["pay"])
        record["logged"] = True
        # Built from the columns that stay put while a status is rewritten; the count tells identical lines apart.
        line_id = "|".join([*role_key(row["company"], row["role"]), row["picked"], row["source"], *sorted(own)])
        seen[line_id] += 1
        record["rows"] = {f"row:{line_id}|{seen[line_id]}"}
        record["outcome"], record["reason"] = outcome, reason
        record["date"] = _status_date(row["status"], row["picked"], today)
        if record["outcome"] == "applied":
            [entry] = applied.parse(line)  # one reading of the status, shared with the chart
            record.update({k: entry[k] for k in ("date", "through", "reply", "reply_date", "followed_up")})
        rows.append(record)
    return rows


def _index_log(rows: list[dict]) -> _Index:
    index = _Index()
    # Picked rows go last: a Picked row is superseded by any later handling of the same role, also under another link.
    newest = sorted(reversed(rows), key=lambda r: r["date"], reverse=True)  # on one date, the lower line is newer
    for row in sorted(newest, key=lambda r: PROGRESS[r["outcome"]]):
        # Two sent applications are two applications, whatever they share.
        same = None if row["outcome"] == "applied" else index.match(row)
        if same is None:
            index.add(row)
        else:
            same["own"] |= row["own"]
            same["rows"] |= row["rows"]
            same["also"] += [row["site"], *row["also"]]
            index.claim(same, row["keys"])
            _fill(same, row["location"], row["pay"])
    return index


def _posting(index: _Index, keys: set[str], company: str, title: str, url: str, sites: list[str], location: str | None,
             pay: str | None, day: str, snippet: str | None = None) -> None:
    """Joins one found posting to the record it already has, or starts a record for it. `sites` name every source that
    listed it, the first one being where the link leads."""
    own = {k for k in keys if k.startswith("url:")}  # found as a posting, so its links are the posting's
    names = [site_name(s) for s in sites] or ["Unknown"]
    record = index.find([*keys, role_key(company, title)], company)
    if record is None:
        record = index.add(_record(keys, own, company, title, url, names[0]))
        record["date"] = day
    else:
        record["own"] |= own
        index.claim(record, keys)
    record["also"] += names
    _fill(record, location, pay)
    if snippet:
        record["snippets"].append(snippet)


def _shortlists(index: _Index, folder: Path, problems: list[str]) -> None:
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:  # oldest first: the date is the first sighting
        try:
            listed = card.read_json(path, "shortlist")
        except (card.CardError, OSError) as exc:
            problems.append(str(exc))
            continue
        bad = 0
        for job in listed if isinstance(listed, list) else [None]:
            try:
                sources = [s for s in job["sources"] if model.valid_link(s["url"])]
                title, company = job["title"].strip(), job["company"].strip()
                keys = card.job_keys({"sources": sources, "company": company, "title": title})
                url, sites = sources[0]["url"], [str(s.get("name") or "") for s in sources]
                _posting(index, keys, company, title, url, sites, str(job.get("location") or ""),
                         str(job.get("compensation") or ""), str(job.get("date") or path.stem))
            except (KeyError, TypeError, AttributeError, IndexError):
                bad += 1
        if bad:
            problems.append(f"shortlist {path.name}: {bad} entries without a text title, company and source link")


def _decided(index: _Index, store: Store, competitions: set[str]) -> None:
    """Jobs the owner decided on whose shortlist or portal entry is gone: the decision file keeps a copy of the card."""
    for entry in store.decisions:
        item = entry.get("item") or {}
        keys = set(entry.get("keys") or [])
        if not item.get("job") or keys & competitions:
            continue
        if all(isinstance(item.get(k), str) for k in ("name", "company", "url")) and model.valid_link(item["url"]):
            _posting(index, keys, item["company"], item["name"], item["url"], [item.get("host") or ""],
                     item.get("location"), item.get("pay"), str(entry.get("decided_on") or ""), item.get("snippet"))


def _archive_keys(record: dict, index: _Index, shared: set[str]) -> set[str]:
    """What an archived job is recognised by on later runs: its log lines, its own links (not one that another job also
    gives as its posting) and, for the job that answers to its company and title, that pair, so a repost under a new
    link stays away. Nothing here may belong to a second job, or archiving one would hide both. A sent application
    goes by its lines and links only: the pair passes to whichever line holds it next, which is another application."""
    keys = {k for k in record["own"] if k not in shared} | record["rows"]
    if record["outcome"] == "applied":
        return keys
    keys |= {k for k in record["keys"] if k.startswith("ct:") and index.by_key[k] is record}
    if index.by_key.get(role_key(record["company"], record["role"])) is record:
        keys |= {k for k in card.job_keys({"company": record["company"], "title": record["role"]})}
    return keys


def build(paths: feed.Paths, store: Store, now: datetime, log_text: str) -> tuple[list[dict], list[str]]:
    """(jobs newest first, problems). `log_text` is the vault applications note."""
    today, problems = now.date(), []
    comps = model.parse_competitions(paths.competitions)[0]
    competitions = set().union(set(), *(c["_keys"] for c in comps))
    for entry in store.decisions:
        if not (entry.get("item") or {}).get("job"):
            competitions |= set(entry.get("keys") or [])

    index = _index_log(_log_rows(log_text, today, competitions))
    _shortlists(index, paths.shortlists, problems)
    for item in model.parse_portal_items(paths.portal_items)[0]:  # its problems are already on the board's list
        _posting(index, item["_keys"], item["company"], item["name"], item["url"], [item["host"]], item["location"],
                 item["pay"], item["found_on"] or "", item["snippet"])
    _decided(index, store, competitions)

    # What is still open on the board can be steered from the table: Apply, Later, Reject.
    try:
        live = [i for i in feed.all_items(feed.build_board(paths, store, now, record=False)) if i["job"]]
    except (card.CardError, model.BoardDataError, OSError) as exc:
        live, problems = [], [*problems, f"board: {exc}"]
    for item in live:
        record = index.find(item["_keys"], item.get("company") or "")
        if record is not None and record["outcome"] != "applied":
            record.setdefault("board_id", item["id"])
            record.setdefault("decision", item["decision"])

    # Posting data is read only from a job's own links: a mentioned page may describe another job.
    links = {k[4:] for r in index.records for k in r["own"]}
    cache = postings.cached_postings(paths.engine_data / "cache" / "http", links)
    registry = platforms.load(paths.platforms_note)[0]  # the server reports the note's problems
    out, ids = [], set()
    owners = Counter(k for r in index.records for k in r["own"])
    shared = {k for k, n in owners.items() if n > 1}
    for r in index.records:
        archive_keys = _archive_keys(r, index, shared)
        archived_on = store.archived_on(archive_keys)
        decision = store.status({k for k in r["keys"] if k in r["own"] or index.by_key[k] is r})
        if r["outcome"] == "queued":
            r["outcome"], r["reason"] = open_outcome(r["role"], decision, picked=r["logged"])
        found = [cache[k[4:]] for k in r["own"] if k[4:] in cache]
        job_id = feed.item_id(r["keys"] or {f"{r['company']}|{r['role']}|{r['date']}"})
        while job_id in ids:
            job_id += "x"
        ids.add(job_id)
        sites = platforms.found_on([r["site"], *r["also"]], sorted(k[4:] for k in r["own"]), registry)
        out.append({
            "id": job_id,
            "site": sites[0], "sites": sites,
            **{k: r[k] for k in ("company", "role", "url", "location", "pay", "date", "outcome", "reason",
                                 "through", "reply", "reply_date", "followed_up")},
            "levels": postings.levels_of(r["role"], [s for f in found for s in f["seniority"]]),
            "tech": postings.tech_of([r["role"]], r["snippets"], [t for f in found for t in f["tech"]]),
            "board_id": r.get("board_id"),
            "decision": r.get("decision"),
            "links": sorted(k[4:] for k in r["own"]),  # the posting's own addresses: how the job panel finds its data
            "archived": archived_on is not None, "archived_on": archived_on, "archive_keys": sorted(archive_keys),
        })
    out.sort(key=lambda j: (j["company"].casefold(), j["role"].casefold()))
    out.sort(key=lambda j: j["date"], reverse=True)
    return out, problems


def outcome_counts(jobs: list[dict]) -> dict:
    by = {o: sum(1 for j in jobs if j["outcome"] == o) for o in OUTCOMES}
    return {"all": len(jobs), "not_applied": len(jobs) - by["applied"], **by}
