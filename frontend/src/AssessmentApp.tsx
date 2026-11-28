import { useCallback, useEffect, useRef, useState } from "react";
import { AssessmentError, confirmAssessmentSection, deleteAssessment, downloadAssessmentReport, getAssessment,
  getAssessmentConfig, readyAssessment, repeatAssessmentSection, sendAudioTurn, sendConversationTurn, setAssessmentLanguage, startAssessment } from "./assessmentApi";
import type { AssessmentSession, ConversationTurn, Language, SessionAccess } from "./assessmentTypes";
import { useLocalSpeech } from "./useLocalSpeech";
import { useAudioRecorder } from "./useAudioRecorder";
import { summarizeAnswer, voiceCopy } from "./voiceCopy";
import { WordSubtitles } from "./WordSubtitles";
import "./voice.css";

function MicIcon({ stop = false }: { stop?: boolean }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
    {stop ? <rect x="6" y="6" width="12" height="12" rx="3" fill="currentColor" stroke="none" /> : <><rect x="9" y="2" width="6" height="13" rx="3" /><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8" /></>}
  </svg>;
}

export default function AssessmentApp() {
  const [lang, setLang] = useState<Language>(() => {
    const requested = new URLSearchParams(window.location.search).get("lang");
    return requested === "en" || (!requested && navigator.language.startsWith("en")) ? "en" : "de";
  });
  const t = voiceCopy[lang], speech = useLocalSpeech(lang), recorder = useAudioRecorder();
  const [serverSpeech, setServerSpeech] = useState(false);
  const [session, setSession] = useState<AssessmentSession | null>(null);
  const [started, setStarted] = useState(false), [busy, setBusy] = useState(false), [reading, setReading] = useState(false);
  const [line, setLine] = useState(""), [wordCount, setWordCount] = useState(0), [text, setText] = useState("");
  const [error, setError] = useState(""), [silent, setSilent] = useState(false), [selected, setSelected] = useState<string[]>([]);
  const access = useRef<SessionAccess | null>(null), canonical = useRef<AssessmentSession | null>(null);
  const pending = useRef(false), generation = useRef(0), operation = useRef(0);
  const subtitleClock = useRef<number>(), finishVisual = useRef<(() => void) | null>(null);
  const reviewRef = useRef<HTMLDialogElement | null>(null);
  const upload = useRef<AbortController | null>(null);
  const switchedLanguage = useRef(false);

  const accept = useCallback((next: AssessmentSession) => {
    if (access.current?.id !== next.id || (canonical.current && canonical.current.revision > next.revision)) return;
    canonical.current = next; setSession(next);
  }, []);
  const cancelNarration = useCallback(() => {
    generation.current++; window.clearInterval(subtitleClock.current); finishVisual.current?.(); finishVisual.current = null;
    speech.stop(); recorder.cancel(); setReading(false);
  }, [speech.stop, recorder.cancel]);

  const narrate = useCallback(async (message: string) => {
    cancelNarration();
    const turn = generation.current, count = message.trim().split(/\s+/).length;
    setLine(message); setWordCount(1); setReading(true);
    let shown = 1, hasWordBoundary = false;
    const visual = new Promise<void>((resolve) => {
      finishVisual.current = resolve;
      subtitleClock.current = window.setInterval(() => {
        if (generation.current !== turn) return;
        shown = Math.min(count, shown + 1); setWordCount(shown);
        if (shown === count) { window.clearInterval(subtitleClock.current); resolve(); }
      }, 230);
    });
    const spoken = await speech.speak(message, { onWord: (index) => {
      if (generation.current !== turn) return;
      if (index > 0) { hasWordBoundary = true; window.clearInterval(subtitleClock.current); }
      shown = Math.max(shown, Math.min(count, index + 1));
      setWordCount(shown);
    } });
    if (generation.current !== turn) return;
    setSilent(!spoken);
    if (!spoken) {
      // A failed voice can stop after emitting boundaries. Its visual clock
      // was already cancelled, so release that wait and show the remaining text.
      if (hasWordBoundary) finishVisual.current?.();
      else await visual;
    }
    if (generation.current !== turn) return;
    window.clearInterval(subtitleClock.current); finishVisual.current = null;
    setWordCount(count); setReading(false);
  }, [cancelNarration, speech.speak]);

  const phaseMessage = useCallback((next: AssessmentSession) => {
    if (next.phase === "section_review") return t.reviewIntro;
    if (next.phase === "completed") return t.complete;
    return next.sections.flatMap((s) => s.questions).find((q) => q.id === next.question_id)?.prompt[lang] ?? t.greeting;
  }, [lang, t]);
  const reset = useCallback(() => {
    operation.current++; cancelNarration(); upload.current?.abort(); upload.current = null;
    access.current = null; canonical.current = null; pending.current = false;
    setSession(null); setStarted(false); setBusy(false); setText(""); setSelected([]); setLine(""); setError("");
  }, [cancelNarration]);
  const handleError = useCallback(async (cause: unknown) => {
    let message = t.generic;
    if (cause instanceof AssessmentError) {
      if ([401, 404, 410].includes(cause.status)) { reset(); setError(t.expired); return; }
      if (cause.privacyStatus === "blocked") message = t.blocked;
      else if (cause.privacyStatus === "unavailable") message = t.filterUnavailable;
      else if (cause.status === 503 && cause.message.startsWith("The AI service")) {
        message = cause.message.includes("usage or credit limit") ? t.apiLimit : t.aiUnavailable;
      }
      else if (cause.status === 409 && access.current) {
        try { const next = await getAssessment(access.current); accept(next); message = `${t.stale} ${phaseMessage(next)}`; } catch { /* Recover with the existing question. */ }
      }
    }
    setError(message); await narrate(message);
  }, [accept, narrate, phaseMessage, reset, t]);

  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  useEffect(() => {
    if (!switchedLanguage.current) return;
    switchedLanguage.current = false;
    const current = canonical.current;
    if (current && current.phase !== "section_review") void narrate(phaseMessage(current));
  }, [lang, narrate, phaseMessage]);
  useEffect(() => {
    const onExit = () => { const current = access.current; reset(); if (current) void deleteAssessment(current, true).catch(() => {}); };
    window.addEventListener("pagehide", onExit);
    return () => { window.removeEventListener("pagehide", onExit); cancelNarration(); };
  }, [cancelNarration, reset]);
  useEffect(() => {
    if (!started) return;
    let checking = false;
    const clock = window.setInterval(async () => {
      const current = access.current;
      if (!current || checking || pending.current || document.hidden) return;
      checking = true;
      try { accept(await getAssessment(current)); }
      catch (cause) {
        if (access.current?.id === current.id && cause instanceof AssessmentError && [401, 404, 410].includes(cause.status)) { reset(); setError(t.expired); }
      } finally { checking = false; }
    }, 15000);
    return () => window.clearInterval(clock);
  }, [started, accept, reset, t]);
  const reviewOpen = session?.phase === "section_review" && !busy && !reading;
  useEffect(() => {
    const dialog = reviewRef.current;
    if (reviewOpen && dialog && !dialog.open) dialog.showModal();
    else if (!reviewOpen && dialog?.open) dialog.close();
  }, [reviewOpen]);
  useEffect(() => { setSelected([]); }, [session?.section_id, session?.phase]);

  async function start() {
    if (pending.current) return;
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); setStarted(true);
    // Start audio in the tap handler, before awaiting network work. Browsers
    // that require a user activation can then grant playback for this turn.
    const greeting = narrate(t.greeting);
    try {
      const config = await getAssessmentConfig();
      if (operation.current !== work) return;
      setServerSpeech(config.speech_available);
      if (!config.assistant_available) { cancelNarration(); setStarted(false); setError(t.unavailable); return; }
      const result = await startAssessment(lang);
      if (operation.current !== work) {
        void deleteAssessment({ id: result.session.id, token: result.access_token }, true).catch(() => {});
        return;
      }
      access.current = { id: result.session.id, token: result.access_token };
      accept(result.session);
      // Start is the explicit readiness action; the model cannot cross this gate.
      await greeting;
      const current = access.current;
      if (!current || operation.current !== work) return;
      const next = await readyAssessment(current, result.session.revision);
      if (operation.current !== work) return;
      accept(next); await narrate(phaseMessage(next));
    } catch (cause) {
      if (operation.current === work) {
        if (!access.current || canonical.current?.phase === "awaiting_ready") {
          const abandoned = access.current;
          reset(); setError(t.generic);
          if (abandoned) void deleteAssessment(abandoned, true).catch(() => {});
        } else await handleError(cause);
      }
    }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  async function submit(answer: string) {
    const current = access.current, snapshot = canonical.current;
    if (!current || !snapshot || snapshot.phase !== "interview" || pending.current || reading || !answer.trim()) return;
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); speech.stop();
    try {
      const result = await sendConversationTurn(current, snapshot.revision, answer.trim());
      if (access.current?.id !== current.id || operation.current !== work) return;
      accept(result.session); setText(""); await narrate(result.session.phase === "section_review" ? t.reviewIntro : result.reply);
    } catch (cause) { if (access.current?.id === current.id && operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  async function submitAudio(audio: Blob, recordedAt: AssessmentSession) {
    const current = access.current, snapshot = canonical.current;
    if (!current || !snapshot || snapshot.phase !== "interview" || snapshot.id !== recordedAt.id || snapshot.revision !== recordedAt.revision || pending.current || reading) return;
    const work = ++operation.current;
    const controller = new AbortController();
    upload.current = controller;
    pending.current = true; setBusy(true); setError(""); speech.stop();
    try {
      const result: ConversationTurn = await sendAudioTurn(current, recordedAt.revision, audio, controller.signal);
      if (access.current?.id !== current.id || operation.current !== work) return;
      accept(result.session); setText("");
      await narrate(result.session.phase === "section_review" ? t.reviewIntro : result.reply);
    } catch (cause) {
      if (access.current?.id === current.id && operation.current === work && !controller.signal.aborted) await handleError(cause);
    } finally {
      if (upload.current === controller) upload.current = null;
      if (operation.current === work) { pending.current = false; setBusy(false); }
    }
  }
  async function review(repeat: boolean) {
    const current = access.current, snapshot = canonical.current;
    if (!current || !snapshot?.section_id || pending.current) return;
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); cancelNarration();
    try {
      const next = repeat ? await repeatAssessmentSection(current, snapshot.revision, snapshot.section_id, selected)
        : await confirmAssessmentSection(current, snapshot.revision, snapshot.section_id, {});
      if (access.current?.id !== current.id || operation.current !== work) return;
      accept(next); setText(""); setSelected([]); await narrate(phaseMessage(next));
    } catch (cause) { if (operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  async function finish() {
    const current = access.current; reset();
    if (current) { try { await deleteAssessment(current); } catch { /* Expiry is the fallback. */ } }
  }

  async function switchLanguage(nextLanguage: Language) {
    if (nextLanguage === lang || pending.current || reading || recorder.recording || recorder.starting) return;
    const current = access.current, snapshot = canonical.current;
    const rememberLanguage = () => {
      setLang(nextLanguage);
      const url = new URL(window.location.href);
      url.searchParams.set("lang", nextLanguage);
      window.history.replaceState(null, "", url);
    };
    if (!current || !snapshot) { cancelNarration(); rememberLanguage(); return; }
    const work = ++operation.current;
    pending.current = true; setBusy(true); cancelNarration();
    try {
      const next = await setAssessmentLanguage(current, snapshot.revision, nextLanguage);
      if (operation.current !== work || access.current?.id !== current.id) return;
      accept(next); switchedLanguage.current = true; rememberLanguage();
    } catch (cause) { if (operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }

  const section = session?.sections.find((s) => s.id === session.section_id);
  const canAnswer = session?.phase === "interview" && !busy && !reading;
  return <main className="voice-app">
    {!reviewOpen && <nav className="voice-language" aria-label={lang === "de" ? "Sprache" : "Language"}>
      {(["de", "en"] as const).map((option) => <button key={option} aria-pressed={lang === option}
        disabled={busy || reading || recorder.recording || recorder.starting} onClick={() => void switchLanguage(option)}>{option.toUpperCase()}</button>)}
    </nav>}
    {!started ? <section className="voice-welcome">
      <p className="voice-brand">{t.name}</p>
      <button className="voice-start" onClick={() => void start()} disabled={busy}><MicIcon /><span>{busy ? t.thinking : t.start}</span></button>
      <p className="voice-welcome-hint">{t.hint}</p><p className="voice-privacy">{t.privacy}</p>
      {error && <p className="voice-error" role="alert">{error} <a href={`?demo=forms&lang=${lang}${window.location.hash}`}>{t.form}</a></p>}
    </section> : <>
      {!reviewOpen && <button className="voice-close" onClick={() => void finish()} aria-label={t.close} title={t.close}>×</button>}
      <section className="voice-stage" aria-label={reading ? t.speaking : t.name}>
        <div className={`voice-pulse ${reading ? "talking" : ""} ${recorder.recording ? "listening" : ""}`} aria-hidden="true"><i /><i /><i /><i /><i /></div>
        <WordSubtitles text={line} visibleWords={wordCount} />
        <p className="voice-sr-only" role="status">{line}</p>
        {busy && !reading && <span className="voice-thinking" role="status">{t.thinking}</span>}
        {silent && !reading && <p className="voice-mode-note">{t.voiceUnavailable}</p>}
      </section>
      {session?.phase === "interview" && (canAnswer || recorder.recording) && <section className="voice-composer" aria-label={t.placeholder}>
        <button className={`voice-mic ${recorder.recording ? "recording" : ""}`} aria-label={recorder.recording ? t.stop : t.mic} title={recorder.recording ? t.stop : t.mic}
          disabled={!canAnswer || !recorder.available || !serverSpeech || recorder.starting} onClick={() => {
            if (recorder.recording) recorder.finish();
            else {
              const recordingSession = canonical.current;
              setError(""); speech.stop();
              if (recordingSession) void recorder.start((audio) => void submitAudio(audio, recordingSession));
            }
          }}><MicIcon stop={recorder.recording} /></button>
        <p className="voice-input-hint">{recorder.recording ? t.listening : recorder.starting ? t.recordingStarting : !serverSpeech ? t.serverSpeechUnavailable : recorder.availabilityReason === "secure" ? t.recordingSecure : !recorder.available ? t.recordingUnsupported : t.recordingHint}</p>
        <form className="voice-text-form" onSubmit={(event) => { event.preventDefault(); void submit(text); }}>
          <input type="text" aria-label={t.placeholder} placeholder={t.placeholder} maxLength={4000} value={text} disabled={!canAnswer || recorder.recording || recorder.starting} onChange={(event) => setText(event.target.value)} />
          <button type="submit" disabled={!canAnswer || recorder.recording || recorder.starting || !text.trim()} aria-label={t.send}>↑</button>
        </form>
        {recorder.error && <p className="voice-error" role="alert">{recorder.error === "permission" ? t.recordingPermission : recorder.error === "too_large" ? t.recordingTooLarge : recorder.error === "empty" ? t.recordingEmpty : t.recordingFailed}</p>}
      </section>}
      {session?.phase === "completed" && !reading && !busy && <section className="voice-finished">
        <h1>{t.done}</h1><button className="voice-primary" onClick={async () => {
          if (!access.current || pending.current) return;
          const work = ++operation.current;
          pending.current = true; setBusy(true);
          try { await downloadAssessmentReport(access.current); } catch (cause) { if (operation.current === work) await handleError(cause); }
          finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
        }}>{t.download}</button><button className="voice-text-button" onClick={() => void finish()}>{t.finish}</button>
      </section>}
      <dialog ref={reviewRef} className="voice-review" aria-labelledby="review-title" onCancel={(event) => event.preventDefault()}>
        <nav className="voice-language voice-language-review" aria-label={lang === "de" ? "Sprache" : "Language"}>
          {(["de", "en"] as const).map((option) => <button key={option} aria-pressed={lang === option} disabled={busy} onClick={() => void switchLanguage(option)}>{option.toUpperCase()}</button>)}
        </nav>
        <button className="voice-review-close" onClick={() => void finish()} aria-label={t.close} title={t.close}>×</button>
        <h1 id="review-title">{t.review}</h1><p className="voice-review-hint">{t.reviewHint}</p>
        <div className="voice-review-answers">{section?.questions.map((question) => {
          const answer = session?.answers[question.id]; if (!answer) return null;
          return <label className={`voice-review-row ${selected.includes(question.id) ? "selected" : ""}`} key={question.id}>
            <input type="checkbox" aria-label={`${t.repeat}: ${question.label[lang]}`} checked={selected.includes(question.id)} onChange={(event) => setSelected((items) => event.target.checked ? [...items, question.id] : items.filter((id) => id !== question.id))} />
            <div><h2>{question.prompt[lang]}</h2>{summarizeAnswer(answer, lang).map((summary, index) => <p className={index ? "review-detail" : ""} key={index}>{summary}</p>)}
              {answer.facts.ability !== "unknown" && answer.facts.source_quote && <blockquote>{answer.facts.source_quote}</blockquote>}
            </div>
          </label>;
        })}</div>
        <button className="voice-primary" disabled={busy} onClick={() => void review(selected.length > 0)}>{selected.length ? t.repeat : t.continue}</button>
      </dialog>
    </>}
  </main>;
}
