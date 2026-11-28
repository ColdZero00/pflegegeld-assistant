import type { AssistantAudio, AssessmentConfig, CareEstimate, AssessmentSession, ConversationTurn, Facts, Language, SessionAccess, Source } from "./assessmentTypes";

const base = "/api/assessment";

export class AssessmentError extends Error {
  constructor(public status: number, message: string, public privacyStatus: string | null = null,
    public speechStatus: string | null = null, public reason: string | null = null) {
    super(message);
    this.name = "AssessmentError";
  }
}

async function checked(response: Response) {
  if (response.ok) return response;
  let detail = "";
  try {
    const body = await response.json();
    if (typeof body.detail === "string") detail = body.detail;
  } catch { /* An upstream error might not be JSON. */ }
  throw new AssessmentError(response.status, detail || `Request failed (${response.status}).`,
    response.headers.get("X-Privacy-Status"), response.headers.get("X-Speech-Status"), response.headers.get("X-Error-Reason"));
}

export function accessHeaders(access: SessionAccess): Record<string, string> {
  return { ...demoHeaders(), Authorization: `Bearer ${access.token}` };
}

export function demoHeaders(): Record<string, string> {
  const invite = new URLSearchParams(window.location.hash.slice(1)).get("invite");
  return invite ? { "X-Demo-Access": invite } : {};
}

export async function getAssessmentConfig(): Promise<AssessmentConfig> {
  return (await checked(await fetch(`${base}/config`, { headers: demoHeaders(), cache: "no-store" }))).json();
}

export async function getAssistantAudio(access: SessionAccess, revision: number, text: string, signal: AbortSignal): Promise<AssistantAudio> {
  return (await checked(await fetch(`${base}/${access.id}/speech`, {
    method: "POST", signal,
    headers: { ...accessHeaders(access), "Content-Type": "application/json" },
    body: JSON.stringify({ revision, text }),
  }))).json();
}

export async function startAssessment(lang: Language): Promise<{ access_token: string; session: AssessmentSession }> {
  return (await checked(await fetch(`${base}/start`, {
    method: "POST", headers: { ...demoHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ lang, consent: true }),
  }))).json();
}

export async function getAssessment(access: SessionAccess): Promise<AssessmentSession> {
  return (await checked(await fetch(`${base}/${access.id}`, { headers: accessHeaders(access), cache: "no-store" }))).json();
}

async function command(access: SessionAccess, action: string, revision: number, fields: object = {}): Promise<AssessmentSession> {
  return (await checked(await fetch(`${base}/${access.id}/${action}`, {
    method: "POST", headers: { ...accessHeaders(access), "Content-Type": "application/json" },
    body: JSON.stringify({ revision, command_id: crypto.randomUUID(), ...fields }),
  }))).json();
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
  await checked(await fetch(`${base}/${access.id}`, { method: "DELETE", headers: accessHeaders(access), keepalive }));
}

export async function getAssessmentEstimate(access: SessionAccess): Promise<CareEstimate> {
  return (await checked(await fetch(`${base}/${access.id}/estimate`, { headers: accessHeaders(access), cache: "no-store" }))).json();
}

export async function downloadAssessmentReport(access: SessionAccess): Promise<void> {
  const response = await checked(await fetch(`${base}/${access.id}/report`, { headers: accessHeaders(access), cache: "no-store" }));
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "pflegebedarfsbericht.pdf";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function sendConversationTurn(access: SessionAccess, revision: number, text: string): Promise<ConversationTurn> {
  return (await checked(await fetch(`${base}/${access.id}/turn`, {
    method: "POST", headers: { ...accessHeaders(access), "Content-Type": "application/json" },
    body: JSON.stringify({ revision, command_id: crypto.randomUUID(), text }),
  }))).json();
}

export async function sendAudioTurn(access: SessionAccess, revision: number, audio: Blob, signal?: AbortSignal): Promise<ConversationTurn> {
  return (await checked(await fetch(`${base}/${access.id}/audio-turn`, {
    method: "POST", signal,
    headers: { ...accessHeaders(access), "Content-Type": audio.type || "application/octet-stream",
      "X-Session-Revision": String(revision), "X-Command-Id": crypto.randomUUID() },
    body: audio,
  }))).json();
}
