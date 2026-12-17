from itertools import pairwise

import pytest

from live.events import TranscriptEvent
from mock_interview.listener import TranscriptListener
from mock_interview.voice import (
    AURA_MAX_CHARS,
    PERSONAS,
    DeepgramAuraVoice,
    FakeVoice,
    LocalVoice,
    estimate_word_timings,
    get_persona,
    split_for_tts,
)


def test_four_personas_with_voices():
    assert len(PERSONAS) == 4
    assert all(p.voice_id.startswith("aura-2-") and p.pace_wpm > 100 for p in PERSONAS.values())
    with pytest.raises(KeyError, match="Choose one of"):
        get_persona("nobody")


def test_word_timings_cover_the_speech_in_order():
    words = estimate_word_timings("Tell me about a time you led a team.", 150)
    assert [w.word for w in words][:2] == ["Tell", "me"]
    assert words[0].start == 0 and all(a.end <= b.start + 1e-6 for a, b in pairwise(words))
    assert words[-1].end == pytest.approx(9 * 60 / 150, abs=0.01)
    scaled = estimate_word_timings("a b c", 150, duration_s=3.0)
    assert scaled[-1].end == pytest.approx(3.0, abs=0.01)
    assert estimate_word_timings("", 150) == ()


def test_split_for_tts_keeps_sentences_under_limit():
    text = " ".join(["This is a sentence of moderate length."] * 100)
    parts = split_for_tts(text)
    assert len(parts) > 1 and all(len(p) <= AURA_MAX_CHARS for p in parts)
    assert " ".join(parts) == text


class FakeResponse:
    def __init__(self, status=200, body=b"\x00" * 48_000):
        self.status_code, self._body = status, body

    def iter_content(self, n):
        for i in range(0, len(self._body), n):
            yield self._body[i:i + n]


def test_aura_adapter_streams_chunks_with_timings_and_duration():
    calls = []

    def post(url, **kw):
        calls.append((url, kw))
        return FakeResponse()

    voice = DeepgramAuraVoice(api_key="k", post=post, chunk_bytes=16_000)
    chunks = list(voice.synthesize_stream("Hello there. Tell me about yourself.", get_persona("maya")))
    assert calls[0][0].startswith("https://api.deepgram.com/")
    assert calls[0][1]["params"]["model"] == "aura-2-thalia-en"
    assert calls[0][1]["headers"]["Authorization"] == "Token k"
    assert chunks[0].words and not any(c.words for c in chunks[1:])
    assert chunks[-1].final and chunks[-1].duration_s == pytest.approx(48_000 / 48_000)
    assert sum(len(c.audio) for c in chunks) == 48_000


def test_aura_adapter_errors_are_plain():
    with pytest.raises(RuntimeError, match="No text-to-speech key"):
        list(DeepgramAuraVoice(api_key="").synthesize_stream("x", get_persona("maya")))
    voice = DeepgramAuraVoice(api_key="k", post=lambda *a, **k: FakeResponse(status=401))
    with pytest.raises(RuntimeError, match="HTTP 401"):
        list(voice.synthesize_stream("x", get_persona("maya")))


def test_local_voice_is_the_real_class_from_voice_local_and_needs_a_model():
    from mock_interview.voice_local import LocalVoice as Real
    assert LocalVoice is Real
    with pytest.raises(ValueError, match="folder that holds the voice model"):
        LocalVoice()
    with pytest.raises(AttributeError):
        import mock_interview.voice as v
        v.NoSuchThing  # noqa: B018


def test_every_speech_chunk_is_marked_as_ai_generated():
    assert all(c.ai_generated for c in FakeVoice().synthesize_stream("one two", get_persona("maya")))


def test_fake_voice_records_and_reports_duration():
    seen = []
    v = FakeVoice(on_speak=lambda t, s: seen.append((t, s)))
    chunks = list(v.synthesize_stream("one two three", get_persona("maya")))
    assert v.spoken == ["one two three"] and seen[0][1] > 0
    assert chunks[0].words and chunks[-1].final


def ev(text, start, end, final=True, sf=False):
    return TranscriptEvent("candidate", text, start, end, final, sf)


def test_listener_joins_pauses_shorter_than_silence_and_ends_on_long_silence():
    events = [ev("So I built", 0.0, 2.0, sf=True), ev("a cache.", 3.5, 5.0, sf=True),   # 1.5 s gap: same answer
              ev("Next answer here.", 12.0, 14.0)]                                      # 7 s gap: new answer
    lis = TranscriptListener(events, silence_s=3.0)
    first = lis.listen(120)
    assert first.text == "So I built a cache." and first.spoken_s == pytest.approx(5.0)
    second = lis.listen(120)
    assert second.text == "Next answer here."


def test_listener_time_limit_and_empty_stream():
    lis = TranscriptListener([ev("late words", 50.0, 52.0)], silence_s=3.0)
    cut = lis.listen(10)
    assert cut.cut_off and cut.text == ""
    assert lis.listen(100).text == "late words"
    assert lis.listen(100).text == ""  # stream over: silence


def test_answer_time_limit_runs_from_the_end_of_the_question():
    """Bug: the limit ran from the end of the previous answer, so the interviewer's own speaking time was
    taken out of the candidate's answer time."""
    events = [ev("First answer.", 0.0, 2.0),
              ev("I started by profiling", 30.0, 33.0), ev("the slow query.", 34.0, 36.0)]  # asked from 5 to 25 s
    lis = TranscriptListener(events, silence_s=3.0)
    assert lis.listen(60).text == "First answer."
    second = lis.listen(15, start_s=25.0)  # 15 s to answer, starting when the question ended
    assert not second.cut_off and second.text == "I started by profiling the slow query."
    assert second.listened_s == pytest.approx(36.0 + 3.0 - 5.0)  # billed from when the stream was last read


def test_words_said_over_the_end_of_the_question_are_kept():
    events = [ev("Sure, so", 9.0, 10.5), ev("I would start with the logs.", 11.0, 13.0)]
    lis = TranscriptListener(events, silence_s=3.0)
    res = lis.listen(30, start_s=10.0)   # the interviewer finished at 10 s; the candidate began at 9 s
    assert res.text == "Sure, so I would start with the logs."
