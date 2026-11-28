# Commands: setup, run, phone, test

All commands are for Windows PowerShell, run from the project folder (for example `cd D:\Hackathon`). macOS/Linux: use `python3` and the `.venv/bin/...` paths instead.

## 1. One-time setup

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-local.ps1
```

This installs everything for all three AI profiles: Python and Node packages, Ollama + Qwen, Whisper, Piper voices, the Privacy Filter and `cloudflared` (for the phone link). The download is about 9 GB, and the script is safe to re-run.

Then put your keys in `.env` if you want the API profiles: `OPENAI_API_KEY`, `ELEVENLABS_API_KEY` + `ELEVENLABS_VOICE_ID`, and optionally `ANTHROPIC_API_KEY`. Never commit `.env`.

Quick setup without local models (rules, report and form work, no AI):

```powershell
python -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
npm --prefix frontend ci
```

## 2. Run on this laptop

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-local.ps1 -AiProfile local    # fully local
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-local.ps1 -AiProfile hybrid   # OpenAI chat + local speech
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-local.ps1 -AiProfile api      # everything via APIs
```

| Open | What |
|---|---|
| http://127.0.0.1:8000 | Voice conversation |
| http://127.0.0.1:8000/?demo=forms | Typed form (works without any AI) |
| http://127.0.0.1:8000/?demo=legacy | First card prototype |
| http://127.0.0.1:8000/api/health | Which profile and models are active |
| http://127.0.0.1:8000/docs | Interactive API docs |

Stop with **Ctrl+C**. To switch profiles, stop the server and start it again with another `-AiProfile`.

## 3. Use it from your phone (or let teammates test)

The phone needs **HTTPS** for the microphone, so a plain `http://<laptop-ip>:8000` will not work. Use the tunnel script:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-laptop.ps1 -Port 8010 -AiProfile local
```

Wait for the green line:

```text
Open on your phone or share with invited testers: https://<random-words>.trycloudflare.com#invite=<token>
```

**Open exactly that link on the phone,** including the `#invite=...` part, over mobile data or any Wi-Fi.
- **New link every run.** Each run creates a new address and invitation. Old links stop working.
- **Keep the laptop running.** It must stay awake and online, with that PowerShell window open. Ctrl+C stops sharing.
- **Mixing profiles works:** `-AiProfile local` keeps the AI on your laptop, while the phone is only the screen and microphone.
- **What passes through Cloudflare:** all traffic, including audio, and Cloudflare can see it. Fictional cases only.

Details and troubleshooting: [11-laptop-hosting.md](11-laptop-hosting.md).

## 4. Check and test

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests          # backend tests
npm --prefix frontend test                                             # frontend checks
npm --prefix frontend run build                                        # type check + build
.\backend\.venv\Scripts\python.exe scripts\render_sample_report.py      # sample PDF (fictional case) -> sample-report.pdf
.\backend\.venv\Scripts\python.exe scripts\diagnose_local_llm.py        # is Ollama/Qwen working? one fictional turn
.\backend\.venv\Scripts\python.exe scripts\diagnose_local_llm.py --question body_care --answer "Beim Waschen braucht sie keine Hilfe."
```

## 5. Common problems

| Symptom | Fix |
|---|---|
| "Start with the assistant" is greyed out | Check `/api/assessment/config`. For `api`/`hybrid`: the OpenAI key and Privacy Filter path must be set. For `local`: Ollama must be running (start the Ollama app) |
| Local answers take 10-20 s | Normal for `qwen3:8b` on a laptop GPU. The first turn after a start is slower because the model loads |
| "The assistant could not process this answer" | Run `diagnose_local_llm.py` with the same answer. It prints the raw model output and why it was rejected |
| `Port 8000 is already in use` | An old server is still running: close its window, or use `-Port 8010` |
| Red `NativeCommandError` lines when the server starts | Cosmetic in Windows PowerShell 5 (uvicorn logs to stderr). The server is running if you see `Uvicorn running on ...` |
| Phone shows "invitation required" | Open the full link including `#invite=...` from the newest run |
