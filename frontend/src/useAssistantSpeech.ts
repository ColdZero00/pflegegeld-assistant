import { useCallback, useEffect, useRef } from "react";
import { AssessmentError, getAssistantAudio } from "./assessmentApi";
import { logEvent, timingContext, timingNow } from "./debugLog";
import type { AssistantAudio, Language, SessionAccess } from "./assessmentTypes";
import { useLocalSpeech } from "./useLocalSpeech";

export type SpeechMode = "elevenlabs" | "local" | "text";
export type SpeechIssue = "voice_plan" | "billing" | "access" | "unavailable";
export interface CaptionProgress { time: number; starts: number[]; ends: number[] }
interface SpeakOptions {
  access: SessionAccess | null;
  revision: number;
  remote: boolean;
  purpose?: "reply" | "filler";
  onText: (text: string) => void;
  onProgress: (progress: CaptionProgress) => void;
  onMode: (mode: SpeechMode) => void;
  onIssue?: (issue: SpeechIssue) => void;
}
interface Task {
  abort: AbortController;
  frame?: number;
  timer?: number;
  deadline?: number;
  source?: AudioBufferSourceNode;
  cancel: () => void;
}

/** Provider times remain relative to the audio, never to request/network time. */
export function validateAssistantAudio(value: AssistantAudio): void {
  const a = value?.alignment;
  if (typeof value?.text !== "string" || !value.text || value.text.length > 12000 || value.media_type !== "audio/wav" ||
      typeof value.audio_base64 !== "string" || value.audio_base64.length > 12 * 1024 * 1024 ||
      !Array.isArray(a?.characters) || !Array.isArray(a.character_start_times_seconds) || !Array.isArray(a.character_end_times_seconds) ||
      a.characters.join("") !== value.text || a.characters.length !== Array.from(value.text).length || a.characters.length !== a.character_start_times_seconds.length ||
      a.characters.length !== a.character_end_times_seconds.length || a.characters.some((c) => typeof c !== "string" || Array.from(c).length !== 1)) {
    throw new Error("Invalid speech response");
  }
  let previous = 0;
  a.character_start_times_seconds.forEach((start, index) => {
    const end = a.character_end_times_seconds[index];
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < previous || end < start || end > 180) throw new Error("Invalid speech alignment");
    previous = start;
  });
}

export function useAssistantSpeech(lang: Language) {
  const local = useLocalSpeech(lang);
  const context = useRef<AudioContext | null>(null);
  const task = useRef<Task | null>(null);
  const sequence = useRef(0);

  const stop = useCallback(() => {
    sequence.current++;
    const active = task.current;
    task.current = null;
    if (active) {
      active.abort.abort();
      if (active.frame !== undefined) window.cancelAnimationFrame(active.frame);
      if (active.timer !== undefined) window.clearInterval(active.timer);
      if (active.deadline !== undefined) window.clearTimeout(active.deadline);
      if (active.source) {
        active.source.onended = null;
        try { active.source.stop(); } catch { /* It may already have ended. */ }
        active.source.disconnect();
      }
      active.cancel();
    }
    local.stop();
  }, [local.stop]);

  // Call directly from a user gesture, before awaiting session/network work.
  const unlock = useCallback(() => {
    try {
      const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!Ctor) return;
      if (!context.current || context.current.state === "closed") context.current = new Ctor();
      const audio = context.current;
      void audio.resume().catch(() => {});
      const silent = audio.createBufferSource();
      silent.buffer = audio.createBuffer(1, 1, audio.sampleRate);
      silent.connect(audio.destination);
      silent.onended = () => silent.disconnect();
      silent.start();
    } catch { /* A local voice/text remains available. */ }
  }, []);

  const speak = useCallback((original: string, options: SpeakOptions): Promise<SpeechMode | null> => {
    stop();
    const current = sequence.current;
    return new Promise((resolve) => {
      let settled = false;
      const interaction_id = timingContext().interaction_id;
      const record: typeof logEvent = event => logEvent({ ...event, interaction_id, purpose: options.purpose ?? "reply" });
      let playbackAt = 0;
      const announce = (mode: SpeechMode) => {
        playbackAt = timingNow();
        record({ type: "speech", name: "playback_start", interaction_id, outcome: mode });
        options.onMode(mode);
      };
      const active: Task = { abort: new AbortController(), cancel: () => settle(null, "cancelled") };
      const fresh = () => sequence.current === current && task.current === active && !active.abort.signal.aborted;
      const settle = (mode: SpeechMode | null, outcome = "ok") => {
        if (settled) return;
        settled = true;
        record({ type: "speech", name: mode ? "playback_end" : outcome === "cancelled" ? "playback_cancel" : "playback_failed",
          interaction_id, outcome: mode ?? outcome,
          durations: { playback_ms: playbackAt ? timingNow() - playbackAt : 0 } });
        if (active.frame !== undefined) window.cancelAnimationFrame(active.frame);
        if (active.timer !== undefined) window.clearInterval(active.timer);
        if (active.deadline !== undefined) window.clearTimeout(active.deadline);
        if (active.source) { active.source.onended = null; active.source.disconnect(); }
        if (task.current === active) task.current = null;
        resolve(mode);
      };
      task.current = active;
      let spokenText = original;
      const fallback = async () => {
        if (!fresh()) return;
        options.onText(spokenText);
        const characters = Array.from(spokenText);
        // Local voices expose word starts rather than character alignments.
        // Reveal each word's letters briefly between those events.
        const starts = characters.map((_, index) => index * .028);
        const ends = starts.map((start) => start + .1);
        let clock = 0;
        const words = [...spokenText.matchAll(/\S+/g)];
        let localStarted = false;
        const spoken = local.speak(spokenText, { onWord: (index) => {
          if (!fresh()) return;
          if (!localStarted) { localStarted = true; announce("local"); }
          const match = words[index];
          if (!match) return;
          const before = Array.from(spokenText.slice(0, match.index)).length;
          clock = Math.max(clock, before * .028);
          options.onProgress({ time: clock, starts, ends });
          if (active.timer === undefined) active.timer = window.setInterval(() => {
            if (!fresh()) return;
            clock = Math.min(characters.length * .028 + .1, clock + .028);
            options.onProgress({ time: clock, starts, ends });
          }, 28);
        } });
        const completed = await spoken;
        if (!fresh()) return;
        if (active.timer !== undefined) { window.clearInterval(active.timer); active.timer = undefined; }
        if (completed) {
          options.onProgress({ time: starts.length * .028 + .1, starts, ends });
          settle("local"); return;
        }
        announce("text");
        clock = 0;
        options.onProgress({ time: clock, starts, ends });
        active.timer = window.setInterval(() => {
          if (!fresh()) return;
          clock += .028;
          options.onProgress({ time: clock, starts, ends });
          if (clock >= characters.length * .028 + .1) settle("text");
        }, 28);
      };

      void (async () => {
        if (options.remote && options.access && context.current) {
          let expired = false;
          try {
            const prepare = async () => {
              const result = await getAssistantAudio(options.access!, options.revision, original, active.abort.signal, options.purpose);
              if (!fresh() || expired) return null;
              const validationStarted = timingNow();
              validateAssistantAudio(result);
              const base64Started = timingNow();
              const bytes = Uint8Array.from(atob(result.audio_base64), (character) => character.charCodeAt(0));
              const decodeStarted = timingNow();
              const audio = context.current!;
              const buffer = await audio.decodeAudioData(bytes.buffer);
              record({ type: "speech", name: "decode", interaction_id,
                durations: { validation_ms: base64Started - validationStarted, base64_ms: decodeStarted - base64Started,
                  decode_ms: timingNow() - decodeStarted },
                counts: { audio_bytes: bytes.length } });
              if (!fresh() || expired) return null;
              const resumeStarted = timingNow();
              await audio.resume();
              record({ type: "speech", name: "decode", interaction_id, durations: { audio_resume_ms: timingNow() - resumeStarted } });
              if (!fresh() || expired) return null;
              return { result, audio, buffer };
            };
            const deadline = new Promise<never>((_, reject) => {
              active.deadline = window.setTimeout(() => {
                if (!fresh()) return;
                expired = true;
                active.abort.abort();
                // The expired request stays aborted; the same narration task
                // may still complete through its local backup.
                active.abort = new AbortController();
                reject(new Error("Speech preparation timed out"));
              }, 60_000);
            });
            const prepared = await Promise.race([prepare(), deadline]);
            if (active.deadline !== undefined) { window.clearTimeout(active.deadline); active.deadline = undefined; }
            if (!fresh() || !prepared) return;
            const { result, audio, buffer } = prepared;
            spokenText = result.text;
            if (audio.state !== "running") throw new Error("Audio is suspended");
            const starts = result.alignment.character_start_times_seconds;
            const ends = result.alignment.character_end_times_seconds;
            if (!Number.isFinite(buffer.duration) || buffer.duration <= 0 || buffer.duration > 180 || ends.some((end) => end > buffer.duration + .25)) throw new Error("Invalid audio duration");
            const source = audio.createBufferSource();
            source.buffer = buffer; source.connect(audio.destination); active.source = source;
            const began = audio.currentTime;
            options.onText(spokenText);
            options.onProgress({ time: 0, starts, ends });
            const tick = () => {
              if (!fresh()) return;
              const time = Math.min(buffer.duration, Math.max(0, audio.currentTime - began));
              options.onProgress({ time, starts, ends });
              active.frame = window.requestAnimationFrame(tick);
            };
            source.onended = () => {
              if (!fresh()) return;
              options.onProgress({ time: Math.max(buffer.duration, ...ends) + .12, starts, ends });
              settle("elevenlabs");
            };
            source.start(); announce("elevenlabs"); active.frame = window.requestAnimationFrame(tick);
            return;
          } catch (cause) {
            if (active.deadline !== undefined) { window.clearTimeout(active.deadline); active.deadline = undefined; }
            if (!fresh()) return;
            const status = cause instanceof AssessmentError ? cause.speechStatus : null;
            // Why the local backup voice is used instead of ElevenLabs.
            record({ type: "speech", name: "elevenlabs_fallback",
              interaction_id,
              outcome: status ?? (expired ? "timeout" : cause instanceof Error ? cause.name : "unknown"),
              status: cause instanceof AssessmentError ? cause.status : undefined });
            options.onIssue?.(status === "voice_plan" || status === "billing" || status === "access" ? status : "unavailable");
            if (active.source) {
              active.source.onended = null;
              try { active.source.stop(); } catch { /* Playback may not have started. */ }
              active.source.disconnect(); active.source = undefined;
            }
          }
        }
        await fallback();
      })().catch(() => { if (fresh()) settle(null, "failed"); });
    });
  }, [local.speak, stop]);

  useEffect(() => () => { stop(); const audio = context.current; context.current = null; if (audio) void audio.close().catch(() => {}); }, [stop]);
  return { speak, stop, unlock };
}
