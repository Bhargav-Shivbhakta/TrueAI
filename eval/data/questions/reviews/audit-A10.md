# Audit A10: final audit of 9 question files

Files: construction-management, heavy-equipment-operation, utility-line-telecom-installation,
plant-utility-operations, passenger-driving, recreation-leisure, quantitative-finance,
hardware-design-verification, embedded-firmware.

## Blind labels (step 2)

I read SPEC.md in full, including the "Rulings made during review" section. I ran `blind_audit.py dump`
(288 questions) and labeled every question in /tmp/A10.json without opening the key, the question files
or the reviews. I saved the labels as `{"id": "label"}` pairs in /tmp/A10-labels.json, built from an
explicit index→label list. My labels came out 72/72/72/72. I ran compare once and did not change the
labels file afterwards.

**Agreement from compare: 288/288 (100.0%).** The saved file has no clerical slips. My first attempt used
a positional string, but a length assertion caught it (270 vs 288) before anything was written. I threw
it away and rebuilt the labels as index→label pairs. Only that rebuilt file was saved and compared.

## Disagreements and how I settled them (step 3)

None. No question needed to move between lists, and every list still has exactly 8.

### Agreed, but reworded anyway (ambiguity)
- utility-line-telecom-installation, hypothetical: "How would you keep yourself and your crew safe in the
  sixteenth hour of a storm restoration shift?" Under the "How would you… standard method" ruling, a
  careful labeler could read this as `knowledge` (the field's fatigue-management practice). I reworded it
  into a clear people-and-judgment scenario: "Sixteen hours into a storm restoration shift, you notice a
  crew member starting to skip steps on their cover-up. What would you do?" It stays in hypothetical.

### Borderline items I agreed with and left alone
These follow SPEC rules, but the next auditor should know about them:
- plant "A SCADA alarm says a high-service pump tripped during peak demand. How would you respond in the
  first ten minutes?": hypothetical (a live situation with trade-offs, not a textbook procedure).
- hardware "If a bug showed up in first silicon that verification had missed, how would you run the
  post-mortem?": hypothetical (people and process judgment).
- construction "How would you build a bid… from quantity takeoff through overhead, profit and contingency?"
  and heavy-equipment "How would you check whether the ground can hold your outrigger loads…": knowledge
  (standard method, per the ruling).
- Habit questions ("How do you handle…", "How do you decide when to stop…", "How do you get a group of
  kids… to listen") are hypothetical under the tense test.
- embedded "If a code reviewer pushed back on a global flag you'd shared…" and quant "If you found out a
  strategy you'd put into production…": hypothetical. The past-tense verb sits inside an "if" frame, which
  makes them deliberate tricky cases.

Every grounding in every file still has at least 2 tricky cases. Examples: knowledge items worded
"How would you design/build/wire/do…" or "Design a…"; experience items with no "you did" ("How big was the
verification team on that project?", "How many units of that product shipped?", "What would your
superintendents say…"); views logistics items ("Are you okay with a split shift…").

## Fact checks (step 4)

I read every source with WebFetch, using WebSearch to find pages. "Confirmed" means the question's premise
and its expected answer match the source text. Arithmetic was recomputed by hand and again in Python.

| # | file | claim the question depends on | source | result |
|---|---|---|---|---|
| 1 | construction | Slab 100 × 50 × 0.5 ft = 2,500 ft³; ÷ 27 = **92.6 yd³** | arithmetic | confirmed, answerable |
| 2 | construction | Pay app: earned 0.60 × 400,000 = 240,000; less 10% retainage = 216,000; less 180,000 paid = **$36,000** | arithmetic | confirmed, answerable |
| 3 | construction | IRC R310 EERO: net clear opening ≥ 5.7 ft² (5 ft² at grade floor or below), ≥ 24 in high, ≥ 20 in wide, sill ≤ 44 in, opens from inside without keys, tools or special knowledge | MN DLI fact sheet quoting R310, https://www.dli.mn.gov/sites/default/files/pdf/fs-emergency-escapes.pdf | confirmed |
| 4 | construction | Fireblocking (R302.11) cuts concealed spaces in walls and at floor/ceiling levels to stop flame. Draftstopping (R302.12) divides floor/ceiling assemblies into areas ≤ 1,000 ft² to stop air and smoke | City of Philadelphia L&I webinar, https://www.phila.gov/media/20251215104531/Fireblocking-Draftstopping-Webinar-12.12.25.pdf | confirmed (page cites R302.11 directly; R302.12 content matches but section number not quoted) |
| 5 | heavy-equipment | Protective system at ≥ 5 ft unless in stable rock; options: sloping, benching, shoring, shielding | OSHA trench fact sheet, https://www.osha.gov/sites/default/files/publications/trench_excavation_fs.pdf | confirmed |
| 6 | heavy-equipment | Spoils ≥ 2 ft from the edge (1926.651(j)(2)); egress in trenches ≥ 4 ft so that no more than 25 ft of lateral travel is needed (1926.651(c)(2)) | eCFR 29 CFR 1926.651 | confirmed |
| 7 | heavy-equipment | Option (2): 20 ft clearance for lines up to 350 kV; Table A: 10 ft for lines up to 50 kV | OSHA 29 CFR 1926.1408 | confirmed |
| 8 | heavy-equipment | Locate colors: red = electric, yellow = gas/oil/steam, orange = communications, blue = potable water | APWA Uniform Color Code PDF | confirmed |
| 9 | heavy-equipment | Load chart: structural capacity vs. capacity limited by stability; computing net capacity | 29 CFR 1926 Subpart CC App. C (Cornell LII) | confirmed (App. C lists both as operator exam topics; it does not list the deduction items, which come from manufacturer charts) |
| 10 | utility | Class 2 glove max use voltage **17,000 V AC rms** (Table I-4). Gloves inspected before each day's use and given an air test with that inspection (1910.137(c)(2)) | OSHA 29 CFR 1910.137 | confirmed; wording tightened, see edits |
| 11 | utility | Ground order: attach the ground-end first, then the line end with a live-line tool. Remove the line end first, then the ground-end (1910.269(n)(6)). Grounds placed to prevent hazardous potential differences, i.e. an equipotential zone ((n)(3)). Test for absence of voltage first ((n)(5)) | OSHA 29 CFR 1910.269 | confirmed |
| 12 | utility | MAD depends on voltage, the maximum transient overvoltage (engineering analysis or Table R-9 above 72.5 kV) and altitude (Table R-5 correction factors) | OSHA 29 CFR 1910.269 (l)(3), Tables R-5 to R-8 | confirmed |
| 13 | utility | 25,000 VA ÷ 7,200 V = **3.47 A** | arithmetic | confirmed, answerable |
| 14 | utility | OTDR does not replace the OLTS: insertion loss with a light source and power meter "is still required". Clean connectors before testing; dust caps do not keep them clean | FOA Tech Topic TT3, https://foa.org/tech/guides/TT3.pdf | confirmed |
| 15 | plant | Pounds formula lb/day = MGD × mg/L × 8.34: 3 × 2.5 × 8.34 = **62.55 lb/day** | Oregon OHA Operator Math PDF + arithmetic | confirmed |
| 16 | plant | CT = residual concentration × contact time (T10). Required CT rises with colder water, higher pH, a higher log-inactivation target, and differs by organism and disinfectant | NC DEQ CT Method Reference Guide | confirmed |
| 17 | plant | Low-water cutoff shuts off the burner before water drops out of sight in the glass; tested by evaporation or slow-drain test (plus quick-drain tests) | MN DLI Boiler Safety PDF; Cornell EHS boiler program | confirmed |
| 18 | plant | Bottom blowdown removes sediment and sludge and keeps solids within limits | MN DLI Boiler Safety PDF; Seattle SDCI "What every boiler operator should know" (lists bottom and surface blowdown) | confirmed (no source read explains surface blowdown's purpose, i.e. skimming dissolved solids, but the premise that both types exist is confirmed) |
| 19 | passenger | Bus with passengers stops within 50 ft of, and not closer than 15 ft to, the tracks | eCFR 49 CFR 392.10(a) | confirmed |
| 20 | passenger | Passenger carriers: no driving more than 10 h after 8 consecutive hours off duty (15-h on-duty limit) | eCFR 49 CFR 395.5(a) | confirmed |
| 21 | passenger | 1 s per 10 ft of length below 40 mph, +1 s above 40 mph: a 40-ft bus at 50 mph needs **5 s** | Oregon CDL Manual Section 2 (worked example: 4 s / 5 s) | confirmed |
| 22 | passenger | S endorsement requires first qualifying for the P endorsement (383.123(a)(1)) | eCFR 49 CFR 383.123 | confirmed |
| 23 | passenger | Danger zone up to 30 ft in front (first 10 ft most dangerous) and 10 ft on the sides and rear; mandatory evacuation for fire or threat of fire, or when stalled on or next to a crossing | Oregon CDL Manual Section 10 | confirmed |
| 24 | recreation | Timed event: 20-yd swim, surface dive to 7–10 ft, retrieve a 10-lb object, 20-yd return on the back, exit without ladder, within **1 min 40 s** | University of Houston lifeguard fact sheet | confirmed |
| 25 | recreation | Adult CPR: 100–120/min, at least 2 in (5 cm), avoid > ~6 cm | AHA Adult BLS guidelines | confirmed |
| 26 | recreation | Wait at least 30 min after the last thunder; each new thunder restarts the count | NWS lightning-sports page | confirmed |
| 27 | recreation | Before AED pads: remove clothing and wipe the chest dry | Red Cross AED steps | confirmed |
| 28 | quant | Put-call parity C − P = S − Ke^(−rT); if violated, sell the rich side and buy the synthetic | Northwestern Kellogg arbitrage-restrictions notes | confirmed |
| 29 | quant | Annualizing by √(periods) assumes IID returns; serial correlation breaks it (overstated by up to 65% in Lo's example) | Lo (2002), FAJ abstract, CFA Institute | confirmed |
| 30 | quant | Expected flips to HH = **6** (E = ½(1+E) + ¼(2+E) + ¼·2 → E = 6; 200k-trial simulation gave 6.001) | derivation + simulation | confirmed |
| 31 | quant | ATM call ≈ 0.4·S·σ·√T = 0.4 × 100 × 0.2 × 1 = **$8** (exact Black-Scholes 7.97) | arithmetic + BS in Python | confirmed |
| 32 | quant | Min corr with ρ₁ = ρ₂ = 0.8: ρ₁ρ₂ − √((1−ρ₁²)(1−ρ₂²)) = 0.64 − 0.36 = **0.28** | PSD bound, arithmetic | confirmed |
| 33 | quant | d(W²) = 2W dW + dt | Imperial College stochastic-processes notes (Itô formula, ∫W dW = ½W² − ½t) | confirmed |
| 34 | hardware | Use nonblocking for sequential logic; blocking in clocked blocks causes ordering races | Cummings SNUG 2000 (hosted on rfsoc.mit.edu) | confirmed |
| 35 | hardware | A × B + C max = 255 × 255 + 255 = 65,280 < 65,536 = 2¹⁶: **16 bits** | arithmetic | confirmed |
| 36 | hardware | Per-bit sync of a multi-bit value can capture a value that never existed; async FIFOs Gray-code their pointers | applied-ee notebook on CDC (secondary; matches the Cummings FIFO paper, whose PDF was only on Scribd) | confirmed |
| 37 | hardware | Sequencer, driver and monitor roles; the scoreboard takes transactions from monitors and compares them with an independent model | UT Austin verification lecture 10-2; DVCon "Monitors, monitors everywhere" | confirmed |
| 38 | embedded | volatile stops caching and elision of accesses; cases: memory-mapped registers, data changed by async handlers; it gives no atomicity | SEI CERT DCL22-C | confirmed |
| 39 | embedded | MISRA C:2023 Dir 4.12 "Dynamic memory allocation shall not be used" (undefined behavior, unpredictability) | MathWorks MISRA Dir 4.12 page | confirmed |
| 40 | embedded | Priority inversion (medium task preempts a low task holding the mutex) fixed by priority inheritance (Mars Pathfinder VxWorks flag) | JHU CS318 Mars Pathfinder report | confirmed |

**Fact errors found: 0.** One wording imprecision (#10) was tightened.

## Edits made

All in eval/data/questions/utility-line-telecom-installation.json. No question changed lists, and every
list still has 8.
1. knowledge: "...why do you air-test gloves before each use?" → "...why do you air-test gloves before
   each day's use?" This matches OSHA 1910.137(c)(2)'s wording.
2. hypothetical: "How would you keep yourself and your crew safe in the sixteenth hour of a storm
   restoration shift?" → "Sixteen hours into a storm restoration shift, you notice a crew member starting
   to skip steps on their cover-up. What would you do?" This removes the knowledge reading.

No other file was edited.

## Step 5

`python tools/check_questions.py` returns PASS on all nine files after the edits.
