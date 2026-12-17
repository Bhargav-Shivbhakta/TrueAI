# Audit A7: final blind audit

Files: general-operations-management, product-management, project-program-management, engineering-management,
marketing-management, healthcare-administration, social-work, counseling, nonprofit-community-programs, law, paralegal.

## 1. Blind labels

I read SPEC.md first, including every ruling under "Rulings made during review". Then I labeled all 352 questions from
/tmp/A7.json alone, without opening the key, the files or the reviews. Labels are saved in /tmp/A7-labels.json.

`python tools/blind_audit.py compare /tmp/A7.json /tmp/A7-labels.json` → **352/352 agree (100.0%)**.

## 2. Disagreements and ambiguity

There were no disagreements with the file labels. Before opening the files, I noted the questions where a careful reader
might pick a different label. I then checked each one against SPEC.md:

| Question (file) | Label | Decision |
|---|---|---|
| "How do you stay accurate when you're logging and Bates-stamping thousands of pages?" (paralegal) | hypothetical | **Reworded.** The habit rule says hypothetical. But this is a technique question with no people or trade-offs, so it can also be read as a field-skill `knowledge` question ("how do you read a blueprint"). That is a real two-way ambiguity, so I replaced it (see edits). |
| "How do you build rapport with a client who was court-mandated and doesn't want to be there?" (counseling) | hypothetical | Kept. It is a habit question about handling a person, which is the people-judgment side of the "How would you…" ruling. It matches the habit convention used across the repo (B1, B3, B10). |
| "Weekly active users dropped 10% week over week. Walk me through how you'd diagnose it." (product-management) | knowledge | Kept. SPEC lists case questions as knowledge, and the "How would you…" ruling makes a standard method knowledge. Diagnosing a metric drop is the standard PM execution case (the Aced source lists root-cause questions as a case type). It is an intended tricky knowledge item. |
| "How would you evaluate whether a plaintiff's case is worth settling before discovery?" (law) | knowledge | Kept. It asks for the standard method (liability, damages, cost of litigation, collectability). It gives no personal situation. |
| "How would you design an outreach plan…" (nonprofit), "How would you set up a document review workflow…" (paralegal), "How would you write a measurable service-plan objective…" (social work) | knowledge | Kept. These are standard-method "how would you", the tricky knowledge pattern SPEC names. |
| "Are you fluent in Spanish?" (nonprofit) | experience | Kept. A skill the candidate has is a fact about them, like the credential ruling. Asking about job-related language skills is legal. |
| "Are there any groups you would feel uncomfortable working with?" (counseling) | views | Kept. It asks for a preference, not a past fact. |

Each grounding in each file still has at least 2 tricky cases. I counted with a heuristic script and then read the
lists by hand.

## 3. Facts checked (at least 4 knowledge questions per file)

All results: **correct**. No fact errors found.

**general-operations-management**
- TOC five focusing steps: identify, exploit, subordinate, elevate, then prevent inertia/repeat. Source: tocinstitute.org/five-focusing-steps.html (file source).
- 5S: Sort, Set in order, Shine, Standardize, Sustain. Source: asq.org five-s-tutorial.
- Inventory turnover = COGS / average inventory. Source: accountingcoach.com.
- Control chart: limits at about 3σ; points outside the limits or non-random runs signal special cause. Source: Wikipedia "Control chart" (Western Electric/Nelson rules).

**product-management**
- RICE = Reach × Impact × Confidence / Effort, with the stated limitations. Source: intercom.com/blog/rice-prioritization.
- A/B sample size depends on baseline rate, MDE and significance (and power). Source: optimizely.com sample-size calculator.
- Leading vs lagging metrics (activation and sessions vs MRR and NRR). Source: amplitude.com/blog/leading-lagging-indicators.
- B2B SaaS pricing models (subscription, usage, tiered, freemium, per-user, hybrid, flat). Source: stripe.com saas-pricing-models-101.

**project-program-management**
- SPI = EV/PV, CPI = EV/AC. The question's numbers give SPI 0.9 and CPI 0.8, both valid. Sources: pmi.org/blog/earned-value-management; eCampusOntario PM text.
- PERT E = (O + 4M + P)/6. Source: Wikipedia "Three-point estimation".
- Scrum timeboxes for a one-month sprint: planning 8h, daily 15 min, review 4h, retro 3h. Source: scrumguides.org (file source).
- Program = related projects managed together for benefits not available individually (PMI definition). Source: uwaterloo.ca PMO program-management page.

**engineering-management**
- DORA metrics: change lead time, deployment frequency, failed deployment recovery time, change fail rate, rework rate, with gaming warnings (Goodhart). Source: dora.dev guide (file source). The question says "such as", so it stays correct now that DORA lists five metrics.
- Conway's law and the inverse Conway maneuver. Source: martinfowler.com/bliki/ConwaysLaw.html.
- Monolith decomposition by capability, extracting decoupled capabilities first. Source: martinfowler.com break-monolith-into-microservices.
- Technical debt as principal and interest, used to weigh against features. Source: martinfowler.com/bliki/TechnicalDebt.html.

**marketing-management**
- Match types: broad, phrase, exact. Source: support.google.com/google-ads/answer/7478529.
- ROAS = revenue/spend, so $80k/$20k = 4. It can still lose money when margin is under 25% (break-even ROAS = 1/gross margin). Source: shopify.com how-to-calculate-roas.
- GA4 purchase event through GTM: data-layer `purchase` event with transaction_id, value, currency and items. Source: developers.google.com GA4 ecommerce (GTM).
- LTV formulas and the 3:1 LTV:CAC benchmark. Source: geckoboard.com LTV:CAC.

**healthcare-administration**
- HRRP cap is 3% (factor 0.97), and HF and pneumonia are covered conditions. Source: cms.gov HRRP (file source).
- HIPAA minimum necessary: role-based access, does not apply to treatment disclosures. Source: hhs.gov minimum-necessary guidance.
- PDSA: Plan, Do, Study, Act. Source: ihi.org PDSA worksheet.
- OSHA BBP 1910.1030: exposure control plan, engineering controls, PPE, HBV vaccination, post-exposure follow-up, training, records. Source: osha.gov quick reference.
- Days in A/R = A/R ÷ average daily charges; preferred 30–40, worry above 50. Source: aafp.org days-ar.

**social-work**
- NASW 1.02: self-determination may be limited for serious, foreseeable and imminent risk. Source: socialworkers.org Code (file source).
- 1.07(c): disclose without consent to prevent serious, foreseeable, imminent harm, sharing the least amount necessary. Same source.
- 1.06(c) dual relationships and 1.17 termination/abandonment. Same source.
- Mandated reporting: wording varies ("reasonable cause to suspect", "reason to believe"), and no proof is required. Source: Stockton-hosted CWIG State Statutes PDF (file source).

**counseling**
- ASCA National Model components: Define, Manage, Deliver, Assess. Source: dpi.wi.gov ASCA model page.
- TTM stages: precontemplation, contemplation, preparation, action, maintenance. Source: cancercontrol.cancer.gov.
- Adjustment disorder (DSM-5-TR): onset within 3 months; distress out of proportion or impairment; not normal bereavement; ends within 6 months of the stressor ending. Source: MSD Manual.
- PHQ-9 measures depression and GAD-7 measures anxiety, over 2 weeks with 0–3 items. Source: ND HHS PHQ-9/GAD-7 form.

**nonprofit-community-programs**
- WIC: pregnant, postpartum and breastfeeding women, infants, children under 5; income ≤185% of poverty guidelines; nutritional risk; SNAP gives adjunctive income eligibility. Source: fna.usda.gov/wic/faqs.
- C3 Project: 10 CHW roles. Source: Indiana-hosted C3 report (file source).
- HRSN screening core domains: housing, food, transportation, utilities, interpersonal safety. Source: NAM, AHC screening tool.
- Teach-back: patients state the information in their own words, a health-literacy universal precaution. Source: ahrq.gov Tool 5.

**law**
- Rule 1.7(a)/(b): direct adversity or material limitation; four consent conditions, written confirmation. Source: mass.gov Rule 1.7 (file source).
- Privilege log: FRCP 26(b)(5)(A) requires describing the withheld items. Source: law.cornell.edu Rule 26.
- Work product: FRCP 26(b)(3), substantial-need exception, opinion work product protected. Same source.
- Mediation (nonbinding facilitator) vs arbitration (decision-maker, often binding). Source: law.pepperdine.edu blog. The americanbar.org page was down for an outage.

**paralegal**
- Answer due 21 days after service, or 60 days after a waiver request. Source: law.cornell.edu FRCP 12 (file source).
- 2016 Rule 6(d) amendment: electronic service no longer adds 3 days. Source: law.cornell.edu FRCP 6 (file source).
- Requests for admission: FRCP 36, 30 days, deemed admitted if no answer. Source: law.cornell.edu FRCP 36.
- Bates numbering: unique sequential page IDs used in discovery. Source: Wikipedia "Bates numbering".

## 4. Source URLs opened (at least 2 per file; all loaded and match the area)

- Ops: Indeed ops manager, Teal ops manager, TOC Institute.
- PM: Aced types of questions, Amplitude PM interview questions.
- PPM: Scrum Guide, Coursera PM interview, Simplilearn PM interview.
- EM: DORA guide, Teal EM.
- Marketing: The Muse brand management, Teal performance marketing.
- Healthcare: CMS HRRP, UMN CCAPS, Teal healthcare administrator.
- Social work: NASW Code, Child Welfare Gateway mandated reporting, Stockton CWIG PDF.
- Counseling: ASCA sample questions, 2U mental health counseling, NCBI TIP 35. The TIP 35 link opens the table of contents only, which still names the stages-of-change chapters and the MI sections.
- Nonprofit: Indeed program coordinator, C3 report.
- Law: Yale CDO PDF, Taylor Root in-house, mass.gov Rule 1.7.
- Paralegal: NALA PDF, Cornell FRCP 6, Cornell FRCP 12.

Minor notes, no edit made:
- The paralegal "NALA (The Paralegal Association): Interview basics" PDF is hosted on nala.org, but the document credits an individual author, not NALA. The content fits the area.
- The Child Welfare Gateway page names social workers as mandated reporters but has no threshold detail. The Stockton PDF covers that.

## 5. Edits

1. **paralegal.json**, hypothetical: replaced "How do you stay accurate when you're logging and Bates-stamping thousands of
   pages?" (ambiguous between knowledge and hypothetical) with "You're halfway through Bates-stamping a 5,000-page
   production due to opposing counsel tomorrow morning, and you notice a range of numbers was skipped. What do you do?"
   It is now a clear judgment-in-a-situation hypothetical. It is also still a tricky case, because it has no "would".
   The list keeps 8 questions.

No other edits. `python tools/check_questions.py` passes on all 11 files.
