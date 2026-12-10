"""The replies employers sent, stored with their scan results for the board's job panel (the owner's private mail notes "Store and scan").

career-data/data/followup.json is gitignored: it holds mail text. Only this command writes it; the board reads it.
Besides the mails it keeps the reply drafts, the posting texts saved when a form was sent (the owner's private apply notes) and the
domain registration dates already looked up.

    uv run python -m job_hunt.followup add BATCH.json [--root DIR] [--no-lookup]
    uv run python -m job_hunt.followup rescan [--root DIR] [--no-lookup]
    uv run python -m job_hunt.followup posting --url URL --company NAME --role TITLE --file TEXT.txt [--root DIR]

BATCH.json is {"mails": [...], "drafts": [...]}; the owner's private mail notes "Store and scan" lists the fields.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from job_hunt import card, mailscan
from job_hunt.board import applied, feed
from job_hunt.board.model import BoardDataError

TEXT_LIMIT = 40_000
SECTIONS = ("mails", "drafts", "postings", "domains")
VERDICT_WORDS = {"fine": "looks fine", "careful": "be careful", "scam": "likely scam"}
_DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


def load(path: Path) -> dict:
    """The stored data; empty before the first mail check. Raises BoardDataError on a file that cannot be read."""
    if not path.exists():
        return {"version": 1, **{s: {} for s in SECTIONS}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not all(isinstance(data.get(s, {}), dict) for s in SECTIONS):
            raise ValueError("a section is not an object")
    except (OSError, ValueError, AttributeError) as exc:
        raise BoardDataError(f"the stored mails {path} are unreadable ({exc}); fix or delete the file") from exc
    return {**data, **{s: data.get(s, {}) for s in SECTIONS}}


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    card.write_atomic(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def _text(raw: dict, field: str, where: str, required: bool = False) -> str:
    value = raw.get(field)
    if value is None and not required:
        return ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"{where}: \"{field}\" must be {'a non-empty text' if required else 'a text'}")
    return value.strip()


def _list(raw: dict, field: str, where: str) -> list:
    value = raw.get(field) or []
    if not isinstance(value, list):
        raise ValueError(f"{where}: \"{field}\" must be a list")
    return value


def clean_mail(raw: dict) -> dict:
    """One mail of a batch, checked field by field so a typo is reported instead of silently shown as "not stored"."""
    if not isinstance(raw, dict):
        raise ValueError("every mail must be an object")
    where = f"mail {raw.get('id')!r}"
    mail = {field: _text(raw, field, where, required=True) for field in ("id", "company", "received", "from", "subject")}
    mail.update({field: _text(raw, field, where) for field in ("role", "posting", "reply_to", "gmail_link")})
    if not mail["posting"] and not mail["role"]:
        raise ValueError(f"{where}: give \"posting\" or \"role\", else no job shows this mail")
    if len(mail["from"]) > 1000 or len(mail["reply_to"]) > 1000:
        raise ValueError(f"{where}: \"from\" and \"reply_to\" are addresses, not whole texts")
    mail["text"] = _text(raw, "text", where)[:TEXT_LIMIT]
    mail["truncated"] = bool(raw.get("truncated")) or len(_text(raw, "text", where)) > TEXT_LIMIT
    try:
        date.fromisoformat(mail["received"][:10])
    except ValueError:
        raise ValueError(f"{where}: \"received\" must start with a date like 2026-12-01") from None
    if mail["gmail_link"] and not mail["gmail_link"].startswith("https://mail.google.com/"):
        raise ValueError(f"{where}: \"gmail_link\" must be the https://mail.google.com/ link the mail tool gave")
    mail["state"] = raw.get("state")
    if mail["state"] not in applied.REPLY_STATES:
        raise ValueError(f"{where}: \"state\" must be one of {', '.join(applied.REPLY_STATES)}")
    mail["company_domains"] = []
    for domain in _list(raw, "company_domains", where):
        folded = str(domain).strip().lower().removeprefix("www.")
        if not _DOMAIN.fullmatch(folded):
            raise ValueError(f"{where}: \"company_domains\" takes bare domains like acme.com, not {domain!r}")
        mail["company_domains"].append(folded)
    mail["links"] = _list(raw, "links", where)
    if not all(isinstance(l, dict) and isinstance(l.get("url"), str) and isinstance(l.get("text") or "", str)
               for l in mail["links"]):
        raise ValueError(f"{where}: \"links\" entries are {{\"url\", \"text\"}}")
    mail["attachments"] = _list(raw, "attachments", where)
    if not all(isinstance(a, dict) and isinstance(a.get("name"), str) for a in mail["attachments"]):
        raise ValueError(f"{where}: \"attachments\" entries are {{\"name\", \"type\"}}")
    auth = raw.get("auth")
    if auth is not None and not isinstance(auth, dict):
        raise ValueError(f"{where}: \"auth\" is {{\"spf\", \"dkim\", \"dmarc\"}} or null")
    mail["auth"] = auth
    action = raw.get("action")
    if action is not None:
        if not isinstance(action, dict):
            raise ValueError(f"{where}: \"action\" is {{\"summary\", \"link\", \"checked\", \"due\"}} or null")
        action = {"summary": _text(action, "summary", f"{where} action", required=True),
                  "link": _text(action, "link", f"{where} action") or None,
                  "checked": _text(action, "checked", f"{where} action").strip() or None,
                  "due": _text(action, "due", f"{where} action") or None}
        # A bare "acme.com/book" would be judged as no web address at all. Other schemes pass, to be flagged.
        if action["link"] and not re.match(r"[a-z][a-z0-9+.-]*:", mailscan.full_url(action["link"]), re.I):
            raise ValueError(f"{where} action: \"link\" must be written with https:// or http://")
    mail["action"] = action
    return mail


def clean_draft(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("every draft must be an object")
    where = f"draft for {raw.get('company')!r}"
    draft = {field: _text(raw, field, where, required=True) for field in ("posting", "company", "link", "created")}
    draft["role"] = _text(raw, "role", where)
    if urlsplit(draft["link"]).scheme not in ("http", "https"):
        raise ValueError(f"{where}: \"link\" must be the draft's reviewUrl")
    return draft


def _age_lookup(cache: dict, today: date, fetch):
    """Registration dates, remembered: a known date is never asked for again, an unanswered domain once a day."""
    def age(domain: str) -> date | None:
        hit = cache.get(domain)
        if hit and (hit.get("registered") or hit.get("checked") == today.isoformat()):
            return date.fromisoformat(hit["registered"]) if hit.get("registered") else None
        try:
            found = fetch(domain)
        except ValueError:  # not something RDAP can be asked about (an underscore, raw letters outside ASCII)
            return None
        cache[domain] = {"registered": found.isoformat() if found else None, "checked": today.isoformat()}
        return found

    return age


def store_batch(data: dict, batch: dict, today: date, fetch=mailscan.rdap_registered) -> list[dict]:
    """Adds or replaces the batch's mails and drafts in `data` and returns the stored mails. `fetch` None: no lookups."""
    if not isinstance(batch, dict):
        raise ValueError("the batch is {\"mails\": [...], \"drafts\": [...]}")
    # Everything is checked before anything is kept, so a bad entry cannot leave half a batch stored.
    mails = [clean_mail(raw) for raw in _list(batch, "mails", "batch")]
    drafts = [clean_draft(raw) for raw in _list(batch, "drafts", "batch")]
    age = _age_lookup(data["domains"], today, fetch) if fetch else None
    for mail in mails:
        mail["scan"] = mailscan.scan(mail, today, age)
        data["mails"][mail["id"]] = mail
    for draft in drafts:
        data["drafts"][card.normalize_url(draft["posting"])] = draft
    return mails


def rescan(data: dict, today: date, fetch=mailscan.rdap_registered) -> list[dict]:
    age = _age_lookup(data["domains"], today, fetch) if fetch else None
    for mail in data["mails"].values():
        mail["scan"] = mailscan.scan(mail, today, age)
    return list(data["mails"].values())


def save_posting(data: dict, url: str, company: str, role: str, text: str, today: date) -> None:
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError("--url must be the posting's web address")
    if not text.strip():
        raise ValueError("the posting text file is empty")
    data["postings"][card.normalize_url(url)] = {"company": company, "role": role, "text": text.strip()[:TEXT_LIMIT],
                                                 "saved_on": today.isoformat()}


def report(mails: list[dict]) -> str:
    """One block per mail for the mail check's report."""
    lines = []
    for mail in sorted(mails, key=lambda m: m["received"], reverse=True):
        result = mail["scan"]
        lines.append(f"{VERDICT_WORDS[result['verdict']].upper()}: {mail['company']}, {mail['subject']} ({mail['received'][:10]})")
        lines += [f"  {r['level']}: {r['text']}" for r in result["reasons"] if r["level"] != "info"]
        if mail.get("action"):
            lines.append(f"  to do: {mail['action']['summary']}")
            if mail["action"].get("link") and not mail["action"].get("checked"):
                lines.append("  no button: the link has no \"checked\" note yet (the owner's private mail notes \"Safety checks\")")
        lines += [f"  note: {note}" for note in result["notes"]]
    return "\n".join(lines) or "no mails"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="job_hunt.followup", description="Store and scan employer mails.")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="store the mails and drafts of a batch file and scan them")
    add.add_argument("batch", type=Path)
    again = commands.add_parser("rescan", help="run the checks again on every stored mail")
    posting = commands.add_parser("posting", help="keep a posting's text for the board's job panel")
    for name in ("url", "company", "role"):
        posting.add_argument(f"--{name}", required=True)
    posting.add_argument("--file", type=Path, required=True)
    for command in (add, again, posting):
        command.add_argument("--root", type=Path, default=card.ROOT, help="the checkout holding career-data")
    for command in (add, again):
        command.add_argument("--no-lookup", action="store_true", help="skip the domain age lookups")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # a mail subject can hold letters the console cannot print

    path = feed.Paths.current(args.root).followup
    today = date.today()
    try:
        data = load(path)
        if args.command == "posting":
            save_posting(data, args.url, args.company, args.role, args.file.read_text(encoding="utf-8"), today)
            out = f"saved the posting text for {args.company}, {args.role}"
        else:
            fetch = None if args.no_lookup else mailscan.rdap_registered
            if args.command == "add":
                batch = json.loads(args.batch.read_text(encoding="utf-8-sig"))
                out = report(store_batch(data, batch, today, fetch))
            else:
                out = report(rescan(data, today, fetch))
        save(path, data)
    except (OSError, ValueError, BoardDataError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
