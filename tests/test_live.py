import pytest

from live.answerer import STYLE_GUIDE, Answerer
from live.consent import CONSENT_STATEMENT, ConsentLog, ConsentRequired, require_consent
from live.detector import QuestionDetector, guess_type, heuristic_score
from live.events import CANDIDATE, INTERVIEWER, TranscriptEvent, Utterance
from live.segmenter import UtteranceSegmenter
from live.session import LiveSession, start_live_session
from live.tone import check_tone


# ---------- fakes ----------
class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


class FakeFastLLM:
    """Stands in for Haiku 5.5."""
    def __init__(self, reply=None, fail=False, clock=None, delay=0.0):
        self.reply, self.fail, self.clock, self.delay, self.calls = reply, fail, clock, delay, 0

    def complete_json(self, system, content, max_tokens=150, retries=0):
        self.calls += 1
        if self.clock:
            self.clock.advance(self.delay)
        if self.fail:
            raise RuntimeError("api down")
        return self.reply


class FakeTopLLM:
    """Stands in for Opus 5.5 streaming."""
    def __init__(self, tokens, clock=None, first_delay=0.0, per_token=0.0):
        self.tokens, self.clock, self.first_delay, self.per_token = tokens, clock, first_delay, per_token
        self.last = None

    def stream(self, system, content, max_tokens=500):
        self.last = (system, content)
        for i, tok in enumerate(self.tokens):
            if self.clock:
                self.clock.advance(self.first_delay if i == 0 else self.per_token)
            yield tok


GOOD_ANSWER = (
    "- I built the Redis cache that cut p95 latency to 40ms [Project: Cache Service]\n"
    "- We picked write-through because reads outnumbered writes [Project: Cache Service]\n"
    "- I'd add metrics on hit rate next [Project: Cache Service]\n"
)


# ---------- consent ----------
def test_consent_lock(tmp_path):
    log = ConsentLog(tmp_path / "consent.jsonl")
    with pytest.raises(ConsentRequired):
        require_consent("s1", log)
    log.record("s1", True)
    require_consent("s1", log)
    log.record("s1", False)  # unticked again -> locked again
    with pytest.raises(ConsentRequired):
        require_consent("s1", log)
    rec = log.records()[0]
    assert rec.statement == CONSENT_STATEMENT and rec.timestamp.endswith("+00:00")


# ---------- segmenter ----------
def test_segmenter_speech_final_and_pause():
    seg = UtteranceSegmenter(pause=0.6)
    assert seg.feed(TranscriptEvent(INTERVIEWER, "Tell me about", 0.0, 1.0)) == []
    done = seg.feed(TranscriptEvent(INTERVIEWER, "your cache project.", 1.1, 2.0, speech_final=True))
    assert len(done) == 1 and done[0].text == "Tell me about your cache project." and done[0].end == 2.0

    seg.feed(TranscriptEvent(CANDIDATE, "Sure.", 3.0, 3.4))
    assert seg.tick(3.7) == []          # 0.3 s quiet: still talking
    out = seg.tick(4.1)                 # 0.7 s quiet: done
    assert out[0].speaker == CANDIDATE


def test_segmenter_gap_splits_and_ignores_interim():
    seg = UtteranceSegmenter(pause=0.6)
    seg.feed(TranscriptEvent(INTERVIEWER, "partial guess", 0.0, 0.5, is_final=False))
    seg.feed(TranscriptEvent(INTERVIEWER, "First thing.", 0.0, 1.0))
    done = seg.feed(TranscriptEvent(INTERVIEWER, "Second thing.", 2.0, 3.0))
    assert [u.text for u in done] == ["First thing."]
    assert [u.text for u in seg.flush_all()] == ["Second thing."]


# ---------- detector ----------
@pytest.mark.parametrize("text,is_q", [
    ("Okay.", False), ("Great, thanks!", False), ("Mm-hmm", False),
    ("Tell me about a time you disagreed with a teammate.", True),
    ("Walk me through your caching project", True),
    ("How would you design a URL shortener?", True),
    ("So that's our team structure.", False),
])
def test_heuristic(text, is_q):
    det = QuestionDetector(llm=None).detect(text)
    assert det.is_question is is_q


def test_guess_type():
    assert guess_type("Tell me about a time you had a conflict") == "behavioral"
    assert guess_type("Write a function to reverse a string") == "coding"
    assert guess_type("How would you design a distributed rate limiter?") == "system_design"
    assert guess_type("Walk me through your project") == "project"


def test_detector_uses_llm_and_skips_filler():
    llm = FakeFastLLM(reply={"is_question": True, "type": "project", "question": "Explain your cache design."})
    d = QuestionDetector(llm=llm)
    assert d.detect("Okay.").is_question is False and llm.calls == 0  # filler never costs a call
    det = d.detect("And the cache, how did that work?", ["Let's talk about your project."])
    assert det.is_question and det.qtype == "project" and det.used_llm and det.question == "Explain your cache design."


def test_detector_falls_back_on_llm_error():
    det = QuestionDetector(llm=FakeFastLLM(fail=True)).detect("How would you scale this?")
    assert det.is_question and not det.used_llm
    assert heuristic_score("How would you scale this?") >= 0.5


# ---------- answerer ----------
def test_answerer_caches_profile_and_uses_style_guide():
    llm = FakeTopLLM(["- I built it [Project: X]"])
    ans = Answerer(llm, "# Candidate profile\nName: Jane")
    out = "".join(ans.stream("Explain X", "project", ["Interviewer: hi"]))
    system, content = llm.last
    assert out.startswith("- I built")
    assert system == STYLE_GUIDE and "Never invent" in system and "Not in your profile:" in system
    assert content[0]["cache_control"] == {"type": "ephemeral"} and "Jane" in content[0]["text"]
    assert "Question type: project" in content[1]["text"]


# ---------- tone ----------
def test_tone_good_answer_passes():
    t = check_tone(GOOD_ANSWER)
    assert t["passes"] and t["points"] == 3 and t["all_points_sourced"] and t["cliches"] == []


def test_tone_flags_cliches_and_rambling():
    bad = "Great question! Certainly, as an AI I would say that " + "really " * 30 + "it depends."
    t = check_tone(bad)
    assert not t["passes"] and "great question" in t["cliches"] and t["avg_words_per_sentence"] > 20


# ---------- session ----------
def _session(tmp_path, clock, consent=True, **llm_kw):
    log = ConsentLog(tmp_path / "c.jsonl")
    s = LiveSession(detector=QuestionDetector(llm=FakeFastLLM(
                        reply={"is_question": True, "type": "project", "question": "Q?"}, clock=clock, delay=0.3)),
                    answerer=Answerer(FakeTopLLM(GOOD_ANSWER.splitlines(keepends=True), clock=clock, **llm_kw),
                                      "profile"),
                    consent_log=log, clock=clock)
    if consent:
        log.record(s.session_id, True)
    return s


def test_session_locked_without_consent(tmp_path):
    s = _session(tmp_path, FakeClock(), consent=False)
    with pytest.raises(ConsentRequired):
        start_live_session(s, [])


def test_session_answers_and_times_questions(tmp_path):
    clock = FakeClock()
    tokens = []
    s = _session(tmp_path, clock, first_delay=0.7, per_token=0.1)
    s.on_token = tokens.append
    events = [
        TranscriptEvent(INTERVIEWER, "Thanks for joining.", 0, 1, speech_final=True),   # filler-ish statement
        TranscriptEvent(INTERVIEWER, "Walk me through your cache project?", 2, 4, speech_final=True),
        TranscriptEvent(CANDIDATE, "Sure, so I built...", 5, 9, speech_final=True),
    ]
    start_live_session(s, events)
    assert len(s.answers) == 1
    rec = s.answers[0]
    assert rec.text.startswith("- I built the Redis cache")
    assert rec.detect_latency == pytest.approx(0.3)
    assert rec.first_token_latency == pytest.approx(1.0)       # 0.3 detect + 0.7 first token
    assert rec.total_latency == pytest.approx(1.2)
    assert "".join(tokens).strip() == rec.text
    assert [u.speaker for u in s.transcript] == [INTERVIEWER, INTERVIEWER, CANDIDATE]
    assert s.recent_lines()[-1].startswith("Me: Sure")
    assert s.hours_used() >= 0


def test_candidate_speech_never_triggers_answers(tmp_path):
    s = _session(tmp_path, FakeClock())
    assert s.handle_utterance(Utterance(CANDIDATE, "How would you do it?", 0, 1)) is None
    assert s.answers == []
