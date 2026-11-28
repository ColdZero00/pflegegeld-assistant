import { useCallback, useState, type ReactNode } from "react";
import AssessmentApp from "./AssessmentApp";
import type { AssessmentSession } from "./assessmentTypes";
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

/** /dev: the real app in a phone frame, with foldable developer panels next to it. */
export function DevShell() {
  const [session, setSession] = useState<AssessmentSession | null>(null);
  const follow = useCallback((next: AssessmentSession | null) => { setSession(next); }, []);
  return <div className="dev-shell">
    <div className="dev-phone"><div className="dev-screen"><AssessmentApp developer onSession={follow} /></div></div>
    <aside className="dev-panel" aria-label="Developer panel">
      <h1>gehört · developer</h1>
      <p className="dev-lede">The phone shows exactly what users see at <code>/</code>. Everything here is for testing only.</p>
      <Fold title="Model and voice"><ModelSwitch /></Fold>
      <Fold title="Progress per question"><DevProgress session={session} /></Fold>
      <Fold title="Timings" open={false}><Timings /></Fold>
    </aside>
  </div>;
}
