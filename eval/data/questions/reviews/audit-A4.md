# Audit A4: law-enforcement, firefighting, security-guard, culinary, food-service-hospitality, custodial-housekeeping, landscaping-grounds, beauty-cosmetology, fitness-training, childcare, hotel-travel-hospitality

Auditor: independent final auditor. I read SPEC.md in full and applied every ruling under "Rulings made during review". I labeled the questions blind from `/tmp/A4.json` before I opened any question file, key or review.

## 1. Blind label agreement

`python tools/blind_audit.py compare /tmp/A4.json /tmp/A4-labels.json`:

**350/352 agree (99.4%)**

## 2. Disagreements and how I resolved them

| # | File | Question | File label | Blind label | Resolution |
|---|---|---|---|---|---|
| 1 | landscaping-grounds | "If you were in charge of our grounds, what would you change about how the property looks?" | views | hypothetical | **Ambiguous.** It asks for an opinion of the property, which is views, but the "If you were… what would you change" framing reads as hypothetical. A careful person could argue either way. I reworded it so the label is clear: **"What's your honest opinion of how our grounds look right now?"** (views). It stays in views, and views still has 8. |
| 2 | childcare | "Why did your last nanny position end?" | experience | views | **The file is wrong, and the question is ambiguous.** The ruling says "Why are you leaving / why did you leave your last job?" is views, because it asks for reasons. But "why did it end" could also be answered with a past fact (the family moved, the contract ended). I took it out of experience. I put a reworded form that matches the ruling into views: **"Why are you looking to leave your current position?"** To keep views at 8, I dropped the generic "What would you hope to get out of this job?" I wrote a new experience question to replace it: **"How many children were you responsible for at one time in your last job?"** This one is tricky because it has no "you did" verb. |

Tricky cases after the edits: landscaping views still has 2 or more (working outside in all weather, early-morning and Saturday availability, the sponsored licence question). Childcare views has the past-tense "What drew you…", the overnights logistics question and the new "Why are you looking to leave…". Childcare experience has "Are you currently certified…" and the new "How many children were you responsible for…".

Near-misses that agreed but that I looked at again: "Imagine the child you're watching starts choking… What are your steps?", "A grease fire starts on the range next to you…" and "If a client's connecting flight were cancelled… how would you get them rebooked?" All three are hypothetical in the files and in my labels: each is a situation that calls for judgment, not a request to recite a standard. I made no change.

## 3. Facts checked (at least 4 knowledge facts per file)

Every source below was opened with WebFetch during this audit and loaded. "OK" means the fact the question relies on matches the source.

**law-enforcement**
- Graham v. Connor uses objective reasonableness under the Fourth Amendment, judged from the view of a reasonable officer on the scene and not with 20/20 hindsight. The factors are severity of the crime, immediate threat, and resisting or fleeing. Source: Cornell LII 490 U.S. 386 (file source). OK
- Miranda is required for custodial interrogation. Source: Cornell LII Wex (file source). OK
- An officer has a duty to intervene in excessive force, and it is both a legal and a policy matter (§1983 liability, applies regardless of rank). Source: Stanford use-of-force module (file source). OK
- Agencies moved away from the step-by-step continuum because it did not match Graham's objective-reasonableness standard and could push officers to escalate step by step. They now emphasize decision-making models and de-escalation. Source: Police Magazine (file source). OK

**firefighting**
- Two-in, two-out: at least two enter the IDLH atmosphere and stay in visual or voice contact, and at least two stay outside. Source: OSHA 29 CFR 1910.134(g)(4) (file source). OK
- PASS = Pull, Aim, Squeeze, Sweep. Source: OSHA eTool (file source). OK
- The fire tetrahedron is heat, fuel, oxygen and the chemical chain reaction. Source: USC EHS (file source). OK
- NFPA 704: blue = health, red = flammability, yellow = instability, white = special hazards. Source: UMass Boston EHS (file source). OK

**security-guard**
- The six shoplifting-stop steps: approach, select, conceal, continuous observation, failure to pay, approach outside. Source: CrimeDoctor probable-cause page (file source). OK
- Merchant or private detention authority comes from shopkeeper statutes or citizen's arrest, not police powers, and searches are left to police. This supports the private-versus-police authority question. Source: CrimeDoctor detention page (file source). OK
- Shrink sources are external theft, employee theft, administrative error and vendor fraud. Source: NRF National Retail Security Survey 2017 (PDF). OK
- Tailgating is unauthorized following through a controlled door. Prevention includes training, turnstiles, mantraps and guards. Source: TechTarget definition. OK

**culinary**
- The danger zone is 41–135 °F, and TCS food must be discarded after 4 hours in it. Source: University of Minnesota Extension (file source). OK
- Two-stage cooling is 135→70 °F within 2 h, then 70→41 °F within 4 more hours (6 h total). Source: Texas DSHS cooling fact sheet (file source). OK
- Poultry must reach 165 °F (instantaneous). Source: Alabama Department of Public Health temperature chart (file source). OK
- Walk-in shelf order from top to bottom is ready-to-eat, whole seafood or whole cuts, ground meats, then poultry at the bottom. Source: Wisconsin DATCP refrigerator storage chart. OK

**food-service-hospitality**
- Acceptable ID is government-issued, with photo, DOB, description and not expired. The FLAG checking method applies. Source: California ABC, Checking identification (file source). OK
- Signs of intoxication fall under reactions, inhibitions, appearance, coordination and judgment. Source: California ABC, Intoxication (file source). OK
- When to wash hands (after the restroom, after handling dirty dishes, when switching from raw to ready-to-eat, and so on). Source: Oregon Department of Agriculture handwashing fact sheet (file source). OK
- When to change gloves: soiled or torn, a new task, every 4 h, after raw meat; wash hands before gloving. Source: Oregon Department of Agriculture gloves fact sheet (file source). OK

**custodial-housekeeping**
- Cleaning, sanitizing and disinfecting are different, and contact or wet time must be met. Source: CDC, When and how to clean and disinfect (file source). OK
- An SDS has 16 sections under HazCom. Source: OSHA QuickCard (file source). OK
- Bleach plus ammonia makes toxic chloramine gas. Source: Washington State Department of Health (file source). OK
- To handle a found syringe, use tongs or pliers, don't recap it, put it in a puncture-resistant container needle-down, and dispose of it properly. Source: Public Health Seattle & King County (file source). OK

**landscaping-grounds**
- The one-third mowing rule. Source: UC IPM (file source). OK
- Lilac and forsythia bloom on old wood, so prune them right after flowering. Source: Penn State Extension (file source). OK
- "The label is the law": using a pesticide inconsistently with its labeling violates federal law. Source: EPA (file source). OK
- IPM definition: thresholds, monitoring and identification, prevention, least-risk control. Source: EPA IPM principles. OK
- Pre-emergent vs post-emergent herbicide. Source: University of Minnesota Extension, crabgrass. OK

**beauty-cosmetology**
- Non-electrical tools need an EPA-registered liquid disinfectant (bactericidal, fungicidal, virucidal), after debris is removed and the tool is washed with soap and water. Source: California Board of Barbering and Cosmetology, Article 12 (file source). OK
- Buffers, pumice, emery boards and wax sticks are single-use. Nippers, pushers, clippers and metal files can be disinfected. Source: the same Article 12 (§981, §979). OK
- A patch test is needed before each coal-tar dye use, and coal-tar dye is not approved for brows or lashes (risk of blindness). Source: FDA, Hair dyes (file source). OK
- Massage restrictions are patient-wide (general) or site-specific (local). Source: NYSED Office of the Professions (file source). The page uses "patient-wide" and "site-specific" rather than "general" and "local", but the idea is the same. OK

**fitness-training**
- PAR-Q+: a YES on the first 7 questions sends the client to pages 2–3. A YES on those follow-up questions means they should get the ePARmed-X+ or see a qualified professional. Source: PAR-Q+ 2015 PDF (file source). OK
- For hypertrophy, the ACSM stand gives 6–12 RM emphasis with 1–2 min rest. For endurance it gives 40–60% 1RM, more than 15 reps and under 90 s rest. For progressive overload it gives a load increase of 2–10%. Source: ACSM position stand, PubMed (file source). OK
- Trainers may not prescribe specific meal plans. They can give general guidance (Dietary Guidelines, MyPlate) and should refer to a registered dietitian. Source: ACE PT Manual Ch. 1 (file source). OK
- Overhead squat assessment compensations: feet turn out, knees cave, excessive forward lean, low back arches, arms fall forward. Source: NASM (file source). OK

**childcare**
- Safe sleep: on the back, with only a fitted sheet and no soft items. Source: NICHD Safe to Sleep (file source). OK
- Milestones by age 2 (two-word phrases, kicks a ball, runs, and so on). Source: CDC Act Early (file source). OK
- Child care providers are mandatory reporters. Source: DOJ Office for Victims of Crime (file source). OK
- Ratios exist for safety and development, and infants get the lowest ratio (recommended 1:3, group of 6 or fewer). Source: childcare.gov (HHS). OK

**hotel-travel-hospitality**
- ADR = room revenue ÷ rooms sold, and RevPAR = ADR × occupancy = room revenue ÷ available rooms. Source: Cvent (file source). OK
- Walking a guest means relocating them to a comparable nearby hotel when overbooked. Best practice is to verify, arrange ahead, and pay or transport the guest. Source: CoStar (STR) (file source). OK
- Minimum connecting time is the official shortest interval to transfer a passenger and bags between flights at an airport. Source: IATA MCT manual page. OK
- A credit-card or deposit-guaranteed reservation is different from a "hold until 6 PM" non-guaranteed one. Source: Oracle OPERA Cloud reservation types. OK

**Fact errors found: 0.**

Source URLs opened per file (every one loaded and supported the file's topics):
- law-enforcement: 4
- firefighting: 4
- security-guard: 2
- culinary: 3
- food-service-hospitality: 4
- custodial-housekeeping: 4
- landscaping-grounds: 3
- beauty-cosmetology: 3
- fitness-training: 4
- childcare: 3
- hotel-travel-hospitality: 2

Every file had at least 2 opened.

## 4. Edits made

- `landscaping-grounds.json` (views): changed "If you were in charge of our grounds, what would you change about how the property looks?" to "What's your honest opinion of how our grounds look right now?"
- `childcare.json` (experience): removed "Why did your last nanny position end?" and added "How many children were you responsible for at one time in your last job?"
- `childcare.json` (views): removed "What would you hope to get out of this job?" and added "Why are you looking to leave your current position?" This is views under the "why are you leaving" ruling.

No other files were changed. I did not add sources, because every fact checked was already backed by a file source, or the extra source only confirmed a fact that was already correct.

## 5. Format check

After the edits, `python tools/check_questions.py` passes for all 11 files.
