import { useEffect, useState } from "react";
import { calculate, downloadReport, explain, extract, getPersona, getQuestions, voiceCommand } from "./api";
import type { Calculation, Card, Question } from "./types";
import { useSpeech } from "./useSpeech";

// SKELETON: one screen that proves the whole loop works (question -> answer -> card -> confirm -> live total).
// TODO(frontend owner): real layout, read-back "Stimmt das so?", voice confirm/correct/remove flow, DE/EN texts, mobile polish.
export default function App() {
  const [lang, setLang] = useState<"de" | "en">("de");
  const [questions, setQuestions] = useState<Question[]>([]);
  const [qIndex, setQIndex] = useState(0);
  const [cards, setCards] = useState<Card[]>([]);
  const [calc, setCalc] = useState<Calculation | null>(null);
  const [answer, setAnswer] = useState("");
  const [text, setText] = useState("");
  const [persona, setPersona] = useState<string | undefined>();
  const { supported, listening, listen, speak, error: speechError } = useSpeech(lang);

  useEffect(() => { getQuestions().then(setQuestions); }, []);
  useEffect(() => { calculate(cards, lang).then(setCalc); setText(""); }, [cards, lang]);

  const question = questions[qIndex];
  const setStatus = (id: string, status: Card["status"]) => setCards((cs) => cs.map((c) => (c.id === id ? { ...c, status } : c)));

  async function submitAnswer(a: string) {
    if (!question || !a.trim()) return;
    const res = await extract(question.id, a, lang);
    setCards((cs) => [...cs, ...res.cards]);
    setAnswer("");
    setQIndex((i) => Math.min(i + 1, questions.length - 1));
    if (res.cards[0]) speak(lang === "de" ? "Stimmt das so?" : "Is that right?");
  }

  async function handleVoiceOnCard(card: Card, spoken: string) {
    const cmd = await voiceCommand(spoken, lang);
    if (cmd.action === "confirm") setStatus(card.id, "confirmed");
    else if (cmd.action === "remove") setStatus(card.id, "removed");
    // "correction": TODO send the corrected sentence through /api/extract again and replace the card
  }

  async function loadDemo() {
    const p = await getPersona();
    setCards(p.start_cards);
    setPersona(p.label);
  }

  const pct = Math.min(100, ((calc?.total_hours ?? 0) / 160) * 100);

  return (
    <main>
      <header>
        <h1>{lang === "de" ? "Pflegegeld Assistent" : "Pflegegeld Assistant"}</h1>
        <button onClick={() => setLang(lang === "de" ? "en" : "de")}>{lang === "de" ? "EN" : "DE"}</button>
        <button onClick={loadDemo}>Demo</button>
      </header>
      <p className="banner">{calc?.disclaimer}</p>
      {speechError && <p role="alert">{speechError}</p>}

      <section className="counter">
        <strong>{calc?.total_hours ?? 0} h</strong>
        <span> / {lang === "de" ? "Monat, geschätzt" : "month, estimated"} · {lang === "de" ? "Bereich Stufe" : "level range"} {calc?.level_range ?? 0}</span>
        <div className="bar"><div className="fill" style={{ width: `${pct}%` }} /><div className="mark" style={{ left: `${(120 / 160) * 100}%` }} title="120 h" /></div>
        {calc?.subsidy_hint && <p className="ok">{calc.subsidy_conditions}</p>}
        {calc && !calc.rules_verified && <small>Rule table: draft (not verified)</small>}
      </section>

      {question && (
        <section>
          <p>{question[lang]}</p>
          <input value={answer} onChange={(e) => setAnswer(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submitAnswer(answer)} placeholder={lang === "de" ? "Antwort tippen oder sprechen" : "Type or speak"} />
          {supported && <button onClick={() => listen((t) => { setAnswer(t); submitAnswer(t); })} disabled={listening}>{listening ? "…" : "🎤"}</button>}
          <button onClick={() => submitAnswer(answer)}>OK</button>
        </section>
      )}

      <section>
        {cards.map((c) => (
          <article key={c.id} className={`card ${c.status} ${c.regularity}`}>
            <b>{c.activity_id}</b> <small>{c.regularity === "occasional" ? "(gelegentlich)" : ""} {c.frequency_note ?? ""}</small>
            <p>„{c.source_quote}“</p>
            {c.status === "proposed" && (
              <>
                <button onClick={() => setStatus(c.id, "confirmed")}>✓</button>
                <button onClick={() => setStatus(c.id, "removed")}>✗</button>
                {supported && <button onClick={() => listen((t) => handleVoiceOnCard(c, t))}>🎤</button>}
              </>
            )}
          </article>
        ))}
      </section>

      <section>
        <button onClick={async () => calc && setText((await explain(calc, lang)).text)}>{lang === "de" ? "Erklärung" : "Explain"}</button>
        <button onClick={() => downloadReport(cards, lang, persona)}>PDF</button>
        {text && <p>{text}</p>}
      </section>
    </main>
  );
}
