import { useCallback, useEffect, useRef, useState } from "react";
import type { Language } from "./assessmentTypes";

interface RecognitionResult { isFinal: boolean; [index: number]: { transcript: string } }
interface LocalRecognition {
  processLocally: boolean;
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { resultIndex: number; results: { length: number; [index: number]: RecognitionResult } }) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
interface LocalRecognitionConstructor {
  new(): LocalRecognition;
  prototype: LocalRecognition;
  available?(options: { langs: string[]; processLocally: true }): Promise<string>;
}
interface SpeakOptions { onWord?: (index: number) => void }

function localRecognizer(): LocalRecognitionConstructor | null {
  const ctor = (window as Window & { SpeechRecognition?: LocalRecognitionConstructor }).SpeechRecognition;
  return ctor && "processLocally" in ctor.prototype && typeof ctor.available === "function" ? ctor : null;
}

/** Local speech only: never fall back to cloud recognition, audio uploads or remote voices. */
export function useLocalSpeech(language: Language) {
  const locale = language === "de" ? "de-DE" : "en-GB";
  const [availability, setAvailability] = useState<"checking" | "available" | "unavailable">("checking");
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [canSpeak, setCanSpeak] = useState(false);
  const [error, setError] = useState<"" | "permission" | "unavailable" | "failed">("");
  const [playbackError, setPlaybackError] = useState<"" | "unavailable" | "failed">("");
  const recognition = useRef<LocalRecognition | null>(null);
  const speechTask = useRef<{ utterance: SpeechSynthesisUtterance; cancel: () => void } | null>(null);
  const attempt = useRef(0);

  const stop = useCallback(() => {
    attempt.current += 1;
    const previous = recognition.current;
    recognition.current = null;
    if (previous) {
      previous.onresult = null; previous.onend = null; previous.onerror = null;
      try { previous.abort(); } catch { /* Already stopped. */ }
    }
    // Cancellation does not consistently emit an end/error event across engines.
    speechTask.current?.cancel();
    speechTask.current = null;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    setListening(false); setSpeaking(false);
  }, []);

  const localVoice = useCallback(() => {
    if (!("speechSynthesis" in window)) return undefined;
    const preferred = language === "de" ? /katja|clara|anna|marlene|hedda|petra/i : /aria|jenny|sonia|serena|samantha|ava|zira/i;
    const score = (voice: SpeechSynthesisVoice) =>
      (voice.lang.toLowerCase() === locale.toLowerCase() ? 80 : 40)
      + (/natural|neural|enhanced|premium/i.test(voice.name) ? 20 : 0)
      + (preferred.test(voice.name) ? 10 : 0) + (voice.default ? 4 : 0) - (/compact/i.test(voice.name) ? 5 : 0);
    return window.speechSynthesis.getVoices()
      .filter((voice) => voice.localService === true && voice.lang.toLowerCase().split("-")[0] === language)
      .sort((a, b) => score(b) - score(a) || a.voiceURI.localeCompare(b.voiceURI))[0];
  }, [language, locale]);

  useEffect(() => {
    let current = true;
    stop(); setError(""); setPlaybackError(""); setAvailability("checking");
    const ctor = localRecognizer();
    if (!ctor?.available) setAvailability("unavailable");
    else void ctor.available({ langs: [locale], processLocally: true }).then((status) => {
      if (current) setAvailability(status === "available" ? "available" : "unavailable");
    }).catch(() => { if (current) setAvailability("unavailable"); });
    const updateVoices = () => { if (current) setCanSpeak(Boolean(localVoice())); };
    updateVoices();
    if ("speechSynthesis" in window) window.speechSynthesis.addEventListener("voiceschanged", updateVoices);
    return () => {
      current = false; stop();
      if ("speechSynthesis" in window) window.speechSynthesis.removeEventListener("voiceschanged", updateVoices);
    };
  }, [locale, localVoice, stop]);

  const listen = useCallback(async (onComplete: (text: string) => void) => {
    stop(); // Stop playback before opening the microphone.
    const currentAttempt = attempt.current;
    setError("");
    const ctor = localRecognizer();
    if (!ctor?.available) { setAvailability("unavailable"); setError("unavailable"); return; }
    try {
      const status = await ctor.available({ langs: [locale], processLocally: true });
      if (currentAttempt !== attempt.current) return;
      if (status !== "available") { setAvailability("unavailable"); setError("unavailable"); return; }
      const instance = new ctor();
      instance.processLocally = true;
      if (instance.processLocally !== true) { setError("unavailable"); return; }
      instance.lang = locale; instance.continuous = false; instance.interimResults = false;
      const finalParts = new Map<number, string>();
      let delivered = false;
      instance.onresult = (event) => {
        if (currentAttempt !== attempt.current || delivered) return;
        for (let index = event.resultIndex; index < event.results.length; index += 1) {
          const result = event.results[index];
          if (result.isFinal && typeof result[0]?.transcript === "string") finalParts.set(index, result[0].transcript.trim());
        }
      };
      instance.onend = () => {
        if (currentAttempt !== attempt.current || delivered) return;
        delivered = true;
        instance.onresult = null; instance.onend = null; instance.onerror = null;
        recognition.current = null; setListening(false);
        const text = [...finalParts].sort(([a], [b]) => a - b).map(([, value]) => value).filter(Boolean).join(" ");
        if (text) onComplete(text);
      };
      instance.onerror = (event) => {
        if (currentAttempt !== attempt.current) return;
        stop(); setError(event.error === "not-allowed" || event.error === "service-not-allowed" ? "permission" : "failed");
      };
      recognition.current = instance;
      setAvailability("available"); setListening(true);
      instance.start();
    } catch {
      if (currentAttempt === attempt.current) { stop(); setError("failed"); }
    }
  }, [locale, stop]);

  const finishRecording = useCallback(() => {
    try { recognition.current?.stop(); } catch { stop(); setError("failed"); }
  }, [stop]);

  const speak = useCallback((text: string, options: SpeakOptions = {}): Promise<boolean> => {
    stop();
    setPlaybackError("");
    const voice = localVoice();
    if (!text.trim()) return Promise.resolve(false);
    if (!voice || voice.localService !== true) { setPlaybackError("unavailable"); return Promise.resolve(false); }
    const currentAttempt = attempt.current;
    const words = [...text.matchAll(/\S+/g)].map((match) => ({ end: match.index! + match[0].length }));
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.voice = voice; utterance.lang = voice.lang; utterance.rate = 0.94; utterance.pitch = 1;
    setSpeaking(true);
    return new Promise<boolean>((resolve) => {
      let done = false;
      let lastWord = -1;
      let watchdog: ReturnType<typeof setTimeout> | undefined;
      const settle = (completed: boolean) => {
        if (done) return;
        done = true;
        if (watchdog) clearTimeout(watchdog);
        utterance.onstart = null; utterance.onboundary = null; utterance.onend = null; utterance.onerror = null;
        if (speechTask.current?.utterance === utterance) { speechTask.current = null; setSpeaking(false); }
        resolve(completed);
      };
      const emitWord = (index: number) => {
        if (currentAttempt !== attempt.current || done || index <= lastWord) return;
        lastWord = index; options.onWord?.(index);
      };
      utterance.onstart = () => emitWord(0);
      utterance.onboundary = (event) => {
        if (event.name && event.name !== "word") return;
        if (!Number.isFinite(event.charIndex) || event.charIndex < 0) return;
        const index = words.findIndex((word) => event.charIndex < word.end);
        emitWord(index < 0 ? words.length - 1 : index);
      };
      utterance.onend = () => {
        if (currentAttempt !== attempt.current) { settle(false); return; }
        emitWord(words.length - 1); settle(true);
      };
      utterance.onerror = () => { if (currentAttempt === attempt.current) setPlaybackError("failed"); settle(false); };
      speechTask.current = { utterance, cancel: () => settle(false) };
      watchdog = setTimeout(() => {
        if (currentAttempt !== attempt.current || done) return;
        settle(false); window.speechSynthesis.cancel(); setPlaybackError("failed");
      }, Math.min(240_000, Math.max(15_000, words.length * 900 + 10_000)));
      try { window.speechSynthesis.speak(utterance); } catch { setPlaybackError("failed"); settle(false); }
    });
  }, [localVoice, stop]);

  return { availability, listening, speaking, canSpeak, error, playbackError, listen, finishRecording, speak, stop };
}
