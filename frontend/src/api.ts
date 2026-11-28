import type { Calculation, Card, Question, VoiceAction } from "./types";
import { demoHeaders } from "./assessmentApi";

async function post<T>(url: string, body: unknown): Promise<T> {
  const r = await fetch(url, { method: "POST", headers: { ...demoHeaders(), "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${url}: ${r.status} ${await r.text()}`);
  return r.json();
}

export const getQuestions = (): Promise<Question[]> => fetch("/api/questions", { headers: demoHeaders() }).then((r) => r.json());
export const getPersona = (): Promise<{ label: string; start_cards: Card[] }> => fetch("/api/demo/persona", { headers: demoHeaders() }).then((r) => r.json());
export const extract = (question_id: string, answer: string, lang: string) =>
  post<{ cards: Card[]; redacted_answer: string }>("/api/extract", { question_id, answer, lang });
export const calculate = (cards: Card[], lang: string) => post<Calculation>("/api/calculate", { cards, lang });
export const explain = (calculation: Calculation, lang: string) => post<{ text: string }>("/api/explain", { calculation, lang });
export const voiceCommand = (text: string, lang: string) =>
  post<{ action: VoiceAction; correction_text?: string }>("/api/voice-command", { text, lang });

export async function downloadReport(cards: Card[], lang: string, persona_label?: string) {
  const r = await fetch("/api/report", { method: "POST", headers: { ...demoHeaders(), "Content-Type": "application/json" }, body: JSON.stringify({ cards, lang, persona_label }) });
  const blob = await r.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "pflegegeld-vorbereitung.pdf";
  a.click();
}
