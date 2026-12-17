import asyncio
import queue

import pytest

from app_bridge.backend_client import FakeBackendClient
from app_bridge.engine import FakeEngine, RealEngine, choose_engine
from app_bridge.protocol import BridgeError
from app_bridge.realtime import MicListener, MicPipeline, PlaybackPacedVoice
from live.events import CANDIDATE, TranscriptEvent
from mock_interview.voice import FakeVoice, SpeechChunk, get_persona


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def ev(text, final=True):
    return TranscriptEvent(CANDIDATE, text, 0, 1, is_final=final)


class SteppedQueue(queue.Queue):
    """Delivers scripted (clock_advance, event) pairs and moves the fake clock when asked for the next one."""

    def __init__(self, clock, script):
        super().__init__()
        self.clock, self.script = clock, list(script)

    def get_nowait(self):
        raise queue.Empty   # nothing was heard before the question finished

    def get(self, block=True, timeout=None):
        if not self.script:
            self.clock.t += timeout or 1
            raise queue.Empty
        step, item = self.script.pop(0)
        self.clock.t += step
        return item


def test_listener_ends_an_answer_after_a_pause():
    c = Clock()
    heard = []
    q = SteppedQueue(c, [(1, ev("I built", False)), (1, ev("I built a cache")), (1, ev("and it was fast"))])
    r = MicListener(q, c, silence_s=3, on_heard=lambda t, f: heard.append((t, f))).listen(120)
    assert r.text == "I built a cache and it was fast" and r.cut_off is False and r.spoken_s == 2.0
    assert heard[0] == ("I built", False) and heard[-1][1] is True


def test_listener_stops_at_the_time_limit():
    c = Clock()
    q = SteppedQueue(c, [(1, ev("one")), (1, ev("two")), (1, ev("three")), (1, ev("four"))])
    r = MicListener(q, c, silence_s=30).listen(3)
    assert r.cut_off is True and r.text == "one two three"


def test_listener_gives_up_on_silence_and_on_close():
    c = Clock()
    r = MicListener(SteppedQueue(c, []), c, no_speech_s=5).listen(120)
    assert r.text == "" and r.spoken_s == 0.0 and not r.cut_off and 5 <= r.listened_s < 7
    q = SteppedQueue(c, [(0, None)])
    listener = MicListener(q, c)
    assert listener.listen(60).text == "" and listener.closed
    assert listener.listen(60).text == ""      # closed: returns at once


def test_listener_drops_what_was_heard_before_the_question_finished():
    q = queue.Queue()
    q.put(ev("the interviewer's voice leaking in"))
    r = MicListener(q, silence_s=0.1, no_speech_s=0.2).listen(2)   # real clock: nothing new arrives
    assert r.text == "" and q.empty()


class FakeSTT:
    def __init__(self, fail_times=0):
        self.fail_times, self.calls, self.got = fail_times, 0, []

    async def run(self, audio, on_event):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("drop")
        async for chunk in audio:
            self.got.append(chunk)
        on_event(ev("done"))


def test_pipeline_streams_audio_and_reports_drops():
    sink, status = queue.Queue(), []
    stt = FakeSTT(fail_times=1)
    p = MicPipeline(stt, sink, status.append, backoff_s=0.01)
    p.start()
    p.feed(b"\x01\x02")
    p.feed(b"")
    p.stop()
    assert stt.got == [b"\x01\x02"] and sink.get_nowait().text == "done" and sink.get_nowait() is None
    assert status == ["Your microphone audio was lost (ConnectionError), reconnecting (1/3)"]


def test_pipeline_gives_up_after_retries_and_says_so():
    sink, status = queue.Queue(), []
    p = MicPipeline(FakeSTT(fail_times=99), sink, status.append, max_retries=1, backoff_s=0.01)
    p.start()
    p.stop()
    assert status[-1].endswith("gave up. Check your connection.") and len(p.errors) == 2


def test_playback_pacing_waits_for_the_voice_to_finish():
    c, slept = Clock(), []

    def sleep(s):
        slept.append(round(s, 3))
        c.t += s
    voice = PlaybackPacedVoice(FakeVoice(), 24000, 0.4, c, sleep)

    class Loud(FakeVoice):
        def synthesize_stream(self, text, persona):
            for _ in range(3):
                yield SpeechChunk(b"\x00" * 48000)   # 1 s of audio each
            yield SpeechChunk(final=True, duration_s=3)
    voice = PlaybackPacedVoice(Loud(), 24000, 0.4, c, sleep)
    chunks = list(voice.synthesize_stream("hi", get_persona("maya")))
    assert len(chunks) == 4 and slept[0] == 0.6 and round(c.t, 3) == 3.0   # done when the 3 s have played
    assert list(PlaybackPacedVoice(FakeVoice(), clock=c, sleep=sleep).synthesize_stream("", get_persona("maya")))


def test_engine_selection(monkeypatch):
    assert isinstance(choose_engine("fake"), FakeEngine) and isinstance(choose_engine("real"), RealEngine)
    monkeypatch.setenv("TRUEAI_ENGINE", "fake")
    assert choose_engine().name == "fake"
    with pytest.raises(ValueError):
        choose_engine("bogus")


def test_real_engine_without_keys_or_audio_says_what_to_do(monkeypatch):
    monkeypatch.setattr("copilot_core.config.ANTHROPIC_API_KEY", None)
    e = RealEngine(platform="darwin")
    with pytest.raises(BridgeError) as err:
        e.live_feed(FakeBackendClient().session_credentials("live-1", "live"))
    assert err.value.code == "audio_unavailable" and "Coding help and mock interviews work" in err.value.message
    with pytest.raises(BridgeError) as err:
        e.answer_llm()
    assert err.value.code == "no_ai_key"
    assert e.audio_status()["interviewer"]["state"] == "unavailable"
    with pytest.raises(BridgeError):
        e.import_project("/definitely/not/a/folder", {})


def test_real_engine_builds_mock_parts_from_fakes(monkeypatch):
    import anthropic  # noqa: F401  (installed dependency)
    monkeypatch.setattr("copilot_core.config.ANTHROPIC_API_KEY", "sk-test")
    e = RealEngine(platform="darwin")
    keys = FakeBackendClient().session_credentials("mock-1", "mock")
    parts = e.mock_parts(get_persona("maya"), keys, lambda *_: None, lambda *_: None)
    assert parts.mic is not None and not parts.voice.inner.api_key   # the fake backend mints no key
    parts.close()
    assert e.coding_llm().model and e.detector().llm.model == "claude-haiku-5-5"
    assert asyncio.get_event_loop_policy() is not None
