# Challenge analysis

## Challenge 01 — Infineon: Smart Campus Room Assistant

**Problem:** students and staff can't find free rooms, ghost bookings (booked but empty) block rooms, and items get lost.
**Build:** an interactive assistant on the Infineon PSOC™ Edge E84 board.
**Show:** one practical scenario working end-to-end, demonstrated with the board.
**Constraints/hints:** live lab with remote hardware; simulated signals are explicitly OK.

The board: PSOC Edge E84 = Cortex-M55 + Ethos-U55 NPU (edge ML) + Cortex-M33, Wi-Fi/BT, touch display on the eval kit. The AI kit variants usually carry a 60 GHz radar, digital mics, IMU and environmental sensors — **confirm on day 1 exactly what the live-lab board has.** Toolchain: ModusToolbox (C), DEEPCRAFT Studio for ML models, LVGL for the display UI.

**Strengths**
- Narrow, concrete brief: no time lost choosing a domain.
- Sponsor track, probably fewer competing teams; a working hardware demo stands out on stage.
- Strong ML fit: privacy-preserving people counting (radar / audio) on an NPU is exactly the kind of thing Infineon wants to see.
- "Simulated signals OK" means the backend, dashboard and logic don't depend on the board.

**Risks**
- Embedded C + ModusToolbox learning curve; flashing and debugging on *remote* hardware is slow.
- Board time may be shared or rationed; a broken toolchain on Saturday morning can kill the project.
- "Lost items" is hard to do well with these sensors.
- Only one person can realistically work on firmware at a time.

## Challenge 02 — Uni Klagenfurt: The $15-an-Hour Expert

**Problem:** someone lacks the expertise for one professional task.
**Build:** a tool that takes them through *The task → Understand → Decide → Done*.
**Judged on:** a specific real task, a clear explanation for a non-expert, support for an informed decision, and a **verifiable outcome shown in the demo**.

**Strengths**
- Pure software: all 4 can work in parallel from hour 1 and the demo is fully in your control.
- Fits the team's Python/ML/LLM background directly.
- Huge freedom: you can pick a domain where one of you has insider knowledge.

**Risks**
- Open-ended: you can lose 3–5 hours choosing a domain. Timebox it.
- Probably the most crowded track; "LLM wrapper that explains a PDF" will be everywhere, including the slide's own rental-contract example. You need a sharp niche plus a **deterministic, checkable** result to stand out.
- Hallucination is the main credibility risk. "Verifiable" means rules, citations and numbers, not just LLM prose.

## Scoring (my estimate, 1–5, higher is better)

| Criterion | Weight | C01 Infineon | C02 $15/h |
|---|---|---|---|
| Fit with team skills (Python/ML) | 3 | 3 | 5 |
| Execution risk in 48h (5 = low risk) | 3 | 2 | 4 |
| Parallel work for 4 people | 2 | 3 | 5 |
| Differentiation / fewer competitors | 2 | 4 | 2 |
| Demo "wow" on stage | 2 | 5 | 3 |
| Real-world usefulness | 1 | 3 | 4 |
| **Weighted total** | | **40** | **52** |

## Recommendation

**Default to Challenge 02**, *unless* the answer to this is yes:

> Has at least one of Sergei / Pavel / Ibrahim already flashed and debugged an MCU in C (ModusToolbox, STM32CubeIDE, ESP-IDF or similar), **and** can we get guaranteed board time on Friday night?

If yes, Challenge 01 becomes the better bet: a smaller field, a sponsor prize, and a hardware demo that's memorable. Split the work 1 firmware / 1 edge-ML / 2 backend+dashboard, and use simulated signals as the safety net.

Either way, decide within **2 hours** of kickoff. For C02 that includes picking the domain (vote using `03-ideas-challenge-02.md`).
