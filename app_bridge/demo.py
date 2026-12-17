"""Sample data for demo mode (TRUEAI_ENGINE=fake): the same person and projects as the approved screens."""

from copilot_core.store import ProfileStore

from .appdata import AppData

PROFILE = {
    "name": "Alex Rivera", "headline": "Backend engineer", "summary": "Backend engineer who speeds up slow systems.",
    "source_file": "alex_resume.pdf", "confirmed_by_user": False,
    "education": [{"school": "State University", "degree": "MS", "field": "Computer Science", "start": "",
                   "end": "Expected May 2027", "highlights": []}],
    "experience": [{"company": "Acme", "title": "Software Engineer Intern", "start": "Jun 2023", "end": "Sep 2023",
                    "location": "", "skills_used": [],
                    "bullets": ["Built a Redis cache for the orders API; p95 latency went from 220 ms to 40 ms.",
                                "Wrote load tests that run in CI before every release."], "metrics": []}],
    "projects": [], "github_username": "alex",
    "skills": {"languages": ["Python"], "frameworks": ["FastAPI", "React"],
               "tools": ["Redis", "PostgreSQL", "Docker"], "cloud": [], "other": []},
}

CACHE = {
    "id": "cache-service", "name": "Cache Service", "one_liner": "A write-through cache for the orders API.",
    "problem": "Order reads were slow under load.", "stack": {"languages": ["Python"], "frameworks": ["FastAPI"],
                                                              "infra": ["Redis", "Docker"], "data": ["PostgreSQL"]},
    "architecture": "A write-through Redis layer in front of PostgreSQL with a change feed that clears keys.",
    "candidate_role": "I built the cache layer and wrote its tests.",
    "candidate_contributions": [{"claim": "wrote through to Redis on every update", "evidence": "cache/write.py"}],
    "hard_problems": [{"problem": "Changes outside the API left stale keys",
                       "solution": "a change feed that clears the affected keys", "evidence": "cache/feed.py"}],
    "design_decisions": [{"decision": "write-through caching", "alternatives": "cache-aside",
                          "why": "most traffic was reads, so a stale read was the bigger risk"}],
    "metrics": [{"metric": "p95 latency", "value": "220 ms to 40 ms", "source": "resume"}],
    "likely_questions": [{"question": "How did you keep the cache consistent when the database changed?",
                          "answer_points": ["write-through", "change feed"], "type": "design"}],
    "needs_confirmation": [], "source": {"repo": "github.com/alex/cache-service", "files_read": 38,
                                         "candidate_commits": 54},
    "confirmed_by_user": True,
}
SCHEDULER = {
    "id": "course-scheduler", "name": "Course Scheduler",
    "one_liner": "A web app that schedules exam proctors for professors.",
    "problem": "Professors needed proctors for exams.",
    "stack": {"languages": ["Python", "TypeScript"], "frameworks": ["React", "FastAPI"], "infra": ["Docker"],
              "data": ["PostgreSQL"]},
    "architecture": "A React front end, a FastAPI service and PostgreSQL.",
    "candidate_role": "The scheduling engine and the sign-up API",
    "candidate_contributions": [{"claim": "built the scheduling engine and the sign-up API", "evidence": "commits"}],
    "hard_problems": [{"problem": "Two proctors could claim the same slot at once",
                       "solution": "You fixed it with a row lock on sign-up.", "evidence": "api/signup.py"}],
    "design_decisions": [{"decision": "slots are stored in UTC and converted for display",
                          "alternatives": "local times",
                          "why": "Campuses sit in different time zones, so slots are stored in UTC and converted for "
                                 "display."}],
    "metrics": [],
    "likely_questions": [
        {"question": "How did you stop two proctors claiming the same slot?", "answer_points": [], "type": "deep-dive"},
        {"question": "Why PostgreSQL rather than a document database?", "answer_points": [], "type": "design"}],
    "needs_confirmation": [
        {"question": "How many people used it?", "hint": "Leave blank if you're not sure.",
         "placeholder": "For example, 30 professors"},
        {"question": "Did you build the React front end too?",
         "options": ["Yes, all of it", "Part of it", "No, a teammate did"]}],
    "source": {"repo": "github.com/alex/course-scheduler", "files_read": 46, "candidate_commits": 31},
    "confirmed_by_user": False,
    "fact_sources": {"stack": "package.json, Dockerfile", "role": "Your commits"},
}
PORTFOLIO = {
    "id": "portfolio-site", "name": "Portfolio site", "one_liner": "My personal site.", "problem": "",
    "stack": {"languages": ["TypeScript"], "frameworks": ["React"], "infra": [], "data": []},
    "architecture": "", "candidate_role": "I built all of it.", "candidate_contributions": [], "hard_problems": [],
    "design_decisions": [], "metrics": [], "likely_questions": [], "needs_confirmation": [],
    "source": {"repo": "github.com/alex/portfolio", "files_read": 12, "candidate_commits": 40},
    "confirmed_by_user": True,
}
JOB = {
    "title": "Backend engineer, payments team, Acme",
    "description": "\n".join(f"Requirement {i}" for i in range(1, 42)),
    "views": {"why_job": "I like money-moving systems where correctness matters, and I want to work on idempotency "
                         "and retries at real scale.",
              "best_at": "Finding the slow part of a system and fixing it. The cache work took p95 from 220 ms to "
                         "40 ms."},
}
EXPECTED_QUESTIONS = [
    "Walk me through the cache service on your resume.",
    "How would you design a rate limiter for a payments API?",
    "Why did you choose write-through caching?",
    "How do you make a payment request idempotent?",
    "Tell me about a time you disagreed with a teammate.",
]


def seed(store: ProfileStore, data: AppData) -> None:
    """Write the demo profile, cards and job once; never overwrites anything the user already has."""
    if not store.profile_path.exists():
        store.save_profile(PROFILE)
    if not store.load_cards():
        for card in (CACHE, SCHEDULER, PORTFOLIO):
            store.save_card(card)
    if not (data.root / "job.json").exists():
        data.save_job(JOB["title"], JOB["description"], JOB["views"])
        import json
        path = data.root / "job.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        saved["expected_questions"] = EXPECTED_QUESTIONS
        path.write_text(json.dumps(saved, indent=2, ensure_ascii=False), encoding="utf-8")


def _live_record() -> dict:
    qs = [
        (872, "How did you keep the cache consistent when the database changed?", "design", "experience",
         "Answered from Cache Service", False),
        (1265, "How many requests per second did it handle?", "technical", "experience", "", True),
        (1632, "How would you handle a teammate who keeps missing deadlines?", "behavioral", "hypothetical",
         "Answered with an approach, backed by Course Scheduler", False),
        (1848, "What's the difference between optimistic and pessimistic locking?", "technical", "knowledge",
         "Answered from general knowledge", False),
        (2020, "Tell me about a time you disagreed with a teammate.", "behavioral", "experience",
         "Answered from Course Scheduler", False),
        (2290, "Why did you choose Redis?", "technical", "experience", "Answered from Cache Service", False),
        (2410, "What would you change about the design?", "design", "hypothetical", "Answered", False),
        (2500, "Explain eventual consistency.", "technical", "knowledge", "Answered from general knowledge", False),
        (2560, "How do you test a cache?", "technical", "hypothetical", "Answered", False),
        (2590, "Why this company?", "behavioral", "views", "Answered", False),
        (2610, "Do you have questions for us?", "behavioral", "views", "Answered", False)]
    firsts = [0.9, 1.1, 0.8, 0.9, 0.9, 1.0, 0.8, 0.9, 0.9, 0.9, 0.8]
    return {"id": "demo-live-1", "kind": "live", "title": "Backend engineer at Acme, round 2",
            "started_at": "", "elapsed_s": 2520, "ended_reason": "stopped", "usage_reported": True,
            "coding_requests": 0,
            "questions": [{"id": i + 1, "t": t, "text": text, "qtype": qt, "grounding": g, "gap": gap,
                           "status": status, "first_token_s": firsts[i]}
                          for i, (t, text, qt, g, status, gap) in enumerate(qs)],
            "next_steps": ["Find the real traffic number for the cache.", "Tighten your answer to “why this company”.",
                           "Prepare one more system design story."],
            "transcript": [{"speaker": "interviewer", "text": text, "start": t, "end": t + 4}
                           for t, text, *_ in qs]}


def _mock_record() -> dict:
    from mock_interview.debrief import build_debrief
    from mock_interview.fakes import SAMPLE_PROFILE, FakeClock, FakeFastLLM, FakeTopLLM, ScriptedListener
    from mock_interview.interviewer import Interviewer
    from mock_interview.plan import build_plan
    from mock_interview.quota import CostMeter
    from mock_interview.voice import FakeVoice, get_persona
    clock, fast, top = FakeClock(), FakeFastLLM(), FakeTopLLM()
    plan = build_plan("software", "mid", "behavioral", 15, "", SAMPLE_PROFILE, 3, fast)
    meter = CostMeter()
    voice = FakeVoice(on_speak=lambda _t, secs: clock.advance(secs))
    result = Interviewer(plan, get_persona("maya"), voice, ScriptedListener(clock), fast, meter, clock=clock).run()
    d = build_debrief(result, SAMPLE_PROFILE, top, meter)
    return {"id": "demo-mock-1", "kind": "mock", "title": "Backend screen", "started_at": "",
            "elapsed_s": result.elapsed_s, "ended_reason": result.ended_reason, "mock": d.to_dict()}


def seed_sessions(data: AppData) -> None:
    """Two past sessions so the home screen and the debrief have something to show. Dates are relative to today."""
    import datetime as dt
    if data.list_sessions():
        return
    now = dt.datetime.now().astimezone().replace(microsecond=0)
    live, mock = _live_record(), _mock_record()
    live["started_at"] = now.isoformat()
    mock["started_at"] = (now - dt.timedelta(days=1)).isoformat()
    data.save_session(live)
    data.save_session(mock)
