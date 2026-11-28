# Rules, questions and levels

How the interview turns confirmed answers into an estimated care need. Code: `backend/app/assessment_rules.py`. Data: `rules/einstv.yaml`. Sources: `rules/SOURCES.md`.

**Principle:** the estimate prepares families for the assessment visit. It is not a decision. Only plain code calculates, never an AI. Only answers the user confirmed in a section review count.

## The official levels (2026)

| Level | Care need per month | Amount | Extra condition |
|---|---|---|---|
| 1 | more than 65 h | 206.20 EUR | hours only |
| 2 | more than 95 h | 380.30 EUR | hours only |
| 3 | more than 120 h | 592.60 EUR | hours only |
| 4 | more than 160 h | 888.50 EUR | hours only |
| 5 | more than 180 h | 1,206.90 EUR | extraordinary care effort |
| 6 | more than 180 h | 1,685.40 EUR | unplannable care day and night, or permanent presence because of danger |
| 7 | more than 180 h | 2,214.80 EUR | no purposeful movement of all four limbs, or equivalent |

Source: oesterreich.gv.at, "Höhe des Pflegegeldes".

## Simplified bands shown to families

| Band | Hours/month | Official levels | Shown as |
|---|---|---|---|
| A | up to 65 | none | "Probably no Pflegegeld yet" |
| B | more than 65 to 120 | 1-2 | "Range of levels 1-2" |
| C | more than 120 to 180 | 3-4 | "Range of levels 3-4" plus the 24h-care subsidy hint |
| D | more than 180 | 4, 5-7 possible | "Range of level 4 and above" plus a note that only the assessment can confirm 5-7 |

The exact official level by hours and its amount are always printed in small print under the band. The lines at 120 h (the 24h-care subsidy becomes possible) and 180 h (special conditions start) are what change things for a family.

## The 8 questions

| # | Section | Question (id) | Sub-steps | Counts (EinstV) | Max |
|---|---|---|---|---|---|
| 1 | Personal care | Dressing (`dressing`) | choose / put on / take off | 20 h, § 1 Abs. 3 | 20 |
| 2 | Personal care | Washing (`body_care`) | washing / teeth / shower | 25 h, § 1 Abs. 4 | 25 |
| 3 | Personal care | Medication (`medication`) | organise / take | 3 h, § 1 Abs. 3 | 3 |
| 4 | Personal care | Toilet and incontinence (`toilet`) | use toilet -> 30 h; incontinence care -> 20 h | § 1 Abs. 3-4 | 50 |
| 5 | Everyday support | Meals (`meal_prep`) | prepare / kitchen safety -> 30 h; eating -> 30 h | § 1 Abs. 4 | 60 |
| 6 | Everyday support | Moving in the home, incl. nights (`moving_inside`) | get up / move around | 15 h, § 1 Abs. 3 | 15 |
| 7 | Everyday support | Household and errands (`shopping`) | errands, cleaning, laundry, heating, going out: 10 h each | § 2 Abs. 2-3 | 50 |
| 8 | Everyday support | Supervision and orientation (`supervision`) | stay safely alone + yes/no **medical** dementia finding -> +45 h | § 1 Abs. 6 | 45 |

The maximum is 268 h, so every band is reachable. Monthly hours = daily value x 30. The regulation itself states no conversion factor; a domain expert should confirm the x30.

## How an answer counts

| Confirmed answer | Hours | In app and report |
|---|---|---|
| Does it alone (`independent`) | 0 | "independent" |
| Help needed (`partial` or `dependent`), **daily** | full official value | counted, with the paragraph |
| Help only on some days (`occasional`) | 0 | yellow note "describe it at the visit" |
| Care activity (questions 1-6) with weekly help only | 0 | note "help not daily" |
| Household (question 7) with daily or weekly help | 10 h per sub-step that needs help | counted |
| Unknown | 0 | note "clarify before the visit" |
| Medical dementia finding = yes | +45 h | counted + note "bring the medical finding" |
| Help reported for toilet, meals or household but no part named | the main part only (toilet 30 h / cooking 30 h / errands 10 h) | note "describe every part at the visit" |

There are three reasons behind these rules:
- **No partial-help rule.** The EinstV has no partial-help rule, so the full fixed value applies when help is needed regularly. The assessor can still judge a case differently.
- **Care values are daily values.** For questions 1-6, help that isn't daily is noted, not counted.
- **The dementia supplement needs a medical finding.** The AI is told never to infer a diagnosis.

Not modelled (named in `rules/SOURCES.md`): catheter, tube and stoma care, enemas, commode, motivational talks (10 h), children's rules, and levels 5-7 conditions.

## Demo case (fictional)

`demo/case_maria.json`, used by the tests and by `scripts/render_sample_report.py`:

| Question | Answer | Hours |
|---|---|---|
| Dressing | partial help, only on some days | note |
| Washing | partial, daily | 25 |
| Medication | dependent, daily | 3 |
| Toilet | needs help getting up at night; no incontinence | 30 |
| Meals | cooking dependent, eats alone | 30 |
| Moving | partial, daily, gets up at night | 15 |
| Household | errands, cleaning, laundry, going out; heating no | 40 |
| Supervision | some supervision, **no** medical dementia finding | 0 |
| **Total** | | **143 h, band C, level 3** |

The story for the pitch: if the family forgets the toilet and night help, the estimate is 113 h, band B (levels 1-2). Below level 3 there is no 24h-care subsidy, and up to 800 EUR/month is at stake. One honest, complete answer moves the estimate across the line. The yellow "only on some days" card shows the tool does not inflate.

## Changing a rule

1. Edit `rules/einstv.yaml`, and add or update the row in `rules/SOURCES.md`.
2. Run `.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests`. `test_assessment_rules.py` locks the demo numbers.
3. If a demo number changes, update `demo/case_maria.json` and the expected values in the test together.
4. Set `meta.verified: true` only after a domain expert has checked every row.
