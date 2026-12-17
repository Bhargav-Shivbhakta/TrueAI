import pytest

from mock_interview.events import CAPTION, ENDED, LISTENING, SPEAKING_START, SPEAKING_STOP, STATE, TIMER
from mock_interview.fakes import FakeClock, FakeFastLLM, ScriptedListener
from mock_interview.interviewer import InterviewConfig, Interviewer, intro_text, rule_followup
from mock_interview.listener import ListenResult
from mock_interview.models import COMPLETED, COST_CAP, STOPPED, TIME_LIMIT
from mock_interview.plan import build_plan
from mock_interview.quota import CostMeter
from mock_interview.voice import FakeVoice, get_persona

VAGUE = ("It went fine.", 4.0)
LONG = ("I did many things over a long time and kept going with the details of the work. " * 3, 100.0)


def make(minutes=15, answers=None, fast=None, meter=None, config=None, on_event=None, round_type="behavioral"):
    clock = FakeClock()
    plan = build_plan("software", round_type=round_type, minutes=minutes, seed=1)
    voice = FakeVoice(on_speak=lambda _t, s: clock.advance(s))
    listener = ScriptedListener(clock, answers=answers or [VAGUE])
    iv = Interviewer(plan, get_persona("maya"), voice, listener, fast, meter or CostMeter(), clock=clock,
                     on_event=on_event, config=config)
    return iv, voice, clock


_n = [0]


def always_followup(system, content):
    _n[0] += 1
    return {"followup": f"Can you be more specific about part number {_n[0]}?"}


def test_intro_discloses_ai_in_first_sentence_with_name_and_role():
    iv, voice, _ = make()
    iv.run()
    first = voice.spoken[0]
    assert first == intro_text(iv.plan, iv.persona)
    first_sentence = first.split(".")[0]
    assert "AI interviewer" in first_sentence and "Maya" in first_sentence
    assert iv.persona.role in first


def test_full_session_completes_and_asks_every_question_in_order():
    iv, voice, _ = make(fast=FakeFastLLM(reply={"followup": None}))
    r = iv.run()
    assert r.ended_reason == COMPLETED and r.questions_asked == 5
    assert [q.text for q in iv.plan.questions] == [t for t in voice.spoken if t in {q.text for q in iv.plan.questions}]
    assert voice.spoken[-1].startswith("That's all my questions")
    assert iv.state == "done"


def test_followups_capped_at_two_per_main_question():
    iv, _, _ = make(minutes=15, fast=FakeFastLLM(reply=always_followup), answers=[VAGUE])
    r = iv.run()
    per_q = {}
    for a in r.answers:
        per_q.setdefault(a.question_index, []).append(a)
    assert all(sum(x.is_followup for x in v) <= 2 for v in per_q.values())
    assert max(sum(x.is_followup for x in v) for v in per_q.values()) == 2


def test_repeated_followup_text_is_not_asked_twice():
    fast = FakeFastLLM(reply={"followup": "Same question again?"})
    iv, voice, _ = make(fast=fast, answers=[VAGUE])
    iv.run()
    assert voice.spoken.count("Same question again?") <= len(iv.plan.questions)


def test_followup_is_based_on_what_the_user_said():
    fast = FakeFastLLM(reply=always_followup)
    iv, _, _ = make(fast=fast, answers=[("I rebuilt the importer on my own.", 6.0)])
    iv.run()
    prompt = fast.calls[0][1][0]["text"]
    assert "I rebuilt the importer on my own." in prompt


def test_no_followup_after_empty_answer_or_when_model_says_null():
    iv, _, _ = make(fast=FakeFastLLM(reply=always_followup), answers=[("", 0.0)])
    r = iv.run()
    assert not any(a.is_followup for a in r.answers)


def test_model_failure_falls_back_to_rules_and_session_continues():
    iv, voice, _ = make(fast=FakeFastLLM(fail=True), answers=[VAGUE])
    r = iv.run()
    assert r.ended_reason == COMPLETED
    assert any("specific example" in t or "result" in t for t in voice.spoken)


def test_rule_followup_probes_missing_result_and_never_repeats():
    q = rule_followup("experience", "I built the thing with a team and it went well", [])
    assert "result" in q
    q2 = rule_followup("experience", "I built the thing with a team and it went well", [q])
    assert "specific example" in q2
    assert rule_followup("experience", "I built the thing with a team and it went well", [q, q2]) is None
    assert rule_followup("knowledge", "word " * 40, []) is None
    assert rule_followup("hypothetical", "short answer", []) is not None


def test_hard_time_budget_ends_with_a_closing_line_inside_the_limit():
    iv, voice, _ = make(minutes=5, answers=[LONG], fast=FakeFastLLM(reply=always_followup))
    r = iv.run()
    assert r.ended_reason == TIME_LIMIT
    assert r.elapsed_s <= 5 * 60
    assert voice.spoken[-1].startswith("We're out of time")
    assert r.turns[-1].kind == "wrapup"
    assert r.questions_asked < len(iv.plan.questions)


def test_answer_cut_off_at_the_session_limit():
    iv, _, _ = make(minutes=5, answers=[("word " * 400, 400.0)],
                    config=InterviewConfig(max_answer_s=1000.0))
    r = iv.run()
    assert r.ended_reason == TIME_LIMIT and r.elapsed_s <= 300
    assert r.answers[-1].text  # partial answer kept


def test_cost_cap_stops_the_session_but_still_says_goodbye():
    meter = CostMeter(cap_usd=0.19)  # 0.15 reserve leaves room for the intro and a question or two
    iv, voice, _ = make(meter=meter)
    r = iv.run()
    assert r.ended_reason == COST_CAP
    assert 1 <= r.questions_asked < len(iv.plan.questions)
    assert voice.spoken[0] == intro_text(iv.plan, iv.persona)
    assert voice.spoken[-1].startswith("I need to wrap up here")
    assert r.cost["total_usd"] <= 0.19


def test_a_session_that_cannot_afford_its_intro_says_nothing():
    """Bug: the closing line used to play even when the intro was blocked, so the user heard an AI that had
    never said it was one."""
    meter = CostMeter(cap_usd=0.151)
    iv, voice, _ = make(meter=meter)
    r = iv.run()
    assert r.ended_reason == COST_CAP and voice.spoken == [] and r.questions_asked == 0


def test_long_answers_never_eat_into_the_debrief_reserve():
    """Bug: STT for an answer was only counted after the answer, so a user who kept talking spent the reserve."""
    meter = CostMeter(cap_usd=0.18)
    iv, _, _ = make(meter=meter, answers=[("word " * 300, 117.0)], fast=FakeFastLLM(reply={"followup": "More?"}))
    r = iv.run()
    assert r.ended_reason == COST_CAP
    closing = meter.tts_cost(iv.voice.spoken[-1])
    assert meter.total_usd - closing <= meter.cap_usd - meter.reserve_usd + 1e-9


class SlowFast(FakeFastLLM):
    """A follow-up model that takes `delay` seconds of session time to answer."""

    def __init__(self, clock, delay):
        super().__init__(reply={"followup": "And what happened next?"})
        self.clock, self.delay = clock, delay

    def complete_json(self, *a, **k):
        self.clock.advance(self.delay)
        return super().complete_json(*a, **k)


@pytest.mark.parametrize("delay", [10.0, 25.0, 40.0, 44.0])
def test_slow_followup_model_never_leaves_a_question_without_time_to_answer(delay):
    """Bug: time was checked before the follow-up call but not after, so a slow reply could still be asked
    with a few seconds left. (Delays past followup_timeout_s cannot happen: the call is abandoned then.)"""
    clock = FakeClock()
    plan = build_plan("software", minutes=15, seed=1)
    voice = FakeVoice(on_speak=lambda _t, s: clock.advance(s))
    cfg = InterviewConfig()
    iv = Interviewer(plan, get_persona("maya"), voice, ScriptedListener(clock, answers=[VAGUE]),
                     SlowFast(clock, delay), CostMeter(), clock=clock, config=cfg)
    r = iv.run()
    assert r.elapsed_s <= 15 * 60 and r.turns[-1].kind == "wrapup"
    for t in r.turns:
        if t.speaker == "interviewer" and t.kind in ("main", "followup"):
            assert 15 * 60 - t.end >= cfg.wrapup_reserve_s + cfg.min_answer_s - 1e-6


def test_followup_model_that_hangs_falls_back_to_rules_in_time():
    import threading
    release = threading.Event()

    class Hangs(FakeFastLLM):
        def complete_json(self, *a, **k):
            release.wait(5)
            return {"followup": "late"}

    iv, voice, _ = make(fast=Hangs(), answers=[VAGUE], config=InterviewConfig(followup_timeout_s=0.01))
    try:
        r = iv.run()
    finally:
        release.set()
    assert r.ended_reason == COMPLETED and "late" not in voice.spoken
    assert any("specific example" in t or "result" in t for t in voice.spoken)


@pytest.mark.parametrize("reply", [["not", "an", "object"], "text", {"followup": 42}, {}])
def test_malformed_followup_reply_never_breaks_the_loop(reply):
    iv, _, _ = make(fast=FakeFastLLM(reply=lambda _s, _c: reply), answers=[VAGUE])
    assert iv.run().ended_reason == COMPLETED


def test_voice_failure_keeps_the_interview_going_in_captions():
    class Broken(FakeVoice):
        def synthesize_stream(self, text, persona):
            raise RuntimeError("Text-to-speech failed (HTTP 503).")
            yield

    seen = []
    clock = FakeClock()
    plan = build_plan("software", minutes=15, seed=1)
    iv = Interviewer(plan, get_persona("maya"), Broken(), ScriptedListener(clock, answers=[VAGUE]), None,
                     CostMeter(), clock=clock, on_event=seen.append)
    r = iv.run()
    assert r.questions_asked == 5 and r.ended_reason == COMPLETED
    assert any(e.kind == STATE and e.text == "voice_unavailable" for e in seen)
    assert any(e.kind == CAPTION and "AI interviewer" in e.text for e in seen)


def test_user_stop_ends_quietly_without_closing_line():
    holder = {}

    def on_event(e):
        if e.kind == LISTENING:
            holder["iv"].stop()

    iv, voice, _ = make(on_event=on_event)
    holder["iv"] = iv
    r = iv.run()
    assert r.ended_reason == STOPPED
    assert not any(t.startswith(("That's all", "We're out", "I need to")) for t in voice.spoken)


def test_events_carry_captions_lip_sync_words_and_timer():
    seen = []
    iv, _, _ = make(on_event=seen.append, fast=FakeFastLLM(reply={"followup": None}))
    iv.run()
    kinds = {e.kind for e in seen}
    assert {CAPTION, SPEAKING_START, SPEAKING_STOP, LISTENING, TIMER, STATE, ENDED} <= kinds
    start = next(e for e in seen if e.kind == SPEAKING_START)
    assert start.words and start.words[0].start == 0
    timers = [e.data["remaining_s"] for e in seen if e.kind == TIMER]
    assert timers == sorted(timers, reverse=True) and timers[0] <= 15 * 60
    assert seen[-1].kind == ENDED and iv.events == seen
    caption = next(e for e in seen if e.kind == CAPTION and e.data["turn_kind"] == "main")
    assert caption.data["total_questions"] == 5


def test_stt_and_tts_are_metered():
    meter = CostMeter()
    iv, _, _ = make(meter=meter, fast=FakeFastLLM(reply={"followup": None}))
    iv.run()
    assert meter.tts_chars > 300 and meter.stt_seconds > 10 and meter.llm_usd > 0


def test_listener_protocol_result_is_used_for_speaking_time():
    class Fixed:
        def listen(self, max_s, start_s=None):
            return ListenResult("I led the work and cut costs by 20 percent.", 7.5, 10.0)

    clock = FakeClock()
    plan = build_plan("software", minutes=5)
    iv = Interviewer(plan, get_persona("daniel"), FakeVoice(on_speak=lambda _t, s: clock.advance(s)), Fixed(), None,
                     CostMeter(), clock=clock)
    r = iv.run()
    assert all(a.spoken_s == 7.5 for a in r.answers)


@pytest.mark.parametrize("persona", ["maya", "daniel", "priya", "marcus"])
def test_every_persona_opens_with_disclosure(persona):
    plan = build_plan("software")
    p = get_persona(persona)
    assert "an AI interviewer" in intro_text(plan, p).split(".")[0] and p.name in intro_text(plan, p)
