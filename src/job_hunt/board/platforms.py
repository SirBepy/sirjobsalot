"""The platforms the owner is on or Claude looked at, read from a vault note, and which of them a job was found on.

The list lives in the vault because it holds the owner's profile links. Nothing here writes it.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from job_hunt.board import applied, model

NOTE_NAME = "Job Hunt - Platforms.md"
GROUPS = ("profile", "own", "planned", "waiting", "feed", "comps", "out")
# Groups whose site can be where a job was found. A posting on the owner's own GitHub page, or on a competition calendar,
# is not a job found there.
JOB_GROUPS = ("profile", "planned", "waiting", "feed", "out")
ICONS = Path(__file__).parent / "static" / "icons"
WIKI = re.compile(r"\[\[(?:[^\]|]*\\?\|)?([^\]|]*)\]\]")


def slug(name: str) -> str:
    """"Remote OK" and "RemoteOK" are one platform."""
    return re.sub(r"[^a-z0-9]", "", name.casefold())


def host_of(url: str) -> str:
    """The host a platform owns: "talent.toptal.com" and "www.toptal.com" are both toptal.com."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return re.sub(r"^(www|talent)\.", "", host)


def _icon(link: str) -> str:
    """The vendored favicon for a link's host, or nothing: the page draws a letter instead."""
    host = host_of(link)
    if host:
        for ext in ("png", "jpg"):
            if (ICONS / f"{host}.{ext}").is_file():
                return f"/icons/{host}.{ext}"
    return ""


def load(path: Path) -> tuple[list[dict], list[str]]:
    """(platforms in note order, problems). A missing note is an empty list: the page says where to add one."""
    if not path.is_file():
        return [], []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return [], [f"platforms note {path.name} is unreadable ({exc})"]
    out: list[dict] = []
    problems: list[str] = []
    seen: set[str] = set()
    for number, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|")):
            continue
        # Wiki links first: their "\|" alias bar must not read as a cell border.
        cells = [c.strip().replace("\\|", "|") for c in applied.CELL_SPLIT.split(WIKI.sub(r"\1", s)[1:-1])]
        if cells[0].casefold() == "platform" or all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        where = f"platforms note line {number}"
        if len(cells) != 5 or not cells[0]:
            problems.append(f"{where}: needs 5 cells, Platform, Group, Link, Opens and Note")
            continue
        name, group, link, opens, note = cells
        group = group.casefold()
        if group not in GROUPS:
            problems.append(f"{where} ({name}): group must be one of {', '.join(GROUPS)}, got {group!r}")
            continue
        if slug(name) in seen:
            problems.append(f"{where} ({name}): listed twice")
            continue
        seen.add(slug(name))
        link = link.strip("<>")
        if link == "-":
            link = ""
        if link and not model.valid_link(link):
            problems.append(f"{where} ({name}): link must be http:// or https://, got {link!r}")
            link = ""
        out.append({"name": name, "group": group, "link": link, "opens": "the site" if opens in ("", "-") else opens,
                    "note": "" if note == "-" else note, "icon": _icon(link)})
    return out, problems


def found_on(names: list[str], links: list[str], registry: list[dict]) -> list[str]:
    """Every site one job was found on, first sighting first: the sources that listed it, then the platforms that own
    one of its posting links. Names are spelled as the note spells them."""
    spelled = {slug(p["name"]): p["name"] for p in registry}
    owners = [(host_of(p["link"]), p["name"]) for p in registry if p["group"] in JOB_GROUPS and p["link"]]
    for link in links:
        host = host_of(link)
        names = [*names, *(name for owner, name in owners if owner and (host == owner or host.endswith("." + owner)))]
    out: dict[str, str] = {}
    for name in names:
        out.setdefault(slug(name), spelled.get(slug(name), name))
    if len(out) > 1:
        out.pop("unknown", None)
    return list(out.values())
