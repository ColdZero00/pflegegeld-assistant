import { useCallback, useEffect, useRef, useState } from "react";

const MAX_BYTES = 8 * 1024 * 1024;
const MAX_DURATION_MS = 90_000;
const MIME_TYPES = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4", "audio/webm", "audio/ogg"];
type RecordingError = "" | "permission" | "unsupported" | "too_large" | "empty" | "failed";
interface Capture {
  recorder: MediaRecorder;
  stream: MediaStream;
  chunks: Blob[];
  bytes: number;
  done: boolean;
  stopping: boolean;
  context?: AudioContext;
  clock?: number;
  deadline?: number;
}

function release(capture: Capture) {
  window.clearInterval(capture.clock);
  window.clearTimeout(capture.deadline);
  capture.stream.getTracks().forEach((track) => { try { track.stop(); } catch { /* Already released. */ } });
  try { if (capture.context) void capture.context.close().catch(() => {}); } catch { /* Already closed. */ }
}

/** Pause after speech that ends and sends the answer (was 1.8 s). */
const SILENCE_MS = 1200;

/** Record locally into RAM, then upload only to the application's own backend. */
export function useAudioRecorder() {
  const available = Boolean(window.isSecureContext && typeof navigator.mediaDevices?.getUserMedia === "function" && typeof MediaRecorder !== "undefined");
  const availabilityReason = !window.isSecureContext ? "secure" : !available ? "unsupported" : null;
  const [recording, setRecording] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<RecordingError>("");
  const active = useRef<Capture | null>(null);
  const generation = useRef(0);

  const cancel = useCallback(() => {
    generation.current++;
    const capture = active.current;
    active.current = null;
    if (capture) {
      capture.done = true;
      capture.chunks = [];
      capture.recorder.ondataavailable = null;
      capture.recorder.onstop = null;
      capture.recorder.onerror = null;
      try { if (capture.recorder.state !== "inactive") capture.recorder.stop(); } catch { /* Already stopped. */ }
      release(capture);
    }
    setRecording(false); setStarting(false);
  }, []);

  const finish = useCallback(() => {
    const capture = active.current;
    if (!capture || capture.done || capture.stopping || capture.recorder.state === "inactive") return;
    capture.stopping = true;
    try { capture.recorder.stop(); }
    catch { cancel(); setError("failed"); }
  }, [cancel]);

  /** `idleMs`: stop quietly (nothing is sent) when no speech starts within this time; `onIdle` is then called. */
  const start = useCallback(async (onComplete: (blob: Blob) => void, options: { idleMs?: number; onIdle?: () => void } = {}) => {
    cancel(); setError("");
    if (!available) { setError("unsupported"); return; }
    const current = generation.current;
    setStarting(true);
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true }, video: false });
      if (current !== generation.current) { stream.getTracks().forEach((track) => track.stop()); return; }
      const mime = MIME_TYPES.find((type) => {
        try { return typeof MediaRecorder.isTypeSupported === "function" && MediaRecorder.isTypeSupported(type); }
        catch { return false; }
      });
      let recorder: MediaRecorder;
      try { recorder = mime ? new MediaRecorder(stream, { mimeType: mime, audioBitsPerSecond: 64000 }) : new MediaRecorder(stream); }
      catch {
        // Some browser encoders accept a container but reject bitrate options.
        recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      }
      const capture: Capture = { recorder, stream, chunks: [], bytes: 0, done: false, stopping: false };
      active.current = capture;
      const fail = (reason: RecordingError) => {
        if (current !== generation.current || capture.done) return;
        cancel(); setError(reason);
      };
      recorder.ondataavailable = (event) => {
        if (current !== generation.current || capture.done || !event.data.size) return;
        capture.bytes += event.data.size;
        if (capture.bytes > MAX_BYTES) { fail("too_large"); return; }
        capture.chunks.push(event.data);
      };
      recorder.onerror = () => fail("failed");
      recorder.onstop = () => {
        if (current !== generation.current || capture.done) return;
        capture.done = true;
        recorder.ondataavailable = null; recorder.onstop = null; recorder.onerror = null;
        if (active.current === capture) active.current = null;
        release(capture); setRecording(false); setStarting(false);
        const blob = new Blob(capture.chunks, { type: recorder.mimeType || capture.chunks[0]?.type || mime || "application/octet-stream" });
        capture.chunks = [];
        if (!blob.size) { setError("empty"); return; }
        try { onComplete(blob); } catch { setError("failed"); }
      };
      // A timeslice bounds the chunk retained before enforcing the byte limit.
      recorder.start(250);
      if (current !== generation.current || capture.done || active.current !== capture) return;
      setStarting(false); setRecording(true);
      capture.deadline = window.setTimeout(() => {
        if (current === generation.current && !capture.done && active.current === capture) finish();
      }, MAX_DURATION_MS);

      // Silence detection is optional. If Web Audio is unavailable, the stop
      // button and duration bound still provide the complete recording flow.
      try {
        const Audio = window.AudioContext || (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (Audio) {
          const context = new Audio();
          capture.context = context;
          const analyser = context.createAnalyser();
          analyser.fftSize = 1024;
          context.createMediaStreamSource(stream).connect(analyser);
          const data = new Float32Array(analyser.fftSize);
          let lastSpeech = 0;
          const opened = Date.now();
          void context.resume().catch(() => {});
          capture.clock = window.setInterval(() => {
            if (current !== generation.current || capture.done || recorder.state !== "recording") return;
            analyser.getFloatTimeDomainData(data);
            const rms = Math.sqrt(data.reduce((sum, sample) => sum + sample * sample, 0) / data.length);
            if (rms >= 0.018) lastSpeech = Date.now();
            else if (lastSpeech && Date.now() - lastSpeech >= SILENCE_MS) finish();
            else if (!lastSpeech && options.idleMs && Date.now() - opened >= options.idleMs) { cancel(); options.onIdle?.(); }
          }, 100);
        }
      } catch { /* Manual stop is available when optional silence detection fails. */ }
    } catch (cause) {
      stream?.getTracks().forEach((track) => track.stop());
      if (current !== generation.current) return;
      cancel();
      setError(cause instanceof DOMException && (cause.name === "NotAllowedError" || cause.name === "SecurityError") ? "permission" : "failed");
    }
  }, [available, cancel, finish]);

  useEffect(() => cancel, [cancel]);
  return { available, availabilityReason, recording, starting, error, start, finish, cancel };
}
