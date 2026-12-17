import json

import pytest

from live.answerer import STYLE_GUIDE, unsourced_claims
from mock_interview.analysis import (
    analyse_answer,
    count_fillers,
    count_words,
    detect_star,
    rule_feedback,
    specificity,
)
from mock_interview.debrief import (
    DEBRIEF_SYSTEM,
    build_debrief,
    compute_metrics,
    format_debrief,
    stronger_answer_prompt,
    tense_rule,
)
from mock_interview.fakes import SAMPLE_PROFILE, FakeTopLLM
from mock_interview.interviewer import SessionResult
from mock_interview.models import Answer, Turn
from mock_interview.plan import InterviewPlan, PlannedQuestion
from mock_interview.quota import CostMeter
from mock_interview.voice import get_persona

STAR_ANSWER = ("Last year our billing API was slow. My job was to cut latency. I added a Redis cache and wrote "
               "the tests. As a result p95 dropped from 800 ms to 300 ms.")
FILLER_ANSWER = "Um, so I, uh, worked on it, you know, and I mean it was, like, fine, basically."


def result(answers, questions=None):
    questions = questions or [PlannedQuestion("Tell me about a time you improved performance.", "experience"),
                              PlannedQuestion("How would you prioritise your first month?", "hypothetical")]
    plan = InterviewPlan("software", "Software engineering", "mid", "behavioral", 15, 0, questions)
    return SessionResult(plan, get_persona("maya"), [Turn("interviewer", "main", questions[0].text, 0, 5, 0)],
                         answers, "completed", 120.0, 2, {})


# ---- metrics computed in code ----
def test_filler_count_on_fixed_transcript():
    assert count_fillers(FILLER_ANSWER) == 6   # um, uh, you know, I mean, like, basically
    assert count_fillers("I like databases and I like cats") == 0   # real "like" is not a filler
    assert count_fillers(STAR_ANSWER) == 0


def test_words_per_minute_and_pace_labels():
    text = " ".join(["word"] * 140)
    m = analyse_answer("q", "knowledge", text, 60.0)
    assert m.words == 140 and m.wpm == 140.0 and m.pace == "good"
    assert analyse_answer("q", "knowledge", " ".join(["w"] * 220), 60.0).pace == "fast"
    assert analyse_answer("q", "knowledge", " ".join(["w"] * 60), 60.0).pace == "slow"
    assert analyse_answer("q", "knowledge", "hi", 2.0).wpm is None  # too short to measure a pace


def test_length_labels_and_filler_rate():
    assert analyse_answer("q", "views", "", 0).length == "none"
    assert analyse_answer("q", "views", "a b c", 10).length == "too_short"
    assert analyse_answer("q", "views", "a b c", 60).length == "good"
    assert analyse_answer("q", "views", "a b c", 200).length == "long"
    m = analyse_answer("q", "views", FILLER_ANSWER, 30.0)
    assert m.fillers_per_min == pytest.approx(12.0)


def test_star_detection():
    full = detect_star(STAR_ANSWER)
    assert full["situation"] and full["task"] and full["action"] and full["result"] and full["score"] == 1.0
    vague = detect_star("It went fine and everyone was happy.")
    assert not vague["action"] and not vague["task"] and vague["score"] < 0.5
    no_result = detect_star("At my last job I built a parser. My job was to speed it up.")
    assert no_result["action"] and not no_result["result"]


def test_star_only_for_experience_questions():
    exp = analyse_answer("Tell me about a time", "experience", STAR_ANSWER, 40)
    hyp = analyse_answer("How would you", "hypothetical", "First I would measure, then I would fix it because "
                         "that is the trade-off.", 20)
    assert exp.star is not None and exp.structure == 1.0
    assert hyp.star is None and hyp.structure == 1.0


def test_specificity_rewards_numbers_names_and_actions():
    concrete, numbers = specificity(STAR_ANSWER)
    vague, none = specificity("It went fine, we did stuff and things got better overall.")
    assert concrete > 0.5 > vague and numbers >= 2 and none == 0


def test_no_relevance_score_is_shown():
    """Removed: keyword overlap scored a good answer that used synonyms ("disagreed with a coworker" for
    "conflict with a teammate") as off-topic and told the user to check they had answered the question."""
    m = analyse_answer("Tell me about a time you handled conflict with a teammate.", "experience",
                       "Last year I disagreed with a coworker about the design, so I set up a meeting.", 40)
    assert "relevance" not in m.to_dict()
    assert not any("answered what was asked" in n for n in rule_feedback(m, "experience"))


# Hand-made transcripts: each metric checked against a count done by hand.
def test_star_ignores_non_answers_that_only_sound_like_stories():
    s = detect_star("Um I don't know, I guess I'm good at stuff and I learned a lot.")
    assert s["score"] == 0.0   # "at", "I learned" and "learned" used to score 0.75
    assert detect_star("At my last job I built a parser. My job was to speed it up.")["situation"]
    assert detect_star("Errors fell 40% over two weeks.")["result"]   # a % followed by a space now counts


def test_fillers_skip_ordinary_phrases_and_backchannels():
    assert count_fillers("What kind of database would you use? This kind of problem is common.") == 0
    assert count_fillers("Do you know Redis? As you know, it is fast.") == 0
    assert count_fillers("Uh-huh. Mhmm. Uh, yes.") == 1           # only the bare "Uh"
    assert count_fillers("It was kind of slow and, you know, sort of hard.") == 3


def test_summary_pace_is_weighted_by_speaking_time():
    from mock_interview.debrief import summarise
    r = result([Answer(0, "q", False, " ".join(["w"] * 300), 120.0),   # 150 wpm over 2 minutes
                Answer(1, "q", False, " ".join(["w"] * 10), 6.0)])     # 100 wpm over 6 seconds
    s = summarise(compute_metrics(r))
    assert s["avg_wpm"] == pytest.approx(310 / 2.1, abs=0.1)   # not the plain mean (125)
    assert s["fillers_per_min"] == 0.0


def test_rule_feedback_is_plain_language():
    short = rule_feedback(analyse_answer("q", "experience", "It went fine.", 5), "experience")
    assert any("short" in n for n in short) and any("situation" in n for n in short)
    assert rule_feedback(analyse_answer("q", "x", "", 0), "x") == ["No answer was captured for this question."]
    assert count_words("don't stop-gap it") == 3


def test_compute_metrics_groups_followups_with_their_question():
    r = result([Answer(0, "Tell me about a time you improved performance.", False, "I fixed it.", 5.0),
                Answer(0, "What was the result?", True, "p95 fell from 800 ms to 300 ms.", 8.0),
                Answer(1, "How would you prioritise your first month?", False, FILLER_ANSWER, 30.0)])
    items = compute_metrics(r)
    assert [i.index for i in items] == [0, 1]
    assert items[0].followups == [{"prompt": "What was the result?", "answer": "p95 fell from 800 ms to 300 ms."}]
    assert items[0].metrics["spoken_s"] == 13.0 and items[0].metrics["numbers"] >= 2


# ---- the stronger answer ----
def test_tense_rule_is_taken_from_the_live_engine():
    assert tense_rule() in STYLE_GUIDE and "Never invent experience" in tense_rule()
    assert tense_rule() in DEBRIEF_SYSTEM


def test_stronger_answer_prompt_has_tense_rule_cached_profile_and_metrics():
    items = compute_metrics(result([Answer(0, "q", False, STAR_ANSWER, 40.0)]))
    system, content = stronger_answer_prompt(items, SAMPLE_PROFILE)
    assert tense_rule() in system and "ONLY from the candidate profile" in system
    assert "I would" in system and "Not in your profile:" in system
    assert content[0]["cache_control"] == {"type": "ephemeral"} and SAMPLE_PROFILE in content[0]["text"]
    assert "Metrics" in content[1]["text"] and "cache_control" not in content[1]


def test_debrief_makes_one_opus_call_and_serialises():
    top, meter = FakeTopLLM(), CostMeter()
    r = result([Answer(0, "q1", False, STAR_ANSWER, 40.0), Answer(1, "q2", False, FILLER_ANSWER, 30.0)])
    d = build_debrief(r, SAMPLE_PROFILE, top, meter)
    assert len(top.calls) == 1 and top.model == "claude-opus-5-5"
    assert d.feedback_source == "model" and d.answers[0].stronger_answer and not d.answers[0].unsourced
    assert d.transcript and d.plan["area"] == "software" and meter.llm_usd > 0
    assert json.loads(json.dumps(d.to_dict()))["answers"][0]["metrics"]["words"] == count_words(STAR_ANSWER)
    assert json.loads(d.to_json())["summary"]["questions_answered"] == 2
    assert "Stronger answer" in format_debrief(d)


def test_unsourced_claims_flags_made_up_experience_in_the_stronger_answer():
    invented = "I built a payments platform at Google that served ten million users.\nI would start by measuring."
    assert unsourced_claims(invented) == ["I built a payments platform at Google that served ten million users."]
    top = FakeTopLLM(reply={"overall": "ok", "answers": [{"index": 0, "feedback": "Good.",
                                                           "stronger_answer": invented}]})
    d = build_debrief(result([Answer(0, "q", False, STAR_ANSWER, 40.0)]), SAMPLE_PROFILE, top)
    assert d.answers[0].unsourced == ["I built a payments platform at Google that served ten million users."]
    assert "WARNING" in format_debrief(d)


def test_sourced_lines_pass_the_check():
    ok = "I built the cache layer. [Project: Cache Service]\nI would measure first. [Approach]"
    assert unsourced_claims(ok) == []


def test_model_failure_still_returns_code_metrics_and_rule_feedback():
    d = build_debrief(result([Answer(0, "q", False, "It went fine.", 5.0)]), SAMPLE_PROFILE, FakeTopLLM(fail=True))
    assert d.feedback_source == "rules" and d.answers[0].stronger_answer is None
    assert d.answers[0].feedback and "answered 1 question at" in d.overall


def test_no_answers_means_no_model_call():
    top = FakeTopLLM()
    d = build_debrief(result([]), SAMPLE_PROFILE, top)
    assert top.calls == [] and d.summary == {"questions_answered": 0} and "No answers" in d.overall


class RecordingTop(FakeTopLLM):
    def complete_json(self, system, content, max_tokens=6000, retries=1):
        self.max_tokens, self.retries = max_tokens, retries
        return super().complete_json(system, content, max_tokens, retries)


def _answered():
    return result([Answer(0, "Tell me about a time you improved performance.", False, STAR_ANSWER, 30.0)])


def test_debrief_worst_case_bill_fits_under_the_cap():
    """Bug: the debrief asked for 6,000 output tokens (about $0.12 alone) whatever was left under the cap,
    and allowed a full-price JSON retry, so a long profile could push the session over its cap."""
    from mock_interview.debrief import DEBRIEF_SYSTEM as system
    from mock_interview.pricing import worst_case_llm_usd
    meter = CostMeter(cap_usd=1.0)
    meter.add_tts("x" * 28_500)  # $0.855 spent: $0.145 left
    top = RecordingTop()
    profile = SAMPLE_PROFILE * 20
    build_debrief(_answered(), profile, top, meter)
    _, content = stronger_answer_prompt(compute_metrics(_answered()), profile)
    chars = len(system) + sum(len(b["text"]) for b in content)
    assert top.retries == 0
    assert worst_case_llm_usd("claude-opus-5-5", chars, top.max_tokens) <= 0.145 + 1e-9


def test_no_room_under_the_cap_means_rule_feedback_and_no_model_call():
    meter = CostMeter(cap_usd=1.0)
    meter.add_tts("x" * 33_000)  # $0.99 spent
    top = RecordingTop()
    d = build_debrief(_answered(), SAMPLE_PROFILE, top, meter)
    assert d.feedback_source == "rules" and top.calls == []
    assert d.answers[0].metrics["words"] > 0


def test_debrief_without_a_meter_uses_the_full_budget():
    top = RecordingTop()
    build_debrief(_answered(), SAMPLE_PROFILE, top)
    from mock_interview.debrief import DEBRIEF_MAX_TOKENS
    assert top.max_tokens == DEBRIEF_MAX_TOKENS
