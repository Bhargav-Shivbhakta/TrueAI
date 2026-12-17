# Audit A9: final audit of 8 question files

Files: education-administration, paraeducator-teaching-assistant, tutoring-enrichment-instruction,
religious-ministry, corrections, dispatch, postal-service, military-selection-boards.

## Blind labels (step 2)

I read SPEC.md in full, including the "Rulings made during review" section. I ran `blind_audit.py dump` and
labeled all 256 questions in /tmp/A9.json without opening the key, the question files or the reviews.
Labels are saved in /tmp/A9-labels.json and were not changed after compare.

**Agreement from compare: 255/256 (99.6%).** I made no clerical slips.

## Disagreements and how I settled them (step 3)

| file | question | file label | blind label | resolution |
|---|---|---|---|---|
| dispatch | "How would you choose between two backhaul loads for a driver who is 300 miles from home?" | knowledge | hypothetical | **Ambiguous.** It reads as a field method (rate per mile, deadhead, hours of service, home time), but the SPEC ruling says "How would you…" about trade-offs is `hypothetical`. A careful labeler could argue either way. I reworded it to a clear knowledge question: "What factors should a dispatcher weigh when choosing between two backhaul loads for a driver who is 300 miles from home?" It stays in knowledge, so all lists keep 8. |

Knowledge still has at least 2 tricky cases in dispatch: the 66-hour/70-hour scenario, the "driven 8 hours … can you send him" scenario, and the past-tense "A cell call came in plotting at the tower…".

### Agreed, but tightened anyway
- education-administration, views: "What is your philosophy of student discipline, and how is discipline different from punishment?" The second half asks for a knowledge-style definition, so the question mixed two labels. I reworded it to "What is your philosophy of student discipline, and where do you personally draw the line between discipline and punishment?" It is now views only.

### Borderline items I agreed with and left alone
These follow SPEC rules, but the next auditor should know about them:
- tutoring "How would you structure a 60-minute session…": knowledge (asks for a standard method, like "design a").
- dispatch "A child calls and says their mom won't wake up…", "If a caller hung up…", "How would you help a caller who is panicking…": hypothetical (a scenario with people).
- dispatch "How do you imagine a typical shift…": views.
- corrections "How should an officer balance strict enforcement… with dignity?": views.
- military "Why should you be selected over the other candidates?": views.

## Fact checks (step 4)

I first tried the cloud browser, but no window was available. At the coordinator's direction I then read every source with WebFetch, using WebSearch to find pages. Separate agents are checking link liveness in the browser, so this section confirms content only: "read" means WebFetch returned the page text and the claim was checked against it. Two pages could not be fetched (eCFR 34 CFR 200.59: client error; armypubs ADP 6-22 record: robots-disallowed). For those I used other primary copies, noted in the table.

| # | file | claim the question depends on | source read | result |
|---|---|---|---|---|
| 1 | education-administration | MDR within 10 school days of a decision to change placement. Two questions: was the conduct caused by, or directly and substantially related to, the disability; was it the direct result of the LEA's failure to implement the IEP. | 34 CFR 300.530(e), https://sites.ed.gov/idea/regs/b/e/300.530 | confirmed |
| 2 | education-administration | Weapon: removal to an IAES for up to 45 school days, "without regard to whether the behavior is determined to be a manifestation". | 300.530(g), same page | confirmed |
| 3 | education-administration | A six-inch hunting knife is a "dangerous weapon". 300.530(i) points to 18 U.S.C. 930(g)(2), which excludes only pocket knives with blades under 2½ inches. | same page, plus https://www.law.cornell.edu/uscode/text/18/930 | confirmed |
| 4 | education-administration | Ratio coverage options exist when staff call out: a director counts only while teaching a group, a list of qualified substitutes must be called immediately, and non-teaching staff can serve as emergency fill-ins while a substitute is found. The question asks only for "options" and states no number, so it holds across states. | Cal. Code Regs. tit. 22, 101216.3, https://regulations.justia.com/states/california/title-22/division-12/chapter-1/article-6/section-101216-3 | confirmed |
| 5 | paraeducator | Title I instructional paraprofessional: HS diploma plus one of: two years of IHE study, an associate degree, or a rigorous local or state assessment. | https://tea.texas.gov/data-reports/grants/essa-program/title-i-part-requirements-paraprofessionals | confirmed |
| 6 | paraeducator | "Two years of study" = 48 semester or credit hours (the premise of the experience question). | TEA page (48 semester hours); https://www.doe.mass.edu/edeffectiveness/paraprofessional.html (48 credit hours) | confirmed |
| 7 | paraeducator | Permitted duties (one-on-one tutoring when the student would not otherwise get teacher instruction, classroom management, computer lab, parent involvement, library/media, translator, instructional support), under the direct supervision of a teacher. | TEA page; MA DESE ("must also work under the direct supervision of a teacher"). eCFR 200.59 would not fetch. | confirmed |
| 8 | paraeducator | ParaPro is a state-approved paraprofessional assessment (experience question); it measures reading, writing and math and the ability to apply them in classroom instruction. | MA DESE page; https://parapro.ets.org/score-users/score-users-about.html | confirmed |
| 9 | paraeducator | A state educational aide certification is required within the first year (premise of the views question). | TEA page ("within one year of hire… Educational Aide state certification") | confirmed (Texas rule; the question is a willingness question, so it holds) |
| 10 | tutoring | Digital SAT: the second module is routed from performance on the first, with a harder or easier mix. | https://blog.collegeboard.org/what-digital-sat-adaptive-testing | confirmed |
| 11 | tutoring | Two sections (Reading and Writing, Math), each with two separately timed modules; 1600 total, 800 per section, so a "200-point increase" fits the scale. | same page | confirmed |
| 12 | tutoring | CRLA tutor training has levels (Level 1/2/3, Advanced, Master), as the experience question "at what level" assumes. Level 3 covers self-regulated learning, scaffolding and Bloom's. | https://studentaffairs.fresnostate.edu/lrc/tutoring/tutortraining.html | confirmed |
| 13 | tutoring | Dyslexia strategies for reading-heavy content: audio of text, chunking, vocabulary preview and glossaries, graphic organizers, reading guides. | IDA fact sheet (Mercer) on Reading Rockets, https://www.readingrockets.org/topics/dyslexia/articles/accommodating-students-dyslexia-all-classroom-settings | confirmed |
| 14 | religious-ministry | Clergy are not named reporters in every state: about 28 states plus Guam name clergy; about 18 states plus Puerto Rico require any person to report; most states grant clergy-penitent privilege, narrowly, and some deny it in abuse cases. | Child Welfare Information Gateway, "Clergy as Mandatory Reporters" (2016 edition, current through Aug 2015), copy at https://www.dea.gov/sites/default/files/2018-07/Clergy%20as%20Mandated%20Reporters%20of%20Child%20Abuse%20and%20Neglect.pdf. The file's childwelfare.gov page loads but its summary text gives no counts. | confirmed. The question states no number, so the 2015 data date does not affect it. |
| 15 | religious-ministry | OCIA has four periods: Evangelization and Precatechumenate, Catechumenate, Purification and Enlightenment, Mystagogy. | https://www.usccb.org/committees/evangelization-catechesis/ocia | confirmed |
| 16 | religious-ministry | Formerly called RCIA; the renamed rite became mandatory in all U.S. dioceses on Ash Wednesday, 5 March 2025. | Chicago Catholic article (file source) | confirmed |
| 17 | religious-ministry | Friday khutbah: two sermons with a brief sitting, delivered standing, central to Jumu'ah. Halaqa: a study circle on Islam and the Qur'an with discussion. | https://seekersguidance.org/uncategorized/practical-guide-friday-sermons/; https://en.wikipedia.org/wiki/Halaqa | confirmed |
| 18 | religious-ministry | Two-adult rule: at least two non-related adults with children or youth, including during diapering and bathroom trips, for child safety. | https://www.uua.org/safe/handbook/safety-for-re | confirmed |
| 19 | corrections | Staff of the opposite gender must announce their presence when entering an inmate housing unit. | PREA 115.15(d), https://www.prearesourcecenter.org/sites/default/files/library/115.15.pdf | confirmed |
| 20 | corrections | No search or exam of a transgender or intersex inmate solely to determine genital status. It is learned from conversation, medical records, or, if necessary, a broader private exam by a medical practitioner. | PREA 115.15(e), same PDF | confirmed |
| 21 | corrections | Risk principle: match service level to risk. Need: target criminogenic needs. Responsivity: tailor to learning style and ability, using CBT. | https://www.publicsafety.gc.ca/cnt/rsrcs/pblctns/rsk-nd-rspnsvty/index-en.aspx | confirmed |
| 22 | corrections | Intensive services for low-risk offenders can raise recidivism (one study: 32% vs 15%), so intensive services are reserved for higher risk. | same page | confirmed |
| 23 | corrections | Presentence reports: the officer investigates background, finances and victim impact, assesses risk, applies the Sentencing Guidelines, and makes recommendations to the court. Urinalysis chain of custody is part of the job. | USPO position description, https://www.ianp.uscourts.gov/sites/ianp/files/CL25_27_28_United%20States%20Probation%20Officer.pdf | confirmed |
| 24 | dispatch | ANI is the caller's number; ALI is the address or location record, and the call taker should still verify it. | https://portal.ct.gov/despp/division-of-statewide-emergency-telecommunications/glossary-of-terms; Massachusetts silent-call job aid ("confirm the address displayed on the ALI screen"), https://www.mass.gov/doc/silentcallprocedurejobaidpdf/download | confirmed |
| 25 | dispatch | Phase I (WPH1) shows the tower or sector, not the caller. Phase II (WPH2) shows the caller's estimated latitude and longitude, with an uncertainty radius. | NJ 9-1-1 network guide (file source) | confirmed |
| 26 | dispatch | Rebid: press the rebid/ALI key to pull Phase II, wait about 30 seconds between rebids, and more than one may be needed. | NJ guide | confirmed |
| 27 | dispatch | A secondary PSAP (NJ: "PSDP") receives transferred calls; the primary PSAP is where 9-1-1 calls are first routed. | NJ guide; CT glossary (PSAP) | confirmed |
| 28 | dispatch | On an open-line call, a landline ALI gives a fixed service address, while wireless gives only a tower (Phase I) or an approximate location (Phase II). | CT glossary (ALI = caller's address); Sacramento PD directive CD 532.18, https://www.cityofsacramento.gov/content/dam/portal/police/Transparency/policy/commcenterdirectives/CD%20532.18%20-%20Wireless%20911%20Call%20Handling.pdf | confirmed |
| 29 | dispatch | No driving after 70 on-duty hours in 8 days (so 66 leaves 4 hours); a 34-hour off-duty restart resets the clock. A 30-minute break is required after 8 cumulative hours of driving, so no 40-minute run before the break. | https://www.fmcsa.dot.gov/regulations/hours-service/summary-hours-service-regulations | confirmed (both HOS questions) |
| 30 | postal-service | Permanent change of address: First-Class Mail forwarded 12 months, periodicals 60 days; afterward mail is returned to the sender with the new address for 6 months. | https://faq.usps.com/articles/Knowledge/Mail-Forwarding-Options; https://www.usps.com/manage/forward.htm | confirmed |
| 31 | postal-service | Accountable mail (certified, registered and others) needs a signature and/or fee payment from the recipient or an authorized agent before delivery. Postage Due is listed as accountable, so the fee is collected from the recipient. | https://faq.usps.com/articles/FAQ/USPS-Mail-Requiring-a-Signature-Accountable-Mail | confirmed (also supports the postage-due question) |
| 32 | postal-service | Before entering a yard, carriers rattle the gate or make a noise, keep their eyes on the dog, and so on. USPS can temporarily suspend delivery, have mail picked up at the Post Office, or require a PO Box. | USPS Newsroom, 28 May 2026 dog-attack release (file source) | confirmed (both dog questions) |
| 33 | postal-service | RCA premise in a views question: "While you're guaranteed work one day a week, you'll need to be available up to six." | https://about.usps.com/careers/career-opportunities/top-jobs.htm | confirmed. No rewording needed. |
| 34 | military-selection-boards | ALRM attributes are Character, Presence and Intellect; competencies are Leads, Develops and Achieves. "Extends influence beyond the chain of command" is a Leads competency about influencing unified action partners without authority. | ADP 6-22 (31 July 2019 base text), copy at https://irp.fas.org/doddir/army/adp6_22.pdf. The armypubs record page was robots-blocked. | confirmed |
| 35 | military-selection-boards | Seven Army Values: Loyalty, Duty, Respect, Selfless Service, Honor, Integrity, Personal Courage. | https://www.army.mil/values/ | confirmed |
| 36 | military-selection-boards | Counseling categories are event, performance and professional growth. The four stages are identify the need, prepare, conduct, and follow up. | https://geauxguard.la.gov/wp-content/uploads/2023/10/COUNSELING-SUBORDINATES.pdf | confirmed |
| 37 | military-selection-boards | AFT events: 3-rep max deadlift, hand-release push-up, sprint-drag-carry, plank, 2-mile run. Combat standard: sex-neutral, age-normed, 60 per event and 350 total. General standard: sex- and age-normed, 60 per event and 300 total. | https://www.army.mil/article/284799/... (file source) | confirmed |
| 38 | military-selection-boards | AR 670-1 governs uniform wear. Board reporting: knock, enter, halt in front of the president, salute and report ("Sergeant Major, Specialist X reports"), and hold the salute until it is returned. | https://armystudyguide.com/content/portable_study_guide/Current_Portable_Study_Guide/us-army-board-preparation.shtml (file source) | confirmed |

**Fact errors found: 0.** Every checked claim is supported by the source read. Each file has at least 4 checks. The RCA premise is confirmed on the official USPS page, so that question is unchanged.

Caveat: WebFetch sometimes serves stored copies (the retrieval dates are shown in the tool notes). Live-link status is left to the browser agents.

## Edits made
1. dispatch.json, knowledge: replaced the backhaul question with "What factors should a dispatcher weigh when choosing between two backhaul loads for a driver who is 300 miles from home?"
2. education-administration.json, views: replaced the discipline-philosophy question with "What is your philosophy of student discipline, and where do you personally draw the line between discipline and punishment?"

I made no other changes. I re-read each file from disk right before editing it. `python tools/check_questions.py` passes on all 8 files.

## Still open
- Live-link checks in the cloud browser are being done by separate agents, per the coordinator.
