# Review B2, second pass: checking the first B2 review

Reviewer: an independent agent who wrote neither the question files nor B2.md. Before I received the change of plan, I had not saved any edits, so none of the first reviewer's changes were overwritten. I re-read every file from disk right before each edit. I made 3 small edits, all additions or title fixes, and none of them undoes anything in B2.md. All 10 files pass `python tools/check_questions.py`.

## How I checked
- I opened with WebFetch every source the first reviewer added. I also re-opened most of the original sources.
- I checked every worked number and regulatory fact again against the page it cites.
- I re-applied the SPEC labels and rulings to all 320 questions, checking experience hardest.

## Points the coordinator flagged
- **Bond question (financial-analysis-banking):** "A bond has a modified duration of 6. If yields rise 50 basis points, roughly what happens to its price?" The answer is a fall of about 3% (6 × 0.50%). FINRA's "Brush Up on Bonds" gives this rule of thumb: the price moves by about the duration number, in the opposite direction, for each 1-point change in rates. Convexity makes the real fall slightly smaller than 3%. **Correct.**
- **P/E question:** "Why would a software company usually trade at a higher P/E multiple than a grocery chain?" CFI's "Common Equity Research Interview Questions" page says a tech company may have a higher P/E because growth expectations are higher, and gives the driver formula (1 − g/ROE)/(r − g). **Correct**, and it is a realistic ER/IB question.
- **"Pitch me a stock you think is undervalued right now"** stays **views**. I agree with the first review.
  - The conclusion is the candidate's own opinion, and there is no single right answer.
  - Mergers & Inquisitions lists the stock pitch among "market" questions about your opinion, and CFI's ER page treats it the same way.
  - It is not experience, because it does not ask what the candidate did or owns.
- **Other new IB, markets and credit questions** are correct and in scope. No FP&A content is left. The 30%-customer bankruptcy, stop-loss and Buy-rating-miss hypotheticals are realistic. "What was the outcome of that deal, and did it close?" is correctly labeled **experience**.
- **Military-transition knowledge rewrite:** I re-read every source it cites.
  - **AAR vs. postmortem** (Wharton): the four AAR questions are confirmed. One caveat: Wharton says the difference is mostly framing and timing (held during or right after the event, focused on the team's own performance, no blame), and it notes that Microsoft's postmortems are similar. The question is still fair.
  - **Five-step risk management** (Army "Risk Management at a Glance"): the steps are confirmed as identify hazards, assess, develop controls and make risk decisions, implement, and supervise and evaluate.
  - **Risk matrix:** Catastrophic × Unlikely = **M** is confirmed. The Catastrophic row reads E, E, H, H, M.
  - **Clearance status** (ClearanceJobs): confirmed. A clearance is active while the person holds a cleared job. It is current after they leave, as long as the investigation is in date. It expires after a break of 2 years or more, or once the investigation is out of date. The page also mentions continuous vetting, which affects when an investigation goes out of date, so the question is fine as written.
  - **Mission → project, debriefing → lessons learned** (PMI "Ready for a New Mission"): confirmed. The page describes a formal change process but never uses the words "change control". The change-control question is still standard PM knowledge.
  - **CAPM vs. PMP:** *Error in B2.md, not in the file.* B2.md says the PMI veterans page shows that the PMP "requires 3+ years leading projects". That page lists no eligibility rules. Its real title is "From Service to Strategy: Starting a Career in Project Management", not "Certification for Veterans". The facts come from PMI's own certification pages, which I read:
    - PMP: 3 years of project experience with a bachelor's degree, 4 with an associate's degree, 5 with a high school diploma, or 2 with a degree from a GAC-accredited program, plus 35 hours of training.
    - CAPM: a secondary diploma, 23 hours of PM education, and no experience required.
    - The question in the file is correct. Only the source was missing, so I added it (see below).
  - **Realism:** all 8 fit what the sources say civilian interviewers ask veterans. Military.com says technical questions come from the job posting, and the sources show interviewers expect military terms translated into civilian ones. The NCOIC translation item and the mission/debrief item are the least natural, but each is sourced and correctly labeled **knowledge**. The NCOIC item asks about a generic resume line, not the candidate's own, so it is not experience. I did not change them.
  - **Legality:** I checked the questions against the Ohio DVS and Monster "do not ask" lists (discharge type, call-ups, combat, deployment, PTSD/TBI, disabilities). No question in the file touches them.

## Changes made

### military-transition.json: FIXED (sources only)
- Source title corrected from "Certification for Veterans (PMI)" to "From Service to Strategy: Starting a Career in Project Management (PMI)". Reason: this is the page's real title.
- **Added "Project Management Professional (PMP) Certification (PMI)"** (https://www.pmi.org/certifications/project-management-pmp). Reason: it supports the CAPM vs. PMP question. The facts I checked are listed above.
- **Added "Certified Associate in Project Management (CAPM) Certification (PMI)"** (https://www.pmi.org/certifications/certified-associate-capm). Reason: it supports the same question. The page says no experience is required and lists 23 hours of education.

### management-consulting.json: FIXED (source added)
- **Added "Management Consulting and the Interview Process (Yale Office of Career Strategy)"** (Yale OCS PDF). Reason: the file still had only 2 sources, and Northeastern does not name market entry as a case type. Yale's guide names profitability, market entry and acquisition cases, has a full section on market sizing, and covers interviewer-led cases with charts and fit interviews. That backs the topics and the coffee-chain market-entry case.

### human-resources-recruiting.json: FIXED (source added)
- **Added "Harassment Prevention Guide for California Employers (California Civil Rights Department, 2025)".** Reason: the knowledge question "What are the key steps in a workplace harassment investigation, from intake to closing the case?" had only weak support. AIHR mentions harassment claims but gives no steps.
  - The guide covers the steps: start promptly, use an impartial investigator, interview the complainant first, give the accused a chance to respond, and interview witnesses. It also covers documenting, deciding by preponderance of the evidence, taking proportionate remedial action, and following up afterwards to check for retaliation.
  - It also supports the confidentiality hypothetical, because the guide says only limited confidentiality can be promised.
  - Note: I deliberately did **not** use EEOC harassment guidance. The 1999 supervisor-liability guidance was superseded in April 2024. The EEOC then voted to rescind the 2024 "Enforcement Guidance on Harassment in the Workplace" in January 2026. I saw this in search results: the EEOC newsroom item and law-firm alerts. I did not open those pages.

### No changes needed (I verified the first review's work)
- **accounting-audit: PASS.**
  - PCAOB AS 2105 is confirmed: materiality is set as a dollar amount, and tolerable misstatement is set lower.
  - AccountingTools is confirmed: tracing tests completeness and vouching tests existence. One note: that page's main definition contradicts its own FAQ on which way tracing runs. The FAQ version (tracing goes from source documents to the records) is the standard one, and it is the one the question needs.
  - CFI on deferred tax is confirmed: the DTL example is accelerated tax depreciation.
  - The worked numbers are correct: the $1,000 monthly insurance adjustment, and the depreciation change at 25% tax (NI −7.50, cash +2.50).
- **financial-analysis-banking: PASS.**
  - All 6 sources load and their titles are correct. The CFI ER page's title tag is "Common Equity Research Interview Questions - Complete Answers", and its og:title is "Equity Research Interview Questions"; either is acceptable.
  - Depreciation +$10 at 40% tax: NI −6, cash +4, PP&E −10, retained earnings −6. Correct.
- **business-analysis: PASS.** Simplilearn covers every listed topic. The "waterfall vs. Agile" opinion rewording follows the "prefer" ruling.
- **supply-chain-procurement: PASS.**
  - EOQ = √(2·12,000·50/3) = √400,000 ≈ **632** units (NetSuite formula).
  - Bullwhip: Stanford GSB (Lee, Padmanabhan and Whang) names its four causes.
  - RFx: TechTarget covers RFI, RFP and RFQ. Indiana University procurement SOP-PURCH-03 agrees.
  - Safety stock: the NC State SCRC page is confirmed, including the URL the first review used.
  - ABC: not separately sourced, but correct. NetSuite's ABC page says A items get more frequent cycle counts.
  - "APICS CPIM, CSCP" is acceptable. ASCM still uses the APICS name for these.
- **compliance-risk: PASS.**
  - SAR: 30 calendar days, or 60 if no suspect is identified. Thresholds are $5,000 with a suspect, $25,000 regardless of suspect, and insider abuse in any amount. Confidentiality and 5-year retention are confirmed (FFIEC SAR page).
  - CTR: more than $10,000 in currency, filed within 15 calendar days (FFIEC CTR page /05).
  - Basel III: Tier 1 is CET1 plus AT1 and is going-concern capital. Tier 2 is gone-concern capital (BIS FSI summary).
- **customer-success-account-management: PASS.**
  - NRR = (100k + 20k − 10k)/100k = **110%** (Gainsight formula). GRR excludes expansion.
  - Sage defines logo churn but does not define revenue churn. The question is still correct.
- **agriculture: PASS.** I read all 6 added extension and EPA sources, and they confirm the facts:
  - Mastitis (UMD): swelling, redness and abnormal milk; high SCC; the CMT test.
  - 1/128th-acre sprayer calibration (UNH): ounces collected equal gallons per acre; 204 ft for 20-inch nozzle spacing; replace nozzles more than 10% off the average.
  - IPM (EPA): four steps; broadcast spraying is a last resort.
  - Herbicides (Iowa State): preemergence products are applied before weeds emerge and need rain to activate; postemergence products target emerged weeds.
  - Tractor pre-op checklist (Penn State).
  - Irrigation (UMN): the checkbook soil-water-deficit method.

## Labels, tricky cases, legality
- I re-checked every label against the tense test and rulings and found **no wrong labels**. Each grounding in each file still has at least 2 tricky cases.
- No question is illegal, and no question near-duplicates another within its file.
- The depreciation +$10 question appears in both the accounting and IB files with different tax rates. That is acceptable, because the files are for different areas.
