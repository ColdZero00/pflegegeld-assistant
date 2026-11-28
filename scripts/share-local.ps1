# Share an already running, access-protected local app through a temporary HTTPS tunnel.
param(
    [ValidateRange(1024, 65535)][int]$Port = 8000,
    [ValidateSet('auto', 'http2', 'quic')][string]$Protocol = 'http2'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$origin = 'http://127.0.0.1:' + $Port
$cloudflaredCommand = Get-Command cloudflared.exe -CommandType Application -ErrorAction SilentlyContinue
if (-not $cloudflaredCommand) { $cloudflaredCommand = Get-Command cloudflared -CommandType Application -ErrorAction SilentlyContinue }
if ($cloudflaredCommand) { $tunnelExecutable = $cloudflaredCommand.Source }
else {
    $tunnelExecutable = Join-Path $projectRoot '.tools\cloudflared.exe'
    if (-not (Test-Path -LiteralPath $tunnelExecutable -PathType Leaf)) {
        throw 'Install cloudflared, or put the official Windows executable at .tools\cloudflared.exe. See docs\11-laptop-hosting.md.'
    }
}

try { $health = Invoke-RestMethod -Uri ($origin + '/api/health') -TimeoutSec 5 }
catch { throw ('The app is not available at ' + $origin + '. Start the backend first.') }
if ($health.status -ne 'ok') { throw 'The local service did not return the expected app health response.' }

# Refuse accidental public access to the paid AI endpoints. Health is public,
# but an API request without an invite must be denied before sharing begins.
$accessStatus = 0
try { $accessStatus = [int](Invoke-WebRequest -Uri ($origin + '/api/assessment/config') -UseBasicParsing -TimeoutSec 5).StatusCode }
catch {
    if ($_.Exception.Response) { $accessStatus = [int]$_.Exception.Response.StatusCode }
    else { throw 'Could not verify the local app access guard.' }
}
if ($accessStatus -notin @(401, 403)) {
    throw 'Sharing requires DEMO_ACCESS_TOKEN protection. Use .\scripts\start-laptop.ps1, or configure the token and restart the backend.'
}

$invite = [Environment]::GetEnvironmentVariable('DEMO_ACCESS_TOKEN', 'Process')
if ($invite) {
    try { $null = Invoke-RestMethod -Uri ($origin + '/api/assessment/config') -Headers @{ 'X-Demo-Access' = $invite } -TimeoutSec 5 }
    catch { throw 'The process invite does not match the running backend. Restart with .\scripts\start-laptop.ps1.' }
}

Write-Host 'Starting a temporary HTTPS link through Cloudflare. Keep this terminal open; Ctrl+C stops sharing.'
Write-Host 'Cloudflare proxies browser traffic, including audio before local transcription and filtering.'
if (-not $invite) { Write-Host 'Append #invite=YOUR_DEMO_ACCESS_TOKEN to the printed URL before sharing it.' }

# Redirect streams in memory, not to log files. No token is passed as a process
# argument. Only the deliberately shared invitation URL includes the invite.
$startInfo = New-Object System.Diagnostics.ProcessStartInfo
$startInfo.FileName = $tunnelExecutable
$startInfo.Arguments = 'tunnel --url ' + $origin + ' --protocol ' + $Protocol + ' --loglevel info'
$startInfo.UseShellExecute = $false
$startInfo.CreateNoWindow = $true
$startInfo.RedirectStandardOutput = $true
$startInfo.RedirectStandardError = $true
foreach ($secretName in @('OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'ELEVENLABS_API_KEY', 'DEMO_ACCESS_TOKEN',
                          'TUNNEL_TOKEN', 'TUNNEL_TOKEN_FILE', 'TUNNEL_LOGFILE', 'TUNNEL_LOGDIRECTORY', 'TUNNEL_LOGLEVEL')) {
    $startInfo.EnvironmentVariables.Remove($secretName)
}
$tunnel = New-Object System.Diagnostics.Process
$tunnel.StartInfo = $startInfo
$printedUrl = $false
$tunnelStarted = $false

try {
    if (-not $tunnel.Start()) { throw 'Could not start cloudflared.' }
    $tunnelStarted = $true
    $streams = @($tunnel.StandardOutput, $tunnel.StandardError)
    $reads = @($streams[0].ReadLineAsync(), $streams[1].ReadLineAsync())
    while ($reads[0] -or $reads[1]) {
        foreach ($streamIndex in @(0, 1)) {
            $read = $reads[$streamIndex]
            if (-not $read -or -not $read.IsCompleted) { continue }
            $line = $read.GetAwaiter().GetResult()
            if ($null -eq $line) { $reads[$streamIndex] = $null; continue }
            if (-not $printedUrl -and $line -match 'https://[a-z0-9-]+\.trycloudflare\.com') {
                $link = $Matches[0]
                if ($invite) { $link += '#invite=' + [Uri]::EscapeDataString($invite) }
                Write-Host ''
                Write-Host ('Open on your phone or share with invited testers: ' + $link) -ForegroundColor Green
                Write-Host ''
                $printedUrl = $true
            } else {
                # cloudflared's default info-level transport messages are useful
                # for connectivity; never enable debug/header/body logging here.
                Write-Host $line
            }
            $reads[$streamIndex] = $streams[$streamIndex].ReadLineAsync()
        }
        if (-not $tunnel.HasExited) { Start-Sleep -Milliseconds 100 }
    }
    $tunnel.WaitForExit()
    if ($tunnel.ExitCode -ne 0) { throw 'cloudflared stopped with an error. Check the connection messages above.' }
} finally {
    if ($tunnelStarted -and -not $tunnel.HasExited) { $tunnel.Kill(); $tunnel.WaitForExit() }
    $tunnel.Dispose()
    $invite = $null
}
