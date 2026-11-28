# Set up the ElevenLabs assistant voice

ElevenLabs generates the assistant's spoken replies. Your laptop still transcribes microphone recordings locally with Whisper. OpenAI still supplies the interview reasoning. Each service has its own API key and usage allowance.

## 1. Create an ElevenLabs key

1. Sign in at [ElevenLabs](https://elevenlabs.io/app).
2. Open **Developers → API Keys → Create API Key**.
3. Give the key a name, such as `Pflegegeld laptop`, and allow **Text to Speech** access, then create it. Copy the full secret immediately: it is only displayed once.

The key is a password for your ElevenLabs account's API allowance. Put it only in the local `.env` file described below. Do not send it in chat, share it with testers, or put it in frontend code.

Official instructions: [create and use an ElevenLabs API key](https://elevenlabs.io/docs/help-center/technical/how-do-i-authorize-myself-using-an-api-key).

## 2. Choose the voice

1. Open **Voices → Explore** or the [Voice Library](https://elevenlabs.io/app/voice-library).
2. Listen to the previews and add the voice you want to **My Voices**. Pick a voice that sounds good in both German and English.
3. In **My Voices**, find that voice, open **More actions (…) → Copy voice ID**. The voice ID selects the speaker; it is different from the secret API key. See [ElevenLabs' voice-ID instructions](https://elevenlabs.io/docs/help-center/technical/how-do-i-find-the-voice-id-of-my-voices-via-the-website-and-api).

**Check API eligibility before choosing a voice.** ElevenLabs' Free plan cannot use Voice Library voices through the API, even if you can preview or save them on the website. To use a community/library voice in this app, the account needs a plan that permits it; otherwise choose a voice whose API use is available to your current account. See [the Voice Library restriction](https://elevenlabs.io/docs/eleven-creative/voices/voice-library). A saved voice ID and a configured key do not prove that speech generation is allowed.

Our app selects v4 Turbo through its backend configuration. You do not have to select a model in the website's speech playground or create an ElevenLabs agent. You do not download an ElevenLabs speech model onto the laptop.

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

Save `.env`. In the terminal that is already running the server/sharing script, press **Ctrl+C** and wait for the prompt. Then restart from the project folder so the backend loads the new settings:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-laptop.ps1 -Port 8010
```

Open the newly printed complete HTTPS invitation on your phone; each new tunnel run changes the link and invitation. Tap Start, allow audio playback if the browser asks, and answer the short opening question. The assistant waits for an affirmative reply before asking about care.

If there is no visible server terminal or port 8010 is already in use, follow [port-conflict recovery](11-laptop-hosting.md#port-already-in-use-or-no-visible-terminal). After a laptop reboot, run the same startup command; the app does not start automatically. Reinstallation is not needed just to load new keys or restart.

## What happens during playback

The server uses **Eleven v4 Turbo**, through ElevenLabs' Text to Dialogue WebSocket with `sync_alignment=true`. It sends the assistant's text through the local Privacy Filter before opening the external synthesis connection. The key stays on the server. User recordings and raw transcriptions are not sent to ElevenLabs.

Audio and character alignment are collected in RAM and the full utterance is returned as a WAV with timestamps; audio is not streamed incrementally to the browser. Each letter fades from transparent to full color over 120 ms, using the AudioContext playback clock. Pausing that clock pauses the reveal. Growing lines stay centered; completed lines retain their position. Reduced-motion preferences disable the fades. Audio and playback state are released when the turn ends or is cancelled.

ElevenLabs may deliver a word's timing after sending several packets of its audio. The server assembles the timing segments separately from the audio packets and validates them against the completed clip. It does not reject a valid word merely because its timestamps extend past the small network packet that carries them.

If ElevenLabs is not configured or generation fails, the application can use a local device voice or show text. Incomplete alignment, or a changed transcript such as `10` becoming `ten`, also triggers fallback so the app does not assign the wrong timestamps to text. That fallback uses approximate character timing; it is not ElevenLabs alignment. The configuration endpoint's `tts_available` flag checks configuration and installed components, not account credit, voice permission, model access or successful generation. A live generation is needed to verify those.

Filtered descriptions can still include sensitive care information. ElevenLabs receives filtered assistant text; provider processing/retention follows your ElevenLabs account settings. The application does not claim provider-side zero retention. The optional Cloudflare sharing link separately proxies browser traffic, including recordings before local filtering.

## If you hear a backup voice or no voice

| Observation | What to check |
| --- | --- |
| Local backup voice / approximate caption timing | Fill the three ElevenLabs settings, keep the exact model ID above, and restart. Local Privacy Filter setup is also required. |
| “This ElevenLabs library voice requires a paid plan for API use” | The provider rejected this voice on the Free plan. Use an API-eligible voice for the account or a plan that supports the selected library voice. Previewing it on the website does not grant API access. |
| Payment or API credit message | ElevenLabs returned `payment_required` / insufficient credit. Check the account's plan and API allowance. The app uses local/text playback while this is unresolved. |
| Configuration appears correct but fallback continues | Check ElevenLabs API credit/limits, Text to Speech permission, the chosen voice's availability and v4 Turbo access in your account. A configuration flag alone does not make a live request. |
| Speech unavailable, letters appear as text | Browser audio may be unavailable/blocked, or both remote and local playback failed. Try opening the complete HTTPS invitation in a regular browser tab and tapping Start. Typing is still available. |
| Voice works but care answers fail with an AI usage-limit message | OpenAI reasoning and ElevenLabs speech have separate accounts/allowances. Replenishing ChatGPT's message quota does not resolve an OpenAI API limit. |

The backend bounds synthesis to 2,400 input characters, 90 seconds of PCM audio and a 45-second provider timeout, with two concurrent requests. It rejects incomplete/invalid alignment and text that fails the local output privacy check. The frontend has a 60-second preparation deadline and cancels stale fetch/decode results. Ending the conversation cancels narration. Language controls are disabled while requests, speech or recording are active; a language change then starts fresh narration in the chosen language. These protections are covered by mocked tests; live generation and phone/browser checks are separate validation steps.

The app reports known plan/payment/access failures beside the backup-voice notice using fixed bilingual messages. Provider bodies and credentials are not displayed. Server code changes require the normal restart; choosing a different voice also requires updating `ELEVENLABS_VOICE_ID` and restarting. A subscription change that keeps the same key/voice can be checked with another conversation attempt.

Technical references: [v4 Turbo model](https://elevenlabs.io/docs/overview/models/), [dialogue WebSocket and character alignment](https://elevenlabs.io/docs/eleven-api/guides/how-to/websockets/realtime-tdd), [WebSocket API](https://elevenlabs.io/docs/api-reference/text-to-dialogue/ttd-websocket).
