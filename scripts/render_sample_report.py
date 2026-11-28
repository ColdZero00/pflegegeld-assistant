"""Render the assessment PDF from a fictional completed session, without running the interview.

Usage (repo root):  python scripts/render_sample_report.py [--lang en] [--out sample-report.pdf]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.assessment import SECTIONS  # noqa: E402
from app.assessment_models import Answer, Facts, SessionSnapshot  # noqa: E402
from app.assessment_report import build_assessment_pdf  # noqa: E402

CASE_FILE = Path(__file__).resolve().parents[1] / "demo" / "case_maria.json"


def sample_session(lang: str = "de", case_file: Path = CASE_FILE, drop: tuple[str, ...] = ()) -> SessionSnapshot:
    """Completed, confirmed session from a demo case JSON (fictional data only)."""
    case = json.loads(case_file.read_text(encoding="utf-8"))["answers"]
    answers = {}
    for section in SECTIONS:
        for q in section.questions:
            facts = case.get(q.id) if q.id not in drop else None
            if facts is None:
                facts, status = {"ability": "unknown", "source": "relative", "unknown_reason": "Nicht gefragt / not asked"}, "unknown"
            else:
                status = "unknown" if facts.get("ability") == "unknown" else "confirmed"
            answers[q.id] = Answer(question_id=q.id, facts=Facts(**facts), status=status, confirmed=True)
    return SessionSnapshot(id="sample", lang=lang, revision=1, phase="completed", section_id=None, question_id=None,
                           sections=SECTIONS, answers=answers, missing_fields=[], expires_in_seconds=0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="de", choices=["de", "en"])
    ap.add_argument("--out", default="sample-report.pdf")
    args = ap.parse_args()
    Path(args.out).write_bytes(build_assessment_pdf(sample_session(args.lang)))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
