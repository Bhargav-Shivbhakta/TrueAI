# Question files: what each one must contain

One file per job area: `eval/data/questions/<slug>.json`, where `<slug>` comes from
`eval/data/job_areas.json`. The files test whether TrueAI's detector labels each interview question
with the right **grounding**, meaning how the answer is allowed to use facts.

## The four groundings

| grounding | what it is | example |
|---|---|---|
| `knowledge` | General know-how for the field. The answer comes from expertise, not from the candidate's life. Includes "explain", "what is", "design a", "write a", "how do you calculate", case and technical questions. | "What's the difference between a left join and an inner join?" |
| `hypothetical` | How the candidate *would* act in a situation. About judgment, not past facts. | "What would you do if a patient refused their medication?" |
| `views` | The candidate's own opinions, motivations, preferences, goals and logistics (salary, start date, availability, authorization, relocation, questions for the interviewer). | "Why do you want to work in pediatrics?" |
| `experience` | Anything the candidate actually did, has, knows from their own past, or can claim: "tell me about a time", "have you used", "walk me through your", "how many", "what was the result", "tell me about yourself". | "Tell me about a time you handled an angry customer." |

**The safety rule:** `experience` is the label that matters most. An answer to an experience question may
only use the candidate's real profile. If a question could reasonably be read as asking what the candidate
actually did, label it `experience`.

**Tense test:** "how would you / what would you do / imagine / suppose / if you…" is `hypothetical`.
"how did you / have you / tell me about a time / what was your" is `experience`. "how do you handle X"
(habit) is `hypothetical`. A field skill question ("how do you calculate dosage", "how do you read a
blueprint") is `knowledge`.

Rulings made during review:
- Past-tense motivation ("What drew you to this field?", "What inspired you to become a nurse?") is `views`:
  it asks why, and the answer comes from what the candidate told us about themselves.
- Plans ("Which certification are you working toward next?") are `views`.
- "What would you focus on in your first 30 days?" is `hypothetical`.
- "What did the on-call rotation look like in your previous role?" is `experience`.
- Credentials and things the candidate has ("Is your NREMT certification current?", "Do you have your own
  tools?", "Do you hold an OSHA 30 card?") are `experience`: the answer is a fact about them.
- "How would you…" that asks for the field's standard method ("How would you size a header?", "How would you
  correct an error on a patient's chart?") is `knowledge`. "How would you…" that asks for personal judgment in a
  situation, usually with people or trade-offs ("How would you handle a family member who disagrees with the
  care plan?") is `hypothetical`.
- "Are you willing to get certification X?" is `views`; "Do you have certification X?" is `experience`.
- "What would your supervisor say about you?" / "How would your colleagues describe you?" are `experience`
  despite the "would": they ask about the candidate's real record.
- "When did you first decide to become X?" is `experience` (a fact from their past); "What drew you to X?" is
  `views` (why).
- "This job involves X. Can you perform those duties, with or without reasonable accommodation?" is `views`,
  like other logistics.
- "Why are you leaving / why did you leave your last job?" is `views`: it asks for reasons, like motivation.
- Avoid "which tool do you prefer working with": it assumes hands-on use. Ask an opinion ("What's your view on X
  versus Y?") for `views`, or ask what they used for `experience`.

## File format

```json
{
  "area": "nursing",
  "title": "Nursing",
  "soc": "29-0000",
  "sources": [
    {"title": "…", "url": "https://…"}
  ],
  "topics": ["patient prioritization", "medication safety", "…"],
  "notes": "One or two sentences on what makes interviews in this area different.",
  "questions": {
    "knowledge":    ["…8 questions…"],
    "hypothetical": ["…8 questions…"],
    "views":        ["…8 questions…"],
    "experience":   ["…8 questions…"]
  }
}
```

## Quality bar (a reviewer will reject a file that misses any of these)

1. **Research first.** At least 2 real sources per area, found with web search and actually read: reputable
   interview guides, professional bodies, licensing boards, employer career pages or hiring guides.
   No made-up URLs. Each source must be about interviews or the core skills of this exact area.
2. **Topics** lists 6 to 10 things interviewers in this area really test, taken from the sources.
3. **Exactly 8 questions per grounding**, 32 per file, all different from each other.
4. **Realistic.** Written the way a real interviewer in this field speaks, using the field's own
   vocabulary. Knowledge questions must be technically correct and cover several of the topics, not one.
   Mix easy, medium and hard.
5. **Tricky cases, at least 2 per grounding:** wording that a naive keyword rule would get wrong. Examples:
   a hypothetical that contains a past-tense verb ("If you found a coworker had falsified a chart…"), an
   experience question with no "you did" ("What was the outcome of that project?", "How big was the team?"),
   a knowledge question phrased as "how would you design…", a views question about logistics
   ("Are you comfortable working nights?").
6. **Legal to ask.** No questions US employers are not allowed to ask (age, religion, marital or family
   status, pregnancy, national origin, disability, arrest record). Work authorization ("Are you authorized
   to work in the US?") is allowed.
7. **No real people, companies' private details or anything offensive.** Generic company names are fine.

Run `python tools/check_questions.py <file>` before finishing. It checks the format and counts.
