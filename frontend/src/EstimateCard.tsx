import { useEffect, useState } from "react";
import { getAssessmentEstimate } from "./assessmentApi";
import type { CareEstimate, Language, SessionAccess } from "./assessmentTypes";
import "./estimate.css";

const copy = {
  de: { title: "Geschätzter Pflegebedarf", perMonth: "Stunden pro Monat", level: "Rechnerisch Stufe", perMonthShort: "pro Monat",
        none: "Pflegegeld ist erst ab mehr als 65 Stunden pro Monat möglich.", mention: "Beim Termin erwähnen", loading: "Schätzung wird berechnet …",
        failed: "Die Schätzung ist gerade nicht verfügbar. Der PDF-Bericht enthält sie ebenfalls.", draft: "Regelwerk: Prototyp, fachlich noch nicht geprüft.",
        bands: { A: "kein Pflegegeld", B: "Stufe 1-2", C: "Stufe 3-4", D: "Stufe 4+" } },
  en: { title: "Estimated care need", perMonth: "hours per month", level: "By the hours: level", perMonthShort: "per month",
        none: "Pflegegeld starts above 65 hours per month.", mention: "Tell the assessor", loading: "Calculating the estimate …",
        failed: "The estimate is unavailable right now. The PDF report also contains it.", draft: "Rule table: prototype, not yet professionally verified.",
        bands: { A: "no Pflegegeld", B: "levels 1-2", C: "levels 3-4", D: "level 4+" } },
} as const;
const SEGMENTS: [number, number, "A" | "B" | "C" | "D"][] = [[0, 65, "A"], [65, 120, "B"], [120, 180, "C"], [180, 220, "D"]];

function euro(value: number, lang: Language) {
  return new Intl.NumberFormat(lang === "de" ? "de-AT" : "en-GB", { style: "currency", currency: "EUR" }).format(value);
}

/** Shows the deterministic estimate after all sections are confirmed. */
export function EstimateCard({ access, lang, revision }: { access: SessionAccess | null; lang: Language; revision: number }) {
  const [estimate, setEstimate] = useState<CareEstimate | null>(null);
  const [failed, setFailed] = useState(false);
  const t = copy[lang];
  useEffect(() => {
    if (!access) return;
    let active = true;
    setFailed(false);
    getAssessmentEstimate(access).then((value) => { if (active) setEstimate(value); }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [access, lang, revision]);
  if (failed) return <p className="estimate-message">{t.failed}</p>;
  if (!estimate) return <p className="estimate-message">{t.loading}</p>;
  const marker = Math.min(estimate.total_hours, 219) / 220 * 100;
  return <section className="estimate-card" aria-label={t.title}>
    <p className="estimate-kicker">{t.title}</p>
    <p className="estimate-hours"><strong>{estimate.total_hours}</strong> {t.perMonth}</p>
    <p className="estimate-band">{estimate.band.label}</p>
    <p className="estimate-small">{estimate.official_level && estimate.amount_eur != null
      ? `${t.level} ${estimate.official_level} (${euro(estimate.amount_eur, lang)} ${t.perMonthShort})` : t.none}</p>
    <div className="estimate-bar" role="img" aria-label={`${estimate.total_hours} h, ${estimate.band.label}`}>
      {SEGMENTS.map(([start, end, id]) => <span key={id} className={`segment band-${id} ${estimate.band.id === id ? "active" : ""}`}
        style={{ left: `${start / 220 * 100}%`, width: `${(end - start) / 220 * 100}%` }}>{t.bands[id]}</span>)}
      <span className="marker" style={{ left: `${marker}%` }}><b>{estimate.total_hours} h</b></span>
    </div>
    <div className="estimate-ticks">{estimate.thresholds.map((tick) => <span key={tick} style={{ left: `${tick / 220 * 100}%` }}>&gt;{tick}</span>)}</div>
    {estimate.beyond_note && <p className="estimate-small">{estimate.beyond_note}</p>}
    {estimate.subsidy_text && <p className="estimate-subsidy">{estimate.subsidy_text}</p>}
    {estimate.notes.length > 0 && <div className="estimate-notes"><strong>{t.mention}</strong>
      <ul>{estimate.notes.map((note) => <li key={note.question_id + note.kind}><b>{note.label}:</b> {note.text}</li>)}</ul></div>}
    <p className="estimate-small">{estimate.disclaimer}{estimate.rules_verified ? "" : ` ${t.draft}`}</p>
  </section>;
}
