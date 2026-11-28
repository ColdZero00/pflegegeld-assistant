export type Language = "de" | "en";
export type Localized = Record<Language, string>;
export type Ability = "independent" | "partial" | "dependent" | "unknown";
export type Frequency = "daily" | "weekly" | "occasional" | "not_applicable" | "unknown";
export type Source = "self" | "relative" | "caregiver" | "unknown";

export interface AssessmentQuestion {
  id: string;
  label: Localized;
  prompt: Localized;
  guidance: Localized;
  subtasks: string[];
}

export interface AssessmentSection {
  id: string;
  title: Localized;
  questions: AssessmentQuestion[];
}

export interface Facts {
  ability?: Ability | null;
  physical_help?: boolean | null;
  guidance?: boolean | null;
  supervision?: boolean | null;
  frequency?: Frequency | null;
  reason?: string | null;
  source?: Source | null;
  source_quote?: string | null;
  notes?: string | null;
  aids?: string | null;
  unknown_reason?: string | null;
  tasks?: Record<string, Ability> | null;
  diagnosed_dementia?: boolean | null;
}

export interface AssessmentAnswer {
  question_id: string;
  facts: Facts;
  status: "partial" | "pending_review" | "unknown" | "confirmed";
  confirmed: boolean;
}

export interface AssessmentSession {
  id: string;
  lang: Language;
  revision: number;
  phase: "awaiting_ready" | "interview" | "section_review" | "completed";
  section_id: string | null;
  question_id: string | null;
  sections: AssessmentSection[];
  answers: Record<string, AssessmentAnswer>;
  missing_fields: string[];
  expires_in_seconds: number;
  /** Who the interview is about; relation is a key such as "mother", never a name. */
  subject?: { kind: "self" | "other"; relation: string | null } | null;
  /** The assistant is asking who the answers are about after an inconsistency. */
  subject_check?: boolean;
  /** Server-owned FSM: one clarification per activity, including identity/helper checks. */
  interview_state: "subject" | "question" | "clarification" | "section_review" | "completed";
  clarification_used: boolean;
  active_prompt: Localized | null;
}

export interface SessionAccess {
  id: string;
  token: string;
}

export interface AssessmentConfig {
  sections: AssessmentSection[];
  realtime_available: boolean;
  assistant_available: boolean;
  privacy_filter_configured: boolean;
  speech_available: boolean;
  tts_available: boolean;
}

export interface AssistantAudio {
  audio_base64: string;
  media_type: "audio/wav";
  text: string;
  alignment: {
    characters: string[];
    character_start_times_seconds: number[];
    character_end_times_seconds: number[];
  };
}

export interface ConversationTurn {
  session: AssessmentSession;
  reply: string;
  redacted_text: string;
  privacy_redacted: boolean;
}

// Deterministic care-hours estimate (backend/app/assessment_rules.py). Never computed by AI.
export interface CareEstimate {
  total_hours: number;
  band: { id: "A" | "B" | "C" | "D"; label: string; levels: string };
  official_level: number;
  amount_eur: number | null;
  beyond_level_4: boolean;
  beyond_note: string | null;
  subsidy_possible: boolean;
  subsidy_text: string | null;
  thresholds: number[];
  lines: { question_id: string; activity_id: string; label: string; hours: number; source: string }[];
  notes: { question_id: string; label: string; kind: string; text: string }[];
  counted_questions: number;
  rules_verified: boolean;
  disclaimer: string;
}
