# Audit A8: final blind audit of 16 question files

Files: sales-management, corporate-finance-fpa, retail-banking-lending, insurance-claims-underwriting,
event-planning, property-management, wholesale-manufacturing-sales, retail-store-management,
restaurant-management, speech-language-pathology, respiratory-therapy, surgical-technology,
athletic-training, medical-billing-coding, animal-care-veterinary, environmental-health-safety.

## Process
1. Read SPEC.md in full, including all "Rulings made during review".
2. Ran `python tools/blind_audit.py dump /tmp/A8.json …` on the 16 files (512 questions). I labeled every
   question from /tmp/A8.json alone, without opening the key, the files or the reviews. Labels are in
   /tmp/A8-labels.json and were not changed after compare.
   - Clerical note: I first typed the labels as one long positional string per block. Before running
     compare, a printout of label next to question showed this had slipped by one position in two places:
     items 97 and 98 were swapped in block 1, and block 2 was misaligned from item 176 on. I rewrote
     those blocks as explicit index:label pairs. compare was run once, after this correction. The labels
     file was not touched after compare.
3. Ran compare once.

## Agreement
**508/512 agree (99.2%).** 4 disagreements, all knowledge questions in the file that I labeled hypothetical.

## Disagreements and resolution
For all four, I judged the item truly ambiguous under the "How would you…" ruling. Each asks for a field
method, but the wording ("how would you", "what would you ask/need") invites personal judgment in a
situation with people and trade-offs. A careful labeler could go either way, so I reworded each one into an
unambiguous knowledge question. All stay in the knowledge list, so the list still has 8 items.

| file | old (file: knowledge, blind: hypothetical) | new (knowledge) |
|---|---|---|
| sales-management | How would you set individual quotas when the company hands you a team number that's 20 percent above last year? | What are the common ways to split a team quota into individual rep quotas, and why do many sales leaders over-assign so the rep quotas add up to more than the team number? |
| wholesale-manufacturing-sales | What questions would you ask the first time you meet a maintenance manager at a manufacturing plant? | Walk me through the four question types in SPIN Selling, with an example of each you could ask a plant maintenance manager. |
| wholesale-manufacturing-sales | What information would you need before you start promoting a newly launched product to your accounts? | What's the difference between a feature and a benefit? Turn "sealed, lubricated-for-life bearings" on a new pump into a benefit for a plant maintenance manager. |
| wholesale-manufacturing-sales | How would you build a case for a $40,000 equipment upgrade to a plant manager who only thinks about the purchase price? | A $40,000 machine saves a plant $6,000 a year in energy and maintenance compared with a $30,000 model. What's the simple payback on the extra cost, and why is total cost of ownership a better basis for the decision than purchase price? |

Tricky-case check after the edits:
- sales-management knowledge still has "When you inspect a rep's pipeline…" (habit wording) and "How would
  you design territories…".
- wholesale knowledge has "How would you plan a weekly call schedule…" and the new "Walk me through the four
  question types in SPIN Selling…" (a "walk me through" that is not experience).
- The other groundings were not changed.

New facts were checked against sources: SPIN = Situation, Problem, Implication, Need-payoff (Neil
Rackham, 1988), per Salesforce. Quota over-assignment means rep quotas summing to more than the target, as a
buffer for commission overruns and attrition, per Forrester. Payback = $10,000 / $6,000 = 1.67 years
(about 20 months), recomputed. Both sources were added to the files.

## Fact checks (all read via WebFetch; arithmetic recomputed)
No fact errors found in any file.

| file | question (short) | source | result |
|---|---|---|---|
| sales-mgmt | 25% win rate, quarter-long cycle: coverage | salesforce.com/blog/sales/pipeline-coverage | Coverage = quota / win rate / (365/cycle), so 1/0.25 = 4x. Source says 3x holds only at a 33% win rate and a 1-year cycle. OK |
| sales-mgmt | commit / best case / pipeline categories | trailhead.salesforce.com forecasting module | Pipeline, Best Case, Commit, Closed listed. OK |
| sales-mgmt | accelerators / decelerators | salesforce.com/blog/sales/decelerator | Accelerators raise the rate above quota; decelerators lower it below thresholds. OK |
| sales-mgmt | quota over-assignment (new) | forrester.com Tao of Quota Over-Assignment | OK |
| corp-fin | cash conversion cycle | financialprofessionals.org glossary | DIO + DSO − DPO. OK |
| corp-fin | ASC 606 five steps | stripe.com ASC 606 overview | 5 steps confirmed. OK |
| corp-fin | SOX 404(b) exemption | sec.gov press release 2020-58 | Smaller reporting companies with revenue under $100M, and EGCs, are exempt. OK |
| corp-fin | price/volume/mix variance | financialprofessionals.org variance analysis | Price, volume and sales-mix variances defined. OK |
| banking | DTI $1,500+$100+$400 on $6,000 | consumerfinance.gov DTI | $2,000 / $6,000 = 33%. Same as the CFPB example. OK |
| banking | Reg B timing and reasons | consumerfinance.gov 1002.9 | 30 days; "internal standards or policies" is insufficient under (b)(2). OK |
| banking | Reg E, POS debit, established account | consumerfinance.gov 1005.11 | 10 business days (or provisional credit), then 90 days for POS (not 45). The question names POS and an established account, so it is correct. OK |
| banking | FDIC limits and couple coverage | fdic.gov understanding deposit insurance | $250k per depositor, per ownership category. Single plus joint categories give more. OK |
| banking | not FDIC-insured items | same | Mutual funds and annuities are not insured; CDs and MMDAs are. OK |
| banking | PMI vs FHA MIP | consumerfinance.gov PMI; HUD ML 2023-05 | PMI: request at 80%, automatic end at 78%. FHA with LTV over 90% (under 10% down): MIP for the loan term. OK |
| insurance | roof ACV/RC holdback | tdi.texas.gov RC vs ACV (deductible subtracted) | (10,000 − 5,000) − 1,000 = $4,000 first, then $5,000 holdback. OK |
| insurance | loss vs combined ratio | verisk.com | Over 100% = underwriting loss. OK |
| insurance | NAIC model 900 practices | content.naic.org model-law-900 | 14 practices listed (A–N). OK |
| insurance | COPE | irmi.com | Construction, Occupancy, Protection, Exposure. OK |
| insurance | subrogation | insurance.wa.gov | Recovery from the at-fault party, including the deductible. OK |
| event | attrition charge | mpi.org cancellation and attrition | 45 − 35 = 10 × 2 nights × $289 = $5,780. Same as the MPI example. OK |
| event | attrition vs cancellation | same | OK |
| event | F&B guarantee | geosociety.org F&B tips | Charged for the guarantee or actual count, whichever is higher. OK |
| event | costs beyond menu price | same | Tax, service charge, small-group fees, bartender fees. OK |
| event | BEO | cvent.com BEO | OK |
| property | NOI and OER | NAA CAM reference guide | NOI = 1.2M − 540k = $660,000; OER = 45%. Method confirmed. OK |
| property | loss to lease | same | (1,800 − 1,740) × 200 = $12,000 a month. OK |
| property | physical vs economic occupancy; renewal % | same | Definitions confirmed. OK |
| property | board vs manager; reserve study | hoaresources.caionline.org | The manager implements and does not set policy; reserve studies support the budget. OK |
| property | ESA premise (hypothetical) | hklaw.com 2026/06 | HUD rescinded its 2020 assistance-animal notice on May 22, 2026. Premise correct |
| wholesale | $5 cost, 30% markup | extension.psu.edu markup vs profit | $6.50 price; 1.50/6.50 = 23% margin. Same as the PSU example. OK |
| wholesale | FOB shipping point vs destination | spscommerce.com FOB | Title and risk pass to the buyer at the BOL vs on arrival; the owner files the damage claim. OK |
| wholesale | AdvaMed entertainment, promo items, meals | advamed.org Code of Ethics PDF | Entertainment and branded items are banned; modest meals subordinate to education/business are allowed. OK |
| wholesale | rep in the OR | same | Technical support at HCP request; must not interfere with clinical decisions. OK |
| wholesale | SPIN; TCO payback (new) | salesforce.com spin-selling; arithmetic | OK |
| retail | labor % | arithmetic | 10,200 / 85,000 = 12% (1 point over the 11% target). OK |
| retail | 46/34 hours overtime | dol.gov/agencies/whd/overtime | 6 OT hours in week 1; "Averaging of hours over two or more weeks is not permitted." OK |
| retail | inventory turnover | corporatefinanceinstitute.com | COGS / average inventory; low = excess or slow stock. OK |
| retail | sales per sq ft | klipfolio.com | Net sales / selling floor area. OK |
| restaurant | food cost % | toasttab.com food cost; arithmetic | (8,000 + 12,000 − 7,400) / 42,000 = 12,600 / 42,000 = 30%. OK |
| restaurant | tipped cash wage and notice | dol.gov fact sheet 15 | $2.13; notice items confirmed. OK |
| restaurant | manager in tip pool | same | Managers may keep only tips received directly for service they solely provided. OK |
| restaurant | nine major allergens | fda.gov food allergies | Sesame added by the FASTER Act, effective 2023. OK |
| restaurant | CA illness reporting | cdph.ca.gov IllRepReq.pdf | Listed pathogens and symptoms; PIC notifies when 2+ employees have acute GI illness or a listed diagnosis. OK |
| SLP | CF requirements | asha.org clinical-fellowship | 36 weeks / 1,260 hours, at least 5 hrs/wk, CCC-SLP mentor, 6 direct + 6 indirect hours per segment. OK |
| SLP | SLPA scope | asha.org SLPA scope of practice | Can treat and screen; cannot diagnose, interpret, determine eligibility or discharge. OK |
| SLP | dysarthria vs AOS | asha.org practice portal: acquired AOS | Weakness/tone, groping, automaticity effects, voice/resonance. OK |
| SLP | bedside swallow vs MBS | asha.org practice portal: adult dysphagia | Components and instrumental indications confirmed. OK |
| RT | ABG pH 7.28 / PaCO2 58 / HCO3 26 | arithmetic | Acute respiratory acidosis; expected acute HCO3 ≈ 24 + 0.1 × 18 = 25.8, so uncompensated. OK |
| RT | SBT readiness and RSBI | ncbi.nlm.nih.gov/books/NBK430712; PMC4966218 | RSBI = f/VT (L), threshold 105. OK |
| RT | spirometry acceptability/repeatability | PMC6794117 (2019 ATS/ERS) | Repeatable within 0.150 L (age over 6); BEV and EOFE criteria. OK |
| RT | HFA vs DPI vs SMI | ccjm.org inhaler considerations | DPI needs PIF ≥30 L/min; older adults, women and post-exacerbation COPD patients struggle. OK |
| surg-tech | count discrepancy | rmf.harvard.edu CRICO retained items | Suspend closure, recount, search, X-ray. OK |
| surg-tech | sterile break and wound class | aorn.org sterile technique | Immediate correction; evaluate wound class change for major breaks. OK |
| surg-tech | laryngoscope blade | cdc.gov Spaulding | Semicritical; at least high-level disinfection. OK |
| surg-tech | BI vs CI; BI frequency; implant release | eventreg.purdue.edu CRCST-207 | BI directly challenges the process; ST79 at least weekly; quarantine implants until BI negative, with documented emergency release. OK |
| athletic-trng | EHS criteria; cool first | nata.org heat illness exec summary | CNS dysfunction and core temperature over 105°F; cold-water immersion before transport. OK |
| athletic-trng | rectal temperature | same | Only accurate method in exercising athletes. OK |
| athletic-trng | heat acclimatization days 1–5 | same | Helmets only days 1–2, shoulder pads days 3–4, full gear day 5; single 3-h practice. OK |
| athletic-trng | concussion RTS and baseline testing | PMC10976337 (NATA 2024 bridge) | 6 steps, ≥24 h each; symptoms at steps 4–6 mean drop back to step 3; baseline testing not mandatory. OK |
| billing | HCPCS Level II | cms.gov HCPCS | Alphanumeric; products, supplies, drugs, DME. OK |
| billing | rule-out, outpatient vs inpatient | ftp.cdc.gov FY2026 ICD-10-CM guidelines | Inpatient II.H: code as if established. Outpatient IV.H: not shown in the fetched text, but it is the well-established rule (code symptoms). OK |
| billing | Excludes1 vs Excludes2 | same | OK |
| billing | modifier 25 | aafp.org modifier 25 | Different diagnosis not required. OK |
| billing | NCCI PTP vs MUE | cms.gov NCCI | OK |
| billing | 2021 E/M | ama-assn.org E/M changes PDF | MDM or total time; history and exam "not used in code level selection". OK |
| animal-care | parvo disinfection; quats | mass.gov parvo cleaning | Clean then disinfect; avoid quats; AHP or bleach. OK |
| animal-care | anesthetic monitoring; hypotension | aaha.org 2020 anesthesia guidelines | SAP <80–90, MAP <60–70. OK |
| animal-care | timing of anesthetic deaths | same | 47–60% postoperative, most in the first 3 h. OK |
| animal-care | VCPR federal requirement | avma.org VCPR | Required federally for certain prescribing, health certificates and VFDs. OK |
| animal-care | permethrin in cats | PMC3866860 (CVJ case report); petpoisonhelpline.com | Permethrin toxicosis in cats; glucuronidation deficiency. OK |
| EHS | TRIR and 200,000 | bls.gov compute incidence rates | 100 employees × 40 h × 50 wk. OK |
| EHS | first aid vs recordable | osha.gov 1904.7 | Bandages and cold therapy are first aid, so a bandage-and-ice cut is not recordable. OK |
| EHS | 300A posting; 8/24-hour reports | osha.gov 1904.32; osha.gov/recordkeeping | Feb 1 – Apr 30; fatality 8 h; hospitalization, amputation or eye loss 24 h. OK |
| EHS | permit-required confined space; test order | osha.gov 1910.146 | 4 characteristics; O2, then combustibles, then toxics. OK |
| EHS | 87 dBA TWA | osha.gov/noise | At or above the 85 dBA action level, so hearing conservation applies; under the 90 dBA PEL. NIOSH 85 dBA / 3 dB exceeded. OK |

URL load check: at least 2 source URLs opened per file. All loaded through WebFetch and supported the
topics. sales 3, corp-fin 5, banking 7, insurance 5, event 3, property 3, wholesale 3, retail 3,
restaurant 4, SLP 2, RT 3, surg-tech 4, athletic 2, billing 5, animal 5, EHS 6. (Direct curl is blocked
by the sandbox proxy for these hosts, so I did not use it.)

## Edits made
- sales-management.json: reworded the quota knowledge question (above). Added source: Forrester, "The Tao of
  Quota Over-Assignment". Re-serialized with the same 2-space indent.
- wholesale-manufacturing-sales.json: reworded 3 knowledge questions (above). Added source: Salesforce, SPIN
  Selling.
- No other files changed.

`python tools/check_questions.py` passes on all 16 files.
