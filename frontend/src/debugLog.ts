/** Content-free telemetry. The server's DEBUG_TIMING flag controls both sides. */
import vocabulary from "../../shared/timing-vocabulary.json";
const names = new Set(vocabulary.names), codes = new Set(vocabulary.codes);
const durationKeys = new Set(vocabulary.durations), countKeys = new Set(vocabulary.counts);
export interface ClientEvent {
  type: "request" | "interaction" | "failure" | "speech" | "lifecycle" | "action" | "milestone";
  name: string;
  event_id?: string;
  at_ms: number;
  started_ms?: number;
  request_id?: string;
  client_request_id?: string;
  interaction_id?: string;
  purpose?: "reply" | "filler";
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
type EventInput = Omit<ClientEvent, "at_ms" | "online" | "connection">;
const randomId = () => {
  if (typeof crypto !== "undefined" && crypto.getRandomValues) {
    return Array.from(crypto.getRandomValues(new Uint8Array(8)), b => b.toString(16).padStart(2, "0")).join("");
  }
  return Math.random().toString(16).slice(2, 10).padEnd(8, "0");
};
let enabled = false, initialized = false, pageId = "", timeOrigin = 0;
const pending: ClientEvent[] = [], recent: ClientEvent[] = [];
const listeners = new Set<() => void>();
let flushTimer: number | undefined, flushing = false, dropped = 0;
let upload: AbortController | undefined;
let interaction: Interaction | null = null;
export const debugPanelEnabled = typeof window !== "undefined" &&
  (window.location.pathname.replace(/\/+$/, "") === "/dev" || new URLSearchParams(window.location.search).get("debug") === "1");
const round = (value: number) => Math.round(value * 1000) / 1000;
export const timingEnabled = () => enabled;
export const timingNow = () => enabled ? performance.now() : 0;
export const newRequestId = () => enabled ? randomId() : "";
export function timingContext() { return enabled ? { page_id: pageId, interaction_id: interaction?.id } : {}; }

export function configureTiming(value: boolean) {
  if (enabled === value) return;
  enabled = value;
  if (value) {
    pageId = randomId();
    timeOrigin = performance.timeOrigin ?? Date.now() - performance.now();
  } else {
    if (flushTimer !== undefined) window.clearTimeout(flushTimer);
    flushTimer = undefined;
    upload?.abort(); upload = undefined;
    pending.length = 0; recent.length = 0; interaction = null;
    listeners.forEach(fn => fn());
  }
}

const safeCode = (value: string | undefined) => value && codes.has(value) ? value : "unknown";
const safeId = (value: string | undefined) => value && /^[a-f0-9]{8,32}$/.test(value) ? value : undefined;
const numeric = (values: Record<string, number> | undefined, allowed: Set<string>) => values &&
  Object.fromEntries(Object.entries(values).filter(([key, value]) => allowed.has(key) && Number.isFinite(value) && value >= 0));
export function logEvent(event: EventInput) {
  if (!enabled) return;
  if (!names.has(event.name)) { dropped++; return; }
  const connection = (navigator as Navigator & { connection?: { effectiveType?: string } }).connection?.effectiveType;
  const entry: ClientEvent = {
    type: event.type, name: event.name, outcome: event.outcome, reason: event.reason, error: event.error,
    purpose: event.purpose,
    durations: event.durations, counts: event.counts, server_timing: event.server_timing,
    status: event.status, started_ms: event.started_ms, request_id: safeId(event.request_id),
    client_request_id: safeId(event.client_request_id), interaction_id: safeId(event.interaction_id),
    event_id: randomId(), at_ms: round(performance.now()), online: navigator.onLine,
    ...(connection && /^(slow-2g|2g|3g|4g)$/.test(connection) ? { connection } : {}),
    ...("interaction_id" in event || !interaction ? {} : { interaction_id: interaction.id }),
  };
  for (const key of ["outcome", "reason", "error"] as const) if (entry[key] !== undefined) entry[key] = safeCode(entry[key]);
  entry.durations = numeric(entry.durations, durationKeys);
  entry.counts = numeric(entry.counts, countKeys);
  if (dropped) { entry.counts = { ...entry.counts, dropped_events: dropped }; dropped = 0; }
  pending.push(entry); recent.push(entry);
  if (pending.length > 200) { dropped += pending.length - 200; pending.splice(0, pending.length - 200); }
  if (recent.length > 60) recent.splice(0, recent.length - 60);
  if (debugPanelEnabled) console.debug("[timing]", entry);
  listeners.forEach(fn => fn());
  if (flushTimer === undefined) flushTimer = window.setTimeout(() => { flushTimer = undefined; void flush(); }, 1500);
}

export async function flush(keepalive = false) {
  if (!enabled || flushing || !pending.length) return;
  flushing = true;
  // Stay below fetch keepalive's shared 64 KiB limit, including envelope overhead.
  const batch: ClientEvent[] = [];
  let bytes = 256;
  while (pending.length && batch.length < 40) {
    const size = JSON.stringify(pending[0]).length;
    if (bytes + size > 48 * 1024) break;
    bytes += size; batch.push(pending.shift()!);
  }
  if (!batch.length) { pending.shift(); dropped++; flushing = false; return; }
  const controller = new AbortController(); upload = controller;
  const deadline = window.setTimeout(() => controller.abort(), 10_000);
  try {
    const invite = new URLSearchParams(window.location.hash.slice(1)).get("invite");
    const response = await fetch("/api/debug/client-log", {
      method: "POST", keepalive, signal: controller.signal,
      headers: { "Content-Type": "application/json", ...(invite ? { "X-Demo-Access": invite } : {}) },
      body: JSON.stringify({ page_id: pageId, time_origin_ms: timeOrigin, events: batch }),
    });
    if (response.headers?.get("X-Timing-Enabled") === "false") { configureTiming(false); return; }
    if (response.status === 422 || response.status === 413) {
      // A bad event must not silently stop telemetry or retry forever.
      logEvent({ type: "failure", name: "telemetry_rejected", status: response.status,
        counts: { rejected_events: batch.length } });
    } else if (!response.ok) throw new Error("Telemetry delivery failed");
  } catch {
    if (enabled) {
      pending.unshift(...batch);
      if (pending.length > 200) { dropped += pending.length - 200; pending.splice(200); }
    }
  } finally {
    window.clearTimeout(deadline);
    flushing = false; if (upload === controller) upload = undefined;
  }
  if (enabled && pending.length && flushTimer === undefined) {
    flushTimer = window.setTimeout(() => { flushTimer = undefined; void flush(); }, 5000);
  }
}

export function recentEvents(): ClientEvent[] { return [...recent]; }
export function subscribe(fn: () => void) { listeners.add(fn); return () => { listeners.delete(fn); }; }
export function parseServerTiming(header: string | null): Record<string, number> {
  const result: Record<string, number> = {};
  for (const part of (header ?? "").split(",")) {
    const [name, ...params] = part.trim().split(";");
    const duration = params.map(p => p.trim()).find(p => p.startsWith("dur="));
    if (name && /^[a-z0-9_]{1,40}$/.test(name) && duration) {
      const value = Number(duration.slice(4));
      if (Number.isFinite(value) && value >= 0) result[name] = round(value);
    }
  }
  return result;
}

/** Gaps between milestones plus an actual start-to-finish total, including failures. */
export class Interaction {
  readonly id: string;
  private readonly started: number;
  private readonly marks: Array<[string, number]> = [];
  private ended = false;
  constructor(readonly kind: string) {
    this.id = enabled ? randomId() : "";
    this.started = timingNow();
    if (enabled) {
      interaction?.end("superseded");
      interaction = this;
      logEvent({ type: "milestone", name: "interaction_start", outcome: kind, interaction_id: this.id });
    }
  }
  mark(name: string) {
    if (!enabled || !this.id || this.ended || this.marks.some(([key]) => key === name)) return;
    this.marks.push([name, performance.now()]);
    logEvent({ type: "milestone", name: "interaction_mark", outcome: name, interaction_id: this.id });
  }
  playback(mode: "elevenlabs" | "local" | "text", purpose: "reply" | "filler") {
    if (purpose === "reply") { this.mark("voice_start"); this.end("ok_" + mode); }
  }
  end(outcome: string, extra: Partial<ClientEvent> = {}) {
    if (this.ended) return;
    this.ended = true;
    if (!enabled || !this.id) return;
    const ended = performance.now(), durations: Record<string, number> = {};
    let previous = this.started;
    for (const [name, at] of this.marks) { durations[name + "_ms"] = round(at - previous); previous = at; }
    durations.remaining_ms = round(ended - previous);
    durations.total_ms = round(ended - this.started);
    logEvent({ ...extra, type: "interaction", name: this.kind, started_ms: this.started,
      interaction_id: this.id, outcome, durations });
    if (interaction === this) interaction = null;
  }
}
export function currentInteraction(): Interaction | null { return interaction; }

export function resourceTimings(url: string, started: number): Record<string, number> {
  if (!enabled || !performance.getEntriesByName) return {};
  const absolute = new URL(url, window.location.href).href;
  const entries = performance.getEntriesByName(absolute) as PerformanceResourceTiming[];
  const item = entries.filter(e => e.startTime >= started - 1).pop();
  if (!item) return {};
  const durations: Record<string, number> = { resource_fetch_ms: item.duration };
  const gap = (name: string, end: number, start: number) => { if (end > 0 && start > 0 && end >= start) durations[name] = end - start; };
  gap("resource_dns_ms", item.domainLookupEnd, item.domainLookupStart);
  gap("resource_connect_ms", item.connectEnd, item.connectStart);
  if (item.secureConnectionStart) gap("resource_tls_ms", item.connectEnd, item.secureConnectionStart);
  gap("resource_ttfb_ms", item.responseStart, item.requestStart);
  gap("resource_download_ms", item.responseEnd, item.responseStart);
  return durations;
}

function navigationEvent(name: "page_navigation" | "page_loaded") {
  const item = performance.getEntriesByType?.("navigation")[0] as PerformanceNavigationTiming | undefined;
  const requestId = document.querySelector<HTMLMetaElement>('meta[name="timing-request-id"]')?.content;
  const durations: Record<string, number> = {};
  if (item) {
    durations.dns_ms = Math.max(0, item.domainLookupEnd - item.domainLookupStart);
    durations.connect_ms = Math.max(0, item.connectEnd - item.connectStart);
    durations.tls_ms = item.secureConnectionStart ? Math.max(0, item.connectEnd - item.secureConnectionStart) : 0;
    durations.response_wait_ms = Math.max(0, item.responseStart - item.requestStart);
    durations.download_ms = Math.max(0, item.responseEnd - item.responseStart);
    durations.dom_interactive_ms = item.domInteractive;
    if (item.loadEventEnd) durations.load_ms = item.loadEventEnd;
  }
  logEvent({ type: "lifecycle", name, request_id: requestId, durations,
    ...(item ? { counts: { transfer_bytes: item.transferSize, encoded_bytes: item.encodedBodySize, decoded_bytes: item.decodedBodySize } } : {}) });
}
function attachLifecycle() {
  navigationEvent("page_navigation");
  if (document.readyState === "complete") navigationEvent("page_loaded");
  else window.addEventListener("load", () => { if (enabled) navigationEvent("page_loaded"); }, { once: true });
  document.addEventListener("click", event => {
    if (!enabled || !(event.target instanceof Element)) return;
    const button = event.target.closest("button");
    if (button) logEvent({ type: "action", name: "button_click", outcome: safeCode(button.dataset.timingAction) });
    // Only an allowlisted technical action code; never a label, text, value or DOM path.
  }, true);
  document.addEventListener("submit", () => logEvent({ type: "action", name: "form_submit" }), true);
  document.addEventListener("visibilitychange", () => logEvent({ type: "lifecycle",
    name: document.hidden ? "page_hidden" : "page_visible" }));
  window.addEventListener("pagehide", () => {
    currentInteraction()?.end("cancelled"); logEvent({ type: "lifecycle", name: "page_exit" }); void flush(true);
  });
  window.addEventListener("online", () => logEvent({ type: "failure", name: "browser_online", outcome: "online" }));
  window.addEventListener("offline", () => logEvent({ type: "failure", name: "browser_offline", outcome: "offline" }));
}
export async function initializeTiming() {
  if (initialized) return;
  initialized = true;
  const flag = document.querySelector<HTMLMetaElement>('meta[name="timing-enabled"]');
  if (flag) configureTiming(flag.content === "true");
  else {
    // Vite development server has no backend-injected meta tag.
    try {
      const invite = new URLSearchParams(window.location.hash.slice(1)).get("invite");
      const response = await fetch("/api/debug/timing-config", {
        cache: "no-store", headers: invite ? { "X-Demo-Access": invite } : {},
      });
      if (response.ok) configureTiming((await response.json()).enabled === true);
    } catch { /* Telemetry is optional and starts disabled. */ }
  }
  if (enabled) attachLifecycle();
}
