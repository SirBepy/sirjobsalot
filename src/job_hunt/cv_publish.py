"""Copies a built CV variant PDF into career-ops's output folder under the name its form filler looks for.

career-ops (modes/apply.md, step 4b) finds the CV to upload at output/cv-{candidate}[-{report}]-{company}-{YYYY-MM-DD}.pdf,
matching the company slug at a token boundary. The PDFs are the ones you build yourself (cv/out/cv-<variant>.pdf, or any file with --pdf).
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from datetime import date as Date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CV_OUT = REPO / "cv" / "out"
DEFAULT_OUTPUT_DIR = REPO / "career-data" / "output"
CANDIDATE = "candidate"


class PublishError(ValueError):
    """The copy cannot be made as asked."""


def slugify(text: str) -> str:
    """career-ops's own company slug (lib/tracker-addition.mjs slugifyCompany), so apply mode's match by company
    slug agrees with this name. It does not fold accents: 'Zürich' is 'z-rich' there too."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def output_name(company: str, day: str, report: str | None = None, candidate: str = CANDIDATE) -> str:
    slug = slugify(company)
    if not slug:
        raise PublishError("company name %r has no letters or digits to build a file name from" % company)
    try:
        # fromisoformat alone also accepts 20261112 and 2026-W46-4, which are not the name apply mode looks for.
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
            raise ValueError(day)
        Date.fromisoformat(day)
    except ValueError:
        raise PublishError("date %r is not YYYY-MM-DD" % day) from None
    parts = ["cv", candidate]
    if report is not None:
        if not re.fullmatch(r"\d{1,6}", report) or int(report) < 1:
            raise PublishError("report %r is not a tracker report number" % report)
        parts.append(report.zfill(3))
    parts += [slug, day]
    return "-".join(parts) + ".pdf"


def variant_pdf(variant: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]+", variant):
        raise PublishError("variant %r is not a variant name" % variant)
    return CV_OUT / ("cv-%s.pdf" % variant)


def publish(pdf: Path, company: str, day: str | None = None, report: str | None = None,
            output_dir: Path = DEFAULT_OUTPUT_DIR, overwrite: bool = False) -> Path:
    day = day or Date.today().isoformat()
    name = output_name(company, day, report)
    if not pdf.is_file():
        raise PublishError("%s does not exist; build or export your CV PDF first" % pdf)
    with pdf.open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise PublishError("%s is not a PDF" % pdf)
    target = output_dir / name
    if target.exists() and target.resolve() == pdf.resolve():
        return target
    # Two roles at one employer on one day share a name unless a report number tells them apart (apply mode cannot
    # choose between two CVs for one company), so a different file under an existing name is never replaced silently.
    if target.exists() and not overwrite and target.read_bytes() != pdf.read_bytes():
        raise PublishError("%s already exists with different content; pass a report number to keep both, "
                           "or --overwrite to replace it" % target)
    output_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pdf, target)
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Copy a CV variant PDF into career-ops's output folder.")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--variant", help="variant name from cv/variants.py, e.g. dark or light")
    which.add_argument("--pdf", type=Path, help="any PDF to copy instead of a variant")
    ap.add_argument("--company", required=True, help="employer name, as in the tracker")
    ap.add_argument("--report", help="career-ops report number, when the job has one")
    ap.add_argument("--date", help="YYYY-MM-DD, default today")
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    ap.add_argument("--overwrite", action="store_true", help="replace a different file that has the same name")
    args = ap.parse_args(argv)
    try:
        pdf = args.pdf or variant_pdf(args.variant)
        target = publish(pdf, args.company, args.date, args.report, args.output_dir, args.overwrite)
    except (PublishError, OSError) as e:
        print("not copied: %s" % e, file=sys.stderr)
        return 1
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
