import { useCallback, useEffect, useState, type ReactNode } from "react";
import AssessmentApp from "./AssessmentApp";
import { accessHeaders } from "./assessmentApi";
import type { AssessmentSession, SessionAccess } from "./assessmentTypes";
import { Timings } from "./DebugPanel";
import { ModelSwitch } from "./ModelSwitch";
import { DevProgress } from "./Progress";
import "./dev.css";

function Fold({ title, children, open: initial = true }: { title: string; children: ReactNode; open?: boolean }) {
  const [open, setOpen] = useState(initial);
  return <section className="dev-fold-box">
    <button type="button" className="dev-fold-title" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "▾" : "▸"} {title}</button>
    {open && <div className="dev-fold-body">{children}</div>}
  </section>;
}

type LogEvent = { ts: string; event: string; question_id?: string; asked?: string; answer?: string; reply?: string; ms?: number; model?: string; kind?: string; status?: string };

/** The exact questions and answers of this session (from logs/sessions, developer page only). */
function SessionLog({ session, access }: { session: AssessmentSession | null; access: SessionAccess | null }) {
  const [events, setEvents] = useState<LogEvent[]>([]);
  const [note, setNote] = useState("");
  useEffect(() => {
    if (!session || !access) { setEvents([]); return; }
    let active = true;
    fetch(`/api/debug/sessions/${session.id}/log`, { headers: accessHeaders(access), cache: "no-store" })
      .then(async (response) => {
        if (!active) return;
        if (!response.ok) { setNote(response.status === 404 ? "Session log is off (SESSION_LOG=false)." : `Log unavailable (${response.status}).`); return; }
        setNote(""); setEvents((await response.json()).events ?? []);
      }).catch(() => undefined);
    return () => { active = false; };
  }, [session?.id, session?.revision, access]);
  const turns = events.filter((event) => event.event !== "start" && event.event !== "end");
  if (note) return <small>{note}</small>;
  if (!turns.length) return <small>No answers yet.</small>;
  return <ol className="dev-list dev-qa">{turns.slice(-12).reverse().map((event, index) => <li key={index}>
    <div><b>{event.question_id ?? "start"}</b> <small>{event.event}{event.kind ? ` ${event.kind}` : ""}{event.ms ? ` · ${(event.ms / 1000).toFixed(1)} s` : ""}{event.model ? ` · ${event.model}` : ""}</small></div>
    {event.answer && <div className="dev-a">“{event.answer}”</div>}
    {event.reply && <div className="dev-r">→ {event.reply}</div>}
  </li>)}</ol>;
}

/** /dev: the real app in a phone frame, with foldable developer panels next to it. */
export function DevShell() {
  const [session, setSession] = useState<AssessmentSession | null>(null);
  const [access, setAccess] = useState<SessionAccess | null>(null);
  const follow = useCallback((next: AssessmentSession | null, nextAccess: SessionAccess | null) => { setSession(next); setAccess(nextAccess); }, []);
  return <div className="dev-shell">
    <div className="dev-phone"><div className="dev-screen"><AssessmentApp developer onSession={follow} /></div></div>
    <aside className="dev-panel" aria-label="Developer panel">
      <h1>gehört · developer</h1>
      <p className="dev-lede">The phone shows exactly what users see at <code>/</code>. Everything here is for testing only.</p>
      <Fold title="Model and voice"><ModelSwitch /></Fold>
      <Fold title="Progress per question"><DevProgress session={session} /></Fold>
      <Fold title="Session log (exact answers)"><SessionLog session={session} access={access} /></Fold>
      <Fold title="Timings" open={false}><Timings /></Fold>
    </aside>
  </div>;
}
