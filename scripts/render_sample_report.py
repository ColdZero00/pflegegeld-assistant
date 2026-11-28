"""Render the assessment PDF from a fictional completed session, without running the interview.

Usage (repo root):  python scripts/render_sample_report.py [--lang en] [--out sample-report.pdf]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.assessment import SECTIONS  # noqa: E402
from app.assessment_models import Answer, Facts, SessionSnapshot  # noqa: E402
from app.assessment_report import build_assessment_pdf  # noqa: E402

# Fictional case "Maria K." - edit freely to test layouts.
CASE = {
    "dressing": dict(ability="partial", physical_help=True, guidance=True, supervision=False, frequency="occasional",
                     reason="Steife Finger an schlechten Tagen", source="relative",
                     source_quote="Zwei-, dreimal die Woche kann sie sich nicht allein anziehen.", aids="Anziehhilfe"),
    "body_care": dict(ability="partial", physical_help=True, guidance=False, supervision=True, frequency="daily",
                      reason="Gleichgewicht, Sturzgefahr in der Dusche", source="relative",
                      source_quote="Ich helfe ihr morgens und abends beim Waschen."),
    "medication": dict(ability="dependent", physical_help=False, guidance=True, supervision=True, frequency="daily",
                       reason="Vergisst die Einnahme", source="relative",
                       source_quote="Ich gebe ihr morgens und abends die Tabletten."),
    "meal_prep": dict(ability="dependent", physical_help=True, guidance=False, supervision=False, frequency="daily",
                      reason="Kann den Herd nicht sicher bedienen", source="relative", source_quote="Ich koche jeden Tag für sie."),
    "moving_inside": dict(ability="partial", physical_help=True, guidance=False, supervision=True, frequency="daily",
                          reason="Steht nachts auf, unsicher beim Gehen", source="relative",
                          source_quote="Sie steht nachts meistens zweimal auf und ich begleite sie zur Toilette."),
    "shopping": dict(ability="dependent", physical_help=True, guidance=False, supervision=False, frequency="weekly",
                     reason="Kann nicht allein aus dem Haus", source="relative", source_quote="Den Einkauf erledige ich."),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="de", choices=["de", "en"])
    ap.add_argument("--out", default="sample-report.pdf")
    args = ap.parse_args()
    answers = {}
    for section in SECTIONS:
        for q in section.questions:
            facts = dict(CASE.get(q.id, dict(ability="unknown", source="relative", unknown_reason="Not asked in the sample")))
            if facts.get("ability") != "unknown":
                facts.setdefault("tasks", {t: facts["ability"] for t in q.subtasks})
            status = "unknown" if facts["ability"] == "unknown" else "confirmed"
            answers[q.id] = Answer(question_id=q.id, facts=Facts(**facts), status=status, confirmed=True)
    snap = SessionSnapshot(id="sample", lang=args.lang, revision=1, phase="completed", section_id=None, question_id=None,
                           sections=SECTIONS, answers=answers, missing_fields=[], expires_in_seconds=0)
    Path(args.out).write_bytes(build_assessment_pdf(snap))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
