# Audit A1: blind label audit and fact check

**Files (13):** software, mobile-development, data, data-engineering, data-science, ai_ml, qa, it_devops, it-support-sysadmin, network-engineering, cybersecurity, database-administration, actuarial.

**Method:** I read SPEC.md in full, including every item under "Rulings made during review". I ran `blind_audit.py dump` on the original files and labeled all 416 questions from `/tmp/A1.json` alone. I did not open the key, the question files or earlier reviews until the labels were saved in `/tmp/A1-labels.json`. Then I ran `compare`.

## Agreement rate

**415/416 (99.8%).**

## Disagreements and how each was resolved

1. **mobile-development:** "Are you comfortable owning both the iOS and Android codebases?"
   - The file labels it `experience`; my blind label was `views`.
   - **Who is right:** neither, clearly. SPEC treats "Are you comfortable working nights?" as `views` (logistics). But "comfortable owning" can also be read as "can you claim you have done this", which is `experience`. A careful person could argue either way, so the question is ambiguous.
   - **Fix:** I replaced it in the experience list with "Have you been the main owner of an iOS and an Android codebase at the same time?" That is clearly `experience`.

## Other ambiguous or rule-breaking questions (my label matched the file)

The task says a test label must not be ambiguous, so I also fixed questions where my blind label agreed with the file but the wording breaks a SPEC ruling or could fairly get two labels.

**SPEC ruling broken: "avoid 'which tool do you prefer working with', it assumes hands-on use".** These are now views questions in the form the ruling asks for:
- qa: "Do you prefer Playwright or Cypress, and why?" → "What's your view on Playwright versus Cypress for a new web test suite?"
- data: "Which BI tool do you prefer, Tableau, Power BI or Looker, and why?" → "What's your view on Tableau versus Power BI for a company that's just starting with BI?"
- mobile-development: "Do you prefer SwiftUI or UIKit for new screens, and why?" → "What's your view on building new screens in SwiftUI versus UIKit?"
- data-engineering: "What's your favorite orchestration tool, and what do you dislike about it?" → "What's your view on Airflow versus newer orchestrators like Dagster or Prefect?"

**Same issue in a milder form.** "Prefer doing X" or "favorite" here can be read as asking what the candidate has done. Reworded as future preference or opinion:
- data-engineering: "Do you prefer batch or streaming work?" → "Would you rather focus on batch or streaming work in your next role?"
- it-support-sysadmin: "Do you prefer working the phones on a help desk or doing hands-on desktop support?" → "Would you rather work the phones on a help desk or do hands-on desktop support?"
- data-science: "What's your favorite statistical method, and why?" → "Which statistical method do you think is most underused in industry, and why?"

**Hypothetical vs knowledge.** These are "how would you…" questions that ask for the field's standard method, which the ruling says is `knowledge`, while sitting in the hypothetical list. Each one was reworded so it asks for judgment with people or trade-offs, which makes it clearly `hypothetical`. Where the original had a past-tense tricky feature, the new wording keeps it.
- database-administration: "If a developer had accidentally run a DELETE without a WHERE clause on production, how would you get the data back?" → "If a developer told you they had just run a DELETE without a WHERE clause on production, what would you do first, and who would you tell?"
- database-administration: "How do you decide whether to add an index a developer is asking for?" → "How would you handle a developer who insists on an index you think will slow down writes on a busy table?"
  - The original nearly duplicated software.json's knowledge question "When would you add an index to a table…", so the two files gave the same question two different labels.
- database-administration: "What would you do if you were asked to move an on-prem SQL Server to the cloud with less than an hour of downtime?" → "What would you do if the business asked you to move an on-prem SQL Server to the cloud with less than an hour of downtime and you didn't think that was realistic?"
- it-support-sysadmin: "If a user who had locked themselves out three times asked you to reset their password over the phone, how would you verify who they are?" → "If a user who had locked themselves out three times got angry when you asked them to verify their identity over the phone, how would you handle it?"
- it-support-sysadmin: "If a file server's system drive hit 98% and the alerts kept firing, how would you free up space safely?" → "If a file server's system drive hit 98% in the middle of the workday and you weren't allowed to reboot it, what would you do?"
- network-engineering: "Suppose you have to push an ACL change to 200 switches tonight. How would you plan it so you don't lock yourself out?" → "Suppose you have to push an ACL change to 200 switches tonight and a senior engineer wants to push it to all of them at once instead of in batches. How would you handle that?"

**Tricky cases:** every edited list still has at least 2 tricky cases. Examples:
- mobile experience: "How many monthly active users did the app have?", "Which crash reporting and analytics tools did your team use?"
- DBA hypothetical: "If a developer told you they had just run…", "A query that ran in two seconds yesterday…"
- views lists: logistics questions such as "Are you comfortable being paged…" and "Are you okay with occasional evening releases?"

## Facts checked

| File | Question / fact | Source | Result |
|---|---|---|---|
| software | Threads share process resources such as memory; each has its own stack | O'Reilly *Programming Interviews Exposed* (file source) | OK |
| software | CAP: during a partition you choose consistency or availability | Hello Interview core concepts (file source) | OK |
| software | PUT is idempotent, POST is not guaranteed to be | MDN Glossary: Idempotent | OK |
| software | Indexes add cost to writes | use-the-index-luke.com, INSERT chapter ("the more indexes a table has, the slower the execution") | OK |
| software | React.memo skips re-render when props are unchanged; useMemo caches values passed as props | react.dev/reference/react/memo | OK |
| mobile | Rotation recreates the Activity (onCreate runs again); ViewModel survives configuration changes | developer.android.com ViewModel overview | OK |
| mobile | ARC frees an instance when no strong references remain; a weak/unowned capture list breaks closure cycles | Swift book (swiftlang/swift-book), ARC chapter | OK |
| mobile | Structs are value types and classes are reference types; stdlib collections copy only on modification | Swift book, Classes and Structures | OK |
| mobile | `launch` returns Job, `async` returns Deferred/await, `withContext` switches dispatcher | kotlinlang.org coroutines basics | OK |
| mobile | FlatList performance props (getItemLayout, windowSize, maxToRenderPerBatch, initialNumToRender, removeClippedSubviews) | reactnative.dev "Optimizing FlatList configuration" | OK |
| data | DENSE_RANK has no gaps after ties; RANK does | Microsoft Learn DENSE_RANK | OK |
| data | XLOOKUP can look left, defaults to exact match, can return arrays | Microsoft Support XLOOKUP | OK |
| data | A WHERE condition on the right table that fails on NULL turns a LEFT JOIN into an inner join | MySQL manual, outer join optimization | OK |
| data | Type I error = rejecting a true null | NIST/SEMATECH e-Handbook 7.1.3.1 (describes α as rejecting a true null; does not name "Type I") | OK |
| data-eng | OLTP vs OLAP | DataCamp DE questions (file source) | OK |
| data-eng | Watermark: late data within the threshold is aggregated, later data may be dropped, old state is cleaned up | Spark Structured Streaming docs | OK |
| data-eng | Iceberg schema evolution is metadata-only and uses column IDs | iceberg.apache.org Evolution | OK |
| data-eng | Iceberg concurrent writes use optimistic concurrency, an atomic metadata swap and retry | iceberg.apache.org Reliability | OK |
| data-science | Bulb Bayes problem: P(B\|defective) = 0.02/0.032 = 5/8 (0.625) | computed exactly | OK, solvable |
| data-science | CLT: sample-mean distribution tends to normal regardless of population shape | DataLemur (file source) | OK |
| data-science | MCAR / MAR / MNAR definitions | Aced statistics guide (file source) | OK |
| data-science | Random forests cut variance through bootstrap samples, random feature subsets and averaging | scikit-learn ensemble docs | OK |
| ai_ml | Attention = softmax(QKᵀ/√d_k)V; the scaling stops large dot products pushing softmax into tiny-gradient regions | Vaswani et al. 2017, arXiv 1706.03762 | OK |
| ai_ml | Training-serving skew definition; prevent it by reusing code and logging serving features | Google "Rules of ML" | OK |
| ai_ml | L2 pushes weights toward 0 but never to exactly 0 (contrast with L1 sparsity) | Google ML Crash Course, regularization | OK. The page states the L2 half; L1 sparsity is standard, but this page does not state it |
| ai_ml | Accuracy is a bad metric at 0.1% fraud: predicting "not fraud" every time scores 99.9% | arithmetic | OK |
| qa | Verification vs validation; test strategy vs test plan; load vs stress testing | TechTarget QA questions (file source) | OK |
| qa | Malformed body → 400; missing or invalid credentials → 401 | MDN 400 and 401 pages | OK |
| qa | Contract testing vs E2E in microservices is a real interview topic | OfferZen QA guide (file source) | OK |
| it_devops | SLI / SLO / SLA definitions | Google SRE book, SLO chapter (file source) | OK |
| it_devops | 99.9% over 30 days = 43.2 min of error budget | computed | OK |
| it_devops | Four golden signals; saturation = how "full" the service is | Google SRE book, Monitoring Distributed Systems | OK |
| it_devops | Liveness failure restarts the container; readiness failure stops traffic | kubernetes.io probes page | OK |
| it-support | GPO order is Local → Site → Domain → OU, and later policies win | Microsoft Learn, Group Policy processing | OK |
| it-support | PDC emulator handles password changes and account lockout | Microsoft Learn, FSMO roles | OK |
| it-support | lastLogon is not replicated; query every DC and take the largest value | Microsoft Learn, Last-Logon attribute | OK |
| it-support | "**six** steps of the CompTIA troubleshooting methodology" | CompTIA's own blog (two pages) lists **seven** steps; Dummies' A+ article lists six (A+ merges plan and implement) | **ERROR**: the count depends on the exam and CompTIA's own page says seven. Fixed (see edits) |
| network | /27 has 32 − 2 = 30 usable hosts | computed | OK |
| network | OSPF stuck in EXSTART: MTU mismatch, broken unicast, duplicate RID | Cisco tech note 13684-12 | OK |
| network | iBGP needs a full mesh because IBGP-learned routes are not re-advertised; route reflectors relax this | RFC 2796 | OK |
| network | STP prevents L2 loops; root bridge = lowest bridge ID (priority + MAC) | Cisco Meraki STP overview | OK |
| cyber | Kerberoasting: a valid TGT is used to request service tickets for SPNs, encrypted with the service account hash, then cracked offline | MITRE ATT&CK T1558.003 | OK |
| cyber | Stored vs reflected XSS | OWASP community, XSS | OK |
| cyber | Parameterized queries keep input from changing SQL syntax | OWASP SQL Injection Prevention Cheat Sheet | OK |
| cyber | IDS detects and alerts; IPS blocks | Infosec Institute (file source) | OK |
| DBA | SIMPLE recovery model cannot do point-in-time restore | Microsoft Learn, recovery models | OK |
| DBA | Deadlock victim: lower DEADLOCK_PRIORITY first, then the cheapest to roll back | Microsoft Learn, deadlocks guide | OK |
| DBA | Clustered index stores rows in key order (one per table); nonclustered is a separate structure with pointers | Microsoft Learn, indexes described | OK |
| DBA | ACID = Atomicity, Consistency, Isolation, Durability | DataCamp DBA questions (file source) | OK |
| actuarial | Pure premium = frequency × severity = losses / exposures | CAS Werner & Modlin, *Basic Ratemaking* | OK |
| actuarial | IBNR = claims incurred but not yet reported to the insurer | CAS Werner & Modlin | OK |
| actuarial | Credibility blends an indication with a complement of credibility | CAS Werner & Modlin, ch. 12 | OK |
| actuarial | Clock at 3:15 = 7.5°; two dice P(sum = 7) = 1/6, E[sum] = 7 | computed exactly; the clock teaser also appears in the UCLA BAS workshop PDF (file source) | OK |

## Source URLs opened

All of these loaded and are on-topic:
- **software:** Tech Interview Handbook intro; Hello Interview system-design-by-level; Hello Interview core concepts; Pragmatic Engineer "Tech Interview Inside-Out"; O'Reilly thread concepts
- **mobile:** Kodeco Android Q&A; Toptal React Native
- **data:** Aced data analyst guide; Coursera data analyst questions
- **data-eng:** Duke Career Hub DE guide; DataCamp DE questions
- **data-science:** Yale career guide; Aced statistics; DataLemur statistics
- **ai_ml:** Aced ML guide; IGotAnOffer ML system design; DataCamp LLM questions
- **qa:** TechTarget QA questions; OfferZen QA guide
- **it_devops:** Google SRE SLO chapter; roadmap.sh DevOps questions
- **it-support:** Coursera IT support; CompTIA Tier 1 day-in-the-life; TechTarget server/networking
- **network:** Dice network engineer; Indeed network engineer
- **cyber:** Fortra SOC questions; Hack The Box pentest questions; Infosec Institute SOC questions
- **DBA:** SolarWinds SQL Server DBA; DataCamp DBA questions
- **actuarial:** Forage actuarial questions; BLS OOH actuaries; UCLA BAS 2025 workshop PDF

## Edits made

**mobile-development.json**
- experience: the "comfortable owning both codebases" question was replaced with "Have you been the main owner of an iOS and an Android codebase at the same time?"
- views: SwiftUI/UIKit preference reworded to a "view on" question.

**data.json**
- views: BI tool preference reworded to a "view on" question.

**data-engineering.json**
- views: batch/streaming preference reworded to "would you rather…".
- views: favorite orchestration tool reworded to a "view on" question.

**data-science.json**
- views: favorite statistical method reworded to an opinion question.

**qa.json**
- views: Playwright/Cypress preference reworded to a "view on" question.

**it-support-sysadmin.json**
- knowledge: "What are the six steps of the CompTIA troubleshooting methodology?" → "What are the steps of the CompTIA troubleshooting methodology, from identifying the problem through documenting the fix?" (fact fix)
- topic: "CompTIA six-step" → "CompTIA method"
- sources: added "CompTIA: Use a Troubleshooting Methodology for More Efficient IT Support"
- hypothetical: reworded the password-verification and full-drive questions
- views: reworded the phones vs desktop preference

**database-administration.json**
- hypothetical: reworded the DELETE, index and cloud-migration questions.

**network-engineering.json**
- hypothetical: reworded the ACL rollout question.

Each list still has exactly 8 questions, and `python tools/check_questions.py` passes on all 13 files.
