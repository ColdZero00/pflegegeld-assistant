"""In-memory PDF of the reviewed interview: estimated care need first, details after.

Page 1  estimate (hours, band, official level in small print), band bar, summary table,
        notes for the assessor, disclaimer
Page 2+ details per question (help, frequency, reason, sub-steps, aids, own words)
Then    checklist and next steps, a 14-day care diary
The estimate comes from app.assessment_rules (deterministic, no AI). Only confirmed answers
of a completed session are printed. The report is generated in RAM and never stored.
"""
from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from .assessment import AssessmentError
from .assessment_models import SessionSnapshot
from .assessment_rules import Estimate, estimate
from .subject import is_self, relation_of

TASK_LABELS = {
    "select_clothes": ("Kleidung auswählen", "Choose clothes"),
    "put_on_clothes": ("Ankleiden", "Put clothes on"),
    "remove_clothes": ("Auskleiden", "Take clothes off"),
    "washing": ("Waschen", "Washing"),
    "teeth_or_dentures": ("Zähne oder Prothesen", "Teeth or dentures"),
    "shower_or_bath": ("Duschen oder Baden", "Showering or bathing"),
    "organise_medication": ("Medikamente organisieren", "Organise medication"),
    "take_medication": ("Medikamente einnehmen", "Take medication"),
    "use_toilet": ("Toilette benutzen", "Use the toilet"),
    "incontinence_care": ("Versorgung bei Inkontinenz", "Incontinence care"),
    "prepare_meal": ("Mahlzeit zubereiten", "Prepare a meal"),
    "use_kitchen_safely": ("Küche sicher benutzen", "Use the kitchen safely"),
    "eat_meal": ("Essen", "Eating"),
    "get_up_or_transfer": ("Aufstehen oder Umsetzen", "Get up or transfer"),
    "move_around_home": ("In der Wohnung bewegen", "Move around the home"),
    "obtain_necessities": ("Notwendiges besorgen", "Obtain necessities"),
    "clean_home": ("Wohnung reinigen", "Clean the home"),
    "laundry": ("Wäsche", "Laundry"),
    "heating": ("Heizen", "Heating"),
    "go_outside": ("Begleitung außer Haus", "Going out with help"),
    "stay_safe_alone": ("Sicher allein bleiben", "Stay safely alone"),
}
VALUES = {
    "independent": ("selbstständig", "independent"),
    "partial": ("teilweise Hilfe", "partial help"),
    "dependent": ("auf Hilfe angewiesen", "dependent"),
    "unknown": ("unbekannt", "unknown"),
    "daily": ("täglich", "daily"), "weekly": ("wöchentlich", "weekly"),
    "occasional": ("an manchen Tagen", "on some days"),
    "not_applicable": ("nicht zutreffend", "not applicable"),
    "self": ("eigene Angaben", "self report"), "relative": ("Angehörige", "relative"),
    "caregiver": ("Betreuungsperson", "caregiver"),
}
ABILITY_COLORS = {
    "independent": colors.HexColor("#E3EFE7"), "partial": colors.HexColor("#FCEFC7"),
    "dependent": colors.HexColor("#F6D5CF"), "unknown": colors.HexColor("#E6E6E6"),
}
BAND_COLORS = {"A": "#DDE7E2", "B": "#BFD8C9", "C": "#8FBFA3", "D": "#5E9C7B"}
GREEN = colors.HexColor("#2F5D50")
SOFT = colors.HexColor("#F3F6F4")
GRID = colors.HexColor("#C9D3CE")
MUTED = colors.HexColor("#5B6B65")


def _eur(value: float, de: bool) -> str:
    text = f"{value:,.2f}"
    return (text.replace(",", "X").replace(".", ",").replace("X", ".") + " €") if de else "EUR " + text


def _hours(value: float) -> str:
    return f"{value:g}"


class _NumberedCanvas(pdf_canvas.Canvas):
    """Footer with 'page x / y' (needs the total, so pages are buffered)."""
    footer = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(MUTED)
            self.drawString(18 * mm, 10 * mm, self.footer)
            self.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{self._pageNumber} / {total}")
            super().showPage()
        super().save()


def _band_bar(result: Estimate, de: bool, width: float) -> Drawing:
    """Horizontal scale 0-220 h with the four bands, threshold ticks and a marker."""
    maximum = 220.0
    height = 24 * mm
    bar_y, bar_h = 11 * mm, 7 * mm
    drawing = Drawing(width, height)
    scale = width / maximum
    edges = [(0, 65, "A"), (65, 120, "B"), (120, 180, "C"), (180, maximum, "D")]
    labels = {"A": ("kein Pflegegeld", "no Pflegegeld"), "B": ("Stufe 1-2", "levels 1-2"),
              "C": ("Stufe 3-4", "levels 3-4"), "D": ("Stufe 4+", "level 4+")}
    for start, end, band in edges:
        active = band == result.band.id
        drawing.add(Rect(start * scale, bar_y, (end - start) * scale, bar_h, strokeColor=colors.white,
                         strokeWidth=1, fillColor=colors.HexColor(BAND_COLORS[band])))
        drawing.add(String((start + end) / 2 * scale, bar_y + 2.3 * mm, labels[band][0 if de else 1],
                           fontName="Helvetica-Bold" if active else "Helvetica", fontSize=7.5,
                           fillColor=colors.white if band == "D" else GREEN if active else MUTED, textAnchor="middle"))
    for tick in result.thresholds:
        drawing.add(Line(tick * scale, bar_y - 1.5 * mm, tick * scale, bar_y, strokeColor=MUTED, strokeWidth=0.6))
        drawing.add(String(tick * scale, bar_y - 4.8 * mm, f">{tick} h", fontName="Helvetica", fontSize=6.5,
                           fillColor=MUTED, textAnchor="middle"))
    x = min(result.total_hours, maximum - 1) * scale
    drawing.add(Line(x, bar_y - 1 * mm, x, bar_y + bar_h + 1 * mm, strokeColor=colors.HexColor("#B23A2B"), strokeWidth=2.2))
    drawing.add(String(x, bar_y + bar_h + 2.5 * mm, f"{_hours(result.total_hours)} h", fontName="Helvetica-Bold",
                       fontSize=9, fillColor=colors.HexColor("#B23A2B"), textAnchor="middle"))
    return drawing



def _subject_line(session, choose) -> str:
    """Who the answers describe and who gave them (relationship only, never a name)."""
    if is_self(session.subject):
        return choose("Angaben über: die pflegebedürftige Person selbst (eigene Angaben)",
                      "Answers about: the person receiving care (given by themselves)")
    relation = relation_of(session.subject)
    noun_de = relation.de_nom.split(" ", 1)[1]
    noun_en = relation.en.removeprefix("your ").removeprefix("the ")
    return choose(f"Angaben über eine betreute Person (Beziehung: {noun_de}), gemacht von der betreuenden Person",
                  f"Answers about a person being cared for (relationship: {noun_en}), given by the person caring for them")

def build_assessment_pdf(session: SessionSnapshot) -> bytes:
    if session.phase != "completed" or any(not answer.confirmed for answer in session.answers.values()):
        raise AssessmentError(409, "Confirm all sections before downloading the report")
    expected = {question.id for section in session.sections for question in section.questions}
    if set(session.answers) != expected:
        raise AssessmentError(409, "The reviewed assessment is incomplete")
    de = session.lang == "de"
    idx = 0 if de else 1
    t = lambda german, english: german if de else english
    value = lambda item: VALUES.get(item, (str(item), str(item)))[idx]
    result = estimate(session)

    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=10.5, textColor=MUTED)
    cell = ParagraphStyle("cell", parent=body, fontSize=8.5, leading=11)
    cell_bold = ParagraphStyle("cellb", parent=cell, fontName="Helvetica-Bold")
    h1 = ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=17, leading=21,
                        textColor=GREEN, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12, leading=15,
                        textColor=GREEN, spaceBefore=8, spaceAfter=4)
    h3 = ParagraphStyle("h3", parent=h2, fontSize=10.5, leading=13, spaceBefore=6, spaceAfter=3)
    big = ParagraphStyle("big", parent=body, fontName="Helvetica-Bold", fontSize=22, leading=26,
                         textColor=GREEN, alignment=TA_CENTER)
    band_style = ParagraphStyle("band", parent=body, fontName="Helvetica-Bold", fontSize=13, leading=16,
                                alignment=TA_CENTER)
    center_small = ParagraphStyle("cs", parent=small, alignment=TA_CENTER)
    quote = ParagraphStyle("quote", parent=cell, fontName="Helvetica-Oblique", textColor=colors.HexColor("#33413C"))

    def p(text, style=body):
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)

    width = A4[0] - 36 * mm
    title = t("Pflegebedarfsbericht - Vorbereitung auf die Pflegegeld-Begutachtung",
              "Care-needs report - preparation for the Pflegegeld assessment")
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm,
                            bottomMargin=17 * mm, title=title, author="Pflegegeld Assistant")
    created = datetime.now(timezone.utc).strftime("%d.%m.%Y" if de else "%Y-%m-%d")
    story = [p(title, h1),
             p(t(f"Erstellt am {created} · Vom Nutzer überprüft und bestätigt · Fragebogen: 8 Fragen, Regelwerk EinstV",
                 f"Created on {created} · Reviewed and confirmed by the user · Questionnaire: 8 questions, EinstV rules"), small),
             p(_subject_line(session, t), small),
             Spacer(1, 4 * mm)]

    # ---- result box ----------------------------------------------------------------
    level_line = (t(f"Rechnerisch Stufe {result.official_level} ({_eur(result.amount_eur, de)} pro Monat, Werte 2026)",
                    f"By the hours: level {result.official_level} ({_eur(result.amount_eur, de)} per month, 2026 values)")
                  if result.official_level else
                  t("Unter 65 Stunden: Pflegegeld ist erst ab mehr als 65 Stunden pro Monat möglich.",
                    "Below 65 hours: Pflegegeld starts above 65 hours per month."))
    box = [[p(t("Geschätzter Pflegebedarf", "Estimated care need"), center_small)],
           [p(t(f"ca. {_hours(result.total_hours)} Stunden pro Monat", f"about {_hours(result.total_hours)} hours per month"), big)],
           [p(result.band.label, band_style)],
           [p(level_line, center_small)]]
    if result.beyond_note:
        box.append([p(result.beyond_note, center_small)])
    result_table = Table(box, colWidths=[width])
    result_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SOFT), ("BOX", (0, 0), (-1, -1), 1, GREEN),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, 0), 7), ("BOTTOMPADDING", (0, -1), (-1, -1), 7)]))
    story += [result_table, Spacer(1, 2 * mm), _band_bar(result, de, width)]
    if result.subsidy_text:
        sub = Table([[p(result.subsidy_text, cell)]], colWidths=[width])
        sub.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#E3EFE7")),
                                 ("BOX", (0, 0), (-1, -1), 0.6, GREEN), ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
        story += [Spacer(1, 1 * mm), sub]

    # ---- summary table ---------------------------------------------------------------
    hours_by_question: dict[str, float] = {}
    rules_by_question: dict[str, list[str]] = {}
    for line in result.lines:
        hours_by_question[line.question_id] = hours_by_question.get(line.question_id, 0) + line.hours
        rules_by_question.setdefault(line.question_id, []).append(line.source.replace("EinstV ", ""))
    notes_by_question = {note.question_id: note for note in result.notes}
    rows = [[p(t("Bereich", "Area"), cell_bold), p(t("Einschätzung", "Ability"), cell_bold),
             p(t("Häufigkeit", "Frequency"), cell_bold), p(t("Gezählt", "Counted"), cell_bold),
             p(t("Regel (EinstV)", "Rule (EinstV)"), cell_bold)]]
    styles = [("GRID", (0, 0), (-1, -1), 0.4, GRID), ("BACKGROUND", (0, 0), (-1, 0), SOFT),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    row = 1
    for section in session.sections:
        for question in section.questions:
            answer = session.answers[question.id]
            facts = answer.facts
            ability = "unknown" if answer.status == "unknown" else (facts.ability or "unknown")
            counted = hours_by_question.get(question.id)
            if question.id == "supervision":
                ability_text = t("ärztl. Befund Demenz: ", "medical dementia finding: ") + (
                    t("ja", "yes") if facts.diagnosed_dementia else t("nein", "no") if facts.diagnosed_dementia is False
                    else t("unbekannt", "unknown"))
            else:
                ability_text = value(ability)
            note = notes_by_question.get(question.id)
            counted_text = f"{_hours(counted)} h" if counted else (t("Hinweis", "note") if note else "0 h")
            rows.append([p(getattr(question.label, session.lang), cell), p(ability_text, cell),
                         p(value(facts.frequency) if facts.frequency and ability != "unknown" else "-", cell),
                         p(counted_text, cell_bold if counted else cell),
                         p(", ".join(dict.fromkeys(rules_by_question.get(question.id, []))) or "-", small)])
            styles.append(("BACKGROUND", (1, row), (1, row), ABILITY_COLORS.get(ability, ABILITY_COLORS["unknown"])))
            row += 1
    rows.append([p(t("Summe", "Total"), cell_bold), "", "", p(f"{_hours(result.total_hours)} h", cell_bold), ""])
    styles += [("SPAN", (0, row), (2, row)), ("BACKGROUND", (0, row), (-1, row), SOFT)]
    summary = Table(rows, colWidths=[46 * mm, 40 * mm, 26 * mm, 18 * mm, width - 130 * mm], repeatRows=1)
    summary.setStyle(TableStyle(styles))
    story += [p(t("Übersicht", "Overview"), h2), summary]

    # ---- notes for the assessor -------------------------------------------------------
    mention = []
    for section in session.sections:
        for question in section.questions:
            facts = session.answers[question.id].facts
            label = getattr(question.label, session.lang)
            if question.id in notes_by_question:
                mention.append(f"{label}: {notes_by_question[question.id].text}")
            if facts.aids:
                mention.append(f"{label}: " + t("Hilfsmittel ", "aids ") + facts.aids)
    if mention:
        items = [[p("- " + item, cell)] for item in mention]
        notes_table = Table([[p(t("Beim Termin unbedingt erwähnen", "Make sure to tell the assessor"), cell_bold)]] + items,
                            colWidths=[width])
        notes_table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF8E1")),
                                         ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#D9A800")),
                                         ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        story += [Spacer(1, 3 * mm), KeepTogether(notes_table)]
    story += [Spacer(1, 3 * mm), p(result.disclaimer, small),
              p(t("Unbekannte Angaben bedeuten nicht, dass kein Hilfebedarf besteht. Gezählt werden nur bestätigte, "
                  "regelmäßige Hilfen mit den festen Richt- und Mindestwerten; Teilhilfe, Hilfsmittel und Sonderfälle "
                  "beurteilt die Begutachtung.",
                  "Unknown information does not mean no care need exists. Only confirmed, regular help is counted, using "
                  "the fixed reference and minimum values; partial help, aids and special cases are judged at the assessment."), small)]
    if not result.rules_verified:
        story.append(p(t("Hinweis: Das Regelwerk ist ein Prototyp und noch nicht fachlich geprüft.",
                         "Note: the rule table is a prototype and not yet professionally verified."), small))

    # ---- details ----------------------------------------------------------------------
    story += [PageBreak(), p(t("Angaben im Detail", "Details"), h1)]
    for section in session.sections:
        for position, question in enumerate(section.questions):
            answer = session.answers[question.id]
            facts = answer.facts
            block = ([p(getattr(section.title, session.lang), h2)] if position == 0 else []) + [
                p(getattr(question.label, session.lang), h3)]
            if answer.status == "unknown":
                details = [[p(t("Einschätzung", "Ability"), cell_bold), p(value("unknown"), cell)],
                           [p(t("Grund", "Reason"), cell_bold), p(facts.unknown_reason or "-", cell)]]
            else:
                yes_no = lambda item: t("ja", "yes") if item is True else t("nein", "no") if item is False else t("unbekannt", "unknown")
                helps = ", ".join(label for key, label in (("physical_help", t("körperliche Hilfe", "physical help")),
                                                           ("guidance", t("Anleitung/Erinnern", "guidance/reminders")),
                                                           ("supervision", t("Aufsicht", "supervision")))
                                  if getattr(facts, key) is True) or t("keine", "none")
                details = [[p(t("Einschätzung", "Ability"), cell_bold), p(value(facts.ability), cell)],
                           [p(t("Art der Hilfe", "Type of help"), cell_bold), p(helps, cell)],
                           [p(t("Häufigkeit", "Frequency"), cell_bold), p(value(facts.frequency), cell)],
                           [p(t("Grund", "Reason"), cell_bold), p(facts.reason or "-", cell)]]
                mentioned = [key for key in question.subtasks if key in (facts.tasks or {})]
                if mentioned:  # Sub-steps are optional detail; print only those that were discussed.
                    steps = "; ".join(f"{TASK_LABELS.get(key, (key, key))[idx]}: {value(facts.tasks[key])}" for key in mentioned)
                    details.append([p(t("Einzelschritte", "Steps"), cell_bold), p(steps, cell)])
                if question.id == "supervision":
                    details.append([p(t("Ärztlicher Befund Demenz", "Medical dementia finding"), cell_bold),
                                    p(yes_no(facts.diagnosed_dementia), cell)])
            if facts.aids:
                details.append([p(t("Hilfsmittel", "Aids"), cell_bold), p(facts.aids, cell)])
            if facts.notes:
                details.append([p(t("Weitere Beobachtungen", "Additional observations"), cell_bold), p(facts.notes, cell)])
            details.append([p(t("Quelle", "Source"), cell_bold), p(value(facts.source or "unknown"), cell)])
            if facts.source_quote:
                details.append([p(t("Aussage", "Reported statement"), cell_bold), p(f"„{facts.source_quote}“", quote)])
            table = Table(details, colWidths=[42 * mm, width - 42 * mm])
            table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                       ("BACKGROUND", (0, 0), (0, -1), SOFT)]))
            block.append(table)
            story.append(KeepTogether(block))

    # ---- checklist + diary ------------------------------------------------------------
    story += [PageBreak(), p(t("Checkliste für den Begutachtungstermin", "Checklist for the assessment visit"), h2)]
    for item in (t("Medikamentenliste, Arztbefunde und Entlassungsberichte bereitlegen.",
                   "Have the medication list, doctors' reports and discharge letters ready."),
                 t("Diesen Bericht und das Pflegetagebuch der letzten zwei Wochen mitnehmen.",
                   "Bring this report and the care diary of the last two weeks."),
                 t("Eine Person dabeihaben, die die Pflege im Alltag kennt.",
                   "Have someone present who knows the daily care."),
                 t("Nachthilfe, schlechte Tage und Hilfsmittel ausdrücklich ansprechen.",
                   "Explicitly mention night help, bad days and aids."),
                 t("Alles so beschreiben, wie es wirklich ist: nichts weglassen, nichts übertreiben.",
                   "Describe everything as it really is: leave nothing out, exaggerate nothing."),
                 t("Unbekannte Angaben vorher mit einer geeigneten Auskunftsperson klären. Dieser Bericht wird nicht automatisch versendet.",
                   "Clarify unknown observations beforehand with someone who can answer them. This report is not sent automatically.")):
        story.append(p("[  ]  " + item))
    story += [Spacer(1, 4 * mm), p(t("Pflegetagebuch (14 Tage)", "Care diary (14 days)"), h2),
              p(t("Notieren Sie jeden Tag, wobei und wie lange geholfen wurde, auch nachts.",
                  "Note every day what help was given and for how long, including at night."), small), Spacer(1, 3 * mm)]
    head = [t("Datum", "Date"), t("Morgens", "Morning"), t("Mittags", "Noon"), t("Abends", "Evening"),
            t("Nachts", "Night"), t("Bemerkungen", "Remarks")]
    diary = Table([[p(h, cell_bold) for h in head]] + [[""] * 6 for _ in range(14)],
                  colWidths=[22 * mm, 27 * mm, 27 * mm, 27 * mm, 27 * mm, width - 130 * mm],
                  rowHeights=[7 * mm] + [11.5 * mm] * 14)
    diary.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, GRID), ("BACKGROUND", (0, 0), (-1, 0), SOFT)]))
    story.append(diary)

    _NumberedCanvas.footer = t("Pflegegeld Assistant · Vorbereitungshilfe, keine Entscheidung",
                               "Pflegegeld Assistant · preparation aid, not a decision")
    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
