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

FACTS_TABLE

## 4. Source URLs opened

SOURCES_TABLE

## 5. Edits made

1. `emergency-medical-services.json` hypothetical: replaced the 400-pound patient question (see #1).
2. `emergency-medical-services.json` knowledge: "your primary assessment" became "the steps of a primary assessment".
3. `welding-machining.json` hypothetical: reworded the chatter question to a judgment call (see #2).
4. `aviation-pilot.json` hypothetical: reworded the engine-fire-after-V1 question to a CRM judgment call (see #3).
5. `manufacturing-production.json` experience: removed the mixed "why did you leave" clause.

No other file needed changes. `python tools/check_questions.py` passes on all 17 files after the edits.
