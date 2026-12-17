"""Turn a saved session (live or mock) into what the Debrief screen shows."""

import re

GROUNDING_PHRASE = {"experience": "about your own work", "knowledge": "on general knowledge",
                    "hypothetical": "about how you'd handle a situation", "views": "about your views"}
FIRST_SOURCE = re.compile(r"\[(?:Project|Experience):\s*([^\]]+)\]|\b(Cache Service|Course Scheduler)\b")


def mmss(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def _count_phrase(questions: list[dict]) -> str:
    counts: dict[str, int] = {}
    for q in questions:
        counts[q.get("grounding", "knowledge")] = counts.get(q.get("grounding", "knowledge"), 0) + 1
    parts = [f"{n} {GROUNDING_PHRASE.get(g, 'on other topics')}" for g, n in counts.items()]
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else ""


def _related_project(question: str, cards: list[dict]) -> dict | None:
    words = {w for w in re.findall(r"[a-z]{4,}", question.lower())}
    best, score = None, 0
    for c in cards:
        hay = " ".join([c.get("name", ""), c.get("one_liner", ""), c.get("problem", "")]).lower()
        s = sum(1 for w in words if w in hay)
        if s > score:
            best, score = c, s
    return best or (cards[0] if cards else None)


def live_view(rec: dict, cards: list[dict]) -> dict:
    qs = rec.get("questions", [])
    gaps = [q for q in qs if q.get("gap")]
    firsts = [q["first_token_s"] for q in qs if q.get("first_token_s") is not None]
    minutes = max(1, round(rec.get("elapsed_s", 0) / 60))
    lede = f"{rec.get('when', 'Today')}, {minutes} {'minute' if minutes == 1 else 'minutes'}."
    if qs:
        n = len(qs)
        lede += f" They asked {n} question{'s' if n != 1 else ''}: {_count_phrase(qs)}."
        if gaps:
            lede += " One had" if len(gaps) == 1 else f" {len(gaps)} had"
            lede += " nothing in your profile to draw on."
        if firsts:
            lede += f" Answers started in {sum(firsts) / len(firsts):.1f} seconds on average."
    else:
        lede += " No questions were picked up from the call."
    items = []
    for q in qs:
        item = {"time": mmss(q.get("t", 0)), "text": q.get("text", "")}
        if q.get("gap"):
            proj = _related_project(q.get("text", ""), cards)
            item.update(gap=True, status="Nothing in your profile. Add the real number so it's there next time.",
                        add_to={"id": proj["id"], "name": proj["name"]} if proj else None)
        else:
            item.update(gap=False, status=q.get("status") or "Answered")
        items.append(item)
    steps = rec.get("next_steps") or [f"Add what you know about: “{q['text']}”" for q in gaps[:3]]
    return {"id": rec["id"], "kind": "live", "title": rec.get("title", "Live session"), "lede": lede,
            "questions": items, "next_steps": steps, "transcript": rec.get("transcript", []),
            "coding_requests": rec.get("coding_requests", 0), "mock": None}


def mock_view(rec: dict) -> dict:
    d = rec.get("mock") or {}
    answers = d.get("answers", [])
    minutes = max(1, round(d.get("elapsed_s", rec.get("elapsed_s", 0)) / 60))
    summary = d.get("summary", {})
    unit = "minute" if minutes == 1 else "minutes"
    lede = f"{rec.get('when', 'Today')}, {minutes} {unit}. {d.get('overall', '')}".strip()
    items = [{"time": mmss(a.get("index", 0)), "text": a["question"], "gap": False,
              "status": " ".join(a.get("feedback", [])[:1]) or "Answered"} for a in answers]
    for n, it in enumerate(items):
        it["time"] = f"Q{n + 1}"
    steps = rec.get("next_steps") or [f"Rework your answer to: “{a['question']}”" for a in answers
                                      if a.get("metrics", {}).get("specificity", 1) < 0.5][:3]
    return {"id": rec["id"], "kind": "mock", "title": rec.get("title", "Mock interview"), "lede": lede,
            "questions": items, "next_steps": steps, "transcript": d.get("transcript", rec.get("transcript", [])),
            "coding_requests": 0,
            "mock": {"overall": d.get("overall", ""), "summary": summary, "ended_reason": d.get("ended_reason", ""),
                     "feedback_source": d.get("feedback_source", ""),
                     "answers": [{"index": a["index"], "question": a["question"], "answer": a.get("answer", ""),
                                  "feedback": a.get("feedback", []), "stronger_answer": a.get("stronger_answer"),
                                  "unsourced": a.get("unsourced", []), "metrics": a.get("metrics", {})}
                                 for a in answers]}}


def session_view(rec: dict, cards: list[dict]) -> dict:
    return mock_view(rec) if rec.get("kind") == "mock" else live_view(rec, cards)


def export_text(view: dict) -> str:
    lines = [view["title"], "", view["lede"], "", "Questions"]
    lines += [f"  {q['time']}  {q['text']}  [{q['status']}]" for q in view["questions"]]
    lines += ["", "Transcript"]
    for t in view["transcript"]:
        who = "Interviewer" if t.get("speaker") == "interviewer" else "You"
        lines.append(f"  {who}: {t.get('text', '')}")
    return "\n".join(lines) + "\n"
