"""The three sites set up on 2026-12-04 (the owner's private site notes): which of them may be read by the scanner."""

import re
from pathlib import Path

PORTALS = (Path(__file__).resolve().parents[1] / "career-data" / "portals.yml").read_text(encoding="utf-8")


def entries() -> list[str]:
    """Every `- name:` block of portals.yml without its comment lines (the repo has no YAML parser)."""
    code = "\n".join(line for line in PORTALS.split("\n") if not line.lstrip().startswith("#"))
    return re.split(r"(?m)^\s*- name:", code)[1:]


def test_justjoin_is_never_scanned_without_written_consent():
    blocks = [b for b in entries() if "justjoin" in b.lower()]
    assert blocks and all(re.search(r"(?m)^\s*enabled: false\s*$", b) for b in blocks)


def test_wellfound_has_no_feed():
    assert not [b for b in entries() if "wellfound" in b.lower()]


def test_himalayas_searches_only_jobs_open_to_croatia():
    (block,) = [b for b in entries() if "provider: himalayas" in b]
    assert re.search(r"(?m)^\s*country: HR\s*$", block)
    assert re.search(r"(?m)^\s*enabled: true\s*$", block)
