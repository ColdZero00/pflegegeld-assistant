# Frontend (React + Vite + TypeScript)

The default screen is the section-based interview in `src/AssessmentApp.tsx`, with its API/types, scoped styles and `useLocalSpeech.ts` hook. It supports structured forms without external AI. Optional conversational turns require local backend privacy filtering. Recognition requires verified on-device support; synthesis uses local voices only.

The original screen below is retained at `/?demo=legacy`. See [the implementation guide](../docs/10-interview-implementation.md) for the current workflow and privacy setup.

Owner: _TBD_ · Node 20+ · Chrome or Edge (browser speech recognition)

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, /api is proxied to the backend on :8000
npm run build      # type-check + production build into dist/
```

| File | What it does |
|---|---|
| `src/types.ts` | Mirror of `backend/app/schemas.py`. Keep in sync. |
| `src/api.ts` | All calls to the backend. |
| `src/useSpeech.ts` | Voice: browser speech-to-text + text-to-speech. Same signature if we swap in a server STT later. |
| `src/App.tsx` | Skeleton screen with the full loop. To be split into components. |
| `src/styles.css` | Minimal styles. |

## Original card demo TODO
- [ ] Split `App.tsx` into components (`QuestionPanel`, `CardList`, `HoursCounter`, `ResultPanel`)
- [ ] Read-back "Stimmt das so?" after each new card, then listen for yes / correction / remove
- [ ] Correction: send the corrected sentence to `/api/extract` and replace the card
- [ ] Human-readable activity labels (from the backend) instead of ids on cards
- [ ] Consent screen + always-visible disclaimer
- [ ] DE/EN texts, large type, mobile layout, typed fallback always visible
