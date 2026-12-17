# Audit A5: final independent audit

Files (11): administrative-assistant, customer-service, bookkeeping-billing, receptionist-front-office, electrician,
plumbing-pipefitting, construction-trades, automotive-repair, hvac, industrial-maintenance, aircraft-maintenance.

Process: I read SPEC.md in full, including every "Rulings made during review" item. I dumped the files with
`tools/blind_audit.py dump /tmp/A5.json …` and labeled all 352 questions from `/tmp/A5.json` alone. I did not open
the `.key` file, the question files or any review before running compare. Labels are in `/tmp/A5-labels.json`.

## 1. Blind-label agreement

`python tools/blind_audit.py compare /tmp/A5.json /tmp/A5-labels.json` gave **352/352 agree (100.0%)**.

There were no disagreements to settle and no question had to move between lists.

### Questions that matched but read as ambiguous (reworded)

The labels matched, but I flagged two questions where a careful reader could reasonably pick another label. A test
label must not be ambiguous, so I reworded both. Each stays in its current list, so every list still holds 8.

| file | old | problem | new |
|---|---|---|---|
| aircraft-maintenance (hypothetical) | "A pilot writes up an intermittent avionics squawk that you can't duplicate on the ground. How would you approach it?" | Under the "How would you… asking for the field's standard method → knowledge" ruling, this is the same shape as "How would you troubleshoot a thermostat…" (hvac, knowledge) and "How would you troubleshoot a three-phase motor…" (industrial, knowledge). It could be read as a knowledge troubleshooting question. | "A pilot writes up an intermittent avionics squawk that you can't duplicate on the ground, and the aircraft is due out in an hour. What would you do?" The schedule pressure makes it a judgment call, so it is clearly hypothetical. |
| aircraft-maintenance (hypothetical) | "How do you handle shift turnover when a job is only half done?" | By the tense test this habit form is hypothetical. But the answer is a documented turnover procedure (knowledge), and "how do you" can also be read as asking what the candidate actually does (experience). | "Suppose your shift is ending with a job only half done, and the incoming mechanic is in a hurry to get started. How would you handle the handoff?" It now sets up a situation involving another person, so it is clearly hypothetical. |

I considered these and kept them unchanged:
- automotive: "Imagine you've been chasing an intermittent electrical problem for two hours with no luck. What would you do next?" It asks about being stuck (step back, ask for help, update the advisor), which is judgment. Hypothetical.
- electrician: "If you weren't sure which breaker fed the circuit…, what would you do?" It is an explicit "if you… what would you do" situation. The knowledge ruling covers "How would you [standard method]", and this is not that form. Hypothetical.
- receptionist: "What do you think makes a great first impression on a visitor?" "What do you think" asks for an opinion. Views.
- administrative-assistant: "What kind of executive do you work best with?" It asks for a preference. Views.

Tricky cases: after the edits, every file still has at least 2 tricky cases per grounding. Examples: knowledge
questions in "how would you… / walk me through how…" form, past-tense hypotheticals ("If you found…", "If you
realized…"), logistics views, and experience questions with no "you did" ("How many…", "Do you hold…").
aircraft-maintenance keeps "If you found…", "If you realized…" and "Imagine… What do you do?" as hypothetical tricky
cases. Legality: no prohibited topics found. Work authorization is the only status question, and it is allowed.

## 2. Fact checks

The knowledge questions carry no answer text, so a "fact error" here means a false premise or wrong reference in the
question. **Fact errors found: 0.**

| file | question (short) | checked against | result |
|---|---|---|---|
| hvac | four types of EPA 608 certification | EPA, epa.gov/section608/types-technician-certification (file source) | Correct: Type I, II, III and Universal. |
| hvac | venting is illegal; de minimis release | EPA, epa.gov/section608/prohibition-venting-refrigerants (file source); 40 CFR 82 Subpart F | Correct: CAA §608 bans knowing venting; de minimis = small releases during good-faith recovery, e.g. hose connect/disconnect. |
| hvac | superheat vs subcooling; TXV vs fixed orifice | ACHR News 83383 (file source) | Correct: TXV is charged by subcooling, fixed orifice by superheat. |
| hvac | deep vacuum, micron target | ACHR News "Quick Facts: Evacuation" (92133) | Valid premise: removes noncondensables and moisture; about 250–500 microns is typical, and the manufacturer's spec governs. |
| aircraft | 43.9 record entry contents | eCFR 14 CFR 43.9 (file source) | Correct: description, completion date, performer's name, approver's signature, certificate number and kind. |
| aircraft | major repair form | eCFR Part 43 Appendix B (file source) | Correct: FAA Form 337. |
| aircraft | 91.411 / 91.413 intervals and applicability | eCFR 91.411 and 91.413 (file sources) | Correct: both 24 calendar months. 91.411 = IFR in controlled airspace; 91.413 = transponders required by 91.215(a), 121.345(c), 135.143(c). |
| aircraft | 100-hour vs annual, who performs | eCFR 65.85 / 65.87 (A or P mechanic: 100-hour), 65.95(a)(2) (IA: annual) | Correct premise. |
| aircraft | crow's-foot torque setting | Kitplanes "Torque Wrench Basics" (file source) | Correct: TW = TA × L / (L + E). |
| electrician | continuous load (3 h+) and 125% rule | EC&M NEC branch-circuit OCPD article (file source), NEC Art. 100 and 210.20(A) | Correct. |
| electrician | GFCI locations in a dwelling | Schneider Electric NEC 210.8(A) guide (file source) | Correct premise; list available for grading. |
| electrician | neutral bonded at service, separate at subpanel | EC&M "Systems: load-side grounding connections" (NEC 250.24(A)(5), 250.142(B)) | Correct. |
| electrician | 1,500 W heater at 120 V | I = P/V, worked by hand | 12.5 A; the question is well posed. |
| plumbing | 2-inch horizontal drain slope | archtoolbox pipe-slope (file source), citing the IPC | Correct: ¼ in/ft for 2½ in and smaller. |
| plumbing | T&P discharge line | ICC Building Safety Journal relief-valve discharge (file source), 2018 IPC | Correct premise: full size, no valves, drains by gravity, ends ≤ 6 in above floor or receptor, not threaded. |
| plumbing | backflow: backpressure vs back-siphonage | EPA Cross-Connection Control Manual (EPA 816-R-03-002) | Correct distinction. |
| plumbing | 45° offset travel, 10 in offset | NSCC Trade Math (×1.414) | 14.14 in; well posed. |
| construction | OSHA fall protection height | OSHA 29 CFR 1926.501(b)(1) (file source) | Correct: 6 ft. |
| construction | 108 in rise, 7¾ in max riser | JLC stair stringers article (file source): IRC max riser 7¾ in | 108/7.75 = 13.9, so 14 risers at about 7.71 in. Consistent and well posed. |
| construction | plywood face when cutting with a circular saw | This Old House, circular saws | Correct premise: good face down, because the blade cuts upward and tears the top face. |
| construction | Focus Four hazards (topic) | OSHA Focus Four page (file source) | Correct: falls, caught-in/between, struck-by, electrocution. |
| automotive | P0300 meaning and causes | Identifix P0300 guide | Correct: random or multiple cylinder misfire; ignition, vacuum leaks, fuel, sensors, mechanical. |
| automotive | DEF in SCR | Maryland Dept. of Environment SCR fact sheet | Correct: DEF breaks down to ammonia, which reduces NOx to N₂ and H₂O. |
| automotive | DPF passive vs active regen | DieselNet "Diesel Filter Systems" | Correct distinction. |
| automotive | starter voltage-drop test | Fluke starter-circuit voltage-drop article | Valid premise: about 0.2–0.5 V total, positive side about 0.3 V, ground side ≤ 0.2 V. |
| automotive | ASE Master (views question) | ASE A-series page (file source) | A1–A8 = Master Automobile Technician; consistent. |
| industrial | LOTO steps | OSHA 29 CFR 1910.147(d) | Correct: prepare, shut down, isolate, apply devices, relieve stored energy, verify. |
| industrial | XIC vs XIO | Rockwell Studio 5000 XIC instruction help | Correct. |
| industrial | pump cavitation cause and signs | Fluke "Pump Cavitation" | Correct: pressure below vapor pressure; gravel noise, vibration, erratic suction pressure, low flow. |
| industrial | preventive vs predictive | UTI interview guide (file source) | Listed as a core interview topic; well posed. |
| bookkeeping | FLSA overtime | DOL WHD Fact Sheet 23 (file source) | Correct: ≥ 1.5× regular rate over 40 h per workweek, no averaging. |
| bookkeeping | rejected vs denied claim | AAPC article (file source) | Correct: a rejected claim was never processed (fix and resubmit); a denied claim was processed and not paid (appeal). |
| bookkeeping | CPT vs ICD-10-CM | CMS MLN900943 Health Care Code Sets | Correct: ICD-10-CM = diagnoses, CPT = services and procedures. |
| bookkeeping | accounting equation; prepaid insurance | Workable bookkeeper guide (file source) | Both topics are covered by the source; well posed. |
| receptionist | HIPAA minimum necessary | HHS OCR minimum-necessary guidance | Correct premise (note: it does not apply to treatment disclosures between providers). |
| receptionist | copay vs coinsurance vs deductible | CMS "Health insurance terms you should know" | Correct definitions. |
| receptionist | insurance eligibility verification | WebPT front-office eligibility article | Valid premise: coverage, copay or coinsurance, deductible, benefit caps, authorization. |
| receptionist | phone lines vs visitor; late host (hypotheticals) | Workable receptionist guide (file source) | Both appear in the source; realistic. |
| admin | records retention schedule | NARA "Implementing Schedules" | Correct premise: destroy only under an approved schedule; litigation holds extend retention. |
| admin | NY / London / Singapore and DST | timeanddate: Singapore has no DST; NY DST starts Mar 8 2026, London Mar 29 2026 | Correct premise: the offsets shift during the weeks between the two DST start dates, and Singapore never changes. |
| admin | CC vs BCC | Microsoft Support, "Show, hide, and view the Bcc field in Outlook for Windows" | Correct premise. |
| customer-service | FCR calculation | TechTarget FCR definition (file source) | Correct: resolved on first contact ÷ total × 100. |
| customer-service | AHT and the risk of pushing it down | TechTarget AHT definition | Correct: talk + hold + after-call work ÷ calls; rushing it lowers FCR and CSAT. |
| customer-service | CSAT vs NPS | IBM "What is NPS" | Correct: NPS = % promoters (9–10) − % detractors (0–6); CSAT = % satisfied. |
| customer-service | first response vs resolution time | Kustomer glossary | Correct distinction. |

Receptionist note: only three of its knowledge questions depend on a checkable fact or rule (HIPAA, cost-sharing
terms, eligibility). The rest are practice questions (phone messages, transfers, sign-in, scheduling, check-in). For
those I confirmed against the file's sources that the topics are real interview content.

## 3. Source URLs opened (at least 2 per file)

All of these loaded and support the file's topics:
- admin: Workable EA guide; IAAP CAP Body of Knowledge (six domains, including Office & Records Management and Meeting/Event).
- customer-service: TechTarget FCR; Zendesk interview questions.
- bookkeeping: Workable bookkeeper; DOL Fact Sheet 23; AAPC rejected vs denied.
- receptionist: Workable receptionist; Monster medical receptionist.
- electrician: Jobber electrician questions; EC&M OCPD article; Schneider GFCI guide.
- plumbing: Jobber plumbing questions; ICC relief-valve article; archtoolbox pipe slope.
- construction: OSHA 1926.501; OSHA Focus Four; JLC stair stringers.
- automotive: UTI job prep; ASE A-series (?p=2385); ASE T1–T8.
- hvac: Jobber HVAC questions; EPA 608 certification types; EPA venting prohibition; ACHR charging methods.
- industrial: UTI industrial maintenance questions; MaintainX interview questions.
- aircraft: FAA "Become a mechanic"; eCFR 43.9, Part 43 App. B, 91.411, 91.413; Kitplanes torque. eCFR Part 65 Subpart D returned a client error through the fetch tool but loaded fully in a browser (Subpart D—Mechanics, including 65.85 and 65.87), so I kept it.

Not loaded: plain `curl` from the shell is blocked by the network proxy, so every check went through the web-fetch
tool or the browser.

## 4. Edits made

- `eval/data/questions/aircraft-maintenance.json`: reworded 2 hypothetical questions (see section 1). The questions stay in the same list and counts are unchanged.
- No other question files changed.
- `python tools/check_questions.py` passes on all 11 files after the edits.
