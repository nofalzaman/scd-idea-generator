"""Append only existing student captures, with limits visible in each caption."""

import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT.parent / "evidence"
CAPTURES = (
    (
        "git/conflict-before.png",
        "Intentional README conflict",
        "Student capture before resolution, PRs 27 and 28. The crop omits the PR title; "
        "linked Git history supplies attribution.",
    ),
    (
        "phase3/ui/discover-intake.png",
        "Discover intake",
        "Experimental evidence preview and niche input. Historical breadcrumb says "
        "Validate while Discover is selected.",
    ),
    (
        "phase3/ui/discover-activity.png",
        "Discover completed activity",
        "Recorded tool and agent events. A static completed timeline does not establish streaming timing.",
    ),
    (
        "phase3/ui/discover-missing-evidence.png",
        "Discover missing evidence",
        "No verified ideas survived. This is an honest abstention, not a useful ranked-"
        "recommendation acceptance pass.",
    ),
    (
        "phase3/ui/discover-history.png",
        "Saved Discover history",
        "The saved search appears in history. This does not establish a positive verdict.",
    ),
    (
        "phase3/ui/whatif-input.png",
        "Concrete what-if input",
        "Revised project fields and new-version action. This image shows input rather "
        "than a completed outcome.",
    ),
    (
        "phase3/ui/whatif-version2.png",
        "Completed version 2",
        "INSUFFICIENT EVIDENCE at 40 estimated hours and 240 available. Passing hard "
        "gates alone does not establish a supported GO.",
    ),
    (
        "phase3/ui/version-comparison.png",
        "Six-dimension version comparison",
        "Both versions abstained on all six dimensions; no numeric improvement is claimed.",
    ),
    (
        "phase3/ui/challenge-outcome.png",
        "Challenge unverified",
        "No supported numeric claim existed in the dimension, so no score was reduced. "
        "This is not an accepted challenge.",
    ),
    (
        "phase3/ui/cache-hit.png",
        "Retrieval cache hit",
        "A retrieval hit and separate scoring miss are visible while the run is active. "
        "This is not a verdict-cache hit.",
    ),
)


FINAL_MANIFEST = EVIDENCE / "final-captures/manifest.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=FINAL_MANIFEST)
    parser.add_argument("--evidence-root", type=Path, default=EVIDENCE)
    parser.add_argument("--body", type=Path, default=ROOT / "Idea-Generator-Report-DRAFT.pdf")
    parser.add_argument("--appendix-out", type=Path, default=ROOT / "Screenshot-Appendix-DRAFT.pdf")
    parser.add_argument("--out", type=Path, default=ROOT / "Idea-Generator-With-Screenshots-DRAFT.pdf")
    parser.add_argument("--footer", default="DRAFT HOLD")
    args = parser.parse_args()
    captures = CAPTURES + tuple(
        (f"final-captures/{row['file']}", row["title"], row["caption"])
        for row in json.loads(args.manifest.read_text(encoding="utf-8"))["captures"]
    )
    styles = getSampleStyleSheet()
    story = []
    for index, (relative, title, caption) in enumerate(captures):
        if index:
            story.append(PageBreak())
        story.append(Paragraph(f"Screenshot {index + 1}: {escape(title)}", styles["Heading1"]))
        story.append(Paragraph(escape(caption), styles["BodyText"]))
        story.append(Spacer(1, 12))
        capture = Image(str(args.evidence_root / relative))
        ratio = min(504 / capture.imageWidth, 510 / capture.imageHeight)
        capture.drawWidth = capture.imageWidth * ratio
        capture.drawHeight = capture.imageHeight * ratio
        story.append(capture)
        story.append(Spacer(1, 12))
        story.append(Paragraph(escape(relative), styles["BodyText"]))
        story.append(
            Paragraph(
                "Original student image retained unchanged. Historical $0 spend labels are not "
                "measured billing. Captions distinguish saved measurements, live displays and "
                "unverified acceptance claims.",
                styles["BodyText"],
            )
        )

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.drawString(54, 29, f"CS4032 | Student screenshot appendix | {args.footer}")
        canvas.drawRightString(558, 29, str(doc.page))

    appendix = args.appendix_out
    appendix.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(
        str(appendix), pagesize=letter, leftMargin=54, rightMargin=54, topMargin=45, bottomMargin=50
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    body = args.body
    if len(PdfReader(body).pages) > 10:
        raise ValueError("Report body exceeds ten pages")
    writer = PdfWriter()
    writer.append(body)
    writer.append(appendix)
    output = args.out
    output.parent.mkdir(parents=True, exist_ok=True)
    writer.write(output)
    print(output)


if __name__ == "__main__":
    main()
