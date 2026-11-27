# "AI expert accountant for small businesses (AT / DE / CH)": market and feasibility research

Research date: 27.11.2026. Vendor statements are marked **(vendor claim)**. Things I could not confirm are marked **unverified**.

## 1. Verdict in five lines

1. The **bookkeeping automation** part (receipt OCR, auto-posting, bank matching) is already built and sold by every major tool in all three countries. Competing there is not realistic in 48 h.
2. The **advisory layer** ("what does the law say about *my* situation, what should I do, by when, with a citation") is much less served for small businesses. Existing legal/tax AI targets accounting firms, not owners.
3. A **single "expert for AT+DE+CH"** is too broad and has legal exposure. A **narrow, rule-based decision tool for one country and one decision** fits the challenge brief and is verifiable.
4. Realistic integrations in 48 h: **Lexware Office** (DE, official API + MCP server), **bexio** (CH, API + sandbox), **sevDesk** (DE, API only on a paid tier). **No confirmed open API for Austrian tools** (BMD, RZL, FreeFinance): use file import or synthetic data.
5. Legal sources are open and machine-readable for **AT (RIS API)** and **CH (Fedlex SPARQL)**; Germany's official API is still a pilot.

## 2. Tool landscape

### Austria
| Tool | Role | Notes |
|---|---|---|
| **BMD** (Steyr) | Standard of Austrian tax advisers and mid-sized firms | >30,000 customers in DACH; direct licence from ~€100/month per user; RKSV, FinanzOnline |
| **RZL** | Second major adviser platform next to BMD | Payroll and bookkeeping |
| **FreeFinance** (Vienna, now part of Visma) | Cloud tool for EPU / Kleinunternehmer | From ~€9/month; RKSV cash register, FinanzOnline, BMD/RZL export; AI receipt recognition with OCR credits |
| everbill, ProSaldo, alven | Austrian EPU / SME alternatives | alven: AI platform, FinanzOnline transmission |
| **Finmatics** (Vienna) | AI automation layer on top of BMD / RZL / DATEV / SAP / Agenda | ~1,300 customers; from ~€390; claims to post up to 80 % of incoming invoices automatically **(vendor claim)** |
| piloq AI, Supercount AI | AI for tax-adviser firms (posting batches into BMD/DATEV) | Supercount founded Sept 2025 |
| sevDesk / Lexware Office | German tools used in AT | Per a competitor (everbill): no RKSV and no BMD/RZL export, DATEV only **(competitor claim)** |

### Germany
| Tool | Role | Notes |
|---|---|---|
| **DATEV** | Standard behind almost every tax-adviser office | Cooperative; cloud + on-premise; Copilot rollout 2026 |
| **sevDesk** | Top-rated cloud tool for freelancers and small firms (FürGründer test winner, grade 1.1) | REST API only from the "Buchhaltung Pro" plan |
| **Lexware Office** (ex-lexoffice) | Grade 1.2 in the same test | Public REST API + official MCP server |
| BuchhaltungsButler, Papierkram, WISO MeinBüro, orgaMAX, Finom, Accountable | Alternatives | Accountable markets an "AI tax adviser" for the self-employed |

### Switzerland
| Tool | Role | Notes |
|---|---|---|
| **bexio** | Market leader for KMU | >100,000 customers; owned by Mobiliar; price rise of ~20 % in early 2026 reported |
| **Abacus** | Enterprise / upper mid-market | >65,000 customers |
| KLARA, Banana, CashCtrl, Pfeffersack, MILKEE | Small-business and cheap options | Pfeffersack offers AI import from CHF 5/month |
| Swiss specifics every tool must handle | QR-bill, MWST, double-entry duty for companies in the commercial register (Art. 957 OR) | |

## 3. How advanced is the AI?

| Capability | Status | Examples |
|---|---|---|
| Receipt OCR + field extraction | **Mature, everywhere** | FreeFinance, sevDesk, Lexware, bexio (since 2023), DATEV |
| Learning auto-posting (Kontierung) | **Mature** | DATEV Automatisierungsservices, Finmatics, piloq, sevDesk suggestions |
| Bank-transaction matching | **Mature** | sevDesk, Lexware, KLARA |
| Product support chatbots | **Common** | BMD Fox, DATEV Service-Assistent, sevDesk "Sevi" |
| Anomaly / plausibility checks | **Early in products** | BMD (patterns pointing to errors in bookkeeping and payroll) |
| Copilot-style assistants inside the product | **Rolling out in 2026** | DATEV Copilot (across all cloud solutions during 2026), bexio personal AI assistant, DATEV objection-letter generator |
| Agent access via MCP | **Just arriving** | Lexware Office official MCP (assistant creates *draft* invoices you approve); third-party MCP servers for bexio and sevDesk |
| Legal/tax research AI | **For professionals** | lerraiOS ("Karl Otto"), Stollfuss GenIA-L, NWB NEO, DATEV Copilot + LEXinform plus (licensed) |
| "AI tax adviser" for owners | **Exists in DE only (found)** | Accountable (says it is not a licensed Steuerberater, trained on German tax law, offers a guarantee). **I did not find an equivalent for Austria or Switzerland (unverified: absence of evidence)** |

Adoption context: Deloitte Austria found only 21 % of surveyed companies use generative AI productively in finance; an Austrian WKO survey says 76 % of the accounting/IT consulting sector use AI in 2026. Many firms use it for single steps, not integrated processes.

## 4. The legal question ("must be an expert on law")

- **Germany:** § 5 StBerG prohibits unauthorised assistance in tax matters; § 6 lists exceptions. A reform bill was before the Bundestag in March 2026. Accountable positions its product as an AI outside the rules for recognised Steuerberater. Whether a given chatbot's output counts as regulated "Hilfeleistung" is a grey area. **Not legal advice; check with a lawyer before any real launch.**
- **Austria:** Certain activities are reserved to Steuerberater under the WTBG 2017; Buchhalter have broad rights for bookkeeping and related advice.
- **Switzerland:** not researched (**unverified**).
- DATEV's own guidance: AI output must be reviewed by a human; professional responsibility stays with the person.

**Practical design rule:** present the tool as *information and preparation* ("here is what the rule says, here is the source, here is your calculation; confirm with your adviser before filing"), cite every statement, and never submit anything to authorities automatically.

## 5. Integration options (what is feasible in 48 h)

| System | Access | Verdict |
|---|---|---|
| Lexware Office | Public REST API, test accounts for partners, **official MCP server** | Easy |
| bexio | REST API, OAuth/PAT, **sandbox (30 days, extendable to 6 months)**, third-party MCP servers | Easy |
| sevDesk | REST API, token per admin, **only on Buchhaltung Pro**; no official MCP | Medium (needs a paid account) |
| DATEV | Developer portal, OAuth data services; marketplace onboarding fee €1,500 + VAT; "Rechnungsdatenservice 2.0" retired 31.12.2026 | Not feasible |
| BMD / RZL / FreeFinance | **No public API confirmed** (an integration aggregator lists BMD/RZL only as "under observation") | Use CSV / synthetic data |

## 6. Open legal data

- **Austria:** RIS Open Government Data API (v2.6), consolidated federal law, CC BY 4.0.
- **Switzerland:** Fedlex SPARQL endpoint; texts as Akoma Ntoso XML; an open-source MCP server for Fedlex exists.
- **Germany:** the federal legal-information portal has an open API in pilot (since 2025, completion planned 2028).
- **Practical sources for rules in plain language:** USP.gv.at (Austria), WKO pages.

## 7. Regulatory dates that matter

- **Germany e-invoicing:** receiving mandatory since 1.1.2025; issuing mandatory from 1.1.2027 for businesses with prior-year turnover above €800,000; from 1.1.2028 for all B2B.
- **Austria Kleinunternehmer (since 2025):** limit **€55,000 gross**; 10 % tolerance (up to €60,500) means VAT liability only starts the following year; above that, all later invoices are taxable from that moment. For flat-rate farms, turnover is assumed at **1.5 × Einheitswert**.
- Austrian e-invoicing obligations: **unverified** (only a WKO event notice found).

## 8. What I'd build instead of "everything"

The brief asks for *a specific, real task* with *a verifiable outcome*. Three options, narrowest first:

**A. "Kleinunternehmer-Wächter" (Austria).** Input: a list of invoices (CSV or API) and the business type. Output: running turnover vs. €55,000 / €60,500, the exact date VAT liability starts, consequences, options (opt in to VAT, adjust timing), and a ready-to-use invoice wording. Rules are explicit, dated and testable; one citation per statement (RIS / USP). Can connect to Lexware Office or bexio for live data and be extended with a country "rule pack" (DE, CH stubs) to show the DACH idea.

**B. "Beleg-Prüfer".** Upload a receipt → extract fields → deterministic checks (VAT rate, mandatory invoice fields, deductibility rules per country) → verdict with citation. Differentiation is lower because OCR and posting are commodity; value is in the rule checks. Deductibility rules still need to be verified per country.

**C. "E-Rechnung-Bereitschaft" (DE, with AT/CH notes).** Check whether an invoice file is a valid structured e-invoice (XRechnung / ZUGFeRD), explain gaps in plain language, and show the timeline. Timely, verifiable with open validators, but tools such as sevDesk and Lexware Office already support e-invoices.

**Recommendation:** A, possibly with a farm side-line variant (ties to the earlier Carinthia agriculture research: turnover = 1.5 × Einheitswert for flat-rate farms).

## 9. Risks

- Rules change yearly; keep a "rule pack" with a valid-from date and source link per rule.
- LLM extraction is fine; **LLM-decided tax outcomes are not**. Use code for the decision, the LLM only for reading documents and explaining.
- Do not touch real customer data; demo with synthetic invoices.
- Pricing and market-share numbers come largely from vendor and comparison sites and should not be quoted as facts in the pitch without a second source.
