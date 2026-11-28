import { useEffect, useRef, useState } from "react";
import type { AssessmentAnswer, AssessmentQuestion, AssessmentSession, Language } from "./assessmentTypes";
import { summarizeAnswer, voiceCopy } from "./voiceCopy";

/** One entry of the visible conversation. Cards show the live answer of a question. */
export type ChatItem =
  | { id: number; kind: "ask"; text: string }
  | { id: number; kind: "say"; text: string; pending?: boolean; failed?: boolean }
  | { id: number; kind: "card"; questionId: string };

/** A card is right by default; the person can only mark it to be talked through again. */
export type CardDecision = "redo";

export function GehoertLogo({ size = 34 }: { size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 200 200" aria-hidden="true">
    <rect width="200" height="200" rx="46" fill="#1F2A44" />
    <g stroke="#3BA99C" strokeWidth="12" strokeLinecap="round">
      <line x1="38" y1="86" x2="38" y2="114" /><line x1="58" y1="68" x2="58" y2="132" /><line x1="78" y1="52" x2="78" y2="148" />
      <line x1="98" y1="74" x2="98" y2="126" /><line x1="118" y1="88" x2="118" y2="112" />
    </g>
    <path d="M130 102 L146 118 L170 82" fill="none" stroke="#E85D4A" strokeWidth="13" strokeLinecap="round" strokeLinejoin="round" />
  </svg>;
}

export function MicGlyph({ stop = false }: { stop?: boolean }) {
  return <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
    {stop ? <rect x="7" y="7" width="10" height="10" rx="2.5" fill="currentColor" />
      : <><rect x="9" y="3" width="6" height="12" rx="3" fill="currentColor" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" /></>}
  </svg>;
}

/** Status of a card: what the person decided, or what the answer itself says. */
export function cardState(answer: AssessmentAnswer | undefined, decision: CardDecision | undefined) {
  if (decision === "redo") return "redo";
  if (answer && (answer.status === "unknown" || answer.facts.ability === "unknown" || answer.facts.frequency === "occasional" || answer.facts.frequency === "unknown")) return "flagged";
  if (answer?.status === "confirmed") return "confirmed";
  return "noted";
}

export function ActivityCard({ question, answer, lang, decision, onDecide, locked }: {
  question: AssessmentQuestion; answer: AssessmentAnswer | undefined; lang: Language;
  decision: CardDecision | undefined; onDecide: (decision: CardDecision | undefined) => void; locked: boolean;
}) {
  const t = voiceCopy[lang];
  if (!answer) return null;
  const state = cardState(answer, decision);
  const [summary] = summarizeAnswer(answer, lang);
  const quote = answer.facts.ability !== "unknown" && answer.facts.source_quote
    ? answer.facts.source_quote.split("\n").pop()!.slice(0, 140) : "";
  const chip = state === "confirmed" ? t.confirmed : state === "redo" ? t.toRedo : state === "flagged" ? t.flagged : t.noted;
  return <div className={`g-card ${state}`}>
    <div className="g-card-top"><span className="g-card-title">{question.label[lang]}</span><span className="g-chip">{chip}</span></div>
    {summary && <div className="g-card-detail">{summary}</div>}
    {quote && <div className="g-card-quote">„{quote}“</div>}
    {!locked && answer.status !== "confirmed" && <div className="g-card-actions">
      <button type="button" onClick={() => onDecide(decision === "redo" ? undefined : "redo")}>{decision === "redo" ? t.undoEdit : `✎ ${t.edit}`}</button>
    </div>}
  </div>;
}

/** The chat transcript; scrolls to the newest entry. */
export function ChatLog({ items, session, lang, decisions, onDecide, typing, speakingId, locked }: {
  items: ChatItem[]; session: AssessmentSession | null; lang: Language; decisions: Record<string, CardDecision>;
  onDecide: (questionId: string, decision: CardDecision | undefined) => void; typing: boolean; speakingId: number | null; locked: boolean;
}) {
  const end = useRef<HTMLDivElement | null>(null);
  const t = voiceCopy[lang];
  const questions = Object.fromEntries((session?.sections ?? []).flatMap((section) => section.questions).map((question) => [question.id, question]));
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [items.length, typing, session?.revision, speakingId]);
  return <div className="g-chat" aria-live="polite">
    {items.map((item) => item.kind === "card" ? (questions[item.questionId] &&
      <ActivityCard key={item.id} question={questions[item.questionId]} answer={session?.answers[item.questionId]} lang={lang}
        decision={decisions[item.questionId]} onDecide={(decision) => onDecide(item.questionId, decision)} locked={locked} />)
      : <div key={item.id} className={`g-msg ${item.kind} ${item.id === speakingId ? "speaking" : ""} ${item.kind === "say" && item.pending ? "pending" : ""} ${item.kind === "say" && item.failed ? "failed" : ""}`}
          aria-busy={item.kind === "say" && item.pending ? true : undefined}>
        {item.kind === "say" && <span className="g-who">{lang === "de" ? "Sie" : "You"}</span>}
        <span>{item.text}</span>
      </div>)}
    {typing && <div className="g-msg ask g-typing" aria-label={t.typing}><i /><i /><i /></div>}
    <div ref={end} />
  </div>;
}

/** Waveform next to the microphone: moves while recording. */
export function Wave({ active }: { active: boolean }) {
  const [heights, setHeights] = useState<number[]>(() => Array(14).fill(6));
  useEffect(() => {
    if (!active) { setHeights(Array(14).fill(6)); return; }
    const timer = window.setInterval(() => setHeights(Array.from({ length: 14 }, () => 6 + Math.random() * 22)), 140);
    return () => window.clearInterval(timer);
  }, [active]);
  return <div className={`g-wave ${active ? "on" : ""}`} aria-hidden="true">{heights.map((height, index) => <i key={index} style={{ height }} />)}</div>;
}
