import { useCallback, useEffect, useRef, useState } from "react";
import { AssessmentError, NetworkFailure, confirmAssessmentSection, deleteAssessment, downloadAssessmentReport, getAssessment,
  getAssessmentConfig, repeatAssessmentSection, sendAudioTurn, sendConversationTurn, setAssessmentLanguage, skipQuestion, startAssessment } from "./assessmentApi";
import type { AssessmentSession, ConversationTurn, Language, SessionAccess } from "./assessmentTypes";
import { useAssistantSpeech, type SpeechIssue, type SpeechMode } from "./useAssistantSpeech";
import { useAudioRecorder } from "./useAudioRecorder";
import { classifyFailure, repeatsQuestion, speakingTip, type FailureKind } from "./failure";
import { currentInteraction, Interaction, logEvent } from "./debugLog";
import { ChatLog, GehoertLogo, MicGlyph, Wave, type CardDecision, type ChatItem } from "./Chat";
import { SummarySheet } from "./Summary";
import { UserProgress } from "./Progress";
import { voiceCopy } from "./voiceCopy";
import "@fontsource/dm-sans/400.css";
import "@fontsource/dm-sans/500.css";
import "@fontsource/dm-sans/600.css";
import "@fontsource/dm-sans/700.css";
import "./gehoert.css";

/**
 * The gehört interview: start screen, then a chat with activity cards and a microphone bar.
 * `developer` (the /dev page) shows technical notes; `onSession` lets the developer panel follow along.
 */
export default function AssessmentApp({ developer = false, onSession }: {
  developer?: boolean; onSession?: (session: AssessmentSession | null, access: SessionAccess | null) => void;
}) {
  const [lang, setLang] = useState<Language>(() => {
    const requested = new URLSearchParams(window.location.search).get("lang");
    return requested === "en" || (!requested && navigator.language.startsWith("en")) ? "en" : "de";
  });
  const t = voiceCopy[lang], speech = useAssistantSpeech(lang), recorder = useAudioRecorder();
  const [serverSpeech, setServerSpeech] = useState(false);
  const [session, setSession] = useState<AssessmentSession | null>(null);
  const [started, setStarted] = useState(false), [busy, setBusy] = useState(false), [reading, setReading] = useState(false);
  const [text, setText] = useState("");
  const [transcribing, setTranscribing] = useState(false);
  const [error, setError] = useState(""), [speechMode, setSpeechMode] = useState<SpeechMode | null>(null);
  const [speechIssue, setSpeechIssue] = useState<SpeechIssue | null>(null);
  const [devDetail, setDevDetail] = useState("");
  // The visible conversation and the person's decisions on cards (✓ right / ✎ talk through again).
  const [items, setItems] = useState<ChatItem[]>([]);
  const [decisions, setDecisions] = useState<Record<string, CardDecision>>({});
  const [speakingId, setSpeakingId] = useState<number | null>(null);
  const nextId = useRef(1);
  const carded = useRef(new Set<string>());
  const access = useRef<SessionAccess | null>(null), canonical = useRef<AssessmentSession | null>(null);
  const pending = useRef(false), generation = useRef(0), operation = useRef(0);
  const remoteVoice = useRef(false);
  const upload = useRef<AbortController | null>(null);
  const switchedLanguage = useRef(false);
  // Microphone first: after each assistant turn the microphone opens by itself.
  // "Type instead" or a manual recording stop keeps the keyboard until voice is chosen again.
  const [inputMode, setInputMode] = useState<"voice" | "text">(() => {
    try { return window.localStorage.getItem("pflegegeld-input") === "text" ? "text" : "voice"; } catch { return "voice"; }
  });
  const [idle, setIdle] = useState(false);
  const autoListened = useRef("");
  // A short spoken filler when an answer takes longer (the big model is thinking).
  const filler = useRef<{ timer: number; playing: Promise<void> | null } | null>(null);
  const fillerCount = useRef(0);

  const push = useCallback((item: { kind: "ask" | "say"; text: string; pending?: boolean } | { kind: "card"; questionId: string }) => {
    const id = nextId.current++;
    setItems((list) => [...list, { ...item, id } as ChatItem]);
    return id;
  }, []);
  const completeAnswer = useCallback((id: number, message: string, failed = false) => {
    setItems((list) => list.map((item) => item.id === id && item.kind === "say"
      ? { ...item, text: message, pending: false, failed } : item));
  }, []);
  const accept = useCallback((next: AssessmentSession) => {
    if (access.current?.id !== next.id || (canonical.current && canonical.current.revision > next.revision)) return;
    const previous = canonical.current;
    canonical.current = next; setSession(next);
    for (const question of next.sections.flatMap((section) => section.questions)) {
      const answer = next.answers[question.id];
      // A repeated question gets a fresh card and a fresh decision.
      if (previous?.answers[question.id] && !answer) {
        carded.current.delete(question.id);
        setDecisions((current) => { const copy = { ...current }; delete copy[question.id]; return copy; });
      }
      // A card appears in the chat as soon as an activity has an answer.
      if (answer && answer.status !== "partial" && !carded.current.has(question.id)) {
        carded.current.add(question.id);
        push({ kind: "card", questionId: question.id });
      }
    }
  }, [push]);
  useEffect(() => { onSession?.(session, access.current); }, [session, onSession]);

  const cancelNarration = useCallback(() => {
    generation.current++;
    speech.stop(); recorder.cancel(); setReading(false); setSpeakingId(null);
  }, [speech.stop, recorder.cancel]);

  const narrate = useCallback(async (message: string, purpose: "reply" | "filler" = "reply") => {
    const waiting = currentInteraction();
    cancelNarration();
    const turn = generation.current;
    const id = push({ kind: "ask", text: message });
    setSpeakingId(id); setSpeechMode(null); setSpeechIssue(null); setReading(true);
    const mode = await speech.speak(message, {
      access: access.current, revision: canonical.current?.revision ?? 0, remote: remoteVoice.current, purpose,
      onText: (next) => { if (generation.current === turn) setItems((list) => list.map((item) => item.id === id && item.kind === "ask" ? { ...item, text: next } : item)); },
      onProgress: () => {},
      onMode: (next) => {
        if (generation.current !== turn) return;
        setSpeechMode(next);
        // The moment the person hears (or sees) the reply ends the wait being measured.
        waiting?.playback(next, purpose);
      },
      onIssue: (next) => { if (generation.current === turn) setSpeechIssue(next); },
    });
    if (mode === null && purpose === "reply") waiting?.end("cancelled");
    if (generation.current === turn) { setReading(false); setSpeakingId(null); }
  }, [cancelNarration, push, speech.speak]);

  const phaseMessage = useCallback((next: AssessmentSession) => {
    if (next.phase === "section_review") return t.reviewIntro;
    if (next.phase === "completed") return t.complete;
    if (next.phase === "awaiting_ready") return next.subject?.kind === "other" ? t.askWho : t.greeting;
    if (next.active_prompt) return next.active_prompt[lang];
    return next.sections.flatMap((s) => s.questions).find((q) => q.id === next.question_id)?.prompt[lang] ?? t.greeting;
  }, [lang, t]);
  const reset = useCallback(() => {
    currentInteraction()?.end("cancelled");
    if (filler.current) { window.clearTimeout(filler.current.timer); filler.current = null; }
    operation.current++; cancelNarration(); upload.current?.abort(); upload.current = null;
    access.current = null; canonical.current = null; pending.current = false;
    carded.current = new Set(); setItems([]); setDecisions({});
    setSession(null); setStarted(false); setBusy(false); setTranscribing(false); setText(""); setError("");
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
    await stopFiller();
    if (kind === "expired") { reset(); setError(t.expired); return; }
    if (kind === "stale" && access.current) {
      try {
        const next = await getAssessment(access.current); accept(next);
        await narrate(`${t.stale} ${phaseMessage(next)}`); return;
      } catch { /* Fall back to asking for the same answer again. */ }
    }
    const current = canonical.current;
    const answering = current?.phase === "interview" || current?.phase === "awaiting_ready";
    const failures: Partial<Record<FailureKind, string>> = t.failures;
    const specific: Partial<Record<FailureKind, string>> = {
      blocked: t.blocked, filter_unavailable: t.filterUnavailable, ai_limit: t.apiLimit, ai_unavailable: t.aiUnavailable,
    };
    const message = specific[kind] ?? (kind === "connection" ? t.failures.connection
      : answering ? failures[kind] ?? t.failures.server_issue : t.actionFailed);
    const tip = speakingTip(kind);
    if (developer && cause instanceof AssessmentError) setDevDetail(`${cause.status} ${cause.reason ?? ""} ${cause.message}`);
    // The chat already shows the question above, so the apology is enough; a speaking tip helps after audio problems.
    await narrate(answering && repeatsQuestion(kind) && tip ? `${message} ${t.tips[tip]}` : message);
  }, [accept, developer, narrate, phaseMessage, reset, t]);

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
    return () => {
      window.removeEventListener("pagehide", onExit);
      if (filler.current) { window.clearTimeout(filler.current.timer); filler.current = null; }
      cancelNarration();
    };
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

  function startFiller() {
    stopFiller();
    const timer = window.setTimeout(() => {
      if (!filler.current) return;
      const text = t.fillers[fillerCount.current++ % t.fillers.length];
      filler.current.playing = narrate(text, "filler");
    }, 2500);
    filler.current = { timer, playing: null };
  }
  /** Ends the filler timer; waits for a filler that is already speaking so the reply follows it smoothly. */
  async function stopFiller() {
    const current = filler.current;
    filler.current = null;
    if (!current) return;
    window.clearTimeout(current.timer);
    if (current.playing) await current.playing;
  }
  // After an answer: speak the reply; at a section end ask the person to look over the cards.
  const afterTurn = async (next: AssessmentSession, reply: string) => {
    await stopFiller();
    if (access.current?.id !== next.id || canonical.current?.revision !== next.revision) return;
    await narrate(next.phase === "section_review" ? t.reviewIntro : reply);
  };

  async function start() {
    if (pending.current) return;
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); setDevDetail(""); setStarted(true);
    speech.unlock();
    const timing = new Interaction("start");
    try {
      const config = await getAssessmentConfig();
      if (operation.current !== work) return;
      setServerSpeech(config.speech_available);
      remoteVoice.current = config.tts_available;
      if (!config.assistant_available) {
        timing.end("unavailable");
        cancelNarration(); setStarted(false); setError(t.unavailable);
        setDevDetail(`assistant_available=false · privacy_filter_configured=${config.privacy_filter_configured} · check the chat key in .env or switch the model`);
        return;
      }
      const result = await startAssessment(lang);
      if (operation.current !== work) {
        void deleteAssessment({ id: result.session.id, token: result.access_token }, true).catch(() => {});
        return;
      }
      access.current = { id: result.session.id, token: result.access_token };
      accept(result.session); timing.mark("session_ready");
      await narrate(t.greeting);
    } catch (cause) {
      if (operation.current === work) {
        if (!access.current || canonical.current?.phase === "awaiting_ready") {
          const abandoned = access.current;
          const kind = classifyFailure(cause);
          logEvent({ type: "failure", name: kind, outcome: cause instanceof NetworkFailure ? cause.stage : "start",
            status: cause instanceof AssessmentError ? cause.status : undefined, error: cause instanceof Error ? cause.name : "unknown" });
          timing.end(kind);
          // 403 = the link has no (or an old) invite code: say so instead of "try again".
          const noInvite = cause instanceof AssessmentError && cause.status === 403;
          reset(); setError(noInvite ? t.needsInvite : kind === "connection" ? t.failures.connection : t.startFailed);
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
    push({ kind: "say", text: answer.trim() });
    setText("");
    const timing = new Interaction("text_answer");
    startFiller();
    try {
      const result = await sendConversationTurn(current, snapshot.revision, answer.trim());
      if (access.current?.id !== current.id || operation.current !== work) return;
      timing.mark("reply_received");
      accept(result.session); await afterTurn(result.session, result.reply);
    } catch (cause) { if (access.current?.id === current.id && operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  function startListening(auto: boolean) {
    const recordingSession = canonical.current;
    if (!recordingSession) return;
    speech.unlock(); setError(""); setIdle(false); speech.stop();
    // Durations start when the person begins speaking: recorded_ms is their answer.
    new Interaction("audio_answer");
    // A silent recording is answered locally, like the server's "no speech" (nothing is uploaded).
    const onSilent = () => void handleError(new AssessmentError(422, "No speech was found.", null, null, "no_speech"));
    void recorder.start((audio) => void submitAudio(audio, recordingSession),
      auto ? { idleMs: 25000, onIdle: () => setIdle(true), onSilent } : { onSilent });
  }
  function rememberInput(mode: "voice" | "text") {
    setInputMode(mode); setIdle(false);
    try { window.localStorage.setItem("pflegegeld-input", mode); } catch { /* Not stored; this page still remembers it. */ }
  }
  function chooseInput(mode: "voice" | "text") {
    currentInteraction()?.end("cancelled");
    rememberInput(mode);
    if (mode === "text") recorder.cancel();
    else autoListened.current = "";
  }
  function finishRecording() {
    // Change the next input mode without cancelling the recording being submitted.
    rememberInput("text");
    recorder.finish();
  }
  async function skip(kind: "skip" | "dont_know") {
    const current = access.current, snapshot = canonical.current;
    if (!current || !snapshot || snapshot.phase !== "interview" || pending.current) return;
    speech.unlock(); recorder.cancel();
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); speech.stop();
    push({ kind: "say", text: kind === "skip" ? t.skip : t.dontKnow });
    const timing = new Interaction(kind);
    try {
      const result = await skipQuestion(current, snapshot.revision, kind);
      if (access.current?.id !== current.id || operation.current !== work) return;
      timing.mark("reply_received");
      accept(result.session);
      await afterTurn(result.session, result.reply);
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
    // Recognition is a silent stage. Only actual, safe transcript text becomes a chat message.
    setTranscribing(true);
    let answerId: number | null = null;
    const showTranscript = (message: string) => {
      if (access.current?.id !== current.id || operation.current !== work || answerId !== null) return;
      answerId = push({ kind: "say", text: message || t.answerReceived });
      setTranscribing(false); timing.mark("transcript_received");
      startFiller();
    };
    try {
      const result: ConversationTurn = await sendAudioTurn(current, recordedAt.revision, audio, controller.signal, showTranscript);
      if (access.current?.id !== current.id || operation.current !== work) return;
      timing.mark("reply_received");
      if (answerId === null) showTranscript(result.redacted_text);
      else completeAnswer(answerId, result.redacted_text || t.answerReceived);
      accept(result.session);
      await afterTurn(result.session, result.reply);
    } catch (cause) {
      if (access.current?.id === current.id && operation.current === work && !controller.signal.aborted) {
        setTranscribing(false);
        await handleError(cause);
      }
    } finally {
      if (upload.current === controller) upload.current = null;
      if (operation.current === work) { pending.current = false; setBusy(false); setTranscribing(false); }
    }
  }
  /** Section end: confirm the section, or talk the cards marked ✎ through again. */
  async function review(automatic = false) {
    const current = access.current, snapshot = canonical.current;
    if (!current || !snapshot?.section_id || pending.current) return;
    const section = snapshot.sections.find((item) => item.id === snapshot.section_id);
    const redo = (section?.questions ?? []).map((question) => question.id).filter((id) => decisions[id] === "redo");
    speech.unlock();
    const work = ++operation.current;
    pending.current = true; setBusy(true); setError(""); cancelNarration();
    const timing = new Interaction(redo.length ? "review_repeat" : "review_confirm");
    logEvent({ type: "action", name: redo.length ? "review_repeat" : "review_confirm",
      outcome: automatic ? "auto" : "manual", interaction_id: timing.id });
    try {
      const next = redo.length ? await repeatAssessmentSection(current, snapshot.revision, snapshot.section_id, redo)
        : await confirmAssessmentSection(current, snapshot.revision, snapshot.section_id, {});
      if (access.current?.id !== current.id || operation.current !== work) return;
      timing.mark("reply_received");
      accept(next); await narrate(phaseMessage(next));
    } catch (cause) { if (operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  async function finish() {
    const current = access.current; reset();
    const timing = new Interaction("finish");
    if (current) { try { await deleteAssessment(current); timing.end("ok"); }
      catch { timing.end("failed"); /* Expiry is the fallback. */ } }
    else timing.end("ok");
  }
  async function download() {
    if (!access.current || pending.current) return;
    const work = ++operation.current;
    pending.current = true; setBusy(true);
    const timing = new Interaction("download");
    try { await downloadAssessmentReport(access.current); timing.end("ok"); } catch (cause) { if (operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }
  async function switchLanguage(nextLanguage: Language) {
    if (nextLanguage === lang || pending.current || reading || recorder.recording || recorder.starting) return;
    speech.unlock();
    const timing = new Interaction("language_switch");
    const current = access.current, snapshot = canonical.current;
    const rememberLanguage = () => {
      setLang(nextLanguage);
      const url = new URL(window.location.href);
      url.searchParams.set("lang", nextLanguage);
      window.history.replaceState(null, "", url);
    };
    if (!current || !snapshot) { cancelNarration(); rememberLanguage(); timing.end("ok"); return; }
    const work = ++operation.current;
    pending.current = true; setBusy(true); cancelNarration();
    try {
      const next = await setAssessmentLanguage(current, snapshot.revision, nextLanguage);
      if (operation.current !== work || access.current?.id !== current.id) return;
      accept(next); switchedLanguage.current = true; rememberLanguage();
      timing.mark("reply_received");
      if (next.phase === "section_review") timing.end("ok");
    } catch (cause) { if (operation.current === work) await handleError(cause); }
    finally { if (operation.current === work) { pending.current = false; setBusy(false); } }
  }

  const answeringPhase = session?.phase === "interview" || session?.phase === "awaiting_ready";
  const canAnswer = answeringPhase && !busy && !reading;
  const voiceReady = inputMode === "voice" && recorder.available && serverSpeech;
  useEffect(() => {
    // Open the microphone once per assistant turn, as soon as the assistant has finished speaking.
    const key = `${session?.id}:${session?.revision}:${items.length}`;
    if (!canAnswer || !voiceReady || idle || recorder.recording || recorder.starting || autoListened.current === key) return;
    if (recorder.error === "permission") { chooseInput("text"); return; }
    autoListened.current = key;
    startListening(true);
  });

  const reviewing = session?.phase === "section_review";
  const composing = answeringPhase || (reviewing && inputMode === "text");
  const hasDraft = Boolean(text.trim());
  const sectionIds = reviewing ? session!.sections.find((item) => item.id === session!.section_id)?.questions.map((q) => q.id) ?? [] : [];
  const anyRedo = sectionIds.some((id) => decisions[id] === "redo");
  // Cards are right by default: at a section end the interview continues by itself after a short
  // pause, unless a card was marked "Edit" (then the marked questions are talked through again).
  const [countdown, setCountdown] = useState<number | null>(null);
  useEffect(() => {
    if (!reviewing || reading || busy || anyRedo || hasDraft) { setCountdown(null); return; }
    setCountdown(8);
    const timer = window.setInterval(() => setCountdown((value) => (value === null ? null : value - 1)), 1000);
    return () => window.clearInterval(timer);
  }, [reviewing, reading, busy, anyRedo, hasDraft, session?.revision]);
  useEffect(() => {
    if (countdown === 0 && reviewing && !hasDraft && !anyRedo && !busy && !reading) { setCountdown(null); void review(true); }
  }, [countdown, reviewing, hasDraft, anyRedo, busy, reading]);
  const languageSwitch = <nav className="g-lang" aria-label={lang === "de" ? "Sprache" : "Language"}>
    {(["de", "en"] as const).map((option) => <button key={option} data-timing-action="language_switch" aria-pressed={lang === option}
      disabled={busy || reading || recorder.recording || recorder.starting} onClick={() => void switchLanguage(option)}>{option.toUpperCase()}</button>)}
  </nav>;

  if (!started) return <main className="g-app g-start">
    <div className="g-start-top">{languageSwitch}</div>
    <div className="g-start-brand"><GehoertLogo size={72} /><h1>{t.name}</h1><p>{t.tagline}</p></div>
    <button className="g-start-button" data-timing-action="start" onClick={() => void start()} disabled={busy}>
      <span className="g-start-circle"><MicGlyph /></span><span>{busy ? t.thinking : t.start}</span>
    </button>
    {error && <p className="g-error" role="alert">{error}</p>}
    {developer && error && devDetail && <p className="g-dev-detail">{devDetail}</p>}
  </main>;

  return <main className="g-app">
    <header className="g-appbar">
      <GehoertLogo />
      <div className="g-appbar-title"><b>{t.name}</b><span>{t.preparing}</span></div>
      {languageSwitch}
      <button type="button" className="g-reset" data-timing-action="finish" onClick={() => void finish()} aria-label={t.restart} title={t.restart}>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
          <path d="M3 11a9 9 0 1 1 2.6 6.4" />
          <path d="M3 4v7h7" />
        </svg>
      </button>
    </header>
    <div className="g-subbar">
      <UserProgress session={session} lang={lang} />
      {session?.phase === "interview" && session.question_id && <div className="g-skip" role="group" aria-label={t.skip}>
        <button type="button" data-timing-action="skip" disabled={busy} onClick={() => void skip("skip")}>{t.skip}</button>
        <button type="button" data-timing-action="dont_know" disabled={busy} onClick={() => void skip("dont_know")}>{t.dontKnow}</button>
      </div>}
    </div>
    <ChatLog items={items} session={session} lang={lang} decisions={decisions} typing={busy && !reading && answeringPhase && !transcribing}
      speakingId={speakingId} locked={session?.phase === "completed"}
      onDecide={(questionId, decision) => setDecisions((all) => {
        const copy = { ...all }; if (decision) copy[questionId] = decision; else delete copy[questionId]; return copy;
      })} />
    {developer && (devDetail || (speechMode && speechMode !== "elevenlabs" && !reading)) && <p className="g-dev-detail">
      {devDetail}{speechMode && speechMode !== "elevenlabs" ? ` voice: ${speechMode}${speechIssue ? ` (${speechIssue})` : ""}` : ""}
    </p>}
    {error && <p className="g-error" role="alert">{error}</p>}

    {reviewing && !reading && <div className="g-review">
      <button className="g-primary" data-timing-action={anyRedo ? "review_repeat" : "review_confirm"} disabled={busy} onClick={() => void review()}>
        {anyRedo ? t.redoMarked : countdown !== null ? `${t.continueIn} ${countdown} s – ${t.continueNow}` : t.continueNow}</button>

    </div>}

    {composing && <footer className="g-bar">
      {((session?.phase === "awaiting_ready" && !session.subject) || session?.subject_check) && !recorder.recording &&
        <div className="g-choices">
          <button type="button" disabled={!canAnswer} onClick={() => void submit(t.aboutMeText)}>{t.aboutMe}</button>
          <button type="button" disabled={!canAnswer} onClick={() => void submit(t.aboutOtherText)}>{t.aboutOther}</button>
        </div>}
      {voiceReady ? <div className="g-bar-row">
        <button className={`g-mic ${recorder.recording ? "on" : ""}`} aria-label={recorder.recording ? t.stop : t.mic} title={recorder.recording ? t.stop : t.mic}
          data-timing-action={recorder.recording ? "recording_stop" : "microphone_requested"} disabled={!(canAnswer || recorder.recording) || recorder.starting}
          onClick={() => { if (recorder.recording) finishRecording(); else startListening(false); }}><MicGlyph stop={recorder.recording} /></button>
        <Wave active={recorder.recording} />
        <span className="g-hint">{recorder.recording ? t.listeningShort : recorder.starting ? t.recordingStarting : idle ? t.idleHint : canAnswer ? t.tapToTalk : ""}</span>
        <button type="button" className="g-input-switch" onClick={() => chooseInput("text")} aria-label={t.useKeyboard} title={t.useKeyboard}>⌨</button>
      </div> : <form className="g-bar-row" onSubmit={(event) => { event.preventDefault(); void submit(text); }}>
        <input type="text" aria-label={t.placeholder} placeholder={t.placeholder} maxLength={4000} value={text} onChange={(event) => setText(event.target.value)} />
        <button type="submit" className="g-send" data-timing-action="text_answer" disabled={!canAnswer || !text.trim()} aria-label={t.send}>↑</button>
        {recorder.available && serverSpeech && <button type="button" className="g-input-switch" onClick={() => chooseInput("voice")} aria-label={t.useVoice} title={t.useVoice}><MicGlyph /></button>}
      </form>}
      {transcribing && <p className="g-small" role="status">{t.transcribingAnswer}</p>}
      {recorder.error && recorder.error !== "permission" && <p className="g-error" role="alert">{recorder.error === "too_large" ? t.recordingTooLarge : recorder.error === "empty" ? t.recordingEmpty : t.recordingFailed}</p>}
      {!recorder.available && inputMode === "voice" && <p className="g-small">{recorder.availabilityReason === "secure" ? t.recordingSecure : t.recordingUnsupported}</p>}
    </footer>}

    <div className={`g-sheet ${session?.phase === "completed" && !reading ? "show" : ""}`}>
      {session?.phase === "completed" && <SummarySheet session={session} access={access.current} lang={lang} busy={busy}
        onDownload={() => void download()} onFinish={() => void finish()} />}
    </div>
  </main>;
}
