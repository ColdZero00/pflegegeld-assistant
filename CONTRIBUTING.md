# How we work

## Ownership (avoids merge conflicts)
| Area | Folder |
|---|---|
| Rules and domain | `rules/`, `backend/app/engine.py` |
| Backend and LLM | `backend/app/` |
| Frontend | `frontend/` |
| Voice, PDF, deploy, README | `frontend/src/useSpeech.ts`, `backend/app/report.py`, `README.md` |

## Git
- `main` must always run. Pull before you start: `git pull --rebase`.
- Small changes in your own folder: commit and push to `main` directly.
- Changes to the **contract** (`backend/app/schemas.py` <-> `frontend/src/types.ts`) or to `rules/`: open a short PR or tell the team in chat first.
- Never commit `.env` or API keys. Share keys via a password manager.
- Commit messages: imperative, short ("Add medication card", "Fix level threshold").

## Before you push
- Backend: `cd backend && pytest -q`
- Frontend: `cd frontend && npm run build`

## Freeze
Last 3 hours before submission: no new features, only fixes. Record the backup demo video before the freeze.
