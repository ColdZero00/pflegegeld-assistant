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

From PowerShell in the project directory, run:

```powershell
.\scripts\start-laptop.ps1
```

If PowerShell reports that running scripts is disabled, start this local script with a policy exception for this process only:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-laptop.ps1
```

This command does not change the computer's persistent execution policy. An organization-enforced policy may still prevent it from running.

This command builds the frontend, creates a fresh invitation token in process memory, starts the backend on loopback with that token, verifies the access guard, and starts the tunnel. The backend process is hidden; the tunnel stays attached to the terminal. No token is placed in process command arguments or a configuration file.

When Cloudflare assigns the hostname, the script prints a complete link shaped like:

```text
https://random-name.trycloudflare.com#invite=temporary-invitation
```

Open the complete link on your phone, or send it to your intended testers. The invitation is an access capability, so share it only with those testers. It is unrelated to your OpenAI API key; never share your `.env` or API key. The browser uses the fragment value to authorize app requests. A fragment is not part of the initial HTTP request URL, but the app sends the invitation in its access header when making API requests.

The phone can be on Wi-Fi or mobile data. Allow microphone permission when asked. Browser recording requires HTTPS or a local secure context: a bare `http://192.168...:8000` laptop address may display the page but will not reliably enable a phone's microphone. The HTTPS tunnel supplies that secure page context. It does not guarantee microphone support in every browser, embedded webview, or device.

Keep the terminal open and laptop awake. Press **Ctrl+C** in this terminal to stop sharing and the backend started by the script. Closing the terminal or stopping the laptop also ends availability. Each new run creates a new token and usually a new hostname, so share the newly printed invitation. Temporary sessions end when the server stops; downloaded PDFs remain on users' devices.

## Existing local app or another port

`start-laptop.ps1` refuses to reuse or stop another process already on its port. Stop your existing app with Ctrl+C, or choose a different port:

```powershell
.\scripts\start-laptop.ps1 -Port 8010
```

For an already-running backend with `DEMO_ACCESS_TOKEN` protection enabled, you can run only the tunnel:

```powershell
.\scripts\share-local.ps1 -Port 8000
```

This helper refuses to expose an app whose configuration API is accessible without an invitation. If `DEMO_ACCESS_TOKEN` is set in the current terminal and matches the backend, it prints the complete invitation. Otherwise append `#invite=` and your configured demo token manually. The helper does not read `.env` to retrieve secrets.

Stopping `share-local.ps1` closes only its tunnel; it does not stop a server launched elsewhere. `start-laptop.ps1` stops only its own backend child during cleanup.

## Connection behavior

The helpers use Cloudflare's `http2` transport by default, which avoids reliance on outbound UDP. You can let Cloudflare choose its transport instead:

```powershell
.\scripts\start-laptop.ps1 -Protocol auto
```

Cloudflare Quick Tunnels need no account or domain and are intended for testing. They have no uptime guarantee, their hostname changes, and they do not support SSE. The current assessment uses ordinary requests and polling, so it does not require SSE. A stable production address needs a separate hosting/tunnel arrangement.

The scripts do not write traffic or tunnel output to log files or enable debug header logging. This does not define Cloudflare's own processing or retention. Local speech recognition and filtering happen on your laptop after requests arrive; filtered descriptions alone are forwarded to the conversational provider by the app.

References: [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/), [cloudflared downloads](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/), [transport parameters](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/run-parameters/), [browser microphone secure contexts](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia).
