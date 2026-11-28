# Backend (FastAPI)

The section-based interview uses the additive `assessment*.py` modules for validated RAM sessions and reviewed-facts PDF. `conversation.py` proposes facts through OpenAI after local filtering; `privacy_guard.py` enforces that boundary for both OpenAI and the legacy Anthropic paths. The structured interview runs without model assets or an API key. See [the implementation guide](../docs/10-interview-implementation.md) for setup, lifecycle and routes. Run a single worker for in-memory sessions.

Owner: _TBD_ · Python 3.11+

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
pytest -q
```

API docs while running: http://localhost:8000/docs

| File | What it does |
|---|---|
| `app/schemas.py` | **The contract.** Card, Calculation and request/response models. Mirror changes in `frontend/src/types.ts`. |
| `app/engine.py` | Rule engine. Pure code, reads `rules/einstv.yaml`. Only confirmed, regular cards count. **No LLM here.** |
| `app/llm.py` | LLM wrapper: extract cards from a sentence, explain a calculation. Mock mode without API key. |
| `app/privacy.py` | Removes phone / insurance numbers / e-mails before text reaches the LLM. |
| `app/voice_commands.py` | The three voice patterns: confirm / remove / correction. |
| `app/report.py` | Preparation summary PDF (reportlab). |
| `app/api.py` | HTTP endpoints under `/api`. |
| `app/main.py` | App setup; serves `frontend/dist` if it exists (one-process hosting). |
| `tests/` | `test_engine.py` (rules), `test_helpers.py` (privacy, voice), `test_api.py` (full demo flow). |

Rules: the LLM never calculates hours or decides a level. Any new endpoint that touches user text must call `privacy.redact` first.
