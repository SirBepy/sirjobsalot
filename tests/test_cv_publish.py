import pytest

from job_hunt import cv_publish
from job_hunt.cv_publish import PublishError, output_name, publish, slugify, variant_pdf


def make_pdf(path, body=b"%PDF-1.7 test"):
    path.write_bytes(body)
    return path


def test_slugify_matches_career_ops_company_slug():
    # lib/tracker-addition.mjs slugifyCompany: lower-case, runs of non-[a-z0-9] become one hyphen, no accent folding.
    assert slugify("Zephyr") == "zephyr"
    assert slugify("  Zürich & Co. ") == "z-rich-co"
    assert slugify("Fašić d.o.o.") == "fa-i-d-o-o"
    assert slugify("???") == ""


def test_output_name_follows_the_career_ops_pattern():
    assert output_name("Zephyr", "2026-11-12") == "cv-candidate-zephyr-2026-11-12.pdf"


def test_output_name_pads_the_report_number():
    assert output_name("Zephyr", "2026-11-12", "18") == "cv-candidate-018-zephyr-2026-11-12.pdf"
    assert output_name("Acme", "2026-11-12", "1234") == "cv-candidate-1234-acme-2026-11-12.pdf"


@pytest.mark.parametrize("bad", ["12/11/2026", "2026-13-01", "", "today", "20261112", "2026-W46-4"])
def test_output_name_rejects_a_bad_date(bad):
    with pytest.raises(PublishError, match="YYYY-MM-DD"):
        output_name("Acme", bad)


@pytest.mark.parametrize("bad", ["abc", "1/2", "", "-5", "0", "000"])
def test_output_name_rejects_a_bad_report(bad):
    with pytest.raises(PublishError, match="report"):
        output_name("Acme", "2026-11-12", bad)


def test_output_name_rejects_a_company_with_no_usable_characters():
    with pytest.raises(PublishError, match="company"):
        output_name("???", "2026-11-12")


def test_publish_copies_the_pdf_byte_for_byte_and_creates_the_folder(tmp_path):
    pdf = make_pdf(tmp_path / "cv-dark.pdf", b"%PDF-1.7 \x00\x01 payload")
    out_dir = tmp_path / "career-data" / "output"
    target = publish(pdf, "Zephyr", "2026-11-12", "7", out_dir)
    assert target == out_dir / "cv-candidate-007-zephyr-2026-11-12.pdf"
    assert target.read_bytes() == pdf.read_bytes()
    assert pdf.exists()


def test_publish_is_idempotent_for_the_same_file(tmp_path):
    pdf = make_pdf(tmp_path / "cv.pdf")
    first = publish(pdf, "Acme", "2026-11-12", None, tmp_path / "out")
    assert publish(pdf, "Acme", "2026-11-12", None, tmp_path / "out") == first


def test_publishing_the_target_file_itself_is_a_no_op(tmp_path, capsys):
    out_dir = tmp_path / "out"
    target = publish(make_pdf(tmp_path / "cv.pdf"), "Acme", "2026-11-12", None, out_dir)
    assert publish(target, "Acme", "2026-11-12", None, out_dir) == target
    assert cv_publish.main(["--pdf", str(target), "--company", "Acme", "--date", "2026-11-12",
                            "--output-dir", str(out_dir)]) == 0


def test_publish_never_replaces_a_different_cv_under_the_same_name_silently(tmp_path):
    out_dir = tmp_path / "out"
    first = publish(make_pdf(tmp_path / "dark.pdf", b"%PDF-1.7 dark"), "Acme", "2026-11-12", None, out_dir)
    light = make_pdf(tmp_path / "light.pdf", b"%PDF-1.7 light")
    with pytest.raises(PublishError, match="already exists"):
        publish(light, "Acme", "2026-11-12", None, out_dir)
    assert first.read_bytes() == b"%PDF-1.7 dark"
    # A report number keeps both, the explicit flag replaces.
    both = publish(light, "Acme", "2026-11-12", "9", out_dir)
    assert both != first and first.read_bytes() == b"%PDF-1.7 dark"
    publish(light, "Acme", "2026-11-12", None, out_dir, overwrite=True)
    assert first.read_bytes() == b"%PDF-1.7 light"


def test_publish_refuses_a_missing_file_and_a_non_pdf(tmp_path):
    with pytest.raises(PublishError, match="build or export"):
        publish(tmp_path / "missing.pdf", "Acme", "2026-11-12", None, tmp_path / "out")
    text = tmp_path / "cv.pdf"
    text.write_text("not a pdf", encoding="utf-8")
    with pytest.raises(PublishError, match="not a PDF"):
        publish(text, "Acme", "2026-11-12", None, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_variant_pdf_points_into_cv_out_and_rejects_paths():
    assert variant_pdf("dark") == cv_publish.CV_OUT / "cv-dark.pdf"
    for bad in ("../x", "dark.pdf", "Dark", "a/b", ""):
        with pytest.raises(PublishError):
            variant_pdf(bad)


def test_main_copies_a_pdf_and_prints_the_target(tmp_path, capsys):
    pdf = make_pdf(tmp_path / "x.pdf")
    code = cv_publish.main(["--pdf", str(pdf), "--company", "Acme", "--date", "2026-11-12",
                            "--output-dir", str(tmp_path / "o")])
    assert code == 0
    assert capsys.readouterr().out.strip().endswith("cv-candidate-acme-2026-11-12.pdf")


def test_main_fails_cleanly_for_an_unbuilt_variant(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cv_publish, "CV_OUT", tmp_path / "nothing")
    code = cv_publish.main(["--variant", "dark", "--company", "Acme", "--output-dir", str(tmp_path / "o")])
    assert code == 1
    assert "not copied" in capsys.readouterr().err
