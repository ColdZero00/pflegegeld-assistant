> Historical team MVP specification, preserved from the original document. Its card/calculator demo and benefit figures are not a description or validation of the current default interview. For current behavior, setup and limits, see [implementation](10-interview-implementation.md), [hosting](11-laptop-hosting.md) and [ElevenLabs voice](12-elevenlabs-voice.md).

AAU AI Hackathon 2026 · University Challenge “The $15-an-Hour Expert”

*Principle: we don't decide anything. The assessor and the pension
insurance (PVA) decide. We make sure the assessor hears everything.*

# 1\. Problem in one case

Maria, 82, lives in Klagenfurt with dementia. Her daughter Anna cares
for her. On the day of the assessment visit Maria has a good day, and
Anna forgets to mention the night help and the medication. The care need
is recorded too low, so Maria lands in level 2 instead of the level 3
range. Below level 3, the family also cannot apply for the 24h-care
subsidy (up to €800/month).

  - \~506,000 people receive Pflegegeld in Austria; \~180,000
    applications per year (new + increase).

  - When the Chamber of Labour Salzburg takes cases to court, it wins
    72%.

  - Our tool helps families give a complete picture of the care they
    provide, before the visit.

# 2\. Flow

1.  The user opens the link and ticks consent.

2.  The assistant asks simple questions in German (e.g. “Does your
    mother need help getting dressed?”).

3.  The user answers by voice (or typing).

4.  Each answer becomes a card: activity, estimated hours, and the
    user's own sentence as source.

5.  The assistant reads the card back and asks: “Is that right?”

6.  The user confirms or corrects by voice: “Ja, stimmt.” → confirmed ·
    “Nein, nur zweimal pro Nacht.” → updated · “Das stimmt nicht,
    streichen.” → removed. Tapping works as a fallback.

7.  The rule engine adds up the hours of **confirmed cards only**, using
    the official reference values, and shows the estimate live.

8.  The user gets a plain-language explanation and a preparation summary
    (PDF): download or send by email.

# 3\. Features

  - Voice input + typing fallback

  - 10 guided questions

  - Live cards with voice confirm / edit / remove (buttons as fallback)

  - Nothing counts until the user confirms it

  - Hours counter + level bar with the level 3 range highlighted

  - Rule engine with official reference values (no AI math)

  - Plain-language explanation

  - Preparation summary (PDF): download or send by email, only on the
    user's request

  - Privacy filter (names, phone numbers, insurance numbers removed
    before the AI) + consent, no data stored

  - Always visible: “This is a preparation aid. The decision is made by
    the assessor and the PVA.”

  - Hosted link + README

**Not in MVP:** login, database, partial-help calculation, special rules
for levels 5–7 and children, appeal letter (legal advice), official
logos or government look.

*Team note: keep voice commands to three patterns (yes / correction /
remove). Open-ended voice editing is too unreliable for a live demo.*

# 4\. Rule engine (official reference values)

Source: Einstufungsverordnung (EinstV), Sozialministerium. If help is
needed, the activity counts with its fixed value.

|                                                                          |             |                 |
| ------------------------------------------------------------------------ | ----------- | --------------- |
| **Activity**                                                             | **Per day** | **Hours/month** |
| Getting dressed / undressed                                              | 2 × 20 min  | 20              |
| Daily body care (minimum)                                                | 2 × 25 min  | 25              |
| Preparing meals (minimum)                                                | 1 h         | 30              |
| Eating (minimum)                                                         | 1 h         | 30              |
| Toilet (minimum)                                                         | 4 × 15 min  | 30              |
| Cleaning after incontinence                                              | 4 × 10 min  | 20              |
| Taking medication                                                        | 6 min       | 3               |
| Moving inside the home                                                   | 30 min      | 15              |
| Auxiliary tasks (shopping, cleaning, laundry, heating, mobility outside) | fixed       | 10 each, max 50 |

|                           |                                       |                     |
| ------------------------- | ------------------------------------- | ------------------- |
| **Estimated hours/month** | **Level range**                       | **Pflegegeld 2026** |
| more than 65              | Level 1                               | €206.20             |
| more than 95              | Level 2                               | €380.30             |
| more than 120             | Level 3                               | €592.60             |
| more than 160             | Level 4                               | €888.50             |
| 180 and more              | Level 5+ possible, special conditions | contact an advisor  |

*To verify before the pitch: the auxiliary-task rule and whether night
help depends on frequency (check the EinstV PDF).*

# 5\. Wording: prepare, don't decide

|                                     |                                                                                                                                                 |
| ----------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| **Avoid**                           | **Use instead**                                                                                                                                 |
| “Your mother qualifies for level 3” | “Based on your answers, the estimated care need is about 123 hours/month, in the range of level 3. The final decision is made by the assessor.” |
| “Level 3 unlocks €800”              | “At level 3, you could apply for the 24h-care subsidy (up to €800/month).”                                                                      |
| “Correct level”                     | “A complete picture of the care you provide”                                                                                                    |
| “Calculates the level”              | “Estimates the care hours using the official reference values”                                                                                  |
| “Result: level 3”                   | “Preparation summary – estimated care need”                                                                                                     |

# 6\. Demo scenario (\~90 s)

**Start:** the interview is halfway through. Five cards are confirmed
(meal prep, body care, shopping, cleaning, laundry). Counter: 105 h,
level 2 range. The level 3 line at 120 h is visible.

## Step 1 – Night help

  - Assistant: “Braucht Ihre Mutter Hilfe, sich in der Wohnung zu
    bewegen – auch nachts?”

  - Anna: “Ja, sie steht nachts dreimal auf und ich muss sie zur
    Toilette begleiten.”

  - New card: Moving inside the home – 15 h/month, with Anna's sentence.
    Assistant: “Stimmt das so?”

## Step 2 – Voice correction

  - Anna: “Eigentlich meistens zweimal.” → card updates to “2× per
    night”; hours stay at 15 h (fixed value).

  - Anna: “Ja, stimmt.” → card turns green. Counter: 120 h, on the line
    but not over it, still level 2 range.

## Step 3 – Medication

  - Assistant: “Wer kümmert sich um ihre Medikamente?”

  - Anna: “Ich gebe ihr morgens und abends die Tabletten.” → card 3
    h/month → “Ja.”

  - Counter: 123 h, level 3 range. Banner: “At level 3 you could apply
    for the 24h-care subsidy (up to €800/month).”

## Step 4 – Honest uncertain case

  - Assistant: “Gibt es schlechte Tage?”

  - Anna: “Zwei-, dreimal die Woche kann sie sich nicht allein
    anziehen.”

  - Yellow card: Dressing – occasional help, not counted automatically.
    Mention this to the assessor.

## Step 5 – Result

  - “Based on your answers, the estimated care need is about 123
    hours/month, in the range of level 3. Night help and medication were
    missing before. Tell the assessor about the bad days. The final
    decision is made by the assessor.”

## Step 6 – Report by email

  - Anna: “Bericht per E-Mail senden.” → the summary goes to the jury
    addresses (entered before the pitch).

  - Presenter: “Check your inbox. That's what Anna takes to the
    assessor's visit.”

*Why it works on stage: the counter stops exactly at 120 h after the
correction (tension), medication pushes it over, and the yellow card
answers “doesn't this inflate claims?” before a judge asks.*

# 7\. Email to the jury (template)

**Subject:** Pflegegeld preparation summary – demo case Maria K.

Hello,

attached is the preparation summary created with the Pflegegeld
Assistant during our demo.

  - Estimated care need: about 123 hours/month (level 3 range)

  - Confirmed activities: 7, each with the family member's own statement

  - Note for the visit: occasional help with dressing on bad days (2–3×
    per week)

The estimate follows the official Einstufungsverordnung reference
values. It is a preparation aid, not a decision. The decision is made by
the assessor and the PVA.

Pflegegeld Assistant – AAU AI Hackathon 2026 · Live demo: \[link\] ·
Code: \[repo\]

# 8\. Risks and backups

  - Live audio fails in a noisy room → typing fallback + screen
    recording of the full demo.

  - Email lands in spam or doesn't send → test Saturday evening; show
    the PDF on screen as backup. Use a transactional email service with
    a verified sender.

  - Hosted link down → test from another device Saturday evening; README
    with local run steps.

  - Sensitive data → privacy filter, consent, no storage; in production
    an EU-hosted model.
