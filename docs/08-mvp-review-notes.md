# Review notes on the team MVP doc (Pflegegeld_Assistant_MVP.docx)

> Historical review of the original card/calculator MVP, retained at `?demo=legacy`. The current default is a six-activity interview with reviewed-observations PDF and no hours/level calculation. Use [guide 10](10-interview-implementation.md) for implemented behavior; the domain-validation notes below have not been resolved by the voice/UI changes.

Overall: clear, well scoped, and the "prepare, don't decide" wording is exactly right. The flow, the three voice patterns and the yellow "occasional" card are good decisions. Items below need a fix or a check **before the pitch**.

## Must fix

1. **Demo arithmetic does not add up.** The five start cards (meal prep 30 + body care 25 + shopping 10 + cleaning 10 + laundry 10) sum to **85 h, not 105 h**. The repo persona adds a sixth card, "cleaning after incontinence" (20 h), which gives 105 -> 120 (night help) -> 123 (medication) exactly as in the script. Tests lock this in (`backend/tests/test_api.py`). If you prefer another start state, change `demo/persona_maria.json` and the test together.
2. **Dementia.** The persona has dementia, but the regulation has a supplement for this (a 2024 Hilfswerk sheet lists 45 h/month; check the current value in the EinstV). It is not modelled. With it, Maria would be far above 120 h and the demo tension disappears. Either keep the persona without a diagnosis (what the repo persona does) or model the supplement and rebuild the script.
3. **Night help mapping.** The 120 h -> 123 h tension depends on "night help" counting as "moving inside the home" with a fixed 15 h. Verify in the EinstV text how night care is treated and whether frequency matters. Same open question as in the doc's own "to verify" note.

## Should fix

4. **Level 5 threshold:** the official table says "more than 180 h" plus special conditions; the doc says "180 and more". The engine uses ">180".
5. **Subsidy wording:** keep "could apply", and add the conditions: round-the-clock care need (medical confirmation at levels 3 and 4) and a net income limit (2,500 EUR/month). Lower Austria has its own model for levels 1-2 with dementia. The rule file carries this text in `subsidy_24h`.
6. **Pitch numbers** (506,000 recipients, 180,000 applications, 72% court wins, "up to 800 EUR") need a second source each, or leave them off the slides.
7. **E-mail to the jury:** keep PDF download as the main path; e-mail is a stretch goal (sender verification, spam). Sending health-related content by e-mail needs explicit user action only (already in the doc).

## Changes vs. the earlier plan (docs/07)

- PDF with **reportlab** instead of WeasyPrint (WeasyPrint needs system libraries that are painful on Windows).
- **One-process hosting:** the backend serves the built frontend, so one hosted service is enough.
- **Mock mode** is built in, so the jury can run the app without an API key.

## Implemented from the doc

Rule engine on confirmed cards only; occasional help becomes an assessor note instead of hours; the three voice patterns (`voice_commands.py`); privacy filter before the LLM; 10 questions; preparation-summary PDF; "preparation aid" disclaimer on every result.
