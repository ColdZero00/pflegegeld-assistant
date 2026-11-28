import { useCallback, useEffect, useRef, useState } from "react";
import { AssessmentError, NetworkFailure, confirmAssessmentSection, deleteAssessment, downloadAssessmentReport, getAssessment,
  getAssessmentConfig, repeatAssessmentSection, sendAudioTurn, sendConversationTurn, setAssessmentLanguage, skipQuestion, startAssessment } from "./assessmentApi";
import type { AssessmentSession, ConversationTurn, Language, SessionAccess } from "./assessmentTypes";
import { useAssistantSpeech, type CaptionProgress, type SpeechIssue, type SpeechMode } from "./useAssistantSpeech";
import { useAudioRecorder } from "./useAudioRecorder";
import { classifyFailure, repeatsQuestion, speakingTip, type FailureKind } from "./failure";
import { currentInteraction, debugPanelEnabled, Interaction, logEvent } from "./debugLog";
import { DebugPanel } from "./DebugPanel";
import { GlassOrb } from "./GlassOrb";
import { summarizeAnswer, voiceCopy } from "./voiceCopy";
import { WordSubtitles } from "./WordSubtitles";
import { EstimateCard } from "./EstimateCard";
import { UserProgress } from "./Progress";
import "./voice.css";

function MicIcon({ stop = false }: { stop?: boolean }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
    {stop ? <rect x="6" y="6" width="12" height="12" rx="3" fill="currentColor" stroke="none" /> : <><rect x="9" y="2" width="6" height="13" rx="3" /><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8" /></>}
  </svg>;
}

/** The interview. `developer` (the /dev page) adds the model switch, progress details and timings. */
export default function AssessmentApp({ developer = false }: { developer?: boolean }) {
  const [lang, setLang] = useState<Language>(() => {
    const requested = new URLSearchParams(window.location.search).get("lang");
    return requested === "en" || (!requested && navigator.language.startsWith("en")) ? "en" : "de";
  });
  const t = voiceCopy[lang], speech = useAssistantSpeech(lang), recorder = useAudioRecorder();
  const [serverSpeech, setServerSpeech] = useState(false);
  const [session, setSession] = useState<AssessmentSession | null>(null);
  const [started, setStarted] = useState(false), [busy, setBusy] = useState(false), [reading, setReading] = useState(false);
  const [line, setLine] = useState(""), [text, setText] = useState("");
  const [caption, setCaption] = useState<CaptionProgress>({ time: -1, starts: [], ends: [] });
  const [error, setError] = useState(""), [speechMode, setSpeechMode] = useState<SpeechMode | null>(null), [selected, setSelected] = useState<string[]>([]);
  const [speechIssue, setSpeechIssue] = useState<SpeechIssue | null>(null);
  // Developer page only: why the assistant could not start.
  const [devDetail, setDevDetail] = useState("");
  // After a failure, the question stays visible in small text but is not spoken again.
  const [retry, setRetry] = useState<{ question: string; tip?: string } | null>(null);
  const lastPrompt = useRef("");
  const access = useRef<SessionAccess | null>(null), canonical = useRef<AssessmentSession | null>(null);
  const pending = useRef(false), generation = useRef(0), operation = useRef(0);
  const remoteVoice = useRef(false);
  const reviewRef = useRef<HTMLDialogElement | null>(null);
  const upload = useRef<AbortController | null>(null);
  const switchedLanguage = useRef(false);
  // Microphone first: after each assistant turn the microphone opens by itself.
  // "Type instead" switches to the keyboard for the rest of the conversation (remembered).
  const [inputMode, setInputMode] = useState<"voice" | "text">(() => {
    try { return window.localStorage.getItem("pflegegeld-input") === "text" ? "text" : "voice"; } catch { return "voice"; }
  });
  const [idle, setIdle] = useState(false);
  const autoListened = useRef("");

  const accept = useCallback((next: AssessmentSession) => {
    if (access.current?.id !== next.id || (canonical.current && canonical.current.revision > next.revision)) return;
    canonical.current = next; setSession(next);
  }, []);
  const cancelNarration = useCallback(() => {
    generation.current++;
    speech.stop(); recorder.cancel(); setReading(false);
  }, [speech.stop, recorder.cancel]);

  const narrate = useCallback(async (message: string) => {
    cancelNarration();
    const turn = generation.current;
    setLine(message); setCaption({ time: -1, starts: [], ends: [] }); setSpeechMode(null); setSpeechIssue(null); setReading(true);
    await speech.speak(message, {
      access: access.current, revision: canonical.current?.revision ?? 0, remote: remoteVoice.current,
      onText: (next) => { if (generation.current === turn) setLine(next); },
      onProgress: (next) => { if (generation.current === turn) setCaption(next); },
      onMode: (next) => {
        if (generation.current !== turn) return;
        setSpeechMode(next);
        // The moment the person hears (or sees) the reply ends the wait being measured.
        const waiting = currentInteraction();
        if (waiting) { waiting.mark("voice_start"); waiting.end(`ok_${next}`); }
      },
      onIssue: (next) => { if (generation.current === turn) setSpeechIssue(next); },
    });
    if (generation.current === turn) setReading(false);
  }, [cancelNarration, speech.speak]);
  // Speak a new assistant prompt; it becomes the question repeated on screen after a failure.
  const say = useCallback((message: string) => {
    lastPrompt.current = message; setRetry(null);
    return narrate(message);
  }, [narrate]);

  const phaseMessage = useCallback((next: AssessmentSession) => {
    if (next.phase === "section_review") return t.reviewIntro;
    if (next.phase === "completed") return t.complete;
    if (next.phase === "awaiting_ready") return next.subject?.kind === "other" ? t.askWho : t.greeting;
    if (next.active_prompt) return next.active_prompt[lang];
    return next.sections.flatMap((s) => s.questions).find((q) => q.id === next.question_id)?.prompt[lang] ?? t.greeting;
  }, [lang, t]);
  const reset = useCallback(() => {
    operation.current++; cancelNarration(); upload.current?.abort(); upload.current = null;
    access.current = null; canonical.current = null; pending.current = false; lastPrompt.current = "";
    setSession(null); setStarted(false); setBusy(false); setText(""); setSelected([]); setLine(""); setError(""); setRetry(null);
  }, [cancelNarration]);
  const handleError = useCallback(async (cause: unknown) => {
    const kind = classifyFailure(cause);
    const request = cause instanceof AssessmentError || cause instanceof NetworkFailure ? cause.clientRequestId ?? undefined : undefined;
    logEvent({ type: "failure", name: kind, client_request_id: request,
      status: cause instanceof AssessmentError ? cause.status : undefined,
      reason: cause instanceof AssessmentError ? cause.reason ?? undefined : undefined,
      outcome: cause instanceof NetworkFailure ? cause.stage : undefined,
      error: cause instanceof Error ? cause.name : "unknown" });
    currentInteraction()?.end(kind);
    if (kind === "expired") { reset(); setError(t.expired); return; }
    if (kind === "stale" && access.current) {
      try {
        const next = await getAssessment(access.current); accept(next);
        // The current question may differ, so it is spoken rather than only shown.
        const prompt = phaseMessage(next);
        setError(t.stale); lastPrompt.current = prompt; setRetry(null);
        await narrate(`${t.stale} ${prompt}`); return;
      } catch { /* Fall back to asking for the same answer again. */ }
    }
    const current = canonical.current;
    const answering = current?.phase === "interview" || current?.phase === "awaiting_ready";
    const failures: Partial<Record<FailureKind, string>> = t.failures;
    const specific: Partial<Record<FailureKind, string>> = {
      blocked: t.blocked, filter_unavailable: t.filterUnavailable, ai_limit: t.apiLimit, ai_unavailable: t.aiUnavailable,
    };
    // Outside an answer (download, review, language switch), "answer again" would not fit.
    const message = specific[kind] ?? (kind === "connection" ? t.failures.connection
      : answering ? failures[kind] ?? t.failures.server_issue : t.actionFailed);
    const question = answering && repeatsQuestion(kind) ? lastPrompt.current || (current ? phaseMessage(current) : "") : "";
    const tip = speakingTip(kind);
    setError(message);
    setRetry(question ? { question, tip: tip ? t.tips[tip] : undefined } : null);
    await narrate(message);
  }, [accept, narrate, phaseMessage, reset, t]);

  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  useEffect(() => {
    if (!switchedLanguage.current) return;
    switchedLanguage.current = false;
    const current = canonical.current;
    if (current && current.phase !== "section_review") void say(phaseMessage(current));
    else setRetry(null);
  }, [lang, say, phaseMessage]);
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
    speech.unlock();
    const timing = new Interaction("start");
    try {
      const config = await getAssessmentConfig();
      if (operation.current !== work) return;
      setServerSpeech(config.speech_available);
      remoteVoice.current = config.tts_available;
      if (!config.assistant_available) {
        cancelNarration(); setStarted(false); setError(t.unavailable);
        setDevDetail(`assistant_available=false · privacy_filter_configured=${config.privacy_filter_configured} · check the chat key in .env or switch the model below`);
        return;
      }
      const result = await startAssessment(lang);
      if (operation.current !== work) {
        void deleteAssessment({ id: result.session.id, token: result.access_token }, true).catch(() => {});
        return;
      }
      access.current = { id: result.session.id, token: result.access_token };
      accept(result.session); timing.mark("session_ready");
      // The spoken invitation gets its own reply before the first care question.
      await say(t.greeting);
    } catch (cause) {
      if (operation.current === work) {
        if (!access.current || canonical.current?.phase === "awaiting_ready") {
          const abandoned = access.current;
          const kind = classifyFailure(cause);
          logEvent({ type: "failure", name: kind, outcome: cause instanceof NetworkFailure ? cause.stage : "start",
            status: cause instanceof AssessmentError ? cause.status : undefined, error: cause instanceof Error ? cause.name : "unknown" });
          timing.end(kind);
          reset(); setError(kind === "connection" ? t.failures.connection : t.startFailed);
          if (abandoned) void deleteAssessment(abandoned, true).catch(() => {});
        } else await handleError(cause);
      }
    }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  async function submit(answer: string) {
    const current = access.current, snapshot = canonical.current;
    if (!current || !snapshot || !["interview", "awaiting_ready"].includes(snapshot.phase) || pending.current || reading || !answer.trim()) return;
    speech.unlock();
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); speech.stop();
    const timing = new Interaction("text_answer");
    try {
      const result = await sendConversationTurn(current, snapshot.revision, answer.trim());
      if (access.current?.id !== current.id || operation.current !== work) return;
      timing.mark("reply_received");
      accept(result.session); setText(""); await say(result.session.phase === "section_review" ? t.reviewIntro : result.reply);
    } catch (cause) { if (access.current?.id === current.id && operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  function startListening(auto: boolean) {
    const recordingSession = canonical.current;
    if (!recordingSession) return;
    speech.unlock(); setError(""); setIdle(false); speech.stop();
    // Durations start when the person begins speaking: recorded_ms is their answer.
    new Interaction("audio_answer");
    void recorder.start((audio) => void submitAudio(audio, recordingSession),
      auto ? { idleMs: 25000, onIdle: () => setIdle(true) } : {});
  }
  function chooseInput(mode: "voice" | "text") {
    setInputMode(mode); setIdle(false);
    try { window.localStorage.setItem("pflegegeld-input", mode); } catch { /* Not stored; this page still remembers it. */ }
    if (mode === "text") recorder.cancel();
    else autoListened.current = "";
  }
  async function skip(kind: "skip" | "dont_know") {
    const current = access.current, snapshot = canonical.current;
    if (!current || !snapshot || snapshot.phase !== "interview" || pending.current) return;
    speech.unlock(); recorder.cancel();
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); speech.stop();
    const timing = new Interaction(kind);
    try {
      const result = await skipQuestion(current, snapshot.revision, kind);
      if (access.current?.id !== current.id || operation.current !== work) return;
      timing.mark("reply_received");
      accept(result.session); setText("");
      await say(result.session.phase === "section_review" ? t.reviewIntro : result.reply);
    } catch (cause) { if (access.current?.id === current.id && operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  async function submitAudio(audio: Blob, recordedAt: AssessmentSession) {
    const current = access.current, snapshot = canonical.current;
    if (!current || !snapshot || !["interview", "awaiting_ready"].includes(snapshot.phase) || snapshot.id !== recordedAt.id || snapshot.revision !== recordedAt.revision || pending.current || reading) return;
    const work = ++operation.current;
    const controller = new AbortController();
    upload.current = controller;
    pending.current = true; setBusy(true); setError(""); speech.stop();
    const timing = currentInteraction() ?? new Interaction("audio_answer");
    timing.mark("recorded");
    logEvent({ type: "speech", name: "recording", interaction_id: timing.id, counts: { audio_bytes: audio.size } });
    try {
      const result: ConversationTurn = await sendAudioTurn(current, recordedAt.revision, audio, controller.signal);
      if (access.current?.id !== current.id || operation.current !== work) return;
      timing.mark("reply_received");
      accept(result.session); setText("");
      await say(result.session.phase === "section_review" ? t.reviewIntro : result.reply);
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
    speech.unlock();
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); cancelNarration();
    const timing = new Interaction(repeat ? "review_repeat" : "review_confirm");
    try {
      const next = repeat ? await repeatAssessmentSection(current, snapshot.revision, snapshot.section_id, selected)
        : await confirmAssessmentSection(current, snapshot.revision, snapshot.section_id, {});
      if (access.current?.id !== current.id || operation.current !== work) return;
      timing.mark("reply_received");
      accept(next); setText(""); setSelected([]); await say(phaseMessage(next));
    } catch (cause) { if (operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  async function finish() {
    const current = access.current; reset();
    if (current) { try { await deleteAssessment(current); } catch { /* Expiry is the fallback. */ } }
  }

  async function switchLanguage(nextLanguage: Language) {
    if (nextLanguage === lang || pending.current || reading || recorder.recording || recorder.starting) return;
    speech.unlock();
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
  const answeringPhase = session?.phase === "interview" || session?.phase === "awaiting_ready";
  const canAnswer = answeringPhase && !busy && !reading;
  const voiceReady = inputMode === "voice" && recorder.available && serverSpeech;
  useEffect(() => {
    // Open the microphone once per assistant turn, as soon as the assistant has finished speaking.
    const key = `${session?.id}:${session?.revision}:${line}`;
    if (!canAnswer || !voiceReady || idle || recorder.recording || recorder.starting || autoListened.current === key) return;
    if (recorder.error === "permission") { chooseInput("text"); return; }
    autoListened.current = key;
    startListening(true);
  });
  return <main className="voice-app">
    {!reviewOpen && <nav className="voice-language" aria-label={lang === "de" ? "Sprache" : "Language"}>
      {(["de", "en"] as const).map((option) => <button key={option} aria-pressed={lang === option}
        disabled={busy || reading || recorder.recording || recorder.starting} onClick={() => void switchLanguage(option)}>{option.toUpperCase()}</button>)}
    </nav>}
    {!started ? <section className="voice-welcome">
      <p className="voice-brand"><img className="voice-logo" src="/logo.png" alt="" width={56} height={56} /><span>{t.name}</span></p>
      <button className="voice-start" onClick={() => void start()} disabled={busy}><MicIcon /><span>{busy ? t.thinking : t.start}</span></button>
      {error && <p className="voice-error" role="alert">{error}</p>}
      {developer && error && devDetail && <p className="voice-dev-detail">{devDetail}</p>}
    </section> : <>
      {!reviewOpen && <button className="voice-close" onClick={() => void finish()} aria-label={t.close} title={t.close}>×</button>}
      {!reviewOpen && <UserProgress session={session} lang={lang} />}
      {session?.phase === "interview" && session.question_id && !reviewOpen && <div className="voice-skip" role="group" aria-label={t.skip}>
        <button type="button" disabled={busy} onClick={() => void skip("skip")}>{t.skip}</button>
        <button type="button" disabled={busy} onClick={() => void skip("dont_know")}>{t.dontKnow}</button>
      </div>}
      <section className="voice-stage" aria-label={reading ? t.speaking : t.name}>
        <WordSubtitles text={line} progress={caption} />
        {retry && answeringPhase && <div className="voice-retry">
          <p className="voice-retry-question">{retry.question}</p>
          {retry.tip && <p className="voice-retry-tip">{retry.tip}</p>}
        </div>}
        <p className="voice-sr-only" role="status">{line}</p>
        {/* Visible only while the person waits: the answer is processed, then the spoken reply is prepared. */}
        {started && (busy && !reading ? <GlassOrb stage="processing" labels={t.wait} />
          : reading && speechMode === null ? <GlassOrb stage="preparing" labels={t.wait} /> : null)}
        {developer && speechMode && speechMode !== "elevenlabs" && !reading && <p className="voice-mode-note" role={speechIssue ? "status" : undefined}>
          {speechIssue && <>{speechIssue === "voice_plan" ? t.voicePlanRequired : speechIssue === "billing" ? t.voiceBillingRequired : speechIssue === "access" ? t.voiceAccessDenied : t.remoteVoiceUnavailable} </>}
          {speechMode === "local" ? t.localVoiceFallback : t.voiceUnavailable}
        </p>}
      </section>
      {answeringPhase && (canAnswer || recorder.recording) && <section className="voice-composer" aria-label={t.placeholder}>
        {inputMode === "voice" && <button className={`voice-mic ${recorder.recording ? "recording" : ""}`} aria-label={recorder.recording ? t.stop : t.mic} title={recorder.recording ? t.stop : t.mic}
          disabled={!canAnswer || !recorder.available || !serverSpeech || recorder.starting} onClick={() => {
            if (recorder.recording) recorder.finish();
            else startListening(false);
          }}><MicIcon stop={recorder.recording} /></button>}
        {/* Who the interview is about: tap instead of speaking, at the start and when the assistant asks again. */}
        {((session?.phase === "awaiting_ready" && !session.subject) || session?.subject_check) && !recorder.recording &&
          <div className="voice-choices">
            <button type="button" disabled={!canAnswer} onClick={() => void submit(t.aboutMeText)}>{t.aboutMe}</button>
            <button type="button" disabled={!canAnswer} onClick={() => void submit(t.aboutOtherText)}>{t.aboutOther}</button>
          </div>}
        {inputMode === "voice" && <p className="voice-input-hint">{recorder.recording ? t.listeningAuto : recorder.starting ? t.recordingStarting : !serverSpeech ? t.serverSpeechUnavailable : recorder.availabilityReason === "secure" ? t.recordingSecure : !recorder.available ? t.recordingUnsupported : idle ? t.idleHint : t.recordingHint}</p>}
        {(inputMode === "text" || !recorder.available || !serverSpeech) && <form className="voice-text-form" onSubmit={(event) => { event.preventDefault(); void submit(text); }}>
          <input type="text" aria-label={t.placeholder} placeholder={t.placeholder} maxLength={4000} value={text} disabled={!canAnswer || recorder.recording || recorder.starting} onChange={(event) => setText(event.target.value)} />
          <button type="submit" disabled={!canAnswer || recorder.recording || recorder.starting || !text.trim()} aria-label={t.send}>↑</button>
        </form>}
        {recorder.available && serverSpeech && <button type="button" className="voice-input-switch"
          onClick={() => chooseInput(inputMode === "voice" ? "text" : "voice")}>
          {inputMode === "voice" ? <>⌨ {t.useKeyboard}</> : <>🎤 {t.useVoice}</>}
        </button>}
        {recorder.error && <p className="voice-error" role="alert">{recorder.error === "permission" ? t.recordingPermission : recorder.error === "too_large" ? t.recordingTooLarge : recorder.error === "empty" ? t.recordingEmpty : t.recordingFailed}</p>}
      </section>}
      {session?.phase === "completed" && !reading && !busy && <section className="voice-finished">
        <h1>{t.done}</h1><EstimateCard access={access.current} lang={session.lang} revision={session.revision} /><button className="voice-primary" onClick={async () => {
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
    {(developer || debugPanelEnabled) && <DebugPanel session={session} />}
  </main>;
}
