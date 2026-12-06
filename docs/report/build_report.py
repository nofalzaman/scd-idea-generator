"""Build the editable-content submission draft with the bundled document runtime."""

import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent


class Architecture(Flowable):
    def __init__(self):
        super().__init__()
        self.width, self.height = 504, 105

    def draw(self):
        c = self.canv
        c.setFont("Helvetica", 9)
        c.setStrokeColor(colors.HexColor("#788990"))
        for i, text in enumerate(
            ["M1 M2 UI store", "M3 M9 supervisor", "M6 M7 evidence", "M10 scorers", "M11 verdict"]
        ):
            x = i * 103
            c.setFillColor(colors.HexColor("#f0f3f4"))
            c.rect(x, 63, 92, 27, stroke=1, fill=1)
            c.setFillColor(colors.black)
            c.drawCentredString(x + 46, 73, text)
            if i < 4:
                c.line(x + 92, 76, x + 103, 76)
                c.line(x + 100, 79, x + 103, 76)
                c.line(x + 100, 73, x + 103, 76)
        for x, width, text in [
            (0, 92, "M8 M12 debate"),
            (120, 176, "M4 scouts -> M5 tools -> M6i"),
            (313, 191, "M13 observations   M14 delivery"),
        ]:
            c.setFillColor(colors.white)
            c.rect(x, 12, width, 27, stroke=1, fill=1)
            c.setFillColor(colors.black)
            c.drawCentredString(x + width / 2, 22, text)
        c.line(46, 39, 149, 63)
        c.line(252, 39, 252, 63)
        c.line(249, 60, 252, 63)
        c.line(255, 60, 252, 63)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--content", type=Path, default=ROOT / "content.json")
    parser.add_argument("--out", type=Path, default=ROOT / "Idea-Generator-Report-DRAFT.pdf")
    parser.add_argument("--footer", default="DRAFT HOLD")
    args = parser.parse_args()
    content = json.loads(args.content.read_text(encoding="utf-8"))
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            "BodyReport", fontName="Helvetica", fontSize=11, leading=14, spaceAfter=10, alignment=TA_LEFT
        )
    )
    styles.add(ParagraphStyle("TableReport", fontName="Helvetica", fontSize=9.5, leading=12))
    styles.add(
        ParagraphStyle(
            "HeaderReport", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=colors.white
        )
    )
    styles["Title"].textColor = colors.black
    styles["Title"].fontName = "Helvetica-Bold"
    styles["Title"].fontSize = 23
    styles["Title"].leading = 27
    styles["Title"].alignment = TA_LEFT
    styles["Heading1"].textColor = colors.black
    styles["Heading1"].fontSize = 17
    styles["Heading1"].leading = 21
    styles["Heading1"].spaceAfter = 14
    story = []
    for index, page in enumerate(content["pages"]):
        if index:
            story.append(PageBreak())
        else:
            story.append(Paragraph(escape(content["title"]), styles["Title"]))
            story.append(Paragraph(escape(content["status"]), styles["BodyReport"]))
            story.append(Spacer(1, 8))
        story.append(Paragraph(escape(page["title"]), styles["Heading1"]))
        for paragraph in page["paragraphs"]:
            story.append(Paragraph(escape(paragraph), styles["BodyReport"]))
        if index == 0:
            story.append(Architecture())
        tables = ([{"rows": page["table"]}] if page.get("table") else []) + page.get("tables", [])
        for item in tables:
            rows = item["rows"]
            if item.get("caption"):
                story.append(Paragraph(escape(item["caption"]), styles["Heading2"]))
            columns = len(rows[0])
            widths = (
                [105, 399]
                if columns == 2
                else [144, 60, 60, 60, 180]
                if columns == 5
                else [189, 105, 105, 105]
            )
            data = [
                [
                    Paragraph(escape(str(cell)), styles["HeaderReport" if i == 0 else "TableReport"])
                    for cell in row
                ]
                for i, row in enumerate(rows)
            ]
            table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#263a42")),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f0f3f4")]),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c6ced1")),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 9),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                        ("TOPPADDING", (0, 0), (-1, -1), 8),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ]
                )
            )
            story.extend([Spacer(1, 5), table, Spacer(1, 12)])
        for paragraph in page.get("after", []):
            story.append(Paragraph(escape(paragraph), styles["BodyReport"]))

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.drawString(54, 29, f"CS4032  |  6 December 2026  |  {args.footer}")
        canvas.drawRightString(558, 29, str(doc.page))

    destination = args.out
    destination.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(
        str(destination),
        pagesize=letter,
        leftMargin=54,
        rightMargin=54,
        topMargin=45,
        bottomMargin=50,
        title=content["title"],
        author="Aoun Muhammad and Nofal Zaman",
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    print(destination)


if __name__ == "__main__":
    main()
