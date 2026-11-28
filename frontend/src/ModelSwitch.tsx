import { useEffect, useState } from "react";
import { demoHeaders } from "./assessmentApi";

type Provider = { id: string; configured: boolean; models: string[] };
type ModelState = {
  enabled: boolean; chat: string; model: string; tts: string;
  assistant_available: boolean; tts_available: boolean;
  chat_providers: Provider[]; tts_providers: Provider[];
  fast_engine: boolean; fast_model: string;
};

const CHAT_NAMES: Record<string, string> = { openai: "OpenAI", anthropic: "Claude", local: "Local (Ollama)" };
const TTS_NAMES: Record<string, string> = { elevenlabs: "ElevenLabs", openai: "OpenAI voice", piper: "Piper (local)", browser: "Browser voice" };
const url = "/api/debug/models";

/** Debug only (?debug=1): switch the chat model and voice for the whole server, until it restarts. */
export function ModelSwitch() {
  const [state, setState] = useState<ModelState | null>(null);
  const [chat, setChat] = useState(""); const [model, setModel] = useState(""); const [tts, setTts] = useState("");
  const [fast, setFast] = useState(true); const [fastModel, setFastModel] = useState("");
  const [status, setStatus] = useState("");

  const load = (next: ModelState) => {
    setState(next); setChat(next.chat); setModel(next.model); setTts(next.tts); setFast(next.fast_engine); setFastModel(next.fast_model);
  };
  useEffect(() => {
    fetch(url, { headers: demoHeaders(), cache: "no-store" })
      .then((response) => response.ok ? response.json() : null).then((body) => body && load(body)).catch(() => undefined);
  }, []);
  if (!state?.enabled) return null;

  const provider = state.chat_providers.find((item) => item.id === chat);
  const apply = async () => {
    setStatus("…");
    const response = await fetch(url, { method: "POST", cache: "no-store",
      headers: { ...demoHeaders(), "Content-Type": "application/json" }, body: JSON.stringify({ chat, model, tts, fast_engine: fast, fast_model: fastModel }) });
    if (!response.ok) { setStatus(`failed (${response.status})`); return; }
    const next: ModelState = await response.json();
    load(next);
    if (next.assistant_available) setStatus("applied – next answer uses it");
    else setStatus("applied, but this chat model is not ready (key or privacy filter missing)");
  };
  const choose = (id: string) => {
    setChat(id);
    const models = state.chat_providers.find((item) => item.id === id)?.models ?? [];
    setModel(id === state.chat ? state.model : models[0] ?? "");
  };

  return <div className="model-switch">
    <b>Chat</b>
    <select value={chat} onChange={(event) => choose(event.target.value)} aria-label="Chat provider">
      {state.chat_providers.map((item) => <option key={item.id} value={item.id}>{CHAT_NAMES[item.id] ?? item.id}{item.configured ? "" : " (no key)"}</option>)}
    </select>
    <input list="model-switch-models" value={model} onChange={(event) => setModel(event.target.value)} aria-label="Model name" />
    <datalist id="model-switch-models">{provider?.models.map((name) => <option key={name} value={name} />)}</datalist>
    <b>Voice</b>
    <select value={tts} onChange={(event) => setTts(event.target.value)} aria-label="Voice provider">
      {state.tts_providers.map((item) => <option key={item.id} value={item.id}>{TTS_NAMES[item.id] ?? item.id}{item.configured ? "" : " (not set up)"}</option>)}
    </select>
    <b>Fast path</b>
    <label><input type="checkbox" checked={fast} onChange={(event) => setFast(event.target.checked)} /> rules + small model</label>
    <input list="model-switch-local" value={fastModel} onChange={(event) => setFastModel(event.target.value)} aria-label="Fast model" placeholder="qwen3:1.7b" />
    <datalist id="model-switch-local">{state.chat_providers.find((item) => item.id === "local")?.models.map((name) => <option key={name} value={name} />)}</datalist>
    <button type="button" onClick={apply} disabled={!model.trim()}>Apply</button>
    <button type="button" onClick={() => window.location.reload()} title="Start a new conversation with these settings">New conversation</button>
    {status && <small>{status}</small>}
  </div>;
}
