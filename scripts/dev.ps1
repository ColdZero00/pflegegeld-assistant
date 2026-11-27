# Windows: starts backend and frontend in two new terminals. Run from the repo root: .\scripts\dev.ps1
Start-Process powershell -ArgumentList '-NoExit','-Command','cd backend; if (!(Test-Path .venv)) { python -m venv .venv; .\.venv\Scripts\pip install -r requirements-dev.txt }; .\.venv\Scripts\uvicorn app.main:app --reload --port 8000'
Start-Process powershell -ArgumentList '-NoExit','-Command','cd frontend; if (!(Test-Path node_modules)) { npm install }; npm run dev'
Write-Host "Backend: http://localhost:8000/docs  Frontend: http://localhost:5173"
