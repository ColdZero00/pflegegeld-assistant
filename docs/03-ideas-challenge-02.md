# Challenge 02: The $15-an-Hour Expert (ideas)

## How to win this track
1. **Narrow user + one task.** Not "legal helper", but "student checking whether their Kollektivvertrag pay is correct".
2. **A deterministic core.** The LLM extracts and explains; rules and numbers decide. Every claim links back to a clause or source.
3. **A verifiable "Done".** A concrete artifact: a number, a filled form, a letter ready to send, a pass/fail checklist with evidence.
4. **Avoid the slide's example** (rental contract). Many teams will build exactly that.
5. **Local angle:** Austrian / Carinthian specifics make it real and hard to copy.

## Generic pipeline (works for every idea below)

```
Upload / form ─► Parse (PDF/OCR) ─► LLM extraction to a typed schema (pydantic)
  ─► Rule engine (deterministic checks, thresholds, deadlines)
  ─► Understand: plain-language explanation, each point citing source text
  ─► Decide: 2–3 options with consequences, cost and risk
  ─► Done: generated artifact (letter / form fields / report) + "verified by" checklist
```
Stack: Python, FastAPI, pydantic, an LLM API with structured output, a simple React/Streamlit front end, pdfplumber/OCR.

## Candidate ideas (vote on these)

| # | User → task | Understand | Decide | Verifiable "Done" | Notes |
|---|---|---|---|---|---|
| A | **Employee/student → "Am I paid correctly?"** under the Austrian Kollektivvertrag | Parse payslip + contract → job group, years, hours | Underpaid? Claim back pay, ask HR, or ignore | Calculated gap in € vs. KV table + claim letter to the employer | Very concrete math, local, few teams will try it. Needs 1–2 KV tables encoded |
| B | **Worker/student → Arbeitnehmerveranlagung** (tax refund) | Which deductions apply (commuter allowance, work equipment, training costs) | Which deductions to claim; worth filing? | Estimated refund + exact FinanzOnline fields to fill | High appeal (everyone has money waiting). Tax formula must be right |
| C | **Anyone → understand an official letter** (Finanzamt, AMS, Magistrat, insurer) | What it says, what's demanded, the deadline | Pay, object, ask for an extension | Deadline in the calendar (.ics) + draft objection/reply | Broad; risky to be shallow. Narrow to one letter type |
| D | **Small business owner → website legal compliance** (Impressum, GDPR, cookie banner) | Crawl the site, check against ECG/MedienG/GDPR checklist | Which fixes matter (risk of fines vs. effort) | Pass/fail report + generated Impressum/privacy text | Demo is very visual: paste a URL → red/green. Rule-based core is easy |
| E | **Homeowner → check a contractor quote** (Kostenvoranschlag) | Line items vs. typical prices, missing items, VAT | Accept, negotiate, get a second quote | Flagged lines + negotiation email | Needs price reference data |
| F | **Student → thesis/paper citation & formatting check** | Find broken/missing citations, style errors | What to fix before submission | Report + corrected bibliography | Judges are academics (relatable), but it's close to existing tools |

**My shortlist: A or D.**
- **A** has the strongest "expert at $15/h" story (normally a labour lawyer or the AK), a crisp number as the outcome, and a local twist.
- **D** has the safest demo (paste a URL live → results in seconds) and the easiest rule-based verification.

## Demo shape (any idea)
1. Persona slide: "Maria, 23, waitress in Klagenfurt."
2. Upload a real-looking (anonymised) document.
3. Understand screen: highlighted source text ↔ plain explanation.
4. Decide screen: options with € impact.
5. Done: download the letter / report, and show the check that proves it's right (e.g. the KV table row it used).
