# Audit A2: final blind audit of 18 engineering, science and education files

Files: civil-engineering, mechanical-engineering, electrical-engineering, chemical-engineering,
industrial-manufacturing-engineering, aerospace-engineering, architecture, engineering-technicians-drafting,
lab-research-science, environmental-science, clinical-research, social-science-research, psychology,
k12-teaching, higher-education, early-childhood-education, library-science, instructional-design-training.

I read SPEC.md in full, including every ruling under "Rulings made during review", before labeling.

## 1. Blind labeling

`python tools/blind_audit.py dump /tmp/A2.json <18 files>` gave 576 questions. I labeled all of them from the
dump alone, without the key, question files or reviews, and saved the labels to /tmp/A2-labels.json.

`python tools/blind_audit.py compare /tmp/A2.json /tmp/A2-labels.json`:

**573/576 agree (99.5%)**

## 2. Disagreements and how I settled them

All three are the same kind of question: a "Suppose…" scenario that asks for a technical diagnostic method.
Under the tense test it is `hypothetical`. Under the ruling that a "How would you…" asking for the field's
standard method is `knowledge`, it could be `knowledge`. A careful reader could argue either way, so each one
is **truly ambiguous**. I reworded each to add a people or trade-off element, which makes it clearly
`hypothetical`. It stays in the hypothetical list, so every list still has 8.

| file | original (file said hypothetical, blind said knowledge) | rewording (hypothetical) |
|---|---|---|
| mechanical-engineering | Suppose your FEA results and your hand calculations disagree by 40 percent. What would you check first? | Suppose your FEA results and your hand calculations disagree by 40 percent, and the program manager wants a single stress number for tomorrow's design review. What would you tell them? |
| industrial-manufacturing-engineering | Suppose a supplier's parts are all in spec but your assembly still fails. What would you look at? | Suppose a supplier's parts are all in spec but your assembly still fails, and the supplier and your assembly lead each blame the other. How would you handle it? |
| social-science-research | Suppose your survey's response rate came in at 8 percent. How would you judge whether nonresponse bias is a problem? | Suppose your survey's response rate came in at 8 percent and the client still wants the results published next week. What would you tell them? |

### Ambiguous items where the labels agreed, also fixed

These matched the file label, but only because my own judgment on these borderline cases happened to
match. A test label must not be ambiguous, so I applied the same rule to them.

| file | original | change | reason |
|---|---|---|---|
| lab-research-science (H) | Suppose your western blot shows no bands at all, not even the loading control. How would you troubleshoot it? | …, and your PI expects the figure at tomorrow's lab meeting. What would you do? | Same pure-diagnostic class as the three above |
| lab-research-science (H) | How do you handle a spill of a chemical you don't recognize at your bench? | If you found an unlabeled chemical spilled on a shared bench and nobody in the lab would say it was theirs, what would you do? | A habit question (`hypothetical`) that asks for a standard safety procedure (`knowledge`) |
| electrical-engineering (H) | Suppose a conveyor motor trips its overload every afternoon but runs fine in the mornings. How would you track down the cause? | Suppose a conveyor motor trips its overload every afternoon, and the shift supervisor asks you to just raise the overload setting so production can keep running. What would you do? | Pure diagnostic method |
| engineering-technicians-drafting (H) | Suppose a test fixture gives readings that don't match the expected values. How would you troubleshoot it? | …, and the engineer needs the test data by the end of the day. What would you do? | Pure diagnostic method |
| aerospace-engineering (V) | What first got you interested in aerospace? | What draws you to aerospace rather than another branch of engineering? | "first" invites a dated fact from the past, close to the "When did you first decide" ruling (`experience`) |
| library-science (V) | What first sparked your interest in library and archives work? | What draws you to library and archives work as a career? | Same as above |
| early-childhood-education (V) | Which age group do you most enjoy working with, toddlers or pre-K? | Which age group would you most like to teach, toddlers or pre-K, and why? | "enjoy working with" assumes hands-on use, like the "which tool do you prefer working with" ruling |
| library-science (V) | Which area do you enjoy most: reference, cataloging, youth services or archives? | Which area would you most like to focus on: reference, cataloging, youth services or archives? | Same as above |

I left these alone on purpose. Situational incident questions that ask for a plan or next step (relief
valve lifted, noisy gearbox, pilot-plant scale-up, customer complaint) involve operational judgment, so they
are clearly `hypothetical`. Preference questions about kinds of work ("Do you prefer bench work…",
"Do you prefer facilitating live sessions…") ask for a view, not a claim of use.

**Tricky cases:** every edit kept a "Suppose/If…" framing, and no edit touched the existing tricky items
(for example, hypotheticals with past-tense verbs such as "If you learned that a supplier had substituted…").
Every edited file still has at least 2 tricky cases per grounding.

**Label fixes (questions moved between lists):** 0. The 3 disagreements and 8 extra ambiguous items were
fixed by rewording in place: 11 rewordings in total.

## 3. Source URLs opened (at least 2 per file; all loaded and were on topic)

Bash could not reach these hosts (the proxy blocks them), so every check below used WebFetch.

| file | sources opened | result |
|---|---|---|
| civil | targetjobs civils technical interviews; Workable civil engineer questions; NCEES PE Civil Structural spec | load; cover loads, beams, foundations, retaining walls, hydraulics, codes |
| mechanical | ASME five interview questions; NCEES PE Mech MDM spec | load; thermodynamics, fatigue, shafts, bearings, fasteners, tolerances |
| electrical | NCEES FE Electrical spec; Teal electrical engineer | load; circuits, power, controls, voltage drop, protection |
| chemical | AIChE CEP hiring managers; Teal process engineer | load; process safety, control, heat exchangers, distillation, PHA |
| industrial-manufacturing | ASQ CQE BOK; Teal manufacturing engineer | load; MSA, control charts, sampling, FMEA, CAPA, Cp/Cpk/Pp/Ppk |
| aerospace | Insight Global aerospace; Glassdoor honeycomb failure question | load; jet vs rocket, subsystem integration, honeycomb failure modes |
| architecture | Teal architect; NCARB ARE 5.0 guidelines (MIT copy) | load; codes, envelope, CA, budget. ARE text was cut off and its detailed content sections were not visible |
| drafting | BLS drafters OOH; Teal drafter | load; CAD, layers, redlines, accuracy |
| lab | Rutgers iJOBS "From Bench to Offer"; Rockefeller RA interview best practices | load; both are interview guides for lab scientists. Rockefeller is general (no technique or safety content) |
| environmental | Teal environmental consultant; BLS environmental scientists | load; Phase II ESA, chlorinated solvents, field conditions, NEPA |
| clinical | ACRP "FDA publishes ICH E6(R3)"; Betterteam CRC questions | load; E6(R3) posted by FDA 9 Sep 2025, risk-based quality management |
| social-science | Stats NZ survey design guide 6th ed.; Indeed economist questions | load; double-barrelled items, frames, nonresponse, error sources |
| psychology | APA gradPSYCH internship interviews; Millersville school psych questions | load; 504 vs IEP, re-evaluation, RTI vs discrepancy, diagnosis disagreement |
| k12 | Edutopia 11 questions; UW-Madison teaching questions | load; disruption, engagement, LRE, IEPs, DEI |
| higher-ed | UW academic interviews; Loyola faculty questions | load; teaching philosophy, non-majors, students in research |
| early-childhood | NAEYC DAP principles; Teal preschool teacher | load; play, domains, DAP, separation anxiety |
| library | ILF sample questions; UW-Madison iSchool interview toolkit | load; ILF lists the book-labeling, out-of-print copying and aide-cut scenarios used in the file |
| instructional-design | ATD 10 questions; Cathy Moore blog questions | load; needs analysis, overruled design decision, virtual engagement, goals |

## 4. Facts checked (at least 4 knowledge questions per file)

| file | fact in question | source | result |
|---|---|---|---|
| civil | Max moment for simply supported UDL beam is wL²/8 at midspan | UBC "Simply supported beam" notes | correct |
| civil | ACI 318 tension-controlled (εt ≥ 0.005) gets φ = 0.90 | U. Michigan concrete beam lecture | correct |
| civil | Dead and live loads get different LRFD factors because live load is more uncertain | Simpson Strong-Tie SE blog | supported (in a comment thread) |
| civil | Manning's full-pipe capacity depends on n, size (A, R) and slope | TxDOT Hydraulic Design Manual | correct |
| mechanical | Aluminum alloys have no true endurance limit | Wikipedia "Fatigue limit" | correct |
| mechanical | Lumped capacitance is valid for Bi < 0.1 | Wikipedia "Biot number" | correct |
| mechanical | Bonus tolerance comes from departure from MMC | gdandtbasics.com | correct |
| mechanical | Bolted joints self-loosen under transverse vibration (Junker test) | Wikipedia "Junker test" | correct |
| electrical | Wye: V_LL = √3·V_LN; P = √3·V_LL·I_L·pf | U. Utah ECE 3600 notes | correct |
| electrical | Phase margin is read at the 0 dB gain crossover, measured from −180° | Wikipedia "Phase margin" | correct |
| electrical | Integral windup comes from actuator saturation | Wikipedia "Integral windup" | correct |
| electrical | Anti-aliasing filter attenuates content above Nyquist (500 Hz at 1 kHz) | Wikipedia "Anti-aliasing filter" | correct |
| chemical | PFR gives higher conversion than a CSTR of the same volume (positive order) | U. Michigan Elements of CRE | correct |
| chemical | Stages go to infinity as reflux approaches minimum (pinch) | URI distillation tutorial | correct |
| chemical | Exothermic reversible: higher T lowers equilibrium conversion and raises rate | U. Michigan Elements of CRE ch. 11 | correct |
| chemical | HAZOP: guide word + parameter = deviation | U. Michigan SAFeCHE HAZOP tutorial | correct |
| industrial | Gage R&R: <10% acceptable, 10–30% marginal, >30% unacceptable (AIAG) | Minitab support | correct |
| industrial | Western Electric rules | NIST e-Handbook 6.3.2 | correct |
| industrial | Cpk uses within-subgroup σ; Ppk uses overall σ | iSixSigma | correct |
| industrial | Balance efficiency = Σt / (n × cycle time). For 40/55/35/50 s: bottleneck 55 s, 180/220 = 81.8% | Univ. of West Bohemia line balancing notes | formula correct; computed answer fits the question |
| aerospace | Hohmann transfer uses two burns; bi-elliptic wins only at radius ratio ≥ 11.94, so Hohmann for an LEO raise | Wikipedia "Hohmann transfer orbit" | correct |
| aerospace | Tsiolkovsky: Δv = Isp·g0·ln(m0/mf) | Wikipedia "Tsiolkovsky rocket equation" | correct |
| aerospace | CD nozzle: Mach 1 at throat; diverging section accelerates supersonic flow | Wikipedia "De Laval nozzle"; NASA GRC | correct |
| aerospace | Margin of safety is computed after the design factor; negative MS fails | Wikipedia "Margin of safety" | correct |
| aerospace | Honeycomb failure modes (wrinkling, dimpling, core shear/crush, disbond) | Glassdoor (file's own source) | correct |
| architecture | ADA route: running slope ≤ 1:20, cross slope ≤ 1:48, 36 in clear width; steeper than 1:20 is a ramp | US Access Board, 2010 ADA Standards ch. 4 | correct |
| architecture | Fire wall is structurally independent and runs foundation to roof; barriers and partitions are not | STRUCTURE magazine | correct |
| architecture | South facades: horizontal overhangs; east/west: vertical, egg-crate or movable shading | U. Idaho ARCH 463 shading slides | correct |
| architecture | MasterFormat: 50 divisions, three-part SectionFormat | Wikipedia "MasterFormat" | correct |
| drafting | Third-angle projection is the US standard (ASME Y14.3); first-angle in Europe/ISO | Xometry | correct |
| drafting | LOTO (29 CFR 1910.147) covers servicing where unexpected startup or energy release could injure | OSHA | correct |
| drafting | Model space vs paper space (layouts, viewports) | Missouri S&T course notes | correct |
| drafting | Datum reference frame: three perpendicular planes; precedence primary/secondary/tertiary | NIST J. Res. 104(4) | correct |
| lab | Class II A2 BSCs recirculate air, and HEPA does not catch vapors, so use a fume hood for volatile solvents | U. Illinois DRS | correct |
| lab | BH controls FDR; Bonferroni controls FWER and is too conservative for thousands of tests | Wikipedia "False discovery rate" | correct |
| lab | Reversed-phase: nonpolar stationary phase; polar compounds elute first | Wikipedia "Reversed-phase chromatography" | correct |
| lab | Ct is the cycle where signal crosses threshold; reference gene normalizes input | Wikipedia "Real-time PCR" | correct |
| environmental | Wetland delineation uses three parameters: vegetation, soils, hydrology | EPA CWA 404 page | correct |
| environmental | EIS is required for a major federal action significantly affecting the environment; otherwise EA/FONSI | EPA NEPA review process | correct |
| environmental | HQ = dose / RfD (or MRL); HQ > 1 exceeds the guideline but is not a probability of harm | ATSDR PHA guidance | correct |
| environmental | ASTM E1527-21 and RECs are part of AAI Phase I | EPA Brownfields AAI | consistent (the page uses REC but does not define it) |
| clinical | 21 CFR 50.25(a) lists 8 basic elements of consent | eCFR | correct |
| clinical | SAE criteria (death, life-threatening, hospitalization, disability, congenital anomaly, important medical event) | Wikipedia "Serious adverse event" (cites FDA) | correct |
| clinical | ALCOA = Attributable, Legible, Contemporaneous, Original, Accurate | UPenn clinical research source documentation | correct |
| clinical | Form FDA 1572 is signed by the investigator | HHS/FDA 1572 FAQ information sheet | correct |
| clinical | ICH E6(R3) brings risk-based quality management and monitoring | ACRP (file's own source) | correct |
| social-science | Omitted variable bias needs both conditions: affects Y and correlates with X | Wikipedia "Omitted-variable bias" | correct |
| social-science | Valid IV needs relevance and exogeneity (exclusion) | Wikipedia "Instrumental variables estimation" | correct |
| social-science | TSE components: sampling error plus nonsampling error (specification, frame, nonresponse, measurement, processing) | Wikipedia "Total survey error"; Stats NZ guide | correct |
| social-science | Leading, lagging and coincident indicators, with examples | Wikipedia "Economic indicator" | correct |
| psychology | IDEA re-evaluation: no more than once a year, at least once every 3 years | 34 CFR 300.303 (eCFR) | correct |
| psychology | Standard score 70 (mean 100, SD 15) is z = −2, about the 2nd percentile | Wikipedia 68–95–99.7 rule (2.28% below −2 SD) | correct; the question asks "roughly", so it is fine |
| psychology | Tarasoff duty to warn or protect an identifiable victim limits confidentiality | Wikipedia "Tarasoff v. Regents" | correct |
| psychology | 504 plan (Section 504) vs IEP (IDEA) | Understood.org | correct |
| psychology | RTI tiers vs the discrepancy model | Wikipedia "Response to intervention" | correct |
| k12 | LRE: educate with nondisabled peers to the maximum extent appropriate | 34 CFR 300.114 (eCFR) | correct |
| k12 | Accommodation changes how; modification changes what is learned | Understood.org | correct |
| k12 | Backward design: results, then evidence, then learning plan | Wikipedia "Understanding by Design" | correct |
| k12 | MTSS/RTI tiers 1–3 | Wikipedia "Response to intervention" | correct |
| higher-ed | FERPA rights transfer to postsecondary students; dependent-student exception for parents | Wikipedia "FERPA" | correct; the question asks "why or why not", so the nuance is the expected answer |
| higher-ed | Constructive alignment comes from Biggs | Wikipedia "Constructive alignment" | correct |
| higher-ed | Revised Bloom: Remember, Understand, Apply, Analyze, Evaluate, Create | Wikipedia "Bloom's taxonomy" | correct |
| higher-ed | Retrieval practice improves retention, and spacing increases the effect | Wikipedia "Testing effect" | correct |
| early-childhood | ZPD (Vygotsky) and scaffolding (Wood, Bruner, Ross) | Wikipedia "Zone of proximal development" | correct |
| early-childhood | Phonological awareness: syllables, onset-rime, phonemes; rhyme activities for 4-year-olds | Wikipedia "Phonological awareness" | correct |
| early-childhood | Developmental domains: physical, cognitive, social-emotional, linguistic, approaches to learning | NAEYC DAP principles (file's source) | correct |
| early-childhood | Play is central to learning, birth through age 8 | NAEYC DAP principles | correct |
| library | MPLP: Greene & Meissner 2005; trades processing depth for access | Wikipedia "More Product, Less Process" | correct |
| library | Section 108 allows preservation/replacement copies and copies for users, under conditions | US Copyright Office, Title 17 ch. 1 | correct |
| library | Respect des fonds (don't mix provenances) vs original order (keep creator's order) | SAA Dictionary, "Provenance" entry | correct; SAA notes the two were once synonyms but now names them as distinct parts of provenance |
| library | DACS is a content standard; EAD is an encoding standard for finding aids | Wikipedia "Encoded Archival Description" | correct |
| library | LC is favored by large academic and research libraries | Wikipedia "Library of Congress Classification" | correct |
| instructional-design | Kirkpatrick levels: Reaction, Learning, Behavior, Results | Wikipedia "Donald Kirkpatrick" | correct |
| instructional-design | xAPI vs SCORM: tracks learning outside the LMS, actor-verb-object statements, LRS | Wikipedia "Experience API" | correct |
| instructional-design | Knowles' adult learning assumptions | Wikipedia "Andragogy" | correct |
| instructional-design | ADDIE phases | Wikipedia "ADDIE Model" | correct |

**Fact errors found: 0.** No knowledge question needed a change. Some checks were limited by the sources:
- WebFetch hit its hourly limit once, and the run then waited for the reset.
- I could not read three FDA or Education Department pages (fda.gov 1572 page, studentprivacy.ed.gov, the
  eCFR 312.32 page). I used the HHS-hosted FDA FAQ, Wikipedia and other sources instead.

## 5. Edits made (all in place; every list still has exactly 8)

1. mechanical-engineering, hypothetical: FEA vs hand-calc question reworded (see section 2)
2. industrial-manufacturing-engineering, hypothetical: in-spec parts question reworded
3. social-science-research, hypothetical: 8 percent response-rate question reworded
4. lab-research-science, hypothetical: western blot question reworded
5. lab-research-science, hypothetical: unknown-chemical spill question reworded
6. electrical-engineering, hypothetical: conveyor overload question reworded
7. engineering-technicians-drafting, hypothetical: test fixture question reworded
8. aerospace-engineering, views: "What first got you interested…" reworded
9. library-science, views: "What first sparked your interest…" reworded
10. early-childhood-education, views: "Which age group do you most enjoy working with…" reworded
11. library-science, views: "Which area do you enjoy most…" reworded

No sources, topics or notes were changed.

## 6. Checker

`python tools/check_questions.py` on all 18 files: **18/18 PASS** after the edits.
