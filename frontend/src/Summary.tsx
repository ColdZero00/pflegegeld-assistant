import { useState } from "react";
import { getAssessmentReport } from "./assessmentApi";
import type { AssessmentSession, Language, SessionAccess } from "./assessmentTypes";
import { cardState } from "./Chat";
import { EstimateCard } from "./EstimateCard";
import { summarizeAnswer, voiceCopy } from "./voiceCopy";

const FILE = "gehoert-vorbereitung-begutachtung.pdf";

/** Summary sheet at the end: hours appear only here, plus PDF download and sharing. */
export function SummarySheet({ session, access, lang, onDownload, onFinish, busy }: {
  session: AssessmentSession; access: SessionAccess | null; lang: Language;
  onDownload: () => void; onFinish: () => void; busy: boolean;
}) {
  const t = voiceCopy[lang];
  const [status, setStatus] = useState("");
  const questions = session.sections.flatMap((section) => section.questions);
  const lines = questions.map((question) => ({ question, answer: session.answers[question.id] })).filter((row) => row.answer);
  const text = [t.shareTitle, "", ...lines.map(({ question, answer }) => `• ${question.label[lang]}: ${summarizeAnswer(answer!, lang)[0] ?? ""}`)].join("\n");

  async function share() {
    if (!access) return;
    setStatus("");
    try {
      const pdf = await getAssessmentReport(access);
      const file = new File([pdf], FILE, { type: "application/pdf" });
      if (navigator.canShare?.({ files: [file] })) {
        // Phones: the share menu offers mail, messengers or saving, with the PDF attached.
        await navigator.share({ files: [file], title: t.shareTitle, text });
        return;
      }
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === "AbortError") return; // closed the share menu
    }
    // No file sharing here: open the mail app with the summary as text (download the PDF separately).
    window.location.href = `mailto:?subject=${encodeURIComponent(t.shareTitle)}&body=${encodeURIComponent(text)}`;
    setStatus(lang === "de" ? "Das PDF können Sie zusätzlich herunterladen und anhängen." : "You can also download the PDF and attach it.");
  }

  return <section className="g-summary" aria-label={t.summary}>
    <h2>{t.summary}</h2>
    <EstimateCard access={access} lang={lang} revision={session.revision} />
    <div className="g-rows">{lines.map(({ question, answer }) => {
      const flagged = cardState(answer, undefined) === "flagged";
      return <div key={question.id} className={`g-row ${flagged ? "flag" : ""}`}>
        <span className="h">{question.label[lang]}{flagged ? " ⚑" : ""}</span>
        <span>{summarizeAnswer(answer!, lang)[0]}</span>
      </div>;
    })}</div>
    <button className="g-primary" data-timing-action="download" disabled={busy} onClick={onDownload}>{t.download}</button>
    <button className="g-secondary" disabled={busy} onClick={() => void share()}>{t.share}</button>
    {status && <p className="g-small">{status}</p>}
    <button className="g-text-button" data-timing-action="finish" onClick={onFinish}>{t.finish}</button>
  </section>;
}
