"""In-memory PDF of reviewed observations, including explicit unknowns."""
from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .assessment import AssessmentError
from .assessment_models import SessionSnapshot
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
    "prepare_meal": ("Mahlzeit zubereiten", "Prepare a meal"),
    "use_kitchen_safely": ("Küche sicher benutzen", "Use the kitchen safely"),
    "get_up_or_transfer": ("Aufstehen oder Umsetzen", "Get up or transfer"),
    "move_around_home": ("In der Wohnung bewegen", "Move around the home"),
    "obtain_necessities": ("Notwendiges besorgen", "Obtain necessities"),
    "carry_purchases": ("Einkäufe transportieren", "Carry purchases"),
}
VALUES = {
    "independent": ("selbstständig", "independent"),
    "partial": ("teilweise Hilfe", "partial assistance"),
    "dependent": ("auf Hilfe angewiesen", "dependent"),
    "unknown": ("unbekannt", "unknown"),
    "daily": ("täglich", "daily"), "weekly": ("wöchentlich", "weekly"),
    "occasional": ("gelegentlich", "occasionally"),
    "not_applicable": ("nicht zutreffend", "not applicable"),
    "self": ("eigene Angaben", "self report"), "relative": ("Angehörige", "relative"),
    "caregiver": ("Betreuungsperson", "caregiver"),
}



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
    choose = lambda german, english: german if de else english
    value = lambda item: VALUES.get(item, (str(item), str(item)))[idx]
    styles = getSampleStyleSheet()
    styles["BodyText"].spaceAfter = 5
    buf = BytesIO()
    title = choose("Pflegebedarfsbericht - Vorbereitung einer Pflegegeldbegutachtung",
                   "Care-needs report - preparation for a Pflegegeld assessment")
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=19 * mm, rightMargin=19 * mm,
                            topMargin=17 * mm, bottomMargin=17 * mm, title=title,
                            author="Pflegegeld Assistant")
    def paragraph(text, style="BodyText"):
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), styles[style])
    story = [paragraph(title, "Title"),
             paragraph(choose("Erstellt am (UTC): ", "Created on (UTC): ") + datetime.now(timezone.utc).strftime("%Y-%m-%d")),
             paragraph(choose(
                 "Diese Vorbereitungshilfe dokumentiert überprüfte Angaben aus sechs Beispielfragen. Sie ist kein medizinisches oder pflegerisches Gutachten und kein verbindlicher Bescheid. Die Entscheidung trifft die zuständige Stelle.",
                 "This preparation aid documents reviewed observations from six representative questions. It is not a medical or nursing expert report or a binding decision. The responsible institution makes the decision.")),
             paragraph(choose(
                 "Keine Stunden- oder Stufenberechnung: Der Fragebogen ist unvollständig und das rechtliche Regelwerk nicht verifiziert. Unbekannte Angaben bedeuten nicht, dass kein Hilfebedarf besteht. Teilhilfe, Anleitung und komplexe Fälle erfordern fachliche Prüfung.",
                 "No hours or level calculation: this questionnaire is incomplete and the legal rules are unverified. Unknown information does not mean no care need exists. Partial help, guidance and complex cases require professional review.")),
             paragraph(choose("Fragebogenversion: Technischer Prototyp 1.0", "Questionnaire version: technical prototype 1.0")),
             paragraph(_subject_line(session, choose))]
    for section in session.sections:
        story += [Spacer(1, 4 * mm), paragraph(getattr(section.title, session.lang), "Heading1")]
        for question in section.questions:
            answer = session.answers[question.id]
            facts = answer.facts
            story.append(paragraph(getattr(question.label, session.lang), "Heading2"))
            story.append(paragraph(choose("Vom Nutzer überprüft und bestätigt", "Reviewed and confirmed by the user")))
            story.append(paragraph(choose("Gesamteinschätzung: ", "Overall ability: ") + value(facts.ability)))
            if answer.status == "unknown":
                story.append(paragraph(choose("Unbekannt - Grund: ", "Unknown - reason: ") + (facts.unknown_reason or "")))
            else:
                labels = {"physical_help": choose("Körperliche Hilfe", "Physical help"),
                          "guidance": choose("Anleitung oder Erinnerungen", "Guidance or reminders"),
                          "supervision": choose("Aufsicht", "Supervision")}
                for key, label in labels.items():
                    item = getattr(facts, key)
                    # The short interview asks for the kind of help, not each kind in turn.
                    rendered = choose("ja", "yes") if item is True else choose("nein", "no") if item is False else choose("nicht besprochen", "not discussed")
                    story.append(paragraph(f"{label}: {rendered}"))
                story.append(paragraph(choose("Häufigkeit: ", "Frequency: ") + value(facts.frequency)))
                story.append(paragraph(choose("Grund: ", "Reason: ") + (facts.reason or "")))
                for key in question.subtasks:
                    if key not in (facts.tasks or {}):
                        continue  # Optional detail that was not mentioned.
                    label = TASK_LABELS[key][idx]
                    story.append(paragraph(f"{label}: {value((facts.tasks or {}).get(key, 'unknown'))}"))
            story.append(paragraph(choose("Quelle: ", "Source: ") + value(facts.source)))
            for key, label in (("source_quote", choose("Aussage", "Reported statement")),
                               ("aids", choose("Hilfsmittel", "Aids")),
                               ("notes", choose("Weitere Beobachtungen", "Additional observations"))):
                if getattr(facts, key):
                    story.append(paragraph(f"{label}: {getattr(facts, key)}"))
    story += [Spacer(1, 4 * mm), paragraph(choose("Nächste Schritte", "Next steps"), "Heading1"),
              paragraph(choose(
                  "Unbekannte Angaben mit einer geeigneten Auskunftsperson klären. Bei der Begutachtung weitere Pflegebereiche, Hilfsmittel, Einschränkungen und Schwankungen besprechen. Medikamentenliste, vorhandene Befunde und Pflegedokumentation bereithalten. Dieser Bericht wird nicht automatisch versendet.",
                  "Clarify unknown observations with someone who can answer them. Discuss other care categories, aids, limitations and variation at the assessment. Have medication lists, available medical records and care documentation ready. This report is not sent automatically."))]
    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawRightString(A4[0] - 19 * mm, 10 * mm, f"Pflegegeld Assistant | {document.page}")
        canvas.restoreState()
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
