# Build, host on loopback, and share a temporary HTTPS invitation. Ctrl+C stops both processes.
param(
    [ValidateRange(1024, 65535)][int]$Port = 8000,
    [ValidateSet('auto', 'http2', 'quic')][string]$Protocol = 'http2',
    # Overrides AI_PROFILE from .env for this run: local | hybrid | api (docs/13-ai-profiles.md).
    [ValidateSet('local', 'hybrid', 'api')][string]$AiProfile = ''
)
if ($AiProfile) { $env:AI_PROFILE = $AiProfile; Write-Host "AI profile: $AiProfile" }

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonExe = Join-Path $projectRoot 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    throw 'Create backend\.venv and install backend requirements first; see README.md.'
}
if (-not (Get-Command cloudflared.exe -CommandType Application -ErrorAction SilentlyContinue) -and
    -not (Get-Command cloudflared -CommandType Application -ErrorAction SilentlyContinue) -and
    -not (Test-Path -LiteralPath (Join-Path $projectRoot '.tools\cloudflared.exe') -PathType Leaf)) {
    throw 'Install cloudflared first; see docs\11-laptop-hosting.md.'
}

# Do not reuse, modify or stop another server that already owns this port.
$portProbe = New-Object System.Net.Sockets.TcpClient
try {
    try { $portProbe.Connect('127.0.0.1', $Port); $occupied = $true }
    catch { $occupied = $false }
} finally { $portProbe.Dispose() }
if ($occupied) { throw ('Port ' + $Port + ' is already in use. Stop the existing app, or choose -Port 8010.') }

$previousPath = $env:PATH
$previousInvite = [Environment]::GetEnvironmentVariable('DEMO_ACCESS_TOKEN', 'Process')
$backend = $null
$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
try {
    if ($npmCommand) { $npmExe = $npmCommand.Source }
    else {
        $portableNode = Get-ChildItem -LiteralPath (Join-Path $projectRoot '.tools') -Directory -Filter 'node-*-win-x64' -ErrorAction SilentlyContinue |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'npm.cmd') } | Select-Object -First 1
        if (-not $portableNode) { throw 'Node.js 20+ with npm is required; see README.md.' }
        $env:PATH = $portableNode.FullName + ';' + $env:PATH
        $npmExe = Join-Path $portableNode.FullName 'npm.cmd'
    }
    & $npmExe --prefix (Join-Path $projectRoot 'frontend') run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed. Install frontend dependencies with npm ci first.' }

    $randomBytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($randomBytes) } finally { $random.Dispose() }
    $env:DEMO_ACCESS_TOKEN = [Convert]::ToBase64String($randomBytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    $randomBytes = $null
    $backendDirectory = Join-Path $projectRoot 'backend'
    $arguments = @('-m', 'uvicorn', 'app.main:app', '--app-dir', ('"' + $backendDirectory + '"'), '--host', '127.0.0.1', '--port', $Port, '--no-access-log')
    $backend = Start-Process -FilePath $pythonExe -ArgumentList $arguments -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru

    $healthy = $false
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        if ($backend.HasExited) { throw 'The backend exited before startup. Check the local setup with .\scripts\run-local.ps1.' }
        try {
            $health = Invoke-RestMethod -Uri ('http://127.0.0.1:' + $Port + '/api/health') -TimeoutSec 1
            if ($health.status -eq 'ok') { $healthy = $true; break }
        } catch { }
        Start-Sleep -Milliseconds 250
    }
    if (-not $healthy) { throw 'The backend did not become ready. Check the local setup with .\scripts\run-local.ps1.' }
    Write-Host ('Laptop app ready on http://127.0.0.1:' + $Port + '. Starting the HTTPS invitation.')
    & (Join-Path $PSScriptRoot 'share-local.ps1') -Port $Port -Protocol $Protocol
} finally {
    # Only this script's child is stopped. No process-name or port-wide kills.
    if ($backend -and -not $backend.HasExited) { Stop-Process -Id $backend.Id -ErrorAction SilentlyContinue }
    $env:PATH = $previousPath
    if ($null -eq $previousInvite) { Remove-Item Env:\DEMO_ACCESS_TOKEN -ErrorAction SilentlyContinue }
    else { $env:DEMO_ACCESS_TOKEN = $previousInvite }
    $previousInvite = $null
}
