import { useCallback, useRef, useState } from "react";

// MVP voice: the browser's built-in speech recognition and synthesis (Chrome / Edge). Typing is always the fallback.
// Upgrade path: replace `listen` with a recording + server-side speech-to-text call, keep the same signature.
const SR: any = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;

export function useSpeech(lang: "de" | "en") {
  const [listening, setListening] = useState(false);
  const rec = useRef<any>(null);
  const supported = Boolean(SR);

  const listen = useCallback((onText: (t: string) => void) => {
    if (!SR) return;
    const r = new SR();
    r.lang = lang === "de" ? "de-AT" : "en-GB";
    r.interimResults = false;
    r.onresult = (e: any) => onText(e.results[0][0].transcript);
    r.onend = () => setListening(false);
    r.onerror = () => setListening(false);
    rec.current = r;
    setListening(true);
    r.start();
  }, [lang]);

  const stop = useCallback(() => rec.current?.stop(), []);

  const speak = useCallback((text: string) => {
    if (!("speechSynthesis" in window)) return;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang === "de" ? "de-AT" : "en-GB";
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
  }, [lang]);

  return { supported, listening, listen, stop, speak };
}
