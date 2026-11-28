import { useState } from "react";
import type { AssessmentSession, Language } from "./assessmentTypes";

/** Position in the interview: answered questions, the current one, and the total. */
export function interviewProgress(session: AssessmentSession | null) {
  const questions = session?.sections.flatMap((section) => section.questions) ?? [];
  const total = questions.length;
  const done = questions.filter((question) => session?.answers[question.id] && session.answers[question.id].status !== "partial").length;
  const index = questions.findIndex((question) => question.id === session?.question_id);
  const current = session?.phase === "interview" && index >= 0 ? index + 1 : Math.min(done + 1, total);
  return { total, done, current, questions };
}

/** Calm progress for users: a thin bar and "Question 3 of 8". */
export function UserProgress({ session, lang }: { session: AssessmentSession | null; lang: Language }) {
  if (!session || session.phase === "awaiting_ready" || session.phase === "completed") return null;
  const { total, done, current } = interviewProgress(session);
  if (!total) return null;
  const label = session.phase === "section_review"
    ? (lang === "de" ? `${done} von ${total} Fragen beantwortet` : `${done} of ${total} questions answered`)
    : (lang === "de" ? `Frage ${current} von ${total}` : `Question ${current} of ${total}`);
  return <div className="voice-progress" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} aria-label={label}>
    <div className="voice-progress-track"><div className="voice-progress-fill" style={{ width: `${(done / total) * 100}%` }} /></div>
    <span>{label}</span>
  </div>;
}

const STATUS_MARK: Record<string, string> = { pending_review: "✓", confirmed: "✓✓", unknown: "?", partial: "…" };

/** Developer view (/dev): where the interview stands, per question. Foldable. */
export function DevProgress({ session }: { session: AssessmentSession | null }) {
  const [open, setOpen] = useState(true);
  const { total, done, questions } = interviewProgress(session);
  return <div className="dev-box">
    <button type="button" onClick={() => setOpen(!open)}>{open ? "▾" : "▸"} Progress {session ? `${done}/${total}` : ""}</button>
    {open && <div className="dev-body">
      {!session ? <small>No session yet.</small> : <>
        <div><b>phase</b> {session.phase} · <b>state</b> {session.interview_state} · <b>rev</b> {session.revision}</div>
        <div><b>about</b> {session.subject ? (session.subject.kind === "self" ? "self" : session.subject.relation ?? "other") : "–"}
          {" · "}<b>clarification used</b> {session.clarification_used ? "yes" : "no"}</div>
        <div><b>missing</b> {session.missing_fields.length ? session.missing_fields.join(", ") : "–"}</div>
        <ol className="dev-questions">{questions.map((question) => {
          const answer = session.answers[question.id];
          const active = question.id === session.question_id && session.phase === "interview";
          return <li key={question.id} className={active ? "active" : ""}>
            <span>{answer ? STATUS_MARK[answer.status] ?? answer.status : active ? "▶" : "·"}</span> {question.id}
            {answer && <small> {answer.status}{answer.facts.ability ? ` · ${answer.facts.ability}` : ""}{answer.facts.frequency ? ` · ${answer.facts.frequency}` : ""}</small>}
          </li>;
        })}</ol>
      </>}
    </div>}
  </div>;
}
