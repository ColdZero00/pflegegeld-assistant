// Mirrors backend/app/schemas.py. If you change one side, change the other (and tell the team).
export type CardStatus = "proposed" | "confirmed" | "removed";
export type Regularity = "regular" | "occasional";

export interface Card {
  id: string;
  activity_id: string;
  needs_help: boolean;
  regularity: Regularity;
  frequency_note?: string | null;
  source_quote: string;
  status: CardStatus;
}

export interface CalcLine { card_id: string; activity_id: string; label: string; hours: number; rule_id: string }
export interface AssessorNote { card_id: string; activity_id: string; label: string; text: string }

export interface Calculation {
  total_hours: number;
  level_range: number;
  pflegegeld_eur: number | null;
  next_threshold: number | null;
  margin_to_next: number | null;
  beyond_level_4: boolean;
  lines: CalcLine[];
  assessor_notes: AssessorNote[];
  ignored_unconfirmed: number;
  subsidy_hint: boolean;
  subsidy_conditions: string | null;
  rules_verified: boolean;
  disclaimer: string;
}

export interface Question { id: string; activity_ids: string[]; de: string; en: string }
export type VoiceAction = "confirm" | "remove" | "correction";
