import { useCallback, useEffect, useRef, useState } from "react";
import type { Language } from "./assessmentTypes";

interface LocalRecognition {
  processLocally: boolean;
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { results: { [index: number]: { [index: number]: { transcript: string } } } }) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  start(): void;
  abort(): void;
}

interface LocalRecognitionConstructor {
  new(): LocalRecognition;
  prototype: LocalRecognition;
  available?(options: { langs: string[]; processLocally: true }): Promise<string>;
}

function localRecognizer(): LocalRecognitionConstructor | null {
  const constructor = (window as Window & { SpeechRecognition?: LocalRecognitionConstructor }).SpeechRecognition;
  return constructor && "processLocally" in constructor.prototype && typeof constructor.available === "function"
    ? constructor : null;
}

/** No cloud recognition fallback, audio upload, language-pack download or remote TTS. */
export function useLocalSpeech(language: Language) {
  const locale = language === "de" ? "de-DE" : "en-GB";
  const [availability, setAvailability] = useState<"checking" | "available" | "unavailable">("checking");
  const [listening, setListening] = useState(false);
  const [canSpeak, setCanSpeak] = useState(false);
  const [error, setError] = useState<"" | "permission" | "unavailable" | "failed">("");
  const recognition = useRef<LocalRecognition | null>(null);
  const attempt = useRef(0);

  const stop = useCallback(() => {
    attempt.current += 1;
    const previous = recognition.current;
    recognition.current = null;
    if (previous) {
      previous.onresult = null;
      previous.onend = null;
      previous.onerror = null;
      try { previous.abort(); } catch { /* Already stopped. */ }
    }
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    setListening(false);
  }, []);

  const localVoice = useCallback(() => {
    if (!("speechSynthesis" in window)) return undefined;
    const voices = window.speechSynthesis.getVoices().filter((voice) => voice.localService === true);
    return voices.find((voice) => voice.lang.toLowerCase() === locale.toLowerCase())
      ?? voices.find((voice) => voice.lang.toLowerCase().startsWith(`${language}-`));
  }, [language, locale]);

  useEffect(() => {
    let current = true;
    stop();
    setError("");
    setAvailability("checking");
    const constructor = localRecognizer();
    if (!constructor?.available) setAvailability("unavailable");
    else void constructor.available({ langs: [locale], processLocally: true }).then((status) => {
      if (current) setAvailability(status === "available" ? "available" : "unavailable");
    }).catch(() => { if (current) setAvailability("unavailable"); });
    const updateVoices = () => setCanSpeak(Boolean(localVoice()));
    updateVoices();
    if ("speechSynthesis" in window) window.speechSynthesis.addEventListener("voiceschanged", updateVoices);
    return () => {
      current = false;
      stop();
      if ("speechSynthesis" in window) window.speechSynthesis.removeEventListener("voiceschanged", updateVoices);
    };
  }, [locale, localVoice, stop]);

  const listen = useCallback(async (onText: (text: string) => void) => {
    stop();
    const currentAttempt = attempt.current;
    setError("");
    const constructor = localRecognizer();
    if (!constructor?.available) { setAvailability("unavailable"); setError("unavailable"); return; }
    try {
      // Check again immediately before microphone use; missing/downloading packs are rejected.
      const status = await constructor.available({ langs: [locale], processLocally: true });
      if (currentAttempt !== attempt.current) return;
      if (status !== "available") { setAvailability("unavailable"); setError("unavailable"); return; }
      const instance = new constructor();
      instance.processLocally = true;
      if (instance.processLocally !== true) { setError("unavailable"); return; }
      instance.lang = locale;
      instance.continuous = false;
      instance.interimResults = false;
      instance.onresult = (event) => {
        if (currentAttempt !== attempt.current) return;
        const text = event.results[0]?.[0]?.transcript;
        if (typeof text === "string" && text.trim()) onText(text);
      };
      instance.onend = () => {
        if (currentAttempt !== attempt.current) return;
        recognition.current = null;
        setListening(false);
      };
      instance.onerror = (event) => {
        if (currentAttempt !== attempt.current) return;
        stop();
        setError(event.error === "not-allowed" || event.error === "service-not-allowed" ? "permission" : "failed");
      };
      recognition.current = instance;
      setListening(true);
      instance.start();
    } catch {
      if (currentAttempt === attempt.current) { stop(); setError("failed"); }
    }
  }, [locale, stop]);

  const speak = useCallback((text: string): boolean => {
    const voice = localVoice();
    if (!voice || voice.localService !== true) return false;
    stop();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.voice = voice;
    utterance.lang = voice.lang;
    window.speechSynthesis.speak(utterance);
    return true;
  }, [localVoice, stop]);

  return { availability, listening, canSpeak, error, listen, speak, stop };
}
