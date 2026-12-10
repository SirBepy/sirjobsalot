"""The person's profile for the board: what the home folder holds (CV, form answers, stack, pay floor), and opening
one of those files in the person's own editor.

The board only reads. Changing a file is the person's job (or their AI's), so the page offers "Edit", which opens the
file where the person's system opens that kind of file. The set of files that can be opened is closed: a key names one
file this module resolved itself, never a path that came from the page.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from job_hunt import home as homes

NOTE_CAP = 120_000  # chars of a note sent to the page: a CV is a few thousand, this only guards against a stray huge file
# Fake values the templates carry: a file still holding them was never filled in.
PLACEHOLDER = re.compile(r"Example|\[FILL\]")
TITLES = {"cv": "CV", "form_answers": "Form answers"}


def effective_home(paths) -> tuple[Path | None, bool]:
    """The home the page describes, and whether the server must restart to use it.

    The server reads the home once, at start. A home created or switched on afterwards (the AI ran `init` in the
    middle of the interview) is shown at once, with a note that a restart makes the board use it.
    """
    fresh = homes.active_home()
    mine = paths.home
    home = fresh or mine
    restart = fresh is not None and (mine is None or fresh.resolve() != mine.resolve())
    return home, restart


def _read_toml(path: Path, problems: list[str]) -> dict | None:
    if not path.is_file():
        return None
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:  # tomllib.TOMLDecodeError is a ValueError
        problems.append(f"{path.name} could not be read: {exc}")
        return None


def section(text: str, heading: str) -> str:
    """The body of the `##` or `###` section named `heading`, up to the next heading of the same or a higher level."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"(#{2,3})\s+(.*?)\s*$", line)
        if not m or m.group(2).lower() != heading.lower():
            continue
        level, body = len(m.group(1)), []
        for rest in lines[i + 1:]:
            n = re.match(r"(#{1,6})\s", rest)
            if n and len(n.group(1)) <= level:
                break
            body.append(rest)
        return "\n".join(body).strip()
    return ""


def _table(parent: dict | None, name: str) -> dict:
    """A TOML table, or {} when the file holds something else under that name (a hand edit gone wrong)."""
    value = (parent or {}).get(name, {})
    return value if isinstance(value, dict) else {}


def _amount(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"


def _pay(profile: dict | None) -> dict | None:
    if profile is None:
        return None
    pay = _table(profile, "pay")
    floor = pay.get("floor_amount", 0)
    out = {"set": isinstance(floor, (int, float)) and not isinstance(floor, bool) and floor > 0,
           "amount": "", "currency": str(pay.get("currency", "")), "period": str(pay.get("period", "")),
           "default_expected": "", "states_current_pay": bool(pay.get("state_current_pay", False))}
    if out["set"]:
        out["amount"] = _amount(floor)
    expected = pay.get("default_expected", 0)
    if isinstance(expected, (int, float)) and not isinstance(expected, bool) and expected > 0:
        out["default_expected"] = _amount(expected)
    return out


def _stack(stack: dict | None) -> dict | None:
    if stack is None:
        return None

    def real(values) -> list[str]:  # a template's "ExampleLang" is not the person's stack
        return [str(v) for v in values if isinstance(v, str) and not PLACEHOLDER.search(v)] if isinstance(values, list) else []

    levels, roles, work = _table(stack, "levels"), _table(stack, "roles"), _table(stack, "work")
    years = {k: v for k, v in _table(stack, "years").items() if isinstance(k, str) and not PLACEHOLDER.search(k)
             and isinstance(v, (int, float)) and not isinstance(v, bool)}
    out = {"core": real(levels.get("core")), "supporting": real(levels.get("supporting")),
           "short": real(levels.get("short")), "outside": real(levels.get("outside")),
           "want": real(roles.get("want")), "min_level": str(roles.get("min_level", "")),
           "max_level": str(roles.get("max_level", "")), "remote_only": bool(work.get("remote_only", True)),
           "contract_types": real(work.get("contract_types")), "years": {k: f"{v:g}" for k, v in years.items()},
           "confirmed": bool(_table(stack, "meta").get("confirmed_on"))}
    out["filled"] = any(out[k] for k in ("core", "supporting", "short", "outside", "want"))
    return out


def _note(key: str, home: Path | None, vault: Path) -> dict:
    path = home / "notes" / homes.NOTES[key][0] if home else vault / homes.NOTES[key][1]
    out = {"key": key, "title": TITLES[key], "path": str(path), "exists": path.is_file(), "text": "", "lines": 0,
           "template": False, "truncated": False}
    if out["exists"]:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, ValueError):  # ValueError: a note saved in another encoding must not sink the whole page
            out["exists"] = False
            out["unreadable"] = True
            return out
        out["truncated"] = len(text) > NOTE_CAP
        out["text"] = text[:NOTE_CAP]
        out["lines"] = len(text.splitlines())
        out["template"] = bool(PLACEHOLDER.search(text)) and "Alex Example" in text
    return out


def build(paths) -> dict:
    """Everything the profile page and the first-run screen need, read fresh."""
    problems: list[str] = []
    home, restart = effective_home(paths)
    vault = paths.vault_log.parent
    profile = _read_toml(home / "profile.toml", problems) if home else None
    stack = _read_toml(home / "stack.toml", problems) if home else None
    notes = [_note(k, home, vault) for k in TITLES]
    problems += [f"{n['path']} could not be read as text (save it as UTF-8)" for n in notes if n.get("unreadable")]
    form_note = next(n for n in notes if n["key"] == "form_answers")
    # A template's pay and years sections are the fake person's: shown as the person's own they would mislead.
    form = "" if form_note["template"] else form_note["text"]

    if home is not None:
        # Only an explicit onboarded = false marks a home as waiting for its interview: a home copied over from an
        # older setup has no profile.toml and its data is real. A note the person really wrote also means the
        # interview happened, whatever a template profile.toml still says (init, then migrate).
        written = any(n["exists"] and not n["template"] for n in notes)
        state = "empty" if _table(profile, "meta").get("onboarded") is False and not written else "ready"
    else:
        # Any file of the older setup counts, so a moved applications log does not turn an existing setup's board into a first run.
        state = "legacy" if paths.vault_log.is_file() or any(n["exists"] for n in notes) else "empty"

    shown = home or homes.home_dir()
    root = paths.root.resolve()
    return {
        "state": state,
        "home": {"path": str(shown), "exists": shown.is_dir(), "active": home is not None, "restart": restart},
        "onboarding": {"path": str(root / "ONBOARDING.md"),
                       "sentence": f"Read ONBOARDING.md in {root} and interview me."},
        "pay": _pay(profile),
        "pay_note": section(form, "Pay"),
        "stack": _stack(stack),
        "years_note": section(form, "Years of experience"),
        "notes": notes,
        "files": {k: {"path": str(p), "exists": p.exists()} for k, p in openable(paths).items()},
        "problems": problems,
    }


def openable(paths) -> dict[str, Path]:
    """Every file the page may ask to open, by key. Missing files are included: the caller says "not there yet"."""
    home, _ = effective_home(paths)
    vault = paths.vault_log.parent
    out: dict[str, Path] = {}
    for key, (note, legacy, _template) in homes.NOTES.items():
        out[key] = home / "notes" / note if home else vault / legacy
    if home:
        out["profile"] = home / "profile.toml"
        out["stack"] = home / "stack.toml"
        out["home"] = home
    else:
        out["home"] = homes.home_dir()
    return out


def open_path(path: Path) -> None:
    """Hands a file or folder to the system, as a double click would."""
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - only ever a path from openable()
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])
