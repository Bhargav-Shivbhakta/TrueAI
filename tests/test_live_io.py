import asyncio
import json

import numpy as np
import pytest

from live.answerer import Answerer
from live.audio import rms, to_16k_mono
from live.consent import ConsentLog, ConsentRequired
from live.detector import QuestionDetector
from live.events import CANDIDATE, INTERVIEWER, TranscriptEvent
from live.metrics import evaluate, percentile
from live.runner import start_live
from live.session import AnswerRecord, LiveSession
from live.stt import DeepgramStream, deepgram_url, parse_deepgram


# ---------- speech-to-text ----------
def dg(text, start=1.0, dur=0.5, final=True, speech_final=False):
    return {"type": "Results", "start": start, "duration": dur, "is_final": final, "speech_final": speech_final,
            "channel": {"alternatives": [{"transcript": text}]}}


def test_deepgram_url_settings():
    url = deepgram_url()
    assert url.startswith("wss://api.deepgram.com/v1/listen?")
    for part in ("model=nova-3", "sample_rate=16000", "endpointing=600", "interim_results=true"):
        assert part in url


def test_parse_deepgram():
    ev = parse_deepgram(json.dumps(dg("Hello there", speech_final=True)), INTERVIEWER, offset=10)
    assert ev.text == "Hello there" and ev.start == 11.0 and ev.end == 11.5 and ev.speech_final
    assert parse_deepgram({"type": "Metadata"}, INTERVIEWER) is None
    assert parse_deepgram(dg(""), INTERVIEWER) is None                     # empty, not end of speech
    assert parse_deepgram(dg("", speech_final=True), INTERVIEWER).speech_final  # empty but ends the turn


class FakeWS:
    def __init__(self, messages):
        self.sent, self.messages = [], messages

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def send(self, data):
        self.sent.append(data)

    def __aiter__(self):
        async def gen():
            for m in self.messages:
                yield json.dumps(m)
        return gen()


async def audio_chunks(n=3):
    for _ in range(n):
        yield b"\x00\x00" * 160


def test_deepgram_stream_sends_audio_and_emits_events():
    ws = FakeWS([dg("Tell me about yourself.", speech_final=True)])
    seen = {}

    def connect(url, additional_headers):
        seen["url"], seen["headers"] = url, additional_headers
        return ws

    events = []
    asyncio.run(DeepgramStream(INTERVIEWER, api_key="temp-key", connect=connect).run(audio_chunks(), events.append))
    assert seen["headers"] == {"Authorization": "Token temp-key"}
    assert len([s for s in ws.sent if isinstance(s, bytes)]) == 3
    assert json.loads(ws.sent[-1]) == {"type": "CloseStream"}
    assert events[0].text == "Tell me about yourself." and events[0].speaker == INTERVIEWER


def test_deepgram_needs_a_key(monkeypatch):
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        asyncio.run(DeepgramStream(INTERVIEWER).run(audio_chunks(), lambda e: None))


# ---------- audio ----------
def test_to_16k_mono_downmixes_and_resamples():
    stereo_48k = np.stack([np.full(4800, 1000, np.int16), np.full(4800, 3000, np.int16)], axis=1).tobytes()
    out = np.frombuffer(to_16k_mono(stereo_48k, channels=2, rate=48000), dtype=np.int16)
    assert len(out) == 1600 and abs(int(out[10]) - 2000) <= 1
    assert to_16k_mono(b"", 1, 16000) == b""
    assert rms(np.full(100, 16384, np.int16).tobytes()) == pytest.approx(0.5, abs=0.01)
    assert rms(b"") == 0.0


# ---------- runner ----------
class FakeSTT:
    def __init__(self, events):
        self.events = events

    async def run(self, audio, on_event):
        async for _ in audio:
            pass
        for ev in self.events:
            on_event(ev)
            await asyncio.sleep(0)


class Canned:
    def stream(self, system, content, max_tokens=500):
        yield "- I built the cache [Project: Cache Service]"


def make_session(tmp_path, consent=True):
    log = ConsentLog(tmp_path / "c.jsonl")
    s = LiveSession(detector=QuestionDetector(), answerer=Answerer(Canned(), "profile"), consent_log=log)
    if consent:
        log.record(s.session_id, True)
    return s


def test_runner_requires_consent(tmp_path):
    with pytest.raises(ConsentRequired):
        asyncio.run(start_live(make_session(tmp_path, consent=False), {}))


def test_runner_end_to_end(tmp_path):
    s = make_session(tmp_path)
    streams = {
        INTERVIEWER: (FakeSTT([TranscriptEvent(INTERVIEWER, "Walk me through your cache project?", 0, 2,
                                               speech_final=True)]), audio_chunks(1)),
        CANDIDATE: (FakeSTT([TranscriptEvent(CANDIDATE, "Sure.", 3, 3.5, speech_final=True)]), audio_chunks(1)),
    }
    shown = []
    asyncio.run(start_live(s, streams, on_transcript=shown.append))
    assert len(s.answers) == 1 and "Cache Service" in s.answers[0].text
    assert {e.speaker for e in shown} == {INTERVIEWER, CANDIDATE}
    assert s.ended_at is not None


# ---------- metrics ----------
def test_percentile():
    assert percentile([1, 2, 3, 4, 5], 50) == 3
    assert percentile([0.1] * 19 + [5.0], 95) == pytest.approx(0.3455, abs=1e-3)
    assert percentile([], 50) is None


def test_evaluate_flags_misses():
    labels = [{"text": "a", "is_question": True, "type": "project"},
              {"text": "b", "is_question": False, "type": "other"},
              {"text": "c", "is_question": True, "type": "coding"}]
    dets = [{"text": "a", "is_question": True, "type": "project"},
            {"text": "b", "is_question": True, "type": "other"},       # false trigger
            {"text": "c", "is_question": False, "type": "other"}]      # missed
    slow = AnswerRecord("q", "project", "Great question! Certainly.", 0.0, 0.9, 2.5, 5.0)
    r = evaluate(labels, dets, [slow])
    assert r.values["recall"] == 0.5 and r.values["precision"] == 0.5
    for name in ("recall", "precision", "detect_p95", "first_token_p95", "total_p95", "cliches"):
        assert name in r.failures
    assert not r.passed and "FAIL" in r.to_markdown()


def test_eval_harness_offline(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
    import run_eval
    assert run_eval.main(["--out", str(tmp_path), "--enforce"]) == 0
    assert (tmp_path / "report.md").exists() and json.loads((tmp_path / "report.json").read_text())["failures"] == []


class _FlakyStream:
    """Fails `fail_times` times, then sends one interviewer line."""

    def __init__(self, fail_times):
        self.fail_times, self.calls = fail_times, 0

    async def run(self, audio, on_event):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("network dropped")
        on_event(TranscriptEvent(speaker=INTERVIEWER, text="Tell me about yourself.", start=0.0, end=1.0,
                                 is_final=True, speech_final=True))


async def _no_audio():
    if False:
        yield b""


def _quiet_session(tmp_path):
    from types import SimpleNamespace

    from live.consent import ConsentLog
    from live.session import LiveSession

    class _NoQuestion:
        def detect(self, text, recent):
            return SimpleNamespace(is_question=False)

    log = ConsentLog(tmp_path / "consent.jsonl")
    s = LiveSession(detector=_NoQuestion(), answerer=None, consent_log=log)
    log.record(s.session_id, True)
    return s


def test_dropped_stream_reconnects_and_reports(tmp_path):
    import asyncio

    from live.runner import start_live

    s, flaky, seen = _quiet_session(tmp_path), _FlakyStream(fail_times=1), []
    asyncio.run(start_live(s, {INTERVIEWER: (flaky, _no_audio())}, on_status=seen.append, backoff_s=0))
    assert flaky.calls == 2
    assert len(s.stt_errors) == 1 and "reconnecting (1/3)" in s.stt_errors[0]
    assert seen == s.stt_errors
    assert [u.text for u in s.transcript] == ["Tell me about yourself."]


def test_dead_stream_gives_up_loudly(tmp_path):
    import asyncio

    from live.runner import start_live

    s, dead = _quiet_session(tmp_path), _FlakyStream(fail_times=99)
    asyncio.run(start_live(s, {INTERVIEWER: (dead, _no_audio())}, max_retries=2, backoff_s=0))
    assert dead.calls == 3
    assert "gave up" in s.stt_errors[-1]


# --- ordering, timing after reconnect, keepalive ---------------------------------------


def test_back_to_back_questions_answer_one_at_a_time(tmp_path):
    """Two quick questions must not stream into the same answer card at the same time."""
    import threading
    import time as _t
    from types import SimpleNamespace

    from live.runner import start_live
    from live.session import LiveSession

    class _Always:
        def detect(self, text, recent):
            return SimpleNamespace(is_question=True, question=text, qtype="behavioral")

    active, overlaps, lock = [0], [0], threading.Lock()

    class _SlowAnswerer:
        def stream(self, question, qtype, recent, grounding="experience"):
            with lock:
                active[0] += 1
                overlaps[0] = max(overlaps[0], active[0])
            for word in question.split():
                _t.sleep(0.02)
                yield word + " "
            with lock:
                active[0] -= 1

    tokens = []
    log = ConsentLog(tmp_path / "c.jsonl")
    s = LiveSession(detector=_Always(), answerer=_SlowAnswerer(), consent_log=log, on_token=tokens.append)
    log.record(s.session_id, True)
    stt = FakeSTT([TranscriptEvent(INTERVIEWER, "one two three", 0, 1, speech_final=True),
                   TranscriptEvent(INTERVIEWER, "four five six", 1.1, 2, speech_final=True)])
    asyncio.run(start_live(s, {INTERVIEWER: (stt, audio_chunks(1))}))
    assert overlaps[0] == 1
    assert "".join(tokens).split() == ["one", "two", "three", "four", "five", "six"]


def test_reconnected_stream_keeps_session_time(tmp_path):
    """The provider restarts its clock at 0 after a reconnect; we must shift events onto session time."""
    from live.runner import start_live

    class _DropsThenSpeaks:
        calls = 0

        async def run(self, audio, on_event):
            self.calls += 1
            if self.calls == 1:
                await asyncio.sleep(0.3)
                raise ConnectionError("drop")
            on_event(TranscriptEvent(INTERVIEWER, "After the drop.", 0.0, 0.5, is_final=True, speech_final=True))

    s = _quiet_session(tmp_path)
    asyncio.run(start_live(s, {INTERVIEWER: (_DropsThenSpeaks(), _no_audio())}, backoff_s=0))
    utt = s.transcript[0]
    assert utt.start >= 0.25 and utt.end >= 0.75  # unshifted would be 0.0; Windows timers are ~15 ms coarse


def test_deepgram_keepalive_during_silence():
    """With no audio for a while, send KeepAlive so the provider doesn't hang up."""

    class _SlowWS(FakeWS):
        def __aiter__(self):
            async def gen():
                await asyncio.sleep(0.25)
                for m in self.messages:
                    yield json.dumps(m)
            return gen()

    async def paused_audio():
        yield b"\x00\x00" * 160
        await asyncio.sleep(0.2)  # silence: the mic sends nothing
        yield b"\x00\x00" * 160

    ws = _SlowWS([dg("ok", speech_final=True)])
    stream = DeepgramStream(INTERVIEWER, api_key="k", connect=lambda url, additional_headers: ws, keepalive_s=0.05)
    asyncio.run(stream.run(paused_audio(), lambda e: None))
    texts = [json.loads(x)["type"] for x in ws.sent if isinstance(x, str)]
    assert "KeepAlive" in texts
    assert texts[-1] == "CloseStream"


def test_filler_words_flag_reaches_the_stt_url_only_when_asked():
    assert "filler_words" not in deepgram_url()
    assert "filler_words=true" in deepgram_url(filler_words=True)


def test_stream_asks_for_filler_words_only_when_built_with_the_flag():
    urls = []

    def connect(url, additional_headers):
        urls.append(url)
        return FakeWS([])

    asyncio.run(DeepgramStream(INTERVIEWER, api_key="k", connect=connect).run(audio_chunks(1), lambda e: None))
    asyncio.run(DeepgramStream(INTERVIEWER, api_key="k", connect=connect, filler_words=True)
                .run(audio_chunks(1), lambda e: None))
    assert "filler_words" not in urls[0]             # live mode: unchanged
    assert urls[1] == deepgram_url(filler_words=True) and "filler_words=true" in urls[1]
    assert urls[0] == deepgram_url()


def test_last_words_before_stream_ends_are_kept(tmp_path):
    """A stream that delivers its final words and closes at once must not lose them.

    Events are queued for the next loop tick; the runner used to see "all streams done, queue empty"
    first and stop, dropping the last sentence (seen as a flaky failure on macOS CI).
    """
    from live.runner import start_live

    class _SpeaksThenCloses:
        def __init__(self, delay):
            self.delay = delay

        async def run(self, audio, on_event):
            await asyncio.sleep(self.delay)
            on_event(TranscriptEvent(INTERVIEWER, "Last question.", 0.0, 0.5, is_final=True, speech_final=True))

    lost = 0
    for i in range(200):  # a tiny tick makes the runner's timeout race the stream closing
        s = _quiet_session(tmp_path)
        asyncio.run(start_live(s, {INTERVIEWER: (_SpeaksThenCloses(0.001 * (i % 7)), _no_audio())}, tick_s=0.0005))
        lost += not s.transcript
    assert lost == 0
