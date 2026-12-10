"""Runs filler/fill-form.mjs headless against a local fixture form and checks it fills, marks blanks and never submits."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = (ROOT / "tests" / "fixtures" / "application-form.html").as_uri()
PLAYWRIGHT = ROOT / "vendor" / "career-ops" / "node_modules" / "playwright"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None or not PLAYWRIGHT.exists(),
    reason="node or the vendored Playwright is not installed",
)


def run_filler(tmp_path, plan):
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    uploads = tmp_path / "uploads"
    uploads.mkdir(exist_ok=True)
    result = subprocess.run(
        ["node", str(ROOT / "filler" / "fill-form.mjs"), str(plan_path), "--headless"],
        capture_output=True, text=True, timeout=120, encoding="utf-8", cwd=ROOT,
        env={**os.environ, "JOB_HUNT_UPLOAD_DIR": str(uploads)},
    )
    return result


def report_of(result):
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture
def cv_pdf(tmp_path):
    (tmp_path / "uploads").mkdir(exist_ok=True)
    pdf = tmp_path / "uploads" / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    return pdf


def test_fills_every_kind_of_control_and_stays_on_the_form(tmp_path, cv_pdf):
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE,
        "screenshot": str(tmp_path / "shot.png"),
        "fields": [
            {"id": "first_name", "value": "Alex"},
            {"id": "email", "value": "alex@example.com"},
            {"id": "question_1", "value": "Two lines\nof text"},
            {"id": "question_2", "value": "One month"},
            {"id": "question_3", "value": "Croatia"},
            {"id": "resume", "file": str(cv_pdf)},
        ],
    }))
    assert report["filled"] == ["first_name", "email", "question_1", "question_2", "question_3", "resume"]
    assert report["problems"] == []
    assert report["stillOnForm"] is True
    assert report["blockedSubmits"] == 0
    assert (tmp_path / "shot.png").stat().st_size > 0


def test_lists_only_required_controls_left_blank(tmp_path):
    report = report_of(run_filler(tmp_path, {"url": FIXTURE, "fields": [{"id": "first_name", "value": "Alex"}]}))
    blank = [b["id"] for b in report["blankRequired"]]
    # phone and question_4 are optional; first_name is filled.
    assert blank == ["last_name", "email", "question_1", "question_2", "resume", "question_3", "question_5"]
    assert report["blankRequired"][0]["label"] == "Last Name*"


def test_never_clicks_a_button_even_when_it_poses_as_a_combobox(tmp_path):
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE,
        "fields": [{"id": "button_combo", "value": "x"}, {"id": "submit", "value": "x"}],
    }))
    problems = {p["id"]: p["problem"] for p in report["problems"]}
    assert problems["button_combo"].startswith("refused to click a button")
    assert problems["submit"] == "submit is a button submit: left for the owner"
    assert report["filled"] == []
    assert report["stillOnForm"] is True


@pytest.mark.parametrize("how", ["#autosubmit", "#autorequest", "#autoclick", "#autodelay"])
def test_swallows_a_submit_the_page_fires_while_filling(tmp_path, how):
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE + how,
        "fields": [{"id": "email", "value": "alex@example.com"}],
    }))
    assert report["blockedSubmits"] >= 1
    assert report["stillOnForm"] is True


def test_reports_a_value_the_control_did_not_take(tmp_path):
    report = report_of(run_filler(tmp_path, {"url": FIXTURE, "fields": [{"id": "question_2", "value": "Six months"}]}))
    assert report["filled"] == []
    assert report["problems"][0]["id"] == "question_2"


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/jobs/view/123",
    "https://uk.linkedin.com/jobs/view/123",
    "https://LinkedIn.com./jobs/view/123",
    "https://lnkd.in/abc",
])
def test_refuses_linkedin_before_any_browser_starts(tmp_path, url):
    result = run_filler(tmp_path, {"url": url, "fields": []})
    assert result.returncode == 1
    assert "LinkedIn is never automated" in result.stderr
    assert result.stdout == ""


def test_uploads_only_pdfs_from_the_upload_folder(tmp_path):
    secret = tmp_path / "id_rsa.pdf"
    secret.write_bytes(b"%PDF-1.4\n%%EOF\n")
    (tmp_path / "uploads").mkdir(exist_ok=True)
    notes = tmp_path / "uploads" / "notes.txt"
    notes.write_text("x", encoding="utf-8")
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE,
        "fields": [{"id": "resume", "file": str(secret)}, {"id": "resume", "file": str(notes)}],
    }))
    assert report["filled"] == []
    assert report["problems"][0]["problem"].startswith("refused to upload a file outside")
    assert report["problems"][1]["problem"] == "refused to upload a file that is not a PDF"


def test_refuses_a_control_character_in_a_single_line_field(tmp_path):
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE + "#autoclick",
        "fields": [
            {"id": "first_name", "value": "Alex\n"},
            {"id": "question_3", "value": "Croatia\r"},
            {"id": "question_4", "value": "Cro\t atia"},
        ],
    }))
    assert report["filled"] == []
    assert [p["problem"] for p in report["problems"]] == [
        "first_name value has a control character",
        "question_3 value has a control character",
        "question_4 value has a control character",
    ]
    assert report["blockedSubmits"] == 0


def test_a_textarea_keeps_its_line_breaks(tmp_path):
    report = report_of(run_filler(tmp_path, {"url": FIXTURE, "fields": [{"id": "question_1", "value": "One\nTwo"}]}))
    assert report["filled"] == ["question_1"]


def test_aborts_every_linkedin_request_the_page_makes(tmp_path):
    report = report_of(run_filler(tmp_path, {"url": FIXTURE + "#linkedinprobe", "fields": []}))
    assert sorted(report["blockedLinkedInRequests"]) == ["px.lnkd.in", "realtime.www.linkedin.com", "www.linkedin.com"]


def test_keeps_filling_when_an_spa_form_rewrites_its_url(tmp_path):
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE + "#pushstate",
        "fields": [{"id": "first_name", "value": "Alex"}, {"id": "email", "value": "alex@example.com"}],
    }))
    assert report["filled"] == ["first_name", "email"]
    assert report["stillOnForm"] is True


def test_stops_filling_once_the_page_leaves_for_a_new_document(tmp_path):
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE + "#leave",
        "screenshot": str(tmp_path / "shot.png"),
        "fields": [{"id": "email", "value": "alex@example.com"}, {"id": "first_name", "value": "Alex"}],
    }))
    assert report["stillOnForm"] is False
    # The email fill itself may or may not read back before the page goes; first_name is never typed.
    assert {"id": "first_name", "problem": "not filled: the page navigated while filling"} in report["problems"]
    assert "first_name" not in report["filled"]
    assert report["blankRequired"] == []
    assert report["screenshot"] is None


def test_refuses_a_sibling_folder_that_shares_the_upload_folder_prefix(tmp_path):
    (tmp_path / "uploads").mkdir(exist_ok=True)
    evil = tmp_path / "uploads-evil"
    evil.mkdir()
    pdf = evil / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    report = report_of(run_filler(tmp_path, {"url": FIXTURE, "fields": [{"id": "resume", "file": str(pdf)}]}))
    assert report["filled"] == []
    assert report["problems"][0]["problem"].startswith("refused to upload a file outside")


def test_fills_a_multi_select_combobox(tmp_path):
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE,
        "fields": [{"id": "question_5", "value": "Croatia"}, {"id": "question_5", "value": "Cyprus"}],
    }))
    assert report["filled"] == ["question_5", "question_5"]
    assert "question_5" not in [b["id"] for b in report["blankRequired"]]


def test_an_old_multi_select_tag_does_not_count_as_a_new_pick(tmp_path):
    report = report_of(run_filler(tmp_path, {
        "url": FIXTURE,
        "fields": [{"id": "question_5", "value": "Croatia"}, {"id": "question_5", "value": "Croatia"}],
    }))
    assert report["filled"] == ["question_5"]
    assert report["problems"] == [{"id": "question_5", "problem": "question_5 did not take the value"}]
