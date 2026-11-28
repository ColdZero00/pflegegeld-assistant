# Set up the ElevenLabs assistant voice

ElevenLabs generates the assistant's spoken replies. Your laptop still transcribes microphone recordings locally with Whisper. OpenAI still supplies the interview reasoning. Each service has its own API key and usage allowance.

## 1. Create an ElevenLabs key

1. Sign in at [ElevenLabs](https://elevenlabs.io/app).
2. Open **Developers → API Keys → Create API Key**.
3. Give the key a name, such as `Pflegegeld laptop`, and allow **Text to Speech** access. Copy the secret key when it is shown.

The key is a password for your ElevenLabs account's API allowance. Put it only in the local `.env` file described below. Do not send it in chat, share it with testers, or put it in frontend code.

Official instructions: [create and use an ElevenLabs API key](https://elevenlabs.io/docs/help-center/technical/how-do-i-authorize-myself-using-an-api-key).

## 2. Choose the voice

Open **Voices** or the [Voice Library](https://elevenlabs.io/app/voice-library), listen to the previews, and add the voice you want to your library. Open that voice's menu/details and copy its **voice ID**. The voice ID selects the speaker; it is different from the secret API key. Pick a voice that sounds good in both German and English.

## 3. Update your existing `.env`

In the project folder, open **`.env`**. Keep the existing OpenAI, Privacy Filter and Whisper settings, and fill in the ElevenLabs entries. Add these lines if they are missing:

```dotenv
ELEVENLABS_API_KEY=paste_your_real_elevenlabs_key_here
ELEVENLABS_VOICE_ID=paste_your_chosen_voice_id_here
ELEVENLABS_MODEL=eleven_v4_turbo
```

Replace the two `paste_...` values. Keep `eleven_v4_turbo` exactly as shown. These are configuration lines, not terminal commands. The file is named `.env`, with no `.txt` extension. It is excluded from Git; `.env.example` is the shared template and contains no real keys.

## 4. Update dependencies and restart

From a PowerShell terminal in the project folder:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
```

Stop the running server/sharing terminal with **Ctrl+C**, then restart it so it loads the new `.env` settings. For the phone link:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-laptop.ps1 -Port 8010
```

Open the newly printed complete HTTPS invitation on your phone. A restart can change the link. Tap Start, allow audio playback if the browser asks, and answer the short opening question. The assistant waits for an affirmative reply before asking about care.

## What happens during playback

The server uses **Eleven v4 Turbo**, through ElevenLabs' Text to Dialogue WebSocket with `sync_alignment=true`. It sends the assistant's text through the local Privacy Filter before opening the external synthesis connection. The key stays on the server. User recordings and raw transcriptions are not sent to ElevenLabs.

Audio and character alignment are collected in RAM, returned as a WAV with timestamps, and played in the browser. Each letter fades from transparent to full color over a short interval, using the audio playback clock. Pausing the audio clock pauses the reveal. Growing lines stay centered; completed lines retain their position. Audio and playback state are released when the turn ends or is cancelled.

If ElevenLabs is not configured or generation fails, the application can use a local device voice or show text. Incomplete alignment, or a changed transcript such as `10` becoming `ten`, also triggers fallback so the app does not assign the wrong timestamps to text. That fallback uses approximate character timing; it is not ElevenLabs alignment. The configuration endpoint's `tts_available` flag checks configuration and installed components, not account credit, voice permission, model access or successful generation. A live generation is needed to verify those.

Filtered descriptions can still include sensitive care information. ElevenLabs receives filtered assistant text; provider processing/retention follows your ElevenLabs account settings. The application does not claim provider-side zero retention. The optional Cloudflare sharing link separately proxies browser traffic, including recordings before local filtering.

Technical references: [v4 Turbo model](https://elevenlabs.io/docs/overview/models/), [dialogue WebSocket and character alignment](https://elevenlabs.io/docs/eleven-api/guides/how-to/websockets/realtime-tdd), [WebSocket API](https://elevenlabs.io/docs/api-reference/text-to-dialogue/ttd-websocket).
