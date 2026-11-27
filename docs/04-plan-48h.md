# 48h plan

Fill in names once skills are known. Vlad is a natural fit for ML/LLM lead.

## Roles

| Role | Challenge 01 (Infineon) | Challenge 02 ($15/h) | Who |
|---|---|---|---|
| 1 | Firmware: ModusToolbox, sensors, LVGL door UI | Extraction + LLM pipeline (schema, prompts, citations) | |
| 2 | Edge ML: radar/mic people counting on the NPU | Rule engine + domain data (tables, checklists) + tests | |
| 3 | Backend: FastAPI, booking sim, rules, MQTT | Backend API + artifact generation (letters, PDF, .ics) | |
| 4 | Web floor map, room-finder chat, pitch + demo | Front end (Understand / Decide / Done screens), pitch + demo | |

## Timeline

| Block | Goal |
|---|---|
| **H0–2** | Decide the challenge (+ domain for C02). Repo, roles, interfaces (JSON schemas) agreed. |
| **H2–10** | Skeletons talking end-to-end with fake data. C01: hello-world on the board, sensor example running. |
| **H10–16** | Sleep in shifts. Never all four asleep at once. |
| **H16–28** | Core features real. C01: real presence → backend → map. C02: real document → correct result. |
| **H28** | **Feature freeze for the MVP scenario.** It must run start to finish. |
| **H28–38** | Extras from the idea list, polish, edge cases, and a test dataset of 3–5 demo documents or scenarios. |
| **H38–44** | Pitch deck, demo script, **record a backup demo video** (essential for remote hardware). |
| **H44–48** | Rehearse twice, timed. Buffer. |

## Rules
- Fake it at the interfaces, make it real at the core. Simulated data is fine everywhere except the thing you're showing off.
- One shared demo scenario drives all priorities: if a feature isn't in the demo, it's an extra.
- Commit often; tag a working demo build at H28 and H40.
