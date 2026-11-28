import { configureTiming, logEvent, newRequestId, parseServerTiming, resourceTimings, timingContext, timingEnabled, timingNow } from "./debugLog";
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

type Body = "json" | "blob" | "none" | "audio-stream";

/** Small, bounded protocol: a safe transcript first, then a result or a safe application error. */
async function audioEvents(response: Response, onTranscript: (text: string) => void,
  onBytes: (count: number) => void, onParse?: (ms: number) => void): Promise<ConversationTurn> {
  if (!response.headers.get("Content-Type")?.includes("application/x-ndjson")) {
    const bytes = await response.arrayBuffer(); onBytes(bytes.byteLength);
    const started = onParse ? timingNow() : 0;
    const result = JSON.parse(new TextDecoder().decode(bytes)) as ConversationTurn;
    if (onParse) onParse(timingNow() - started);
    if (!result?.session || typeof result.reply !== "string" || typeof result.redacted_text !== "string") {
      throw new SyntaxError("Invalid audio response");
    }
    onTranscript(result.redacted_text); // Compatibility with a server that has not restarted yet.
    return result;
  }
  if (!response.body) throw new SyntaxError("Missing audio response stream");
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "", received = 0, transcribed = false, result: ConversationTurn | undefined, complete = false;
  const frame = (line: string) => {
    if (!line.trim()) return;
    if (result) throw new SyntaxError("Unexpected data after result");
    const started = onParse ? timingNow() : 0;
    const event = JSON.parse(line);
    if (onParse) onParse(timingNow() - started);
    if (event.type === "transcript" && !transcribed && typeof event.text === "string" && event.text.length <= 16000) {
      transcribed = true; onTranscript(event.text);
    } else if (event.type === "result" && transcribed && event.result?.session && typeof event.result.reply === "string" && typeof event.result.redacted_text === "string") {
      result = event.result;
    } else if (event.type === "error" && Number.isInteger(event.status) && event.status >= 400 && event.status <= 599 && typeof event.detail === "string") {
      throw new AssessmentError(event.status, event.detail, event.privacy_status ?? null, null, event.reason ?? null);
    } else throw new SyntaxError("Invalid audio response event");
  };
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (value) { received += value.byteLength; onBytes(value.byteLength); }
      if (received > 1024 * 1024) throw new SyntaxError("Audio response exceeds limit");
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      let boundary: number;
      while ((boundary = buffer.indexOf("\n")) >= 0) { const line = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 1); frame(line); }
      if (done) break;
    }
    frame(buffer);
    if (!result) throw new SyntaxError("Incomplete audio response");
    complete = true;
    return result;
  } finally {
    if (!complete) await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

/**
 * Every API call goes through here: it tags the request with X-Client-Request-Id
 * (also written by the server to logs/timing.jsonl) and logs how long the
 * browser waited, how much of that the server spent, and where a failure happened.
 */
async function timed<T>(name: string, url: string, init: RequestInit, body: Body,
  onTranscript?: (text: string) => void): Promise<T> {
  const collect = timingEnabled(), id = newRequestId(), started = timingNow(), context = timingContext();
  const headers = new Headers(init.headers);
  if (collect) {
    headers.set("X-Client-Request-Id", id);
    headers.set("X-Page-Id", context.page_id!);
    if (context.interaction_id) headers.set("X-Interaction-Id", context.interaction_id);
  }
  const uploadBytes = collect ? init.body instanceof Blob ? init.body.size :
    typeof init.body === "string" ? new TextEncoder().encode(init.body).length : undefined : undefined;
  const base = { type: "request" as const, name, client_request_id: id || undefined,
    purpose: headers.get("X-Speech-Purpose") === "filler" ? "filler" as const : name === "speech" ? "reply" as const : undefined,
    interaction_id: context.interaction_id, started_ms: started,
    ...(uploadBytes !== undefined ? { counts: { upload_bytes: uploadBytes } } : {}) };
  if (collect) logEvent({ ...base, type: "milestone", outcome: "request" });
  let response: Response;
  try {
    response = await fetch(url, { ...init, headers });
  } catch (cause) {
    const aborted = cause instanceof DOMException && cause.name === "AbortError";
    if (collect) logEvent({ ...base, outcome: aborted ? "aborted" : "network_error",
      error: cause instanceof Error ? cause.name : "unknown", durations: { request_ms: timingNow() - started } });
    if (aborted) throw cause;
    throw new NetworkFailure("request", id);
  }
  const headersAt = timingNow();
  const flag = response.headers.get("X-Timing-Enabled");
  if (flag !== null) configureTiming(flag === "true");
  const serverTiming = collect ? parseServerTiming(response.headers.get("Server-Timing")) : {};
  const requestId = response.headers.get("X-Request-Id") ?? undefined;
  let bodyMs = 0, parseMs = 0, downloadBytes = 0, parsing = false;
  const details = (outcome: string, status = response.status, reason?: string | null) => {
    if (!collect || !timingEnabled()) return;
    const durations: Record<string, number> = { request_ms: timingNow() - started,
      until_headers_ms: headersAt - started, body_ms: bodyMs, parse_ms: parseMs,
      ...resourceTimings(url, started) };
    // Residual until headers: combines network/proxy/browser delay; never label it pure network time.
    if (serverTiming.total !== undefined) durations.headers_residual_ms = Math.max(0, headersAt - started - serverTiming.total);
    logEvent({ ...base, request_id: requestId, status, outcome, server_timing: serverTiming,
      counts: { ...base.counts, download_bytes: downloadBytes }, durations,
      reason: reason ?? response.headers.get("X-Error-Reason") ?? response.headers.get("X-Speech-Status") ?? response.headers.get("X-Privacy-Status") ?? undefined });
  };
  let value: unknown;
  try {
    if (body === "audio-stream" && response.ok) {
      try {
        value = await audioEvents(response, onTranscript ?? (() => {}), count => { downloadBytes += count; },
          collect && timingEnabled() ? ms => { parseMs += ms; } : undefined);
      } finally {
        if (collect) bodyMs = Math.max(0, timingNow() - headersAt - parseMs);
      }
    } else if (collect && timingEnabled()) {
      const bytes = body === "none" && response.ok ? undefined : await response.arrayBuffer();
      bodyMs = timingNow() - headersAt;
      downloadBytes = bytes?.byteLength ?? 0;
      const parseStarted = timingNow();
      parsing = true;
      value = body === "blob" && response.ok ? new Blob([bytes!], { type: response.headers.get("Content-Type") ?? "" }) :
        bytes?.byteLength ? JSON.parse(new TextDecoder().decode(bytes)) : undefined;
      parseMs = timingNow() - parseStarted;
    } else {
      value = body === "none" && response.ok ? undefined : body === "blob" && response.ok ? await response.blob() : await response.json();
    }
  } catch (cause) {
    if (response.ok) {
      if (cause instanceof AssessmentError) {
        cause.clientRequestId = id;
        details("http_error", cause.status, cause.reason ?? cause.privacyStatus);
        throw cause;
      }
      details(parsing ? "parse_failed" : "body_failed");
      if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
      throw new NetworkFailure("response_body", id);
    }
  }
  if (!response.ok) {
    details("http_error");
    const detail = value && typeof value === "object" && "detail" in value && typeof value.detail === "string" ? value.detail : "";
    throw new AssessmentError(response.status, detail || "Request failed (" + response.status + ").",
      response.headers.get("X-Privacy-Status"), response.headers.get("X-Speech-Status"), response.headers.get("X-Error-Reason"), id);
  }
  details("ok");
  return value as T;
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

export async function getAssistantAudio(access: SessionAccess, revision: number, text: string, signal: AbortSignal,
  purpose: "reply" | "filler" = "reply"): Promise<AssistantAudio> {
  return timed("speech", `${base}/${access.id}/speech`, {
    method: "POST", signal,
    headers: { ...accessHeaders(access), "Content-Type": "application/json", "X-Speech-Purpose": purpose },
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

export async function sendAudioTurn(access: SessionAccess, revision: number, audio: Blob, signal?: AbortSignal,
  onTranscript?: (text: string) => void): Promise<ConversationTurn> {
  return timed("audio-turn", `${base}/${access.id}/audio-turn`, {
    method: "POST", signal,
    headers: { ...accessHeaders(access), Accept: "application/x-ndjson", "Content-Type": audio.type || "application/octet-stream",
      "X-Session-Revision": String(revision), "X-Command-Id": crypto.randomUUID() },
    body: audio,
  }, "audio-stream", onTranscript);
}
