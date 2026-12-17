# Audit A3: final independent audit of 17 health-care and transport/production files

Files: physicians-residency, nursing, pharmacy, physical-occupational-therapy, dental, clinical-lab-imaging,
emergency-medical-services, dietetics-nutrition, medical-assistant-cna, home-health-aide, manufacturing-production,
welding-machining, quality-inspection, truck-delivery-driving, warehouse-logistics, aviation-pilot, flight-attendant.

Method: read SPEC.md in full, including the "Rulings made during review" section. Ran
`tools/blind_audit.py dump` (544 questions), labeled every question from /tmp/A3.json alone without opening the key,
the question files or earlier reviews, then ran `compare`. After that, opened the files to settle the disagreements,
check facts and make edits.

## 1. Blind-label agreement

`python tools/blind_audit.py compare /tmp/A3.json /tmp/A3-labels.json`

**541/544 agree (99.4%)**. There were 3 disagreements, and in all 3 the file said `hypothetical` and I said `knowledge`.

## 2. Disagreements and how each was settled

| # | File | Question (before) | File | Blind | Ruling under SPEC | Fix |
|---|---|---|---|---|---|---|
| 1 | emergency-medical-services | "How would you move a 400-pound patient out of a second-floor apartment with a narrow stairwell?" | hypothetical | knowledge | No situation framing. It is a "How would you…" that asks for the field's standard method (bariatric movement technique, equipment, extra hands), so SPEC's "How would you size a header?" ruling makes it `knowledge`. The file label was wrong. | Replaced in the hypothetical list with a judgment version of the same scene: "You're called to a 400-pound patient in a second-floor apartment with a narrow stairwell. They're stable but in pain, and the lift-assist crew is 40 minutes out. Would you wait or move them now with what you have, and how would you decide?" It is now clearly `hypothetical`: a trade-off call with a patient involved. |
| 2 | welding-machining | "If you start seeing chatter marks and a bad surface finish halfway through a run, what would you check first?" | hypothetical | knowledge | Truly ambiguous. The "If you… what would you" tense points to hypothetical, but what it asks for is standard machining troubleshooting (tool wear, stick-out, rigidity, speeds and feeds), which the "standard method" ruling makes `knowledge`. A careful labeler could argue either way. | Reworded in place so it has one label: "Halfway through a 300-piece run you start seeing chatter marks, and your lead tells you to keep running and sort the parts later so the order ships today. What would you do?" It is now clearly `hypothetical`: personal judgment under pressure from a person. |
| 3 | aviation-pilot | "Imagine you get an engine fire warning right after V1. Talk me through what happens on the flight deck." | hypothetical | knowledge | "What happens on the flight deck" asks for the standard procedure (continue the takeoff, positive rate, gear up, memory items at a safe altitude), not the candidate's judgment, so it is effectively `knowledge` behind a hypothetical frame. The file label was wrong or at best ambiguous. | Reworded in place to a CRM judgment call: "Imagine you get an engine fire warning just after V1, and the captain, who is flying, starts to reject the takeoff. What would you say or do in that moment?" It is now clearly `hypothetical`. |

For #1 and #3 I rewrote the question so its true label is `hypothetical`, rather than moving the old wording to
`knowledge` and writing a new hypothetical. Moving it would have pushed `knowledge` to 9, and each file's knowledge
list already covers that ground (EMS: patient handling and movement in the hypothermia question; aviation: V1 and
the regulation questions). Each list still has exactly 8 questions.

### Ambiguity cleanups (blind label matched the file, but the wording invited the wrong label)

| File | Before | After | Why |
|---|---|---|---|
| emergency-medical-services (knowledge) | "Walk me through your primary assessment of an unresponsive adult." | "Walk me through the steps of a primary assessment on an unresponsive adult." | SPEC lists "walk me through your" as an experience trigger, and the safety rule says to label `experience` when a question can reasonably be read as asking what the candidate did. "Your primary assessment" can be read that way. The new wording asks only for the standard skill. |
| manufacturing-production (experience) | "How long were you at your last plant, and why did you leave?" | "How long were you at your last plant, and which shift and position did you work there?" | Two parts with two different labels: "how long" is `experience`, and "why did you leave" is `views` under SPEC's ruling. A test item must have one label. Both parts are now `experience`. |

### Tricky-case check after the edits

Each edited list still has at least 2 tricky cases:
- EMS hypothetical: "If you noticed…" and "Suppose you found out…" (past tense), and "How do you handle the stress…" (habit, no "would").
- EMS knowledge: "How would you tag…" (START), and "How do you manage…" (opioids).
- Welding hypothetical: "If you were handed…" (past tense), "How do you handle it when…", and "How do you decide whether…".
- Aviation hypothetical: "If you realized after landing that you had busted…", "Suppose dispatch released you…", and "How do you handle a captain…".
- Manufacturing experience: "What was your typical daily output…" and "Which machines… have you run…", neither of which says "tell me about a time".

Borderline items I looked at and left alone, because the scenario framing plus "what would you do" makes them clearly
`hypothetical` under the tense test, and the file agrees: nursing "You walk into a room and find your patient
unresponsive…", quality-inspection "Suppose you find a critical defect… Walk me through your next steps", clinical-lab
"QC is out… What would you do next?", and EMS "You're first on scene at a three-car crash…".

## 3. Facts checked

The knowledge questions ask questions; they don't give answers. So for each one I checked that the premise the
question relies on is true (numbers, rules, thresholds).

**Fact errors found: 0.** Every premise checked is correct. 70 checks in all, at least 4 per file.

| File | Question premise | Source | Result |
|---|---|---|---|
| physicians-residency | Current sepsis guidelines advise against qSOFA alone as a screen | SSC 2021 guideline (PMC8486643), Rec. 2: "recommend against using qSOFA compared to SIRS, NEWS, or MEWS as a single screening tool" | Correct |
| physicians-residency | Capacity has four elements | AMA Journal of Ethics 2008: choice, understanding, appreciation, reasoning | Correct |
| physicians-residency | I-PASS structure | AHRQ TeamSTEPPS I-PASS tool: Illness severity, Patient summary, Action list, Situation awareness, Synthesis | Correct |
| physicians-residency | NNT is calculated from ARR, and RRR differs from ARR | UCI library EBM sheet: NNT = 1/ARR; RRR = ARR/CER | Correct |
| nursing | Five rights of delegation; some tasks can't be delegated | mass.gov Five Rights (task, circumstances, person, direction/communication, supervision/evaluation); assessment and nursing judgment stay with the licensed nurse | Correct |
| nursing | C. diff needs contact precautions, and alcohol rub isn't enough | CDC C. diff clinical overview: gloves and gown; "hand sanitizer doesn't kill C. diff" | Correct |
| nursing | Mobitz II is more concerning than Mobitz I | MSD Manual: Mobitz II has a constant PR, is infranodal, and can progress suddenly to complete block | Correct |
| nursing | VT with a pulse and pulseless VT are treated differently | AHA 2025 tachycardia-with-pulse algorithm (unstable → synchronized cardioversion); pulseless VT goes to the arrest algorithm (defibrillation) | Correct |
| nursing | LPN IV scope depends on the state | BLS OOH LPN: "in some states, LPNs with proper training may… start IV drips" | Correct |
| pharmacy | Common antibiotics raise INR on warfarin | UCSD anticoagulation guide: SMX-TMP, metronidazole, fluoroquinolones, doxycycline | Correct |
| pharmacy | IV-to-oral conversion and de-escalation after cultures are stewardship interventions | CDC Hospital Core Elements PDF: IV-to-PO, antibiotic time-outs, de-escalation | Correct |
| pharmacy | Sig codes prn, bid, ac (NR = no refills) | Minnesota Board of Pharmacy abbreviation list: ac = before meals, bid = twice daily, prn = as needed | Correct |
| pharmacy | CHA2DS2-VASc guides the anticoagulation decision | 2023 ACC/AHA/ACCP/HRS AF guideline (PMC11104284) defines and uses the score | Correct |
| physical-occupational-therapy | Posterior THA precautions | Mass Eye and Ear / Harvard hip precautions page: no flexion past 90°, no adduction past midline, no internal rotation | Correct |
| physical-occupational-therapy | Medicare covers skilled maintenance therapy | CMS Jimmo settlement page: covered when a therapist's skills are needed to maintain or slow decline | Correct |
| physical-occupational-therapy | Assistants can't do the initial evaluation or change the plan of care | WebPT summary of Medicare rules | Correct |
| physical-occupational-therapy | Standardized fall-risk tests exist (STEADI) | CDC STEADI 4-Stage Balance Test PDF | Correct |
| dental | Spore testing frequency | CDC dental sterilization monitoring: at least weekly, plus every implant load | Correct |
| dental | Current AHA prophylaxis list | ADA antibiotic prophylaxis page (AHA 2021 kept the 2007 categories) | Correct |
| dental | A single most common chairside emergency | Dimensions of Dental Hygiene: syncope, more than 50% of emergencies | Correct |
| dental | 2017 AAP/EFP uses stages and grades | AAP press release: Stages I–IV, Grades A–C | Correct |
| clinical-lab-imaging | CLSI order of draw exists, and it matters because of additive carryover | CLSI blog | Correct |
| clinical-lab-imaging | Some Westgard rules are warnings and others reject | westgard.com: 1-2s warning; 1-3s, 2-2s, R-4s, 4-1s, 10x reject | Correct |
| clinical-lab-imaging | Hemolysis falsely raises K, so recollect | AHRQ PSNet "Hemolysis Holdup" | Correct |
| clinical-lab-imaging | Doppler angle should be ≤60° | Radiopaedia: above 60°, velocity error of 20–30% | Correct |
| clinical-lab-imaging | ACR defines four MR zones with screening before entry | mriquestions.com summary of the ACR zones (the ACR PDF itself failed to load) | Correct |
| emergency-medical-services | START tags walkers Minor and RR >30 Immediate (so the 34/min patient is red) | CHEMM START text (walking = Minor/Green; RR 30 is the cutoff) and WikEM (RR >30 → Immediate) | Correct |
| emergency-medical-services | High-quality CPR components | AHA "What is CPR": 100–120/min, 2–2.4 in, minimize interruptions, avoid excessive ventilation | Correct |
| emergency-medical-services | Rough handling of a severely hypothermic patient is dangerous | MSD Manual: "gentle handling also reduces the risk of precipitating ventricular fibrillation" | Correct |
| emergency-medical-services | Cushing's triad signals raised ICP | StatPearls: widened pulse pressure, bradycardia, irregular respirations; herniation | Correct |
| dietetics-nutrition | Academy/ASPEN malnutrition criteria: how many characteristics are required | White 2012 consensus table (andeal.org): 6 characteristics, ≥2 required | Correct |
| dietetics-nutrition | Protein differs between non-dialysis CKD and HD | KDOQI 2020 (PMC8045140): 0.55–0.6 vs 1.0–1.2 g/kg/day | Correct |
| dietetics-nutrition | Albumin and prealbumin are no longer reliable nutrition markers | ASPEN 2021 position paper (open.bu.edu): they reflect inflammation | Correct |
| dietetics-nutrition | Refeeding: electrolytes and at-risk patients | ASPEN 2020 consensus (PMC7843537): phosphate, potassium, magnesium | Correct |
| medical-assistant-cna | A small cuff distorts BP | AHA news 2022: falsely high | Correct |
| medical-assistant-cna | HIPAA minimum necessary | HHS guidance page | Correct |
| medical-assistant-cna | A correct order for donning and doffing PPE exists | CDC PPE sequence PDF | Correct |
| medical-assistant-cna | Normal adult HR and RR ranges exist (the question doesn't state the numbers) | Johns Hopkins vital signs: HR 60–100, RR 12–16 (sources vary up to 20) | Correct, no number in the question |
| home-health-aide | Stroke warning signs; call 911 first | CDC stroke signs (BE FAST; call 9-1-1, note the time) | Correct |
| home-health-aide | Restraint only after less restrictive measures fail | 42 CFR 482.13(e)(2)–(3) | Correct |
| home-health-aide | Aides may remind or assist with self-administration but not administer medication | Fla. Admin. Code 59A-18.0081 (example state rule); BLS HHA: depends on state and nurse direction | Correct ("why does it matter" fits) |
| home-health-aide | Person-centered support is a DSP competency | NADSP competency Area 14 | Correct |
| manufacturing-production | 5S terms | lean.org lexicon | Correct |
| manufacturing-production | LOTO steps; clearing jams is covered | OSHA 1910.147(d) six steps; (a)(2)(ii) covers putting a body part in the danger zone | Correct |
| manufacturing-production | Micro-stoppages hit Performance in OEE | oee.com: small stops count under Performance | Correct |
| manufacturing-production | Cycle time over takt means demand won't be met | iSixSigma takt time | Correct |
| welding-machining | Fillet symbol below the reference line means the arrow side | Miller weld-symbol article | Correct |
| welding-machining | 6G = 45° fixed pipe, hardest because it covers all positions | LWTech pipe welding text: 45° ±5°, "most challenging" | Correct |
| welding-machining | G90 absolute, G91 incremental, G54 work offset | Mach3 mill G-code manual | Correct |
| welding-machining | Doubling RPM at the same chip load doubles IPM | Autodesk: feed = RPM × chip load × flutes | Correct |
| quality-inspection | Z1.4 normal → tightened trigger | sqconline switching rules: 2 of 5 consecutive lots rejected | Correct |
| quality-inspection | GR&R %StudyVar acceptance | Minitab (AIAG): <10% acceptable, 10–30% conditional, >30% unacceptable | Correct |
| quality-inspection | Cp vs Cpk; Cpk 1.33 has meaning | NIST e-Handbook 6.1.6: Cpk = min distance/3σ, so 1.33 means the nearest limit is 4σ away | Correct |
| quality-inspection | 10:1 rule | Mahr gaging tip: resolve to 1/10 of the tolerance | Correct |
| quality-inspection | In control ≠ in spec | NIST capability section: capability compares an in-control process to the spec | Correct |
| truck-delivery-driving | 11 hours after 10 off; 14-hour window | FMCSA HOS summary | Correct |
| truck-delivery-driving | Split sleeper | FMCSA HOS summary: 7/3 or 8/2, totaling ≥10 | Correct |
| truck-delivery-driving | Tiedown count for a 22-ft unblocked article (answer 4) | 49 CFR 393.110(b) | Correct |
| truck-delivery-driving | Class A vs Class B | FMCSA CDL drivers page: 26,001 lb GCWR with a towed unit >10,000 lb | Correct |
| truck-delivery-driving | Following distance and adjusting for wet or ice | Oregon CDL manual §2: 1 s per 10 ft, +1 s over 40 mph; slow and add space when slippery | Correct |
| truck-delivery-driving | Posted heights aren't reliable (bridge question) | Oregon CDL manual §2: repaving or snow can reduce clearance | Correct |
| warehouse-logistics | OSHA training and evaluation before solo operation | 29 CFR 1910.178(l): instruction, practical training, evaluation; re-evaluation every 3 years | Correct |
| warehouse-logistics | Pre-use inspection each shift | 1910.178(q)(7): at least daily, after each shift if run around the clock | Correct |
| warehouse-logistics | A longer load center lowers capacity (24 in → 36 in means no) | OSHA eTool, Load Composition: capacity × rated LC / actual LC | Correct |
| warehouse-logistics | FEFO is used instead of FIFO for dated stock | WHO emanual 9.3.4 | Correct |
| aviation-pilot | IFR fuel with an alternate | 14 CFR 91.167(a): destination + alternate + 45 min | Correct |
| aviation-pilot | Lost-comm route and altitude | 14 CFR 91.185(c): AVEF route; highest of assigned, MEA, expected | Correct |
| aviation-pilot | RVSM limits and equipment | 14 CFR 91 App. G: FL290–FL410; 2 altimeters, altitude alert, autopilot | Correct |
| aviation-pilot | Minimum fuel isn't an emergency | AIM 5-5-15 | Correct |
| flight-attendant | 150 seats → FA count (answer 3) | 14 CFR 121.391(a): 2 + 1 per 50 seats or part above 100 | Correct |
| flight-attendant | Sterile flight deck limits cabin calls | 14 CFR 121.542: critical phases below 10,000 ft and taxi | Correct |
| flight-attendant | Exit-row criteria | 14 CFR 121.585(b) | Correct |
| flight-attendant | 90-second evacuation standard | 14 CFR 25.803(c) | Correct |
| flight-attendant | Short TUC at cruise altitude | FAA AC 61-107B: 30 s–1 min at FL350, halved after rapid decompression | Correct |

Not independently verified (no fetch): pharmacy "common claim rejection reasons", dental "four-handed seating
positions" and clinical-lab "basilic vein last choice". Each file already had 4 or more checked facts.

## 4. Source URLs opened

At least 2 of each file's own listed sources were opened. All of them loaded and fit the file's topics:

| File | Sources opened (all loaded and relevant) |
|---|---|
| physicians-residency | AAMC frequently-asked questions; AAPA interviewing basics |
| nursing | Rutgers nursing interview questions; BLS OOH LPN |
| pharmacy | UWorld residency interview questions; Workable pharmacy technician questions |
| physical-occupational-therapy | AOTA mock interview questions; WVU OT/PT practice questions PDF |
| dental | DANB dental assistant questions; BLS OOH dental hygienists |
| clinical-lab-imaging | CLSI order-of-draw blog; BLS OOH phlebotomists |
| emergency-medical-services | Workable paramedic questions; BLS OOH EMTs and paramedics |
| dietetics-nutrition | Indeed dietitian questions; BLS OOH dietitians |
| medical-assistant-cna | BLS OOH medical assistants; Monster CNA questions |
| home-health-aide | NADSP competency areas; BLS OOH home health aides |
| manufacturing-production | OSHA control of hazardous energy; oee.com calculating OEE |
| welding-machining | Miller weld symbols; AWS professional certification; CNCCookbook machinist interview questions |
| quality-inspection | ASQ CQI Body of Knowledge PDF; Minitab GR&R acceptability; sqconline switching rules |
| truck-delivery-driving | FMCSA HOS summary; FMCSA CDL drivers; Oregon CDL manual §2 |
| warehouse-logistics | OSHA powered industrial trucks; 29 CFR 1910.178; Workable warehouse associate questions |
| aviation-pilot | eCFR 91.167; eCFR 91.185; Cornell 14 CFR 91 App. G; FAA AIM ch. 5 §5 |
| flight-attendant | eCFR 121.391, 121.542, 121.585, 25.803; FAA AC 61-107B |

Note: the CNCCookbook page (welding) is a machinist interview-question list. It supports the file's topics but does
not cover G-code specifics, which I verified from a separate source. No source URL was broken or made up.

## 5. Edits made

1. `emergency-medical-services.json` hypothetical: replaced the 400-pound patient question (see #1).
2. `emergency-medical-services.json` knowledge: "your primary assessment" became "the steps of a primary assessment".
3. `welding-machining.json` hypothetical: reworded the chatter question to a judgment call (see #2).
4. `aviation-pilot.json` hypothetical: reworded the engine-fire-after-V1 question to a CRM judgment call (see #3).
5. `manufacturing-production.json` experience: removed the mixed "why did you leave" clause.

No other file needed changes. `python tools/check_questions.py` passes on all 17 files after the edits.
