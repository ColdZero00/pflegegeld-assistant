import { useCallback, useEffect, useRef, useState } from "react";

// Privacy boundary: never allow browser recognition or synthesis to use a remote service.
const SR: any = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;

export function useSpeech(lang: "de" | "en") {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const rec = useRef<any>(null);
  const supported = Boolean(SR && SR.prototype && "processLocally" in SR.prototype && typeof SR.available === "function");

  const listen = useCallback(async (onText: (t: string) => void) => {
    setError("");
    if (!supported) return;
    const locale = lang === "de" ? "de-DE" : "en-GB";
    try {
      if (await SR.available({ langs: [locale], processLocally: true }) !== "available") {
        setError(lang === "de" ? "Lokale Spracherkennung ist nicht verfügbar. Bitte tippen Sie Ihre Antwort." : "On-device speech recognition is unavailable. Please type your answer.");
        return;
      }
    } catch {
      setError(lang === "de" ? "Lokale Spracherkennung ist nicht verfügbar." : "On-device speech recognition is unavailable.");
      return;
    }
    rec.current?.abort();
    const r = new SR();
    r.processLocally = true;
    r.lang = locale;
    r.interimResults = false;
    r.onresult = (e: any) => onText(e.results[0][0].transcript);
    r.onend = () => setListening(false);
    r.onerror = () => { setListening(false); setError(lang === "de" ? "Bitte tippen Sie Ihre Antwort." : "Please type your answer."); };
    rec.current = r;
    setListening(true);
    try { r.start(); } catch { setListening(false); }
  }, [lang, supported]);

  const stop = useCallback(() => rec.current?.stop(), []);

  const speak = useCallback((text: string) => {
    if (!("speechSynthesis" in window)) return;
    const voice = window.speechSynthesis.getVoices().find((v) => v.localService && v.lang.startsWith(lang));
    if (!voice) return;
    const u = new SpeechSynthesisUtterance(text);
    u.voice = voice;
    u.lang = lang === "de" ? "de-AT" : "en-GB";
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
  }, [lang]);

  useEffect(() => () => { rec.current?.abort(); window.speechSynthesis?.cancel(); }, []);
  return { supported, listening, listen, stop, speak, error };
}
