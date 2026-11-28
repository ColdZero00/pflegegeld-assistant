# Build and serve the complete app in this terminal. No global installation.
# -AiProfile local|hybrid|api overrides AI_PROFILE from .env for this run (see docs/13-ai-profiles.md).
param([ValidateSet('local', 'hybrid', 'api')][string]$AiProfile = '')
$ErrorActionPreference = 'Stop'
if ($AiProfile) { $env:AI_PROFILE = $AiProfile; Write-Host "AI profile: $AiProfile" }
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonExe = Join-Path $projectRoot 'backend\.venv\Scripts\python.exe'
$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
$previousPath = $env:PATH

if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw 'Create backend\.venv and install backend\requirements-dev.txt first; see README.md.'
}
if (-not $npmCommand) {
    $portableNode = Get-ChildItem -LiteralPath (Join-Path $projectRoot '.tools') -Directory -Filter 'node-*-win-x64' -ErrorAction SilentlyContinue |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'npm.cmd') } |
        Select-Object -First 1
    if (-not $portableNode) { throw 'Node.js 20+ with npm is required; see README.md.' }
    $env:PATH = $portableNode.FullName + ';' + $env:PATH
    $npmExe = Join-Path $portableNode.FullName 'npm.cmd'
} else { $npmExe = $npmCommand.Source }

try {
    & $npmExe --prefix (Join-Path $projectRoot 'frontend') run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed. Install frontend dependencies with npm ci first.' }
    Write-Host 'Open http://127.0.0.1:8000 . Press Ctrl+C to stop and clear temporary sessions.'
    # uvicorn logs to stderr; Windows PowerShell 5 would treat that as a fatal error under 'Stop'.
    $ErrorActionPreference = 'Continue'
    & $pythonExe -m uvicorn app.main:app --app-dir (Join-Path $projectRoot 'backend') --host 127.0.0.1 --port 8000 --no-access-log
} finally { $env:PATH = $previousPath }
