import { useEffect, useState } from "react";
import { recentEvents, subscribe, type ClientEvent } from "./debugLog";

const seconds = (ms: number) => ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)}ms`;

function describe(event: ClientEvent): string {
  const parts: string[] = [];
  if (event.status !== undefined) parts.push(String(event.status));
  if (event.outcome) parts.push(event.outcome);
  if (event.reason) parts.push(event.reason);
  const durations = Object.entries(event.durations ?? {}).map(([key, value]) => `${key.replace(/_ms$/, "")} ${seconds(value)}`);
  const server = Object.entries(event.server_timing ?? {}).filter(([key]) => key !== "total").map(([key, value]) => `${key} ${seconds(value)}`);
  return [...parts, ...durations, ...(server.length ? [`server: ${server.join(", ")}`] : [])].join(" · ");
}

/** Timing log for the developer page. Contains no answer text. */
export function Timings() {
  const [events, setEvents] = useState<ClientEvent[]>(recentEvents);
  useEffect(() => subscribe(() => setEvents(recentEvents())), []);
  const shown = events.filter((event) => event.name !== "session").slice(-20).reverse();
  if (!shown.length) return <small>No requests yet.</small>;
  return <ol className="dev-list">{shown.map((event, index) => <li key={`${event.at_ms}-${index}`} className={event.type === "failure" || (event.status ?? 0) >= 400 || event.outcome === "network_error" ? "bad" : ""}>
    <b>{event.type === "interaction" ? "▶ " : ""}{event.name}</b> {describe(event)}
    {event.client_request_id && <small> #{event.client_request_id}</small>}
  </li>)}</ol>;
}
