import { logEvent, newRequestId, parseServerTiming } from "./debugLog";
import type { AssistantAudio, AssessmentConfig, CareEstimate, AssessmentSession, ConversationTurn, Facts, Language, SessionAccess, Source } from "./assessmentTypes";

const base = "/api/assessment";

export class AssessmentError extends Error {
  constructor(public status: number, message: string, public privacyStatus: string | null = null,
    public speechStatus: string | null = null, public reason: string | null = null, public clientRequestId: string | null = null) {
    super(message);
    this.name = "AssessmentError";
  }
}

/** The request never got a complete response: offline, tunnel or connection dropped. */
export class NetworkFailure extends TypeError {
  constructor(public stage: "request" | "response_body", public clientRequestId: string) {
    super(stage === "request" ? "No response from the server" : "The response was interrupted");
    this.name = "NetworkFailure";
  }
}

type Body = "json" | "blob" | "none";

/**
 * Every API call goes through here: it tags the request with X-Client-Request-Id
 * (also written by the server to logs/timing.jsonl) and logs how long the
 * browser waited, how much of that the server spent, and where a failure happened.
 */
async function timed<T>(name: string, url: string, init: RequestInit, body: Body): Promise<T> {
  const id = newRequestId(), started = performance.now();
  const headers = new Headers(init.headers);
  headers.set("X-Client-Request-Id", id);
  const uploadBytes = init.body instanceof Blob ? init.body.size : typeof init.body === "string" ? init.body.length : undefined;
  const base = { type: "request" as const, name, client_request_id: id, ...(uploadBytes !== undefined ? { counts: { upload_bytes: uploadBytes } } : {}) };
  let response: Response;
  try {
    response = await fetch(url, { ...init, headers });
  } catch (cause) {
    const aborted = cause instanceof DOMException && cause.name === "AbortError";
    logEvent({ ...base, outcome: aborted ? "aborted" : "network_error", error: cause instanceof Error ? cause.name : "unknown",
      durations: { request_ms: performance.now() - started } });
    if (aborted) throw cause;
    throw new NetworkFailure("request", id);
  }
  const headersAt = performance.now();
  const serverTiming = parseServerTiming(response.headers.get("Server-Timing"));
  const details = (outcome: string, extra: Record<string, number> = {}) => {
    const total = performance.now() - started;
    const durations: Record<string, number> = { request_ms: total, until_headers_ms: headersAt - started, ...extra };
    // What the browser waited beyond the server's own processing: network, tunnel, queuing.
    if (serverTiming.total !== undefined) durations.network_ms = Math.max(0, headersAt - started - serverTiming.total);
    logEvent({ ...base, status: response.status, outcome, server_timing: serverTiming, durations,
      reason: response.headers.get("X-Error-Reason") ?? response.headers.get("X-Speech-Status") ?? response.headers.get("X-Privacy-Status") ?? undefined });
  };
  if (!response.ok) {
    let detail = "";
    try {
      const parsed = await response.json();
      if (typeof parsed.detail === "string") detail = parsed.detail;
    } catch { /* An upstream error (proxy, tunnel) might not be JSON. */ }
    details("http_error");
    throw new AssessmentError(response.status, detail || `Request failed (${response.status}).`,
      response.headers.get("X-Privacy-Status"), response.headers.get("X-Speech-Status"), response.headers.get("X-Error-Reason"), id);
  }
  try {
    const value = body === "json" ? await response.json() : body === "blob" ? await response.blob() : undefined;
    details("ok", { body_ms: performance.now() - headersAt });
    return value as T;
  } catch (cause) {
    details("body_failed", { body_ms: performance.now() - headersAt });
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new NetworkFailure("response_body", id);
  }
}

export function accessHeaders(access: SessionAccess): Record<string, string> {
  return { ...demoHeaders(), Authorization: `Bearer ${access.token}` };
}

export function demoHeaders(): Record<string, string> {
  const invite = new URLSearchParams(window.location.hash.slice(1)).get("invite");
  return invite ? { "X-Demo-Access": invite } : {};
}

export async function getAssessmentConfig(): Promise<AssessmentConfig> {
  return timed("config", `${base}/config`, { headers: demoHeaders(), cache: "no-store" }, "json");
}

export async function getAssistantAudio(access: SessionAccess, revision: number, text: string, signal: AbortSignal): Promise<AssistantAudio> {
  return timed("speech", `${base}/${access.id}/speech`, {
    method: "POST", signal,
    headers: { ...accessHeaders(access), "Content-Type": "application/json" },
    body: JSON.stringify({ revision, text }),
  }, "json");
}

export async function startAssessment(lang: Language): Promise<{ access_token: string; session: AssessmentSession }> {
  return timed("start", `${base}/start`, {
    method: "POST", headers: { ...demoHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ lang, consent: true }),
  }, "json");
}

export async function getAssessment(access: SessionAccess): Promise<AssessmentSession> {
  return timed("session", `${base}/${access.id}`, { headers: accessHeaders(access), cache: "no-store" }, "json");
}

async function command(access: SessionAccess, action: string, revision: number, fields: object = {}): Promise<AssessmentSession> {
  return timed(action, `${base}/${access.id}/${action}`, {
    method: "POST", headers: { ...accessHeaders(access), "Content-Type": "application/json" },
    body: JSON.stringify({ revision, command_id: crypto.randomUUID(), ...fields }),
  }, "json");
}

export const readyAssessment = (access: SessionAccess, revision: number) => command(access, "ready", revision);
export const setAssessmentLanguage = (access: SessionAccess, revision: number, lang: Language) => command(access, "language", revision, { lang });
export const saveAssessmentAnswer = (access: SessionAccess, revision: number, question_id: string, facts: Facts) =>
  command(access, "answer", revision, { question_id, facts });
export const markAssessmentUnknown = (access: SessionAccess, revision: number, question_id: string, reason: string, source: Source) =>
  command(access, "unknown", revision, { question_id, reason, source });
export const confirmAssessmentSection = (access: SessionAccess, revision: number, section_id: string, corrections: Record<string, Facts>) =>
  command(access, "confirm-section", revision, { section_id, corrections });
export const repeatAssessmentSection = (access: SessionAccess, revision: number, section_id: string, question_ids: string[]) =>
  command(access, "repeat-section", revision, { section_id, question_ids });

export async function deleteAssessment(access: SessionAccess, keepalive = false): Promise<void> {
  await timed("delete", `${base}/${access.id}`, { method: "DELETE", headers: accessHeaders(access), keepalive }, "none");
}

export async function getAssessmentEstimate(access: SessionAccess): Promise<CareEstimate> {
  return timed<CareEstimate>("estimate", `${base}/${access.id}/estimate`, { headers: accessHeaders(access), cache: "no-store" }, "json");
}

export async function getAssessmentReport(access: SessionAccess): Promise<Blob> {
  return timed<Blob>("report", `${base}/${access.id}/report`, { headers: accessHeaders(access), cache: "no-store" }, "blob");
}

export async function downloadAssessmentReport(access: SessionAccess): Promise<void> {
  const pdf = await getAssessmentReport(access);
  const url = URL.createObjectURL(pdf);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "pflegebedarfsbericht.pdf";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function sendConversationTurn(access: SessionAccess, revision: number, text: string): Promise<ConversationTurn> {
  return timed("turn", `${base}/${access.id}/turn`, {
    method: "POST", headers: { ...accessHeaders(access), "Content-Type": "application/json" },
    body: JSON.stringify({ revision, command_id: crypto.randomUUID(), text }),
  }, "json");
}

/** "Skip question" or "I don't know": the question is recorded as unknown and the next one comes. */
export async function skipQuestion(access: SessionAccess, revision: number, kind: "skip" | "dont_know"): Promise<ConversationTurn> {
  return timed("skip", `${base}/${access.id}/skip`, {
    method: "POST", headers: { ...accessHeaders(access), "Content-Type": "application/json" },
    body: JSON.stringify({ revision, command_id: crypto.randomUUID(), kind }),
  }, "json");
}

export async function sendAudioTurn(access: SessionAccess, revision: number, audio: Blob, signal?: AbortSignal): Promise<ConversationTurn> {
  return timed("audio-turn", `${base}/${access.id}/audio-turn`, {
    method: "POST", signal,
    headers: { ...accessHeaders(access), "Content-Type": audio.type || "application/octet-stream",
      "X-Session-Revision": String(revision), "X-Command-Id": crypto.randomUUID() },
    body: audio,
  }, "json");
}
