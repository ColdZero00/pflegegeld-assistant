# Challenge 01: Smart Campus Room Assistant (ideas)

## Core concept: "RoomSense", an honest room status

Each room gets a board at the door. It knows whether people are inside (privacy-preserving, no camera), compares that with the booking system, and acts on it.

### The one scenario to demo end-to-end (ghost booking → freed → used)
1. Z.1.09 is booked 10:00–12:00; the radar detects **0 people** at 10:10.
2. The door screen shows: *"Booked, but empty. Releasing in 5:00 unless someone checks in."* (big "I'm here" button)
3. Nobody taps → the room is released → the live floor map flips Z.1.09 to **free**.
4. A student asks the map (or the board by voice) *"free room for 4 near Z.1?"* → gets Z.1.09.
5. They walk in → radar detects presence → board shows *"Welcome. Free until 12:00"* + check-in.

This covers both "find free rooms" and "ghost bookings" and is fully demoable with one real board plus 4 simulated rooms.

## Feature menu

**MVP (must have)**
- Presence / people count from the radar (or mic activity as fallback) → occupied / free / ghost.
- Door UI on the touch display (LVGL): status, current/next booking, check-in, release.
- Auto-release rule for ghost bookings, with a grace countdown.
- Backend (FastAPI + SQLite): rooms, bookings, live state; MQTT or HTTP from the board.
- Web floor map like the slide (occupied / ghost / free) with simulated rooms.

**Strong extras**
- On-device ML on the NPU: people *count* (0 / 1 / 2–5 / 6+) instead of just presence, trained in DEEPCRAFT Studio.
- Voice keyword on the board: "Is this room free?", "Extend", "Release".
- Room-finder chat (LLM over live state): "quiet room for 3 people until 14:00".
- Room quality: noise level / air (if sensors present) → "good for studying" tag.
- Utilisation analytics: ghost-booking rate per room/week, freed hours → "X hours returned to students".

**Lost items (stretch; be honest in the pitch)**
- Touch flow: "Found something?" → category + photo from phone via QR → listed on the map with the room pin (the circle on the slide).
- "Left behind?" nudge: when the last person leaves and the session ends, the screen flashes *"Check your seat: charger? bottle?"*. Cheap, demoable, and it prevents losses.
- Advanced: with a camera, before/after desk diff. Only if a camera is available and time allows.

## Architecture

```
[PSOC Edge E84] radar/mic → NPU model → state ──MQTT/HTTP──► [FastAPI + SQLite]
   └─ LVGL door UI (check-in / release)                        │  booking sim + rules
                                                               ▼
                                [Web floor map + room-finder chat]  ◄── simulated rooms
```

## Day-1 checklist
- [ ] Which sensors are on the live-lab board? How do we access and flash it remotely?
- [ ] Build and flash a hello-world + Wi-Fi example from ModusToolbox.
- [ ] Get the radar presence example running (Infineon ships presence-detection code examples).
- [ ] Agree on the state JSON schema between board and backend.
