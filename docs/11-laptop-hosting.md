# Test the laptop-hosted app from a phone

The application runs on your laptop. A temporary HTTPS tunnel supplies a phone-friendly URL while FastAPI stays bound to `127.0.0.1`; no router port forwarding or inbound Windows firewall rule is needed. The laptop must stay awake, connected, and running for the link to work.

The public-link option uses **Cloudflare as a reverse proxy**. Browser traffic, including unfiltered recordings before local transcription, passes through Cloudflare. If raw audio must remain exclusively within infrastructure you control, use a separately configured direct HTTPS endpoint or private network.

## One-time prerequisites

1. Install the ordinary backend/frontend dependencies from the root README.
2. Configure the conversational assistant and local Privacy Filter as described in [the implementation guide](10-interview-implementation.md).
3. Install the server speech dependency and provision its local model using the speech setup instructions. The public link does not install or enable models automatically.
   For the assistant's ElevenLabs voice, also follow [ElevenLabs setup](12-elevenlabs-voice.md) and restart after updating `.env`.
4. Install the official `cloudflared` Windows executable. Download the 64-bit executable from [Cloudflare's downloads page](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/), then place it at `.tools/cloudflared.exe`, or make `cloudflared` available on your terminal's `PATH`.

The tunnel helper does not install software, create a Cloudflare account, or modify `.env`. The `.tools/` directory is ignored by Git.

## Start and share

After the one-time setup, open PowerShell or **Terminal → New Terminal** in VS Code. Run:

```powershell
cd "C:\Projects\Campus Compile Hackathon\pflegegeld-assistant"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-laptop.ps1 -Port 8010
```

Use your own checkout path if it differs. The command works whether or not the prompt displays `(.venv)`: it uses `backend/.venv/Scripts/python.exe` directly. Type/paste it as one line, without a trailing backslash. Port 8010 is the shared-demo example throughout this guide; the script defaults to 8000 when `-Port` is omitted.

If local PowerShell script execution is already allowed, the equivalent shorter command is:

```powershell
.\scripts\start-laptop.ps1 -Port 8010
```

The `-ExecutionPolicy Bypass` form changes policy for that PowerShell process only. It does not change the computer's persistent policy; an organization-enforced policy may still prevent it from running.

This command builds the frontend, creates a fresh invitation token in process memory, starts the backend on loopback with that token, verifies the access guard, and starts the tunnel. The backend process is hidden; the tunnel stays attached to the terminal. No token is placed in process command arguments or a configuration file.

When Cloudflare assigns the hostname, the script prints a complete link shaped like:

```text
https://random-name.trycloudflare.com#invite=temporary-invitation
```

Open the complete link on your phone, or send it to your intended testers. The invitation is an access capability, so share it only with those testers. It is unrelated to your OpenAI API key; never share your `.env` or API key. The browser uses the fragment value to authorize app requests. A fragment is not part of the initial HTTP request URL, but the app sends the invitation in its access header when making API requests.

The phone can be on Wi-Fi or mobile data. Allow microphone permission when asked. Browser recording requires HTTPS or a local secure context: a bare `http://192.168...:8000` laptop address may display the page but will not reliably enable a phone's microphone. The HTTPS tunnel supplies that secure page context. It does not guarantee microphone support in every browser, embedded webview, or device.

Keep the terminal open and laptop awake. Use **Ctrl+C in the launcher terminal** to stop the tunnel and run cleanup for its backend child. Closing the terminal or stopping the laptop ends availability too, but an abruptly interrupted launcher can leave a Python process behind; see recovery below. Each new run creates a new token and hostname, so share the newly printed invitation. Temporary sessions end when the server stops; downloaded PDFs remain on users' devices.

## Restart after editing `.env`

1. Save `.env` in the project root. Do not replace it with `.env.example` or put keys in terminal commands.
2. In the terminal running `start-laptop.ps1`, press **Ctrl+C** and wait for the prompt to return.
3. Run the same startup command again:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-laptop.ps1 -Port 8010
```

4. Open and share the **new complete invitation link**. The old hostname/invitation is not reused.

The backend reads `.env` itself at startup. VS Code's message about `python.terminal.useEnvFile` concerns terminal injection; enabling it is not required for the app to read its configuration. If you manually set the same variables in a terminal, those process variables override `.env`; use a fresh terminal if old values are masking your edits. Changing the file does not update an already-running server.

## Start again after a laptop reboot

Rebooting stops the server and tunnel, invalidates the old link and loses RAM-only interview sessions. The project does **not** install a Windows service, scheduled task or automatic startup entry.

After signing back in, open the project folder in PowerShell/VS Code and repeat the command in [Start and share](#start-and-share). You do not need to recreate `.env`, reinstall dependencies or redownload models after every reboot. Wait for a new HTTPS invitation, then open/share that link. A stable hostname or automatic startup would require a separate hosting/service setup.

## Port already in use or no visible terminal

The sharing script intentionally starts Python in a hidden window. Its visible controller is the PowerShell terminal that ran `start-laptop.ps1`. An instance launched by an earlier tool/session may have no terminal you can see. A virtual-environment prompt does not indicate whether a server is running.

First stop a visible launcher with Ctrl+C. If there is none, identify the listener before stopping anything. These read-only commands inspect port 8010:

```powershell
$listenerIds = Get-NetTCPConnection -LocalPort 8010 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique
foreach ($listenerId in $listenerIds) {
    $serverProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$listenerId"
    $serverProcess | Select-Object ProcessId, ParentProcessId, ExecutablePath, CommandLine
    Get-CimInstance Win32_Process -Filter "ProcessId=$($serverProcess.ParentProcessId)" |
        Select-Object ProcessId, ParentProcessId, ExecutablePath, CommandLine
}
```

For this app, expect `uvicorn app.main:app` and `--port 8010`. Check the executable/parent against this checkout's `backend/.venv` and launcher. On Windows the listening process can use the base Python executable while its parent belongs to the project virtual environment. If inspection is denied, use Windows Task Manager's Details view with the Command line column, or an elevated PowerShell terminal.

Only after verifying a PID belongs to this app, stop that specific process:

```powershell
Stop-Process -Id REPLACE_WITH_VERIFIED_PID
```

Replace the placeholder with the numeric PID you verified; do not paste it unchanged. Do not stop every Python/PowerShell process. If an old Cloudflare tunnel remains, identify its exact process in the same way: this project's `.tools/cloudflared.exe` (or your installed binary), with `tunnel --url http://127.0.0.1:8010`. Stop only that verified tunnel too. Then run the startup command again. A reboot also clears a leftover local server and requires starting/sharing a new link afterwards.

As a temporary alternative, choose an unused port, such as 8012. This does not stop the old server or its tunnel. The script's generic error may suggest 8010 even when 8010 is the busy port; choose a genuinely different port.

## Existing local app or another port

`start-laptop.ps1` refuses to reuse or stop another process already on its port. Stop your existing app with Ctrl+C, or choose a different port:

```powershell
.\scripts\start-laptop.ps1 -Port 8012
```

For an already-running backend with `DEMO_ACCESS_TOKEN` protection enabled, you can run only the tunnel:

```powershell
.\scripts\share-local.ps1 -Port 8010
```

This helper refuses to expose an app whose configuration API is accessible without an invitation. If `DEMO_ACCESS_TOKEN` is set in the current terminal and matches the backend, it prints the complete invitation. Otherwise append `#invite=` and your configured demo token manually. The helper does not read `.env` to retrieve secrets.

Stopping `share-local.ps1` closes only its tunnel; it does not stop a server launched elsewhere. `start-laptop.ps1` stops only its own backend child during cleanup.

## Connection behavior

The helpers use Cloudflare's `http2` transport by default, which avoids reliance on outbound UDP. You can let Cloudflare choose its transport instead:

```powershell
.\scripts\start-laptop.ps1 -Port 8010 -Protocol auto
```

Cloudflare Quick Tunnels need no account or domain and are intended for testing. They have no uptime guarantee, their hostname changes, and they do not support SSE. The current assessment uses ordinary requests and polling, so it does not require SSE. A stable production address needs a separate hosting/tunnel arrangement.

The scripts do not write traffic or tunnel output to log files or enable debug header logging. This does not define Cloudflare's own processing or retention. Local speech recognition and filtering happen on your laptop after requests arrive. Filtered care descriptions go to OpenAI for reasoning; locally filtered assistant text goes to ElevenLabs for speech. The browser calls our backend, not those providers directly. Cloudflare's lack of SSE support does not affect the backend-to-ElevenLabs WebSocket: browser playback receives an ordinary WAV/JSON response.

References: [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/), [cloudflared downloads](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/), [transport parameters](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/run-parameters/), [browser microphone secure contexts](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia).
