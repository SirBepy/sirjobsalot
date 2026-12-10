"""The first-run screen and the Profile page markup (static/home.js), run under node so the real file is tested."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parents[1] / "src" / "job_hunt" / "board" / "static"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

SCRIPT = """
const H = require(process.argv[1] + '/home.js');
const [kind, p] = [process.argv[2], JSON.parse(process.argv[3])];
process.stdout.write(JSON.stringify({ first: () => H.firstRun(p), page: () => H.profilePage(p) }[kind]()));
"""


def run(kind: str, payload: dict) -> str:
    done = subprocess.run([NODE, "-e", SCRIPT, str(STATIC), kind, json.dumps(payload)], capture_output=True, text=True,
                          encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", html)).strip()


def note(key="cv", title="CV", **kw):
    return {"key": key, "title": title, "path": f"/h/notes/{key}.md", "exists": True, "text": "line one\nline two", "lines": 2,
            "template": False, "truncated": False, **kw}


def prof(**kw):
    base = {
        "state": "ready",
        "home": {"path": "/h", "exists": True, "active": True, "restart": False},
        "onboarding": {"path": "/r/ONBOARDING.md", "sentence": "Read ONBOARDING.md in /r and interview me."},
        "pay": {"set": True, "amount": "40", "currency": "USD", "period": "hour", "default_expected": "", "states_current_pay": False},
        "pay_note": "", "years_note": "",
        "stack": {"core": ["Lang"], "supporting": ["Db"], "short": [], "outside": ["Other"], "want": ["Developer"], "min_level": "mid",
                  "max_level": "senior", "remote_only": True, "contract_types": ["contract"], "years": {"Lang": "3"}, "confirmed": True, "filled": True},
        "notes": [note(), note("form_answers", "Form answers")],
        "files": {"profile": {"path": "/h/profile.toml", "exists": True}, "stack": {"path": "/h/stack.toml", "exists": True},
                  "form_answers": {"path": "/h/notes/form-answers.md", "exists": True}, "home": {"path": "/h", "exists": True}},
        "problems": [],
    }
    return {**base, **kw}


def test_first_run_says_what_happens_what_to_tell_the_ai_and_where_the_files_go():
    html = run("first", prof(state="empty"))
    words = text(html)
    assert "interviews you" in words and "Nothing is sent to anyone" in words
    assert 'data-copy="Read ONBOARDING.md in /r and interview me."' in html
    assert "Your files live in /h" in words and 'data-copy="/h"' in html and 'data-open="home"' in html


def test_first_run_before_the_folder_exists_offers_no_open_button_and_says_will_be():
    html = run("first", prof(state="empty", home={"path": "/h", "exists": False, "active": False, "restart": False}))
    assert "Your files will be saved in /h" in text(html) and 'data-open="home"' not in html


def test_first_run_after_the_ai_made_the_home_asks_for_one_restart():
    html = run("first", prof(state="empty", home={"path": "/h", "exists": True, "active": True, "restart": True}))
    assert "Restart the board once" in text(html)


def test_first_run_escapes_what_it_shows():
    html = run("first", prof(home={"path": "<img src=x onerror=alert(1)>", "exists": True, "active": True, "restart": False}))
    assert "<img" not in html


def test_profile_shows_the_pay_floor_stack_and_both_notes_each_with_an_edit_action():
    html = run("page", prof())
    words = text(html)
    assert "USD 40" in words and "per hour" in words and "A job that pays less is skipped" in words
    assert "Built around Lang 3 yr" in words and "Next to the main work Db" in words and "Not for me Other" in words
    assert "Wants Developer" in words and "mid to senior" in words and "Remote only" in words
    for key in ("profile", "stack", "cv", "form_answers"):
        assert f'data-open="{key}"' in html
    assert html.count("Read it here") == 2 and "line one" in html


def test_profile_without_a_pay_floor_says_so_and_still_offers_the_file():
    words = text(run("page", prof(pay={"set": False, "amount": "", "currency": "USD", "period": "hour", "default_expected": "", "states_current_pay": False})))
    assert "Not set yet" in words and "USD 0" not in words


def test_an_empty_home_shows_a_banner_with_the_sentence_and_marks_template_notes():
    html = run("page", prof(state="empty", pay=None, stack={"filled": False, "core": [], "supporting": [], "short": [], "outside": [], "want": [],
                                                           "min_level": "", "max_level": "", "remote_only": True, "contract_types": [], "years": {}, "confirmed": False},
                            notes=[note(template=True), note("form_answers", "Form answers", exists=False, text="", lines=0)]))
    words = text(html)
    assert "Nothing is filled in yet" in words and "Read ONBOARDING.md in /r and interview me." in words
    assert "Still the template" in words and "Not written yet" in words and "Not filled in yet" in words
    assert 'data-open="form_answers"' not in html  # a file that is not there cannot be edited


def test_a_setup_without_a_home_falls_back_to_the_notes_text_and_says_where_the_home_will_be():
    html = run("page", prof(state="legacy", pay=None, stack=None, pay_note="Floor 40 an hour.", years_note="Lang 3",
                            home={"path": "/h", "exists": False, "active": False, "restart": False}))
    words = text(html)
    assert "These come from your older notes" in words and "Floor 40 an hour." in words and "Lang 3" in words
    assert "Home folder, once set up /h" in words


def test_note_text_is_escaped():
    html = run("page", prof(notes=[note(text="<script>alert(1)</script>"), note("form_answers", "Form answers")]))
    assert "<script>alert" not in html


def test_problems_with_a_file_are_listed():
    assert "profile.toml could not be read" in text(run("page", prof(problems=["profile.toml could not be read: bad"])))
