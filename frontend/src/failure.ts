/**
 * Turn any failed request into one specific, user-facing failure kind.
 *
 * The backend sends a stable `X-Error-Reason` code (see AssessmentError in
 * backend/app/assessment.py). Older or upstream responses without a code are
 * classified by status. Duck typing keeps this module free of runtime imports.
 */
export type FailureKind =
  | "not_understood" | "no_speech" | "too_long" | "unsupported_audio" | "busy" | "speech_unavailable"
  | "connection" | "blocked" | "filter_unavailable" | "ai_limit" | "ai_unavailable"
  | "server_issue" | "stale" | "expired";

interface RequestFailure { status: number; message?: string; reason?: string | null; privacyStatus?: string | null }

const REASONS: Record<string, FailureKind> = {
  not_understood: "not_understood", no_speech: "no_speech", too_long: "too_long",
  unsupported_audio: "unsupported_audio", speech_busy: "busy", busy: "busy",
  speech_unavailable: "speech_unavailable", assistant_failed: "server_issue",
  ai_limit: "ai_limit", ai_unavailable: "ai_unavailable",
};

function isRequestFailure(cause: unknown): cause is RequestFailure {
  return typeof cause === "object" && cause !== null && typeof (cause as RequestFailure).status === "number";
}

export function classifyFailure(cause: unknown): FailureKind {
  if (!isRequestFailure(cause)) {
    // fetch() rejects with a TypeError when the server or network is unreachable.
    return cause instanceof TypeError ? "connection" : "server_issue";
  }
  const { status, reason, privacyStatus, message = "" } = cause;
  if ([401, 404, 410].includes(status)) return "expired";
  if (privacyStatus === "blocked") return "blocked";
  if (privacyStatus === "unavailable") return "filter_unavailable";
  if (reason && REASONS[reason]) return REASONS[reason];
  if (status === 409) return "stale";
  if (status === 503 && message.startsWith("The AI service")) return message.includes("usage or credit limit") ? "ai_limit" : "ai_unavailable";
  if (status === 413) return "too_long";
  if (status === 415) return "unsupported_audio";
  if (status === 429) return "busy";
  // A tunnel or proxy answers these when the backend itself cannot be reached.
  if (status === 502 || status === 504 || (status >= 520 && status <= 530)) return "connection";
  return "server_issue";
}

/** Failures after which the person should simply answer the same question again. */
export function repeatsQuestion(kind: FailureKind): boolean {
  return kind !== "stale" && kind !== "expired";
}

/** Failures caused by how the recording sounded, where a speaking tip helps. */
export function speakingTip(kind: FailureKind): "not_understood" | "no_speech" | null {
  return kind === "not_understood" || kind === "no_speech" ? kind : null;
}
