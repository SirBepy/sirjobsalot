"""The per-user home folder: every personal file of one person's job hunt lives under it.

Layout:
    <home>/
      .job-hunt-home        marker: the home is in use (see active_home)
      profile.toml, stack.toml
      data/                 board state, needs-you, seen jobs, competitions, portal items, followup
      shortlists/           the daily ranked shortlists
      notes/                cv.md, form-answers.md, applications.md, platforms.md

Where the home is: env JOB_HUNT_HOME, else %APPDATA%\\JobHunt on Windows and ~/.job-hunt elsewhere.

Until a home carries the marker file, `active_home()` is None and every caller keeps the repo and vault paths it had
before this module existed. A process that already imported card, daily or master_cv keeps the paths it saw at import
until it restarts. With a home active, `--root` no longer moves the board's data, shortlists or notes: those come from
the home. `init` and `migrate` write the marker only with --activate, so creating a home or copying a person's
data in cannot switch a running chain over by itself.

Commands:
    python -m job_hunt.home init [--activate]            a new person's home, from templates/ (in use only with --activate)
    python -m job_hunt.home migrate --from-vault DIR     COPY an existing setup into the home (never moves or deletes)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPLATES = REPO / "templates"
MARKER = ".job-hunt-home"
MARKER_TEXT = "This folder is a job-hunt home. Deleting this file switches the tools back to the repo paths.\n"

# note key -> (file in <home>/notes, file in the legacy vault, template file or None)
NOTES = {
    "cv": ("cv.md", "Job Hunt - Master CV.md", "Master CV.md"),
    "form_answers": ("form-answers.md", "Job Hunt - Form Answers.md", "Form Answers.md"),
    "applications": ("applications.md", "Job Hunt - Applications.md", "Applications.md"),
    "platforms": ("platforms.md", "Job Hunt - Platforms.md", None),
}
# The board's own JSON state under data/. The scanner's files (scan-history.tsv, pipeline.md, cache/) stay with the
# engine in career-data/data: they are rebuilt by every scan and hold no personal answers.
DATA_FILES = (
    "needs-you.json", "board-state.json", "seen-jobs.json", "competitions.json",
    "portal-items.json", "followup.json", "card-pending.json",
)
PLATFORMS_STARTER = """---
tags: [job-hunt]
---

# Platforms

One row per site you are on or looked at. Five cells: Platform, Group, Link, Opens and Note. Group is one of:
profile, own, planned, waiting, feed, comps, out.

| Platform | Group | Link | Opens | Note |
| --- | --- | --- | --- | --- |
"""


def _is_windows() -> bool:
    return sys.platform == "win32"


def home_dir() -> Path:
    """Where the home folder is (or would be): it need not exist."""
    env = os.environ.get("JOB_HUNT_HOME", "").strip()
    if env:
        return Path(env).expanduser()
    if _is_windows():
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            return Path(appdata) / "JobHunt"
    return Path.home() / ".job-hunt"


def active_home() -> Path | None:
    """The home folder when one is in use, else None (callers then use the legacy repo and vault paths)."""
    home = home_dir()
    return home if (home / MARKER).is_file() else None


def data_dir(root: Path) -> Path:
    home = active_home()
    return home / "data" if home else root / "career-data" / "data"


def shortlists_dir(root: Path) -> Path:
    home = active_home()
    return home / "shortlists" if home else root / "shortlists"


def note_path(key: str, legacy: Path) -> Path:
    """The note `key` in the home, or `legacy` (the vault path used before homes existed) when no home is active."""
    home = active_home()
    return home / "notes" / NOTES[key][0] if home else legacy


# --- init ------------------------------------------------------------------------------------------------------

def init(home: Path, templates: Path = TEMPLATES, *, activate: bool = False) -> list[str]:
    """Creates the home folder from the templates. Never overwrites a file that is already there. Returns what it wrote.

    The marker that puts the home in use is written only with `activate`: a plain init on a machine whose running
    setup still reads the older paths must not point the tools at an empty home.
    """
    for needed in (templates / "profile.toml", templates / "stack.toml"):
        if not needed.is_file():
            raise SystemExit(f"error: template {needed} is missing")
    wrote: list[str] = []
    for sub in ("data", "shortlists", "notes"):
        (home / sub).mkdir(parents=True, exist_ok=True)

    def put(dest: Path, text: str) -> None:
        if dest.exists():
            return
        dest.write_text(text, encoding="utf-8", newline="\n")
        wrote.append(dest.relative_to(home).as_posix())

    for name in ("profile.toml", "stack.toml"):
        put(home / name, (templates / name).read_text(encoding="utf-8"))
    for key, (note, _legacy, template) in NOTES.items():
        if template is None:
            put(home / "notes" / note, PLATFORMS_STARTER)
        else:
            source = templates / "notes" / template
            if source.is_file():
                put(home / "notes" / note, source.read_text(encoding="utf-8"))
    if activate:
        put(home / MARKER, MARKER_TEXT)
    return wrote


# --- migrate ---------------------------------------------------------------------------------------------------

@dataclass
class Item:
    label: str
    source: Path
    dest: Path
    status: str = ""  # copied | same | differs | absent | updated
    detail: str = ""


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _count(path: Path, suffix: str) -> str:
    """Entries of a JSON file, so a copy can be checked by size; other files by lines."""
    if suffix == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):  # UnicodeDecodeError is a ValueError
            return "unreadable"
        return f"{len(data)} entries" if isinstance(data, (list, dict)) else "1 value"
    return f"{len(path.read_text(encoding='utf-8', errors='replace').splitlines())} lines"


def plan(home: Path, vault: Path, root: Path) -> list[Item]:
    items = [Item(f"note {key}", vault / legacy, home / "notes" / note) for key, (note, legacy, _t) in NOTES.items()]
    items += [Item(f"data {name}", root / "career-data" / "data" / name, home / "data" / name) for name in DATA_FILES]
    folder = root / "shortlists"
    if folder.is_dir():
        for source in sorted(folder.iterdir()):
            if source.is_file() and source.suffix in (".json", ".md"):
                items.append(Item(f"shortlist {source.name}", source, home / "shortlists" / source.name))
    return items


def migrate(home: Path, vault: Path, root: Path, *, dry_run: bool = False, update: bool = False,
            activate: bool = False) -> list[Item]:
    """COPIES the vault notes, board data and shortlists into the home. Sources are only ever read.

    A file already in the home that differs from its source is kept and reported, unless `update` lets the source
    replace it. After copying, every file is checked against its source (sha256) and a JSON file by entry count.
    """
    for folder in (vault, root):
        if not folder.is_dir():
            raise SystemExit(f"error: {folder} is not a folder")
    home_r = home.resolve()
    for source_dir in (vault.resolve(), root.resolve() / "career-data" / "data", root.resolve() / "shortlists"):
        if home_r == source_dir or source_dir in home_r.parents or home_r in source_dir.parents:
            raise SystemExit(f"error: the home {home} and the source {source_dir} must be separate folders")
    if update and (home / MARKER).is_file():
        raise SystemExit("error: this home is in use, so --update would overwrite state written since the first copy")
    items = plan(home, vault, root)
    for item in items:
        if not item.source.is_file():
            item.status = "absent"
        elif not item.dest.exists():
            item.status = "copied"
        elif _digest(item.source) == _digest(item.dest):
            item.status = "same"
        else:
            item.status = "updated" if update else "differs"
        if dry_run or item.status not in ("copied", "updated"):
            continue
        item.dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = item.dest.with_name(item.dest.name + ".tmp")
        try:
            shutil.copyfile(item.source, tmp)
            # Verified before it replaces anything, so a bad copy never overwrites a good file in the home.
            if _digest(item.source) != _digest(tmp) or _count(item.source, item.dest.suffix) != _count(tmp, item.dest.suffix):
                raise SystemExit(f"error: verification failed for {item.dest}: the copy differs from {item.source}")
            os.replace(tmp, item.dest)
        finally:
            tmp.unlink(missing_ok=True)
        item.detail = _count(item.dest, item.dest.suffix)
    if not dry_run:
        for sub in ("data", "shortlists", "notes"):
            (home / sub).mkdir(parents=True, exist_ok=True)
        if activate:
            # A half-filled home would change what the tools read, so activation needs a complete one.
            stale = [i.label for i in items if i.status == "differs"]
            missing = [i.label for i in items if i.label in ("note cv", "note applications") and not i.dest.is_file()]
            if stale or missing:
                raise SystemExit("error: not activated: " + ", ".join(f"{x} ({'differs' if x in stale else 'missing'})"
                                                                    for x in stale + missing))
            (home / MARKER).write_text(MARKER_TEXT, encoding="utf-8")
    return items


def _report(items: list[Item], dry_run: bool) -> str:
    lines = [f"{'would be ' if dry_run and i.status in ('copied', 'updated') else ''}{i.status:8} {i.label}"
             + (f" ({i.detail})" if i.detail else "") for i in items]
    tally: dict[str, int] = {}
    for i in items:
        tally[i.status] = tally.get(i.status, 0) + 1
    lines.append("summary: " + ", ".join(f"{n} {s}" for s, n in sorted(tally.items())))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m job_hunt.home", description=__doc__.splitlines()[0])
    ap.add_argument("--home", type=Path, help="home folder (default: JOB_HUNT_HOME, else the per-user default)")
    sub = ap.add_subparsers(dest="command", required=True)
    ini = sub.add_parser("init", help="create a home folder from templates/ for a new person (not in use until --activate)")
    ini.add_argument("--activate", action="store_true", help="write the marker so the tools start using this home")
    sub.add_parser("where", help="print the home folder and whether it is active")
    mig = sub.add_parser("migrate", help="copy an existing setup into the home (never moves or deletes)")
    mig.add_argument("--from-vault", type=Path, required=True, help="folder holding the Job Hunt - *.md notes")
    mig.add_argument("--root", type=Path, default=REPO, help="checkout holding career-data/data and shortlists/")
    mig.add_argument("--dry-run", action="store_true", help="print what would be copied and write nothing")
    mig.add_argument("--update", action="store_true", help="let a changed source replace its copy in the home")
    mig.add_argument("--activate", action="store_true", help="write the marker so the tools start using this home")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    home = args.home or home_dir()
    if args.command == "where":
        print(f"{home} ({'active' if (home / MARKER).is_file() else 'not active'})")
        return 0
    if args.command == "init":
        wrote = init(home, activate=args.activate)
        print(f"home: {home}")
        print("wrote: " + (", ".join(wrote) if wrote else "nothing, everything was already there"))
        if not (home / MARKER).is_file():
            print("note: not in use yet, the tools keep their older paths; run init --activate to switch them to this home")
        return 0
    items = migrate(home, args.from_vault, args.root, dry_run=args.dry_run, update=args.update, activate=args.activate)
    print(f"home: {home}")
    print(_report(items, args.dry_run))
    if any(i.status == "differs" for i in items):
        print("note: files marked differs were kept; run again with --update to replace them from the source", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
