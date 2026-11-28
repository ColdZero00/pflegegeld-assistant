# Frontend (React + Vite + TypeScript)

The default screen in `src/AssessmentApp.tsx` is a minimal conversation: a green animated Start bubble, DE/EN switch, ElevenLabs v4 Turbo playback and centered letter subtitles, microphone auto-send or a text field, and section review with selective repetition. The opening waits for an affirmative reply. It requires the configured AI assistant and local backend privacy filtering. `useAudioRecorder.ts` records audio for local transcription on the backend; it does not require browser speech recognition. `useAssistantSpeech.ts` plays server-generated audio and uses its playback clock and character alignment for short letter fades. Local voices/text are the fallback. The developer page `/dev` adds the model/voice switch, per-question progress and timings. See [ElevenLabs setup](../docs/12-elevenlabs-voice.md).

See [the implementation guide](../docs/10-interview-implementation.md) for the current workflow and privacy setup.

## Screens and browser support

| URL | Screen | Requirements |
| --- | --- | --- |
| `/` | Current conversation | OpenAI and local backend Privacy Filter. Whisper enables microphone answers; ElevenLabs enables aligned assistant audio. |
| `/dev` | Same interview for developers | Model/voice switch (`ModelSwitch.tsx`), progress per question (`Progress.tsx`), timings (`DebugPanel.tsx`), technical notes. |

Use `?lang=en` or `?lang=de`, or the on-screen language switch. Switching language preserves recorded facts; original quoted answers are not translated. With invitation protection, retain the complete `#invite=...` fragment, including when adding query parameters.

The current screen uses `getUserMedia`/`MediaRecorder`. Microphone access requires permission and HTTPS or localhost. Supported recording formats are negotiated by the browser; typing remains available when recording is unsupported. Compatibility is not guaranteed on every device or embedded webview. No browser recognition language pack is required for this screen.

## Development and checks

Node 20+. From this directory, with the backend running on port 8000:

```powershell
npm ci
npm run dev        # http://localhost:5173, /api is proxied to the backend on :8000
npm run build      # type-check + production build into dist/
npm test           # mocked playback synchronization, local speech, and recorder lifecycle checks
```

For the one-server laptop demo, use [the hosting script](../README.md#start-stop-and-restart-on-windows) from the repository root; it builds the frontend before starting FastAPI.

## Current files

| File | Responsibility |
|---|---|
| `src/main.tsx` | Renders the interview; `/dev` turns on the developer panels. |
| `src/AssessmentApp.tsx` | Readiness, session snapshots, language switching, narration, recording and review. |
| `src/assessmentTypes.ts` | Mirrors `backend/app/assessment_models.py` plus conversation and synthesis response contracts. |
| `src/assessmentApi.ts` | Session requests, audio uploads, synthesis and PDF download. Adds invitation and session bearer headers. |
| `src/useAudioRecorder.ts` | In-memory capture, format negotiation, 90-second/8-MiB limits, optional silence finish and cancellation. |
| `src/useAssistantSpeech.ts` | User-gesture AudioContext unlock, cancellable fetch/decode/playback, audio-clock captions, 60-second preparation timeout and local/text fallback. |
| `src/WordSubtitles.tsx` | Measured line layout, centered visible prefixes and 120-ms letter-opacity fades. |
| `src/voiceCopy.ts`, `src/voice.css` | Bilingual copy, summaries, layout, bubble animations and reduced-motion support. |
| `src/useLocalSpeech.ts` | Local-only fallback playback and the structured form's optional on-device dictation. |
| `src/Chat.tsx`, `src/Summary.tsx`, `src/gehoert.css` | gehört chat: bubbles, activity cards with ✓/✎, microphone bar, summary sheet with PDF and sharing. |
| `src/DevShell.tsx`, `src/dev.css` | Developer page `/dev`: app in a phone frame with foldable panels. |
| `src/Progress.tsx` | User progress bar ("Question 3 of 8") and the developer progress tab. |

The legacy `App.tsx`, `api.ts`, `types.ts` and `useSpeech.ts` remain separate. Changes to legacy `types.ts` mirror `backend/app/schemas.py`, not the current assessment contracts.

Sessions, recordings, generated audio and transcripts are not written to localStorage or IndexedDB. Invitation access is read from the URL fragment and sent as `X-Demo-Access`; session tokens stay in memory and are sent as bearer headers. Closing or cancelling releases active recording/playback resources. Downloaded PDFs remain on the user's device.

Unit checks simulate browser audio and provider responses. They do not replace a live ElevenLabs generation or phone/browser microphone test. See [validation limits](../docs/10-interview-implementation.md#validation-and-remaining-scope).



Timing collection follows the backend's DEBUG_TIMING flag, supplied in hosted HTML before
JavaScript runs. Disabled clients do not collect or upload telemetry. Events use the shared
allowlist in shared/timing-vocabulary.json; text, audio, transcripts and DOM labels are never
included. See [timing logs](../docs/17-timing-logs.md). The old disk-based Q&A panel was removed.
