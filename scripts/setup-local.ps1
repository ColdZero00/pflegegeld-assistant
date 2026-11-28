<#
.SYNOPSIS
  One-time setup of everything for all three AI profiles (api / hybrid / local) on Windows.

.DESCRIPTION
  Run from the repository root in PowerShell:
      powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-local.ps1

  Steps (each is skipped when already done, so re-running is safe):
    1. Python venv + backend packages (dev, speech, privacy filter, Piper)
    2. Frontend packages (npm ci)
    3. Ollama (via winget) + local chat model (default qwen3:8b, ~5 GB)
    4. Whisper speech model (~145 MB), Piper voices (~120 MB), Privacy Filter (~2.8 GB)
    5. .env: created from .env.example if missing; empty model paths are filled in.
       Existing values (your API keys) are never overwritten.
  Total download: about 9 GB. Models land in .models\ (ignored by git).

.PARAMETER FastModel
  Small Ollama model for the fast answer path (default qwen3:1.7b).
.PARAMETER Model
  Ollama model for the local profile. qwen3:8b fits an 8 GB GPU (RTX 4070 laptop).
  Use qwen3:14b with 12 GB+ VRAM, or qwen2.5:7b-instruct as a faster alternative.

.PARAMETER SkipPrivacyFilter
  Skip the 2.8 GB filter. Then only AI_PROFILE=local can run the assistant.
#>
param(
    [string]$Model = 'qwen3:8b',
    [string]$FastModel = 'qwen3:1.7b',
    [switch]$SkipPrivacyFilter,
    [switch]$SkipOllama
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$venvPython = Join-Path $root 'backend\.venv\Scripts\python.exe'
$models = Join-Path $root '.models'

function Run {
    # Run a program; judge it by its exit code only. Windows PowerShell 5 would otherwise
    # turn harmless warnings on stderr (npm, pip, ollama progress) into fatal errors.
    # Plain function with $args so arguments like -m / -r are passed through unchanged.
    $file = $args[0]
    $rest = @($args | Select-Object -Skip 1)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $file @rest 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $previous }
    if ($LASTEXITCODE -ne 0) { throw "$file $($rest -join ' ') failed with exit code $LASTEXITCODE" }
}

function Step($text) { Write-Host ''; Write-Host "==> $text" -ForegroundColor Cyan }
function Done($text) { Write-Host "    $text" -ForegroundColor Green }

function Set-EnvValue([string]$Key, [string]$Value) {
    # Fill KEY=VALUE in .env only when the key is missing or empty; never overwrite.
    $envFile = Join-Path $root '.env'
    $lines = @(Get-Content -LiteralPath $envFile -Encoding UTF8)
    $index = -1
    for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match ('^\s*' + [regex]::Escape($Key) + '\s*=')) { $index = $i; break } }
    if ($index -ge 0) {
        $current = ($lines[$index] -split '=', 2)[1].Trim()
        if ($current) { Write-Host "    $Key already set, kept." ; return }
        $lines[$index] = "$Key=$Value"
    } else { $lines += "$Key=$Value" }
    Set-Content -LiteralPath $envFile -Value $lines -Encoding UTF8
    Done "$Key=$Value"
}

# ---------------------------------------------------------------- 1. Python
Step 'Python environment and backend packages'
if (-not (Test-Path -LiteralPath $venvPython)) {
    $python = Get-Command py -ErrorAction SilentlyContinue
    if ($python) { Run py -3 -m venv backend\.venv } else { Run python -m venv backend\.venv }
}
Run $venvPython -c "import sys; assert sys.version_info >= (3, 11), 'Python 3.11+ required'"
Run $venvPython -m pip install --upgrade pip --quiet
Run $venvPython -m pip install -r backend\requirements-dev.txt -r backend\requirements-speech.txt -r backend\requirements-local.txt --quiet
if (-not $SkipPrivacyFilter) { Run $venvPython -m pip install -r backend\requirements-privacy.txt --quiet }
Done 'Backend packages installed.'

# ---------------------------------------------------------------- 2. Frontend
Step 'Frontend packages'
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Node.js 20+ is required: https://nodejs.org (LTS), then re-run this script.' }
Run npm.cmd --prefix frontend ci --no-audit --no-fund
Done 'Frontend packages installed.'

# ---------------------------------------------------------------- 3. Ollama
if (-not $SkipOllama) {
    Step "Ollama and local chat model ($Model)"
    $ollama = (Get-Command ollama.exe -ErrorAction SilentlyContinue).Source
    if (-not $ollama) { $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe' }
    if (-not (Test-Path -LiteralPath $ollama)) {
        if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) { throw 'Install Ollama from https://ollama.com/download, then re-run.' }
        Run winget.exe install --id Ollama.Ollama --accept-source-agreements --accept-package-agreements --silent
        $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    }
    # The Ollama app starts a local server on 127.0.0.1:11434; start it if it is not running.
    try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/version' -TimeoutSec 3 | Out-Null }
    catch { Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden; Start-Sleep -Seconds 5 }
    Run $ollama pull $Model
    # Small model for the fast answer path (docs/20-fast-engine.md), about 1.4 GB.
    Run $ollama pull $FastModel
    # Keep models loaded between answers, so no answer waits for a model to load.
    [Environment]::SetEnvironmentVariable('OLLAMA_KEEP_ALIVE', '30m', 'User')
    Done "Ollama ready with $Model and $FastModel (it uses your NVIDIA GPU automatically)."
}

# ---------------------------------------------------------------- 3b. cloudflared (phone link)
Step 'cloudflared for the HTTPS phone link'
$hasTunnel = (Get-Command cloudflared.exe -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath (Join-Path $root '.tools\cloudflared.exe'))
if (-not $hasTunnel -and (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
    try { Run winget.exe install --id Cloudflare.cloudflared --accept-source-agreements --accept-package-agreements --silent; Done 'cloudflared installed (open a new terminal before start-laptop.ps1).' }
    catch { Write-Host '    cloudflared could not be installed; the phone link needs it (see docs/11-laptop-hosting.md).' -ForegroundColor Yellow }
} else { Done 'cloudflared available.' }

# ---------------------------------------------------------------- 4. Models
Step 'Local models (Whisper, Piper voices, Privacy Filter)'
# All models are public: never send a stored (possibly expired) Hugging Face login.
$env:HF_HUB_DISABLE_IMPLICIT_TOKEN = '1'
New-Item -ItemType Directory -Force -Path $models | Out-Null
$whisper = Join-Path $models 'faster-whisper-base'
if (-not (Test-Path -LiteralPath (Join-Path $whisper 'model.bin'))) { Run $venvPython scripts\setup_speech_model.py --directory $whisper }
$piper = Join-Path $models 'piper'
Run $venvPython scripts\setup_piper_voices.py --directory $piper
$filter = Join-Path $models 'privacy-filter'
if (-not $SkipPrivacyFilter -and -not (Test-Path -LiteralPath (Join-Path $filter 'original'))) {
    Run $venvPython scripts\setup_privacy_filter.py --directory $filter
}
Done 'Models downloaded.'

# ---------------------------------------------------------------- 5. .env
Step '.env configuration'
if (-not (Test-Path -LiteralPath (Join-Path $root '.env'))) { Copy-Item .env.example .env; Done 'Created .env from .env.example.' }
Set-EnvValue 'AI_PROFILE' 'local'
Set-EnvValue 'LOCAL_LLM_MODEL' $Model
Set-EnvValue 'SPEECH_MODEL_PATH' ($whisper -replace '\\', '/')
Set-EnvValue 'PIPER_VOICE_DE' ((Join-Path $piper 'de_DE-thorsten-medium.onnx') -replace '\\', '/')
Set-EnvValue 'PIPER_VOICE_EN' ((Join-Path $piper 'en_US-lessac-medium.onnx') -replace '\\', '/')
if (-not $SkipPrivacyFilter) { Set-EnvValue 'PRIVACY_FILTER_CHECKPOINT' ((Join-Path $filter 'original') -replace '\\', '/') }

Step 'Finished'
Write-Host '  Start locally:      .\scripts\run-local.ps1 -AiProfile local      (or hybrid / api)'
Write-Host '  Share with others:  .\scripts\start-laptop.ps1 -Port 8010 -AiProfile local'
Write-Host '  API profiles need keys in .env: OPENAI_API_KEY, ELEVENLABS_API_KEY + ELEVENLABS_VOICE_ID (or ANTHROPIC_API_KEY).'
Write-Host '  Check what is active: http://127.0.0.1:8000/api/health'
