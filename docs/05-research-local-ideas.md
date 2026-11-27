# Challenge 02: local (Carinthia / Austria) idea research

Research date: 27.11.2026. Method: web search across LK Kärnten, Land Kärnten, BMLUK, AMA, WKO, oesterreich.gv.at, INSPIRE geoportal.
**Caveat:** rule details below come from secondary pages (chamber articles, info sheets). Before building, verify the exact thresholds in the primary source (listed per idea). Several programmes changed in 2026.

## Evidence that these problems are real

| Signal | Source |
|---|---|
| Kärnten has ~18,000 farm and forestry family businesses; the Chamber is demanding simpler bureaucracy and automatic renewal of the Mehrfachantrag | LK Kärnten resolutions |
| Villach-area farmers complain they spend more time in the office than in the field | meinbezirk.at, Villach |
| Share of damaged wood in total felling 2024: Tirol 72.8 %, **Kärnten 70.1 %**, Steiermark 50.3 % | BMLUK, Holzeinschlag 2024 |
| >400,000 fm of timber lost to storms in Kärnten in a single event | LK Kärnten |
| ~1,800 Almen cover ~16 % of Kärnten's land and 26 % of its agricultural area | LK Kärnten |
| 133 confirmed wolf kills in 2023 (+273 missing); Wildschadensfonds exists since 2019 | Land Kärnten press release (Dec 2023) |
| Extreme-weather damage in Kärnten 2019–2023: €194 M; only ~5 % of private assets insured; state aid covers ~30 % | Rechnungshof 2025, WK Kärnten |
| New Kärnten programmes from 1.1.2026 (Sanierungs-Euro, new PV rules) and a federal Sanierungsbonus closed on 2.2.2026 | Land Kärnten, oesterreich.gv.at |

## Ranked candidates

### 1. "Käfer-Kompass": bark-beetle and storm-damage navigator for small forest owners (recommended)
- **User:** a small forest owner (often a part-time farmer or someone who inherited woodland) who finds beetle-infested or wind-thrown trees.
- **Expert replaced:** Forstberater (LK) / Bezirksforstinspektion.
- **Task:** "What must I do, by when, and what money can I get?"
- **Understand:** explain the legal duty to deal with infested wood, reforestation duty (5 years after clearing is the usual rule for large-scale damage), priorities (low altitude and already-infested stands first).
- **Decide:** rule engine over the funding options. Known rules to verify: Land Kärnten Forstschutz subsidy 60 % (80 % on forest with medium/high protective function), max 50 fm/ha recognised, no subsidy for clear-cuts, none for fully mechanised harvester cutting; Nothilfswerk application via the municipality for damage areas ≥0.3 ha; Waldfonds measures (some only for certain regions, e.g. Wertverlust only NÖ/OÖ).
- **Done:** personalised plan: obligations + deadlines + eligible measures with € estimate + pre-filled application data and a calendar file.
- **Data:** BMLUK Waldfonds info sheets, Land Kärnten Abt. 10 forms, LK Kärnten Forst articles, ForstG §§13, 44. Optional map layer: INVEKOS/KAGIS parcels.
- **Why it can win:** huge local relevance, rules are deterministic, little political baggage, every number traceable to a source.
- **Risks:** funding rules change yearly; mitigate by encoding 5–6 measures well rather than all.
- **Verify first:** ktn.lko.at "Weitere Mittel für Forstschutzmaßnahmen", Waldfonds Infoblätter (BMLUK), ForstG §13/§44.

### 2. "Almhelfer": wildlife-kill paperwork assistant for Alm farmers
- **User:** an Almbauer whose sheep or calves are killed or go missing.
- **Expert replaced:** LK adviser plus several offices (Land/Wildschadensfonds, AMA).
- **Pain point:** several parallel duties. Example: a "Höhere Gewalt" notification to the AMA within 3 weeks, with proof of cause of death, separate from the Almauftriebsliste; plus the Land damage claim.
- **Done:** a timeline of what to report to whom and when, document checklist (photos, ear-tag numbers, vet confirmation), generated notification texts, and an estimate of what the fund may pay.
- **Data:** LK Kärnten AMA-Meldung page, Kärntner Wildschadensfonds Richtlinie, K-AWSG (Alm- und Weideschutzgesetz), Almschutzgebiete lists, INVEKOS Alm references.
- **Strengths:** emotionally strong story; real deadlines; very Carinthian.
- **Risks:** the wolf topic is politically charged, so frame it strictly as paperwork help; funding guidelines are less clear in public sources, so a Fonds-eligibility estimate may be hard to verify.

### 3. "AMA-Bescheid-Check": did I get everything I applied for?
- **User:** farmer after the AMA payout.
- **Task:** compare the AMA notice (Mitteilung) with the Mehrfachantrag and flag missing or reduced premiums and recovery risks.
- **Evidence:** LK Kärnten publishes advice to check AMA notices; in 2023 some applied-for items were not paid in the December run.
- **Data:** INVEKOS field data is open (CC-BY-AT 4.0), ÖPUL 2023 Sonderrichtlinie (26 measures) and info sheets with premium rates.
- **Done:** € gap per measure with the rule cited, plus an objection or enquiry letter.
- **Risks:** domain is large and needs real sample notices; PDF layouts are unknown to us; must be narrowed to 2–3 measures. Needs a farmer to validate.

### 4. Home-funding navigator for Kärnten (safe fallback)
- **User:** a homeowner planning a heating swap, insulation or PV.
- **Rules (verify):** Kärntner Sanierungs-Euro from 1.1.2026 = €1 × reduction in heating demand (kWh/m²·a) × heated area (example: 50 × 120 m² = €6,000), plus fixed amounts for heating and solar; federal Sanierungsbonus no longer accepts new applications since 2.2.2026, only Kesseltausch; Land PV subsidy €3,000 only together with a battery storage; PV applications only during funding calls.
- **Done:** a stack of eligible funds, € total, order of applications, deadlines.
- **Pros:** formulas are explicit, easy demo. **Cons:** it's "a calculator", least differentiated, and rules are in flux.

### 5. Plot check: "Can I build here?" (geo demo)
- Click a parcel → Flächenwidmung, Gefahrenzone (red/yellow), required documents per the K-BAV Merkblatt.
- **Data:** Kärnten INSPIRE services (WMS for planned land use, natural-hazard events), federal Gefahrenzonenplan WMS/WFS.
- **Pros:** most visual demo, real open data. **Cons:** coordinate handling and WMS quirks eat hours; legal conclusions must be cautious ("indicator", not permission).

### 6. Privatzimmer / "Urlaub am Bauernhof" classifier
- Decision tree: pure room rental vs Privatzimmer (max 10 beds, own main residence) vs free trade vs regulated trade; guest registration within 24 h; Ortstaxe; tax category.
- **Pros:** very clear rules, strong tourism relevance. **Cons:** mostly a questionnaire, so the "AI" content is thin. Rules for short-term rentals are changing.

### Considered and parked
- **Hofübergabe planner** (e.g. land-transfer tax exemption up to a €75,000 Einheitswert base, pension and social-insurance effects): high stakes but too many interacting rules for 48 h.
- **Unwetter damage claims:** only ~30 % aid coverage and a patchy process; Kärnten's own guideline wasn't found in public sources.

## Scoring (1–5)

| Idea | Local fit | Rules checkable | Data available | Buildable in 48h | Differentiation | Total |
|---|---|---|---|---|---|---|
| 1 Käfer-Kompass | 5 | 4 | 3 | 4 | 4 | **20** |
| 2 Almhelfer | 5 | 3 | 2 | 4 | 5 | 19 |
| 3 AMA-Bescheid-Check | 5 | 4 | 4 | 2 | 4 | 19 |
| 4 Home funding | 4 | 5 | 4 | 5 | 2 | 20 |
| 5 Plot check | 4 | 3 | 4 | 3 | 4 | 18 |
| 6 Privatzimmer | 4 | 5 | 3 | 5 | 2 | 19 |

## Open data worth knowing
- INVEKOS field boundaries (Feldstücke/Schläge/Hofstellen), downloadable as GPKG/GML, CC-BY-AT 4.0 (© Agrarmarkt Austria).
- Kärnten INSPIRE services via KAGIS (planned land use, natural-hazard event cadastre).
- Federal Gefahrenzonenplan WMS/WFS (INSPIRE).

## Next steps (before committing to an idea)
1. Everyone votes on the top 3 (15 min).
2. Pick an **expert to call**: LK Kärnten Forstberatung or a Bezirksbauernkammer. A 10-minute phone call to validate the rules is worth hours.
3. Collect 3 realistic sample cases (anonymised) for the demo and as test data.
4. Fix the output artifact ("Done") and the 5-minute demo script before writing code.
