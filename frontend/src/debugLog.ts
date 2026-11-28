/**
 * Content-free client timing log. Events hold only ids, endpoint names, status
 * codes, reason codes, error class names and durations, never answer text,
 * transcripts, audio or session credentials. Events are batched to
 * /api/debug/client-log (server writes them to logs/timing.jsonl) and, with
 * ?debug=1, shown in an on-screen panel.
 */
export interface ClientEvent {
  type: "request" | "interaction" | "failure" | "speech";
  name: string;
  at_ms: number;
  client_request_id?: string;
  interaction_id?: string;
  status?: number;
  outcome?: string;
  reason?: string;
  error?: string;
  durations?: Record<string, number>;
  server_timing?: Record<string, number>;
  counts?: Record<string, number>;
  online?: boolean;
  connection?: string;
}

const randomId = () => Math.random().toString(16).slice(2, 10).padEnd(8, "0");
const pageId = randomId();
const pending: ClientEvent[] = [];
const recent: ClientEvent[] = [];
const listeners = new Set<() => void>();
let flushTimer: number | undefined;
let flushing = false;

export const debugPanelEnabled = typeof window !== "undefined" && (window.location.pathname.replace(/\/+$/, "") === "/dev" || new URLSearchParams(window.location.search).get("debug") === "1");
export const newRequestId = () => randomId();
const round = (value: number) => Math.round(value * 10) / 10;
const safeCode = (value: string | null | undefined) => value && /^[A-Za-z0-9_./{}:-]{1,64}$/.test(value) ? value : undefined;

let interaction: Interaction | null = null;

export function logEvent(event: Omit<ClientEvent, "at_ms" | "online" | "connection">) {
  const connection = (navigator as Navigator & { connection?: { effectiveType?: string } }).connection?.effectiveType;
  const entry: ClientEvent = {
    ...event, at_ms: round(performance.now()), online: navigator.onLine,
    ...(safeCode(connection) ? { connection } : {}),
    ...(event.interaction_id || !interaction ? {} : { interaction_id: interaction.id }),
  };
  for (const key of ["outcome", "reason", "error", "name"] as const) {
    if (entry[key] !== undefined) entry[key] = safeCode(entry[key] as string) ?? "invalid";
  }
  pending.push(entry); recent.push(entry);
  if (pending.length > 200) pending.splice(0, pending.length - 200);
  if (recent.length > 60) recent.splice(0, recent.length - 60);
  if (debugPanelEnabled) console.debug("[timing]", entry);
  listeners.forEach((listener) => listener());
  if (flushTimer === undefined) flushTimer = window.setTimeout(() => { flushTimer = undefined; void flush(); }, 1500);
}

/** Send buffered events; failures keep them for the next attempt (e.g. after a network drop). */
export async function flush(keepalive = false) {
  if (flushing || !pending.length) return;
  flushing = true;
  const batch = pending.splice(0, 100);
  try {
    const invite = new URLSearchParams(window.location.hash.slice(1)).get("invite");
    const response = await fetch("/api/debug/client-log", {
      method: "POST", keepalive,
      headers: { "Content-Type": "application/json", ...(invite ? { "X-Demo-Access": invite } : {}) },
      body: JSON.stringify({ page_id: pageId, events: batch }),
    });
    if (!response.ok && response.status !== 422) throw new Error("Log upload failed");
  } catch {
    pending.unshift(...batch);
    if (pending.length > 200) pending.splice(200);
  } finally {
    flushing = false;
  }
  if (pending.length && flushTimer === undefined) flushTimer = window.setTimeout(() => { flushTimer = undefined; void flush(); }, 5000);
}

export function recentEvents(): ClientEvent[] { return [...recent]; }
export function subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; }

export function parseServerTiming(header: string | null): Record<string, number> {
  const result: Record<string, number> = {};
  for (const part of (header ?? "").split(",")) {
    const [name, ...params] = part.trim().split(";");
    const duration = params.map((param) => param.trim()).find((param) => param.startsWith("dur="));
    if (name && /^[a-z0-9_]{1,40}$/.test(name) && duration) {
      const value = Number(duration.slice(4));
      if (Number.isFinite(value) && value >= 0) result[name] = round(value);
    }
  }
  return result;
}

/**
 * One user-visible exchange, e.g. "recorded answer -> assistant starts speaking".
 * Marks are named moments; the logged durations are the gaps between them.
 */
export class Interaction {
  readonly id = randomId();
  private readonly started = performance.now();
  private readonly marks: Array<[string, number]> = [];
  private ended = false;
  constructor(readonly kind: string) { interaction = this; }

  mark(name: string) { if (!this.ended && !this.marks.some(([existing]) => existing === name)) this.marks.push([name, performance.now()]); }

  end(outcome: string, extra: Partial<ClientEvent> = {}) {
    if (this.ended) return;
    this.ended = true;
    const durations: Record<string, number> = {};
    let previous = this.started;
    for (const [name, time] of this.marks) { durations[`${name}_ms`] = round(time - previous); previous = time; }
    durations.total_ms = round(previous - this.started);
    logEvent({ ...extra, type: "interaction", name: this.kind, interaction_id: this.id, outcome, durations });
    if (interaction === this) interaction = null;
  }
}

export function currentInteraction(): Interaction | null { return interaction; }

if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => { void flush(true); });
  window.addEventListener("online", () => logEvent({ type: "failure", name: "browser_online", outcome: "online" }));
  window.addEventListener("offline", () => logEvent({ type: "failure", name: "browser_offline", outcome: "offline" }));
}
