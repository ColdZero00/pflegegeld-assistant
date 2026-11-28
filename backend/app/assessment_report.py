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

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (CondPageBreak, Flowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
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
# ---- design tokens ------------------------------------------------------------------
INK = colors.HexColor("#1F3B33")
GREEN = colors.HexColor("#2F6B55")
GREEN_DEEP = colors.HexColor("#24574A")
MINT = colors.HexColor("#EAF3EE")
MINT_SOFT = colors.HexColor("#F4F9F6")
LINE = colors.HexColor("#DCE5DF")
MUTED = colors.HexColor("#66756F")
AMBER_BG = colors.HexColor("#FDF5DF")
AMBER = colors.HexColor("#B07D12")
# Ability pills: (background, text)
PILLS = {
    "independent": ("#DCEFE3", "#22634A"), "partial": ("#FBEBC2", "#865800"),
    "dependent": ("#F8DAD2", "#9B3A26"), "unknown": ("#E8ECEA", "#56655F"),
}
BAND_COLORS = {"A": "#E3ECE7", "B": "#C7DFD0", "C": "#93C2A7", "D": "#4F8F70"}
SOFT = MINT  # kept for callers of the old palette
GRID = LINE


def _eur(value: float, de: bool) -> str:
    text = f"{value:,.2f}"
    return (text.replace(",", "X").replace(".", ",").replace("X", ".") + " €") if de else "EUR " + text


def _hours(value: float) -> str:
    return f"{value:g}"


class Pill(Flowable):
    """Rounded status label (ability, counted hours)."""
    def __init__(self, text: str, fill: str, ink: str, size: float = 7.6):
        super().__init__()
        self.text, self.fill, self.ink, self.size = text, colors.HexColor(fill), colors.HexColor(ink), size
        self.width = stringWidth(text, "Helvetica-Bold", size) + 4.2 * mm
        self.height = size + 4.6

    def wrap(self, *_):
        return self.width, self.height

    def draw(self):
        self.canv.setFillColor(self.fill)
        self.canv.roundRect(0, 0, self.width, self.height, self.height / 2, fill=1, stroke=0)
        self.canv.setFillColor(self.ink)
        self.canv.setFont("Helvetica-Bold", self.size)
        self.canv.drawCentredString(self.width / 2, self.height / 2 - self.size * 0.35, self.text)


class PillRow(Flowable):
    """Pills aligned to the right edge of the available width."""
    def __init__(self, pills: list[Pill], gap: float = 1.6 * mm):
        super().__init__()
        self.pills, self.gap = pills, gap

    def wrap(self, available_width, *_):
        self.available = available_width
        return available_width, max(item.height for item in self.pills)

    def draw(self):
        x = self.available
        for item in reversed(self.pills):
            x -= item.width
            item.drawOn(self.canv, x, 0)
            x -= self.gap


class CheckBox(Flowable):
    def wrap(self, *_):
        return 4.2 * mm, 4.2 * mm

    def draw(self):
        self.canv.setStrokeColor(GREEN)
        self.canv.setLineWidth(0.9)
        self.canv.roundRect(0, 0, 4.2 * mm, 4.2 * mm, 1 * mm, fill=0, stroke=1)


class NumberBadge(Flowable):
    def __init__(self, number: int):
        super().__init__()
        self.number = number

    def wrap(self, *_):
        return 7.5 * mm, 7.5 * mm

    def draw(self):
        self.canv.setFillColor(GREEN)
        self.canv.circle(3.75 * mm, 3.75 * mm, 3.75 * mm, fill=1, stroke=0)
        self.canv.setFillColor(colors.white)
        self.canv.setFont("Helvetica-Bold", 10)
        self.canv.drawCentredString(3.75 * mm, 2.45 * mm, str(self.number))


class HeaderBand(Flowable):
    """Title band of the first page."""
    def __init__(self, width: float, title: str, subtitle: str, meta: str):
        super().__init__()
        self.width, self.height = width, 30 * mm
        self.title, self.subtitle, self.meta = title, subtitle, meta

    def wrap(self, *_):
        return self.width, self.height

    def draw(self):
        c, w, h = self.canv, self.width, self.height
        c.saveState()
        c.setFillColor(GREEN_DEEP)
        c.roundRect(0, 0, w, h, 4 * mm, fill=1, stroke=0)
        path = c.beginPath()
        path.roundRect(0, 0, w, h, 4 * mm)
        c.clipPath(path, stroke=0, fill=0)
        for x, y, r, alpha in ((w - 18 * mm, h + 2 * mm, 26 * mm, 0.16), (w - 2 * mm, 2 * mm, 18 * mm, 0.10),
                               (w - 48 * mm, -14 * mm, 20 * mm, 0.08)):
            c.setFillColor(colors.Color(1, 1, 1, alpha=alpha))
            c.circle(x, y, r, fill=1, stroke=0)
        c.restoreState()
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 20)
        c.drawString(8 * mm, h - 12.5 * mm, self.title)
        c.setFont("Helvetica", 10.5)
        c.setFillColor(colors.Color(1, 1, 1, alpha=0.88))
        c.drawString(8 * mm, h - 19 * mm, self.subtitle)
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.Color(1, 1, 1, alpha=0.75))
        c.drawString(8 * mm, 5.5 * mm, self.meta)


class _NumberedCanvas(pdf_canvas.Canvas):
    """Running header (from page 2), footer rule, and 'page x / y' (pages are buffered)."""
    footer = ""
    header = ""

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
            left, right = 18 * mm, A4[0] - 18 * mm
            self.setStrokeColor(LINE)
            self.setLineWidth(0.5)
            self.line(left, 13.5 * mm, right, 13.5 * mm)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(MUTED)
            self.drawString(left, 9.5 * mm, self.footer)
            self.drawRightString(right, 9.5 * mm, f"{self._pageNumber} / {total}")
            if self._pageNumber > 1:
                self.setFont("Helvetica-Bold", 7.5)
                self.setFillColor(GREEN)
                self.drawString(left, A4[1] - 10 * mm, self.header)
                self.line(left, A4[1] - 12 * mm, right, A4[1] - 12 * mm)
            super().showPage()
        super().save()


def _band_bar(result: Estimate, de: bool, width: float) -> Drawing:
    """Scale 0-220 h: four rounded bands, threshold labels and a marker with the value."""
    maximum = 220.0
    height = 22 * mm
    bar_y, bar_h, gap = 7.5 * mm, 7 * mm, 1.4 * mm
    drawing = Drawing(width, height)
    scale = width / maximum
    edges = [(0, 65, "A"), (65, 120, "B"), (120, 180, "C"), (180, maximum, "D")]
    labels = {"A": ("kein Pflegegeld", "no Pflegegeld"), "B": ("Stufe 1-2", "levels 1-2"),
              "C": ("Stufe 3-4", "levels 3-4"), "D": ("Stufe 4+", "level 4+")}
    for start, end, band in edges:
        active = band == result.band.id
        x0 = start * scale + (gap / 2 if start else 0)
        x1 = end * scale - (gap / 2 if end < maximum else 0)
        fill = colors.HexColor(BAND_COLORS[band]) if not active else GREEN
        drawing.add(Rect(x0, bar_y, x1 - x0, bar_h, rx=2 * mm, ry=2 * mm, strokeColor=None, fillColor=fill))
        drawing.add(String((x0 + x1) / 2, bar_y + 2.4 * mm, labels[band][0 if de else 1],
                           fontName="Helvetica-Bold" if active else "Helvetica", fontSize=7.3,
                           fillColor=colors.white if active or band == "D" else MUTED, textAnchor="middle"))
    for tick in result.thresholds:
        drawing.add(String(tick * scale, bar_y - 4.4 * mm, f"{tick} h", fontName="Helvetica", fontSize=6.5,
                           fillColor=MUTED, textAnchor="middle"))
    x = min(max(result.total_hours, 2), maximum - 2) * scale
    marker = colors.HexColor("#B4432F")
    drawing.add(Polygon([x - 1.6 * mm, bar_y + bar_h + 2.6 * mm, x + 1.6 * mm, bar_y + bar_h + 2.6 * mm,
                         x, bar_y + bar_h + 0.6 * mm], fillColor=marker, strokeColor=None))
    label = f"{_hours(result.total_hours)} h"
    label_w = stringWidth(label, "Helvetica-Bold", 8.5) + 4 * mm
    left = min(max(x - label_w / 2, 0), width - label_w)
    drawing.add(Rect(left, bar_y + bar_h + 2.6 * mm, label_w, 5 * mm, rx=2.5 * mm, ry=2.5 * mm,
                     fillColor=marker, strokeColor=None))
    drawing.add(String(left + label_w / 2, bar_y + bar_h + 4.15 * mm, label, fontName="Helvetica-Bold",
                       fontSize=8.5, fillColor=colors.white, textAnchor="middle"))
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

def _subject_short(session, t) -> tuple[str, str]:
    """(about whom, given by whom) for the info cards."""
    if is_self(session.subject):
        return t("Die pflegebedürftige Person selbst", "The person receiving care"), t("Der Person selbst", "The person themselves")
    relation = relation_of(session.subject)
    noun_de = relation.de_nom.split(" ", 1)[1]
    noun_en = relation.en.removeprefix("your ").removeprefix("the ")
    return t(f"Betreute Person ({noun_de})", f"Person cared for ({noun_en})"), t("Der betreuenden Person", "The person caring for them")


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
    body = ParagraphStyle("body", parent=base["BodyText"], fontName="Helvetica", fontSize=9.3, leading=13, textColor=INK)
    small = ParagraphStyle("small", parent=body, fontSize=7.8, leading=10.5, textColor=MUTED)
    cell = ParagraphStyle("cell", parent=body, fontSize=8.6, leading=11.2)
    cell_bold = ParagraphStyle("cellb", parent=cell, fontName="Helvetica-Bold")
    label_style = ParagraphStyle("label", parent=body, fontName="Helvetica-Bold", fontSize=6.6, leading=8.5,
                                 textColor=MUTED)
    value_style = ParagraphStyle("value", parent=body, fontSize=9, leading=12)
    value_bold = ParagraphStyle("valueb", parent=value_style, fontName="Helvetica-Bold")
    head = ParagraphStyle("head", parent=label_style, textColor=GREEN)
    h1 = ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=16, leading=20,
                        textColor=INK, spaceBefore=2, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12, leading=15,
                        textColor=INK, spaceBefore=0, spaceAfter=0)
    h3 = ParagraphStyle("h3", parent=h2, fontSize=10.6, leading=13.5)
    eyebrow = ParagraphStyle("eyebrow", parent=body, fontName="Helvetica-Bold", fontSize=8.5, leading=11,
                             textColor=GREEN, alignment=TA_CENTER)
    big = ParagraphStyle("big", parent=body, fontName="Helvetica-Bold", fontSize=15, leading=34,
                         textColor=INK, alignment=TA_CENTER)
    center_small = ParagraphStyle("cs", parent=small, alignment=TA_CENTER)
    quote = ParagraphStyle("quote", parent=cell, fontName="Helvetica-Oblique", textColor=colors.HexColor("#33413C"))

    def p(text, style=body):
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)

    def field(label: str, text: str, bold: bool = False):
        return [p(label.upper(), label_style), p(text or "–", value_bold if bold else value_style)]

    def callout(rows, background, accent):
        box = Table([[row] for row in rows], colWidths=[width], cornerRadii=[2.5 * mm] * 4)
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), background),
                                 ("LINEBEFORE", (0, 0), (0, -1), 3, accent),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 4 * mm),
                                 ("TOPPADDING", (0, 0), (-1, -1), 1.4), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4),
                                 ("TOPPADDING", (0, 0), (-1, 0), 3 * mm), ("BOTTOMPADDING", (0, -1), (-1, -1), 3 * mm)]))
        return box

    def pill(ability: str, text: str | None = None):
        fill, ink = PILLS.get(ability, PILLS["unknown"])
        return Pill(text or value(ability), fill, ink)

    width = A4[0] - 36 * mm
    title = t("Pflegebedarfsbericht", "Care-needs report")
    subtitle = t("Vorbereitung auf die Pflegegeld-Begutachtung", "Preparation for the Pflegegeld assessment")
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=19 * mm, title=f"{title} - {subtitle}", author="Pflegegeld Assistant")
    created = datetime.now(timezone.utc).strftime("%d.%m.%Y" if de else "%Y-%m-%d")
    about, given_by = _subject_short(session, t)
    story = [HeaderBand(width, title, subtitle, t("Fragebogen: 8 Fragen · Regelwerk EinstV · vom Nutzer überprüft und bestätigt",
                                                    "Questionnaire: 8 questions · EinstV rules · reviewed and confirmed by the user")),
             Spacer(1, 4 * mm)]

    # ---- who / when ---------------------------------------------------------------------
    info = Table([[field(t("Angaben über", "Answers about"), about, True),
                   field(t("Angaben von", "Answers given by"), given_by, True),
                   field(t("Erstellt am", "Created on"), created, True)]],
                 colWidths=[width * 0.4, width * 0.36, width * 0.24])
    info.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("LINEAFTER", (0, 0), (1, 0), 0.5, LINE), ("LEFTPADDING", (1, 0), (-1, 0), 4 * mm)]))
    story += [info, Spacer(1, 4 * mm)]

    # ---- estimate ----------------------------------------------------------------------
    level_line = (t(f"Rechnerisch Stufe {result.official_level} ({_eur(result.amount_eur, de)} pro Monat, Werte 2026)",
                    f"By the hours: level {result.official_level} ({_eur(result.amount_eur, de)} per month, 2026 values)")
                  if result.official_level else
                  t("Unter 65 Stunden: Pflegegeld ist erst ab mehr als 65 Stunden pro Monat möglich.",
                    "Below 65 hours: Pflegegeld starts above 65 hours per month."))
    amount = Paragraph(f'<font size="30">{escape(t("ca.", "about"))} {_hours(result.total_hours)}</font>&nbsp; '
                       f'{escape(t("Stunden pro Monat", "hours per month"))}', big)
    band_pill = Table([[Pill(result.band.label, "#2F6B55", "#FFFFFF", size=9)]], colWidths=[width - 16 * mm])
    band_pill.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    hero_rows = [[p(t("Geschätzter Pflegebedarf", "Estimated care need"), eyebrow)], [amount], [band_pill],
                 [p(level_line, center_small)]]
    if result.beyond_note:
        hero_rows.append([p(result.beyond_note, center_small)])
    hero_rows.append([_band_bar(result, de, width - 16 * mm)])
    hero = Table(hero_rows, colWidths=[width], cornerRadii=[4 * mm] * 4)
    hero.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), MINT), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 8 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 8 * mm),
                              ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                              ("TOPPADDING", (0, 0), (-1, 0), 4 * mm), ("BOTTOMPADDING", (0, -1), (-1, -1), 2 * mm),
                              ("TOPPADDING", (0, -1), (-1, -1), 2 * mm)]))
    story.append(hero)
    if result.subsidy_text:
        story += [Spacer(1, 3 * mm), callout([p(result.subsidy_text, cell)], MINT_SOFT, GREEN)]

    # ---- overview ----------------------------------------------------------------------
    hours_by_question: dict[str, float] = {}
    rules_by_question: dict[str, list[str]] = {}
    for line in result.lines:
        hours_by_question[line.question_id] = hours_by_question.get(line.question_id, 0) + line.hours
        rules_by_question.setdefault(line.question_id, []).append(line.source.replace("EinstV ", ""))
    notes_by_question = {note.question_id: note for note in result.notes}
    rows = [[p(t("BEREICH", "AREA"), head), p(t("EINSCHÄTZUNG", "ABILITY"), head), p(t("HÄUFIGKEIT", "FREQUENCY"), head),
             p(t("GEZÄHLT", "COUNTED"), head), p(t("REGEL (EINSTV)", "RULE (EINSTV)"), head)]]
    for section in session.sections:
        for question in section.questions:
            answer = session.answers[question.id]
            facts = answer.facts
            ability = "unknown" if answer.status == "unknown" else (facts.ability or "unknown")
            counted = hours_by_question.get(question.id)
            if question.id == "supervision":
                finding = (t("ja", "yes") if facts.diagnosed_dementia else t("nein", "no") if facts.diagnosed_dementia is False
                           else t("unbekannt", "unknown"))
                ability_cell = [pill(ability), p(t("ärztl. Befund Demenz: ", "medical dementia finding: ") + finding, small)]
            else:
                ability_cell = pill(ability)
            note = notes_by_question.get(question.id)
            counted_text = f"{_hours(counted)} h" if counted else (t("Hinweis", "note") if note else "0 h")
            rows.append([p(getattr(question.label, session.lang), cell_bold), ability_cell,
                         p(value(facts.frequency) if facts.frequency and ability != "unknown" else "–", cell),
                         p(counted_text, cell_bold if counted else small),
                         p(", ".join(dict.fromkeys(rules_by_question.get(question.id, []))) or "–", small)])
    rows.append([p(t("Summe", "Total"), cell_bold), "", "", p(f"{_hours(result.total_hours)} h", cell_bold), ""])
    last = len(rows) - 1
    summary = Table(rows, colWidths=[47 * mm, 40 * mm, 27 * mm, 19 * mm, width - 133 * mm], repeatRows=1)
    summary.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, 0), 1, GREEN),
        ("LINEBELOW", (0, 1), (-1, last - 1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 2.5 * mm),
        ("ROWBACKGROUNDS", (0, 1), (-1, last - 1), [colors.white, MINT_SOFT]),
        ("SPAN", (0, last), (2, last)), ("BACKGROUND", (0, last), (-1, last), MINT),
        ("LINEABOVE", (0, last), (-1, last), 1, INK)]))
    story += [Spacer(1, 5 * mm), p(t("Übersicht", "Overview"), h2), Spacer(1, 2 * mm), summary]

    # ---- notes for the assessor ----------------------------------------------------------
    mention = []
    for section in session.sections:
        for question in section.questions:
            facts = session.answers[question.id].facts
            label = getattr(question.label, session.lang)
            if question.id in notes_by_question:
                mention.append((label, notes_by_question[question.id].text))
            if facts.aids:
                mention.append((label, t("Hilfsmittel ", "aids ") + facts.aids))
    if mention:
        items = [p(t("Beim Termin unbedingt erwähnen", "Make sure to tell the assessor"),
                   ParagraphStyle("amber", parent=cell_bold, textColor=AMBER))]
        items += [Paragraph(f"<b>{escape(label)}:</b> {escape(text)}", cell) for label, text in mention]
        story += [Spacer(1, 5 * mm), KeepTogether(callout(items, AMBER_BG, AMBER))]
    story += [Spacer(1, 4 * mm), p(result.disclaimer, small),
              p(t("Unbekannte Angaben bedeuten nicht, dass kein Hilfebedarf besteht. Gezählt werden nur bestätigte, "
                  "regelmäßige Hilfen mit den festen Richt- und Mindestwerten; Teilhilfe, Hilfsmittel und Sonderfälle "
                  "beurteilt die Begutachtung.",
                  "Unknown information does not mean no care need exists. Only confirmed, regular help is counted, using "
                  "the fixed reference and minimum values; partial help, aids and special cases are judged at the assessment."), small)]
    if not result.rules_verified:
        story.append(p(t("Hinweis: Das Regelwerk ist ein Prototyp und noch nicht fachlich geprüft.",
                         "Note: the rule table is a prototype and not yet professionally verified."), small))

    # ---- details -----------------------------------------------------------------------
    # Details continue on the same page when there is room, otherwise on a new one.
    story += [CondPageBreak(90 * mm), Spacer(1, 4 * mm), p(t("Angaben im Detail", "Details"), h1)]
    inner = width - 10 * mm
    for number, section in enumerate(session.sections, start=1):
        heading = Table([[NumberBadge(number), p(getattr(section.title, session.lang), h2)]],
                        colWidths=[10 * mm, width - 10 * mm])
        heading.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story += [Spacer(1, 2 * mm), heading, Spacer(1, 2.5 * mm)]
        for question in section.questions:
            answer = session.answers[question.id]
            facts = answer.facts
            unknown = answer.status == "unknown"
            ability = "unknown" if unknown else (facts.ability or "unknown")
            counted = hours_by_question.get(question.id)
            badges = [pill(ability)]
            if counted:
                badges.insert(0, Pill(t(f"gezählt {_hours(counted)} h", f"counted {_hours(counted)} h"), "#FFFFFF", "#2F6B55"))
            badge_row = PillRow(badges)
            fields: list[list] = []
            wide: list[list] = []
            if unknown:
                fields.append(field(t("Grund für „unbekannt“", "Why unknown"), facts.unknown_reason or "–"))
            else:
                helps = ", ".join(label for key, label in (("physical_help", t("körperliche Hilfe", "physical help")),
                                                           ("guidance", t("Anleitung/Erinnern", "guidance/reminders")),
                                                           ("supervision", t("Aufsicht", "supervision")))
                                  if getattr(facts, key) is True) or t("keine", "none")
                fields += [field(t("Art der Hilfe", "Type of help"), helps),
                           field(t("Häufigkeit", "Frequency"), value(facts.frequency)),
                           field(t("Grund", "Reason"), facts.reason or "–")]
                if question.id == "supervision":
                    yes_no = (t("ja", "yes") if facts.diagnosed_dementia is True else t("nein", "no")
                              if facts.diagnosed_dementia is False else t("unbekannt", "unknown"))
                    fields.append(field(t("Ärztlicher Befund Demenz", "Medical dementia finding"), yes_no))
                mentioned = [key for key in question.subtasks if key in (facts.tasks or {})]
                if mentioned:  # Sub-steps are optional detail; print only those that were discussed.
                    steps = "  ·  ".join(f"{TASK_LABELS.get(key, (key, key))[idx]}: {value(facts.tasks[key])}" for key in mentioned)
                    wide.append(field(t("Einzelschritte", "Steps"), steps))
            if facts.aids:
                fields.append(field(t("Hilfsmittel", "Aids"), facts.aids))
            fields.append(field(t("Quelle", "Source"), value(facts.source or "unknown")))
            if facts.notes:
                wide.append(field(t("Weitere Beobachtungen", "Additional observations"), facts.notes))
            columns = 3
            grid_rows = [fields[i:i + columns] + [""] * (columns - len(fields[i:i + columns]))
                         for i in range(0, len(fields), columns)]
            grid = Table(grid_rows, colWidths=[inner / columns] * columns)
            grid.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                      ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                      ("BOTTOMPADDING", (0, 0), (-1, -1), 3 * mm)]))
            card_rows = [[p(getattr(question.label, session.lang), h3), badge_row], [grid, ""]]
            for item in wide:
                card_rows.append([item, ""])
            if facts.source_quote:
                said = Table([[p(f"„{facts.source_quote}“", quote)]], colWidths=[inner])
                said.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, -1), 2.2, GREEN), ("BACKGROUND", (0, 0), (-1, -1), MINT_SOFT),
                                          ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm), ("TOPPADDING", (0, 0), (-1, -1), 2.2 * mm),
                                          ("BOTTOMPADDING", (0, 0), (-1, -1), 3 * mm)]))
                card_rows.append([[p(t("AUSSAGE", "REPORTED STATEMENT"), label_style), Spacer(1, 1 * mm), said], ""])
            card = Table(card_rows, colWidths=[width * 0.6, width * 0.4], cornerRadii=[3 * mm] * 4)
            style = [("BOX", (0, 0), (-1, -1), 0.6, LINE), ("BACKGROUND", (0, 0), (-1, 0), MINT_SOFT),
                     ("LINEBELOW", (0, 0), (-1, 0), 0.5, LINE), ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
                     ("VALIGN", (0, 1), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                     ("LEFTPADDING", (0, 0), (-1, -1), 5 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 5 * mm),
                     ("TOPPADDING", (0, 0), (-1, 0), 3 * mm), ("BOTTOMPADDING", (0, 0), (-1, 0), 3 * mm),
                     ("TOPPADDING", (0, 1), (-1, 1), 3.5 * mm), ("TOPPADDING", (0, 2), (-1, -1), 0.8 * mm),
                     ("BOTTOMPADDING", (0, 1), (-1, -1), 1 * mm), ("BOTTOMPADDING", (0, -1), (-1, -1), 4 * mm)]
            style += [("SPAN", (0, row), (1, row)) for row in range(1, len(card_rows))]
            card.setStyle(TableStyle(style))
            story += [KeepTogether(card), Spacer(1, 3.5 * mm)]

    # ---- checklist + diary ---------------------------------------------------------------
    story += [PageBreak(), p(t("Checkliste für den Begutachtungstermin", "Checklist for the assessment visit"), h1)]
    checklist = [[CheckBox(), p(item)] for item in (
        t("Medikamentenliste, Arztbefunde und Entlassungsberichte bereitlegen.",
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
          "Clarify unknown observations beforehand with someone who can answer them. This report is not sent automatically."))]
    checks = Table(checklist, colWidths=[9 * mm, width - 9 * mm])
    checks.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("TOPPADDING", (0, 0), (-1, -1), 2.2 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2 * mm),
                                ("LINEBELOW", (0, 0), (-1, -2), 0.4, LINE)]))
    story += [checks, Spacer(1, 7 * mm), p(t("Pflegetagebuch (14 Tage)", "Care diary (14 days)"), h1),
              p(t("Notieren Sie jeden Tag, wobei und wie lange geholfen wurde, auch nachts.",
                  "Note every day what help was given and for how long, including at night."), small), Spacer(1, 3 * mm)]
    diary_head = [t("Datum", "Date"), t("Morgens", "Morning"), t("Mittags", "Noon"), t("Abends", "Evening"),
                  t("Nachts", "Night"), t("Bemerkungen", "Remarks")]
    diary = Table([[p(item.upper(), head) for item in diary_head]] +
                  [[p(f"{day}.", small)] + [""] * 5 for day in range(1, 15)],
                  colWidths=[22 * mm, 27 * mm, 27 * mm, 27 * mm, 27 * mm, width - 130 * mm],
                  rowHeights=[8 * mm] + [10.8 * mm] * 14, cornerRadii=[2.5 * mm] * 4)
    diary.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), MINT), ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                               ("LINEBELOW", (0, 1), (-1, -2), 0.4, LINE), ("LINEAFTER", (0, 1), (-2, -1), 0.4, LINE),
                               ("VALIGN", (0, 0), (-1, 0), "MIDDLE"), ("VALIGN", (0, 1), (0, -1), "TOP"),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, MINT_SOFT])]))
    story.append(diary)

    _NumberedCanvas.footer = t("Pflegegeld Assistant · Vorbereitungshilfe, keine Entscheidung",
                               "Pflegegeld Assistant · preparation aid, not a decision")
    _NumberedCanvas.header = f"{title} · {subtitle}"
    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
