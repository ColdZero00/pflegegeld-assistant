"""Preparation summary PDF (reportlab, pure Python so it installs everywhere)."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .schemas import Calculation, Card

T = {
    "de": {
        "title": "Pflegegeld: Vorbereitung auf den Begutachtungstermin",
        "case": "Fall", "estimate": "Geschätzter Pflegebedarf", "per_month": "Stunden/Monat",
        "range": "im Bereich der Stufe", "below": "unterhalb der Stufe 1",
        "confirmed": "Bestätigte Tätigkeiten", "activity": "Tätigkeit", "hours": "Std./Monat", "quote": "Ihre Aussage",
        "notes": "Beim Termin erwähnen", "checklist": "Checkliste für den Termin",
        "check_items": ["Medikamentenliste und Arztbefunde bereitlegen", "Pflegetagebuch der letzten Wochen mitbringen",
                        "Eine Person dabeihaben, die die Pflege kennt", "Nachtdienste und schlechte Tage ausdrücklich erwähnen",
                        "Alles beschreiben, wie es wirklich ist: nichts weglassen, nichts übertreiben"],
        "diary": "Pflegetagebuch", "date": "Datum", "morning": "Morgens", "noon": "Mittags", "evening": "Abends", "night": "Nachts", "remarks": "Bemerkungen",
        "draft": "Regelwerk: Entwurf, noch nicht gegen die Verordnung geprüft",
    },
    "en": {
        "title": "Pflegegeld: preparation for the assessment visit",
        "case": "Case", "estimate": "Estimated care need", "per_month": "hours/month",
        "range": "in the range of level", "below": "below level 1",
        "confirmed": "Confirmed activities", "activity": "Activity", "hours": "Hours/month", "quote": "Your statement",
        "notes": "Tell the assessor", "checklist": "Checklist for the visit",
        "check_items": ["Have the medication list and doctors' reports ready", "Bring the care diary of the last weeks",
                        "Have someone present who knows the care routine", "Explicitly mention night care and bad days",
                        "Describe everything as it really is: leave nothing out, exaggerate nothing"],
        "diary": "Care diary", "date": "Date", "morning": "Morning", "noon": "Noon", "evening": "Evening", "night": "Night", "remarks": "Remarks",
        "draft": "Rule table: draft, not yet checked against the regulation",
    },
}


def build_pdf(cards: list[Card], calc: Calculation, lang: str = "de", persona_label: str | None = None) -> bytes:
    t = T["de" if lang == "de" else "en"]
    styles = getSampleStyleSheet()
    quote_by_card = {c.id: c.source_quote for c in cards}
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=t["title"])
    p = lambda s, style="BodyText": Paragraph(escape(s), styles[style])
    story = [p(t["title"], "Title")]
    if persona_label:
        story.append(p(f"{t['case']}: {persona_label}"))
    rng = t["below"] if calc.level_range == 0 else f"{t['range']} {calc.level_range}"
    story += [Spacer(1, 4 * mm), p(f"{t['estimate']}: ca. {calc.total_hours:g} {t['per_month']}, {rng}", "Heading2"), p(calc.disclaimer)]
    if not calc.rules_verified:
        story.append(Paragraph(f"<font size=8 color='grey'>{escape(t['draft'])}</font>", styles["BodyText"]))

    rows = [[t["activity"], t["hours"], t["quote"]]] + [
        [Paragraph(escape(l.label), styles["BodyText"]), f"{l.hours:g}", Paragraph(escape(quote_by_card.get(l.card_id, "")), styles["BodyText"])]
        for l in calc.lines]
    tbl = Table(rows, colWidths=[55 * mm, 22 * mm, 95 * mm], repeatRows=1)
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                             ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [Spacer(1, 4 * mm), p(t["confirmed"], "Heading3"), tbl]

    if calc.assessor_notes:
        story += [Spacer(1, 4 * mm), p(t["notes"], "Heading3")]
        story += [p(f"- {n.label}: {n.text}") for n in calc.assessor_notes]
    story += [Spacer(1, 4 * mm), p(t["checklist"], "Heading3")] + [p(f"[ ] {i}") for i in t["check_items"]]

    story.append(PageBreak())
    story.append(p(t["diary"], "Heading2"))
    head = [t["date"], t["morning"], t["noon"], t["evening"], t["night"], t["remarks"]]
    diary = Table([head] + [[""] * 6 for _ in range(14)], colWidths=[24 * mm, 26 * mm, 26 * mm, 26 * mm, 26 * mm, 44 * mm], rowHeights=[8 * mm] + [12 * mm] * 14)
    diary.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey)]))
    story.append(diary)
    doc.build(story)
    return buf.getvalue()
