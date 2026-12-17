# Quality metrics

The Live engine ships only when it meets every target on the fixed test set (replayed mock interviews).
Full table and method: see the "TrueAI - company and system architecture" doc.

| Area | Targets |
| --- | --- |
| Detection speed | question detected p50 <= 400 ms, p95 <= 700 ms |
| Answer speed | first words p50 <= 1.2 s, p95 <= 2.0 s; full answer p95 <= 4 s |
| Detection accuracy | recall >= 97%, precision >= 95%, type correct >= 90%, transcription WER <= 8% |
| Credibility | claims traceable to the confirmed profile >= 99.5%; technical answers correct >= 95%; says "not in your profile" instead of inventing >= 95% |
| Human tone | blind rating >= 4/5; preferred over human-written >= 45%; zero AI cliches; <= 20 words per sentence, first person |
| Reliability and cost | >= 99.5% crash-free sessions; <= $3.11 AI cost per live hour |
