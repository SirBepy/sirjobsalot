---
tags: [job-hunt]
---

# Applications

One row per job the AI looked at and decided on. Nine columns, in this order, because the board's reader
(`src/job_hunt/board/applied.py`) splits a row into exactly these: Picked (the day, YYYY-MM-DD), Company, Role,
Location, Pay, Source (the site the job was found on), Posting (the link), CV variant, Status. Put a `\|` for a
pipe inside a cell. New rows go inside the table, newest at the bottom. A worked sample of rows and of a
`## Submitted answers` entry is in `Applications.sample.md` next to this file in `templates/notes/`; it is never copied into a home.
The `## Submitted answers` section goes below the table and is created when the first form is filled, so rows
appended to the file always land in the table.

Status values:
- `Picked`: chosen, nothing filled yet.
- `Filled: waiting for <name> (<what they do>)`: the form is filled and open, the person clicks Submit. This is the normal result in fill-only mode.
- `Applied (<employer form <url> | LinkedIn Easy Apply | the board's own form>, <name> submitted YYYY-MM-DD)`: the person clicked Submit, or the AI did after the grant in profile.toml. The board counts only rows starting with `Applied`.
- `Check: <what is missing>`: not sent, a person has to look.
- `Blocked: <reason>`: not sent for good (`Blocked: eligibility: ...`, `Blocked: stack: ...`, `Blocked: closed: ...`).

A mail check may append `; Reply: <waiting|positive|negative|info> <YYYY-MM-DD>` to an Applied status.

| Picked | Company | Role | Location | Pay | Source | Posting | CV variant | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
