import struct
import wave
from datetime import datetime, timezone

from mock_interview.audio_mark import CHUNK_ID, GENERATOR, mark_payload, read_mark, wav_bytes, write_marked_wav

NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)


def test_marked_wav_is_a_normal_wav_that_says_it_is_ai_generated(tmp_path):
    pcm = struct.pack("<4h", 0, 100, -100, 0)
    path = write_marked_wav(tmp_path / "a.wav", pcm, 24_000, "maya")
    with wave.open(str(path)) as w:      # stdlib readers skip the extra chunks
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 24_000, 4)
        assert w.readframes(4) == pcm
    mark = read_mark(path)
    assert mark["ai_generated"] is True and mark["persona"] == "maya" and mark["generator"] == GENERATOR
    assert "Art. 50(2)" in mark["regulation"]
    raw = path.read_bytes()
    assert b"ICMT" in raw and b"AI-generated synthetic speech" in raw and CHUNK_ID in raw


def test_read_mark_handles_files_without_or_with_broken_marking():
    plain = wav_bytes(b"\x00\x00", now=NOW)
    assert read_mark(plain)["created"] == "2026-12-17T12:00:00Z"
    assert read_mark(b"not a wav") is None
    assert read_mark(plain.replace(CHUNK_ID, b"XXXX")) is None
    broken = plain.replace(b'{"ai_generated"', b'{"ai_generated\xff', 1)
    assert read_mark(broken) is None
    assert mark_payload(now=NOW)["persona"] is None


def test_odd_sized_chunks_are_padded_so_readers_stay_in_sync():
    data = wav_bytes(b"\x01\x02", persona="p", now=NOW)
    assert read_mark(data)["persona"] == "p"
    assert len(data) % 2 == 0
