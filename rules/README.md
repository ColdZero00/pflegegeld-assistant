# Rules (domain owner edits here)

Owner: _TBD_

- `einstv.yaml`: activities with fixed monthly hours, group caps, level thresholds, Pflegegeld amounts, 24h-care subsidy conditions.
- `questions.yaml`: the 10 guided questions and which activities each one can create.
- `SOURCES.md`: one row per rule with the paragraph of the Einstufungsverordnung (EinstV) it comes from.

**Status: draft, not verified.** Set `meta.verified: true` only when every activity in `einstv.yaml` has a source row.

Workflow for a change: edit the YAML -> add/update the row in `SOURCES.md` -> run `cd backend && pytest -q` -> if a demo number changes, update `demo/persona_maria.json` and `backend/tests/test_api.py` together.

Open questions are listed in `einstv.yaml` under `meta.open_questions` and in `docs/08-mvp-review-notes.md`.
