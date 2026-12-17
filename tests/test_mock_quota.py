import pytest

from mock.fakes import FakeFastLLM, FakeTopLLM
from mock.pricing import HAIKU_5_5, OPUS_5_5, TTS_USD_PER_1K_CHARS, llm_cost_usd
from mock.quota import (
    FREE_MINUTES,
    CostMeter,
    FreeSessionTooLong,
    FreeSessionUsed,
    InMemoryQuotaStore,
    NotVerified,
    claim_free_session,
)


def test_one_free_session_per_verified_account():
    store = InMemoryQuotaStore(verified={"a", "b"})
    claim_free_session(store, "a", "s1")
    with pytest.raises(FreeSessionUsed, match="already used"):
        claim_free_session(store, "a", "s2")
    claim_free_session(store, "b", "s3")  # other accounts are unaffected


def test_unverified_and_too_long_are_refused_with_plain_messages():
    store = InMemoryQuotaStore(verified={"a"})
    with pytest.raises(NotVerified, match="Verify your account"):
        claim_free_session(store, "ghost", "s")
    with pytest.raises(FreeSessionTooLong, match="15 minutes"):
        claim_free_session(store, "a", "s", minutes=FREE_MINUTES + 1)
    assert not store.free_session_used("a")  # a refused claim uses nothing up


def test_release_gives_the_free_session_back_only_to_the_same_session():
    store = InMemoryQuotaStore(verified={"a"})
    claim_free_session(store, "a", "s1")
    store.release_free_session("a", "other")
    assert store.free_session_used("a")
    store.release_free_session("a", "s1")
    claim_free_session(store, "a", "s2")


def test_store_holds_no_user_content():
    store = InMemoryQuotaStore(verified={"a"})
    claim_free_session(store, "a", "s1")
    assert store.used["a"] == ("s1", 15)


def test_prices_in_one_place():
    assert TTS_USD_PER_1K_CHARS == 0.030
    assert llm_cost_usd("claude-opus-5-5", {"input_tokens": 1_000_000}) == OPUS_5_5.input
    assert llm_cost_usd("claude-haiku-5-5", {"output_tokens": 1_000_000}) == HAIKU_5_5.output
    assert llm_cost_usd("mystery-model", {"input_tokens": 1_000_000}) == OPUS_5_5.input  # unknown: assume dearest


def test_meter_adds_up_stt_tts_and_llm():
    m = CostMeter(cap_usd=1.0)
    m.add_stt(120)
    m.add_tts("x" * 1000)
    assert m.tts_usd == pytest.approx(0.030)
    top = FakeTopLLM()
    top.usage["input_tokens"] = 100_000
    m.sync_llm(top)
    m.sync_llm(top)  # nothing new: must not be counted twice
    assert m.llm_usd == pytest.approx(0.4)
    assert m.total_usd == pytest.approx(m.stt_usd + 0.030 + 0.4)
    assert m.to_dict()["tts_chars"] == 1000


def test_would_exceed_keeps_the_debrief_reserve_under_the_cap():
    m = CostMeter(cap_usd=1.0, reserve_usd=0.15)
    assert not m.would_exceed(0.8)
    assert m.would_exceed(0.86)
    m.add_tts("x" * 30_000)  # $0.90
    assert m.would_exceed()


def test_two_llms_are_tracked_separately():
    m = CostMeter()
    fast, top = FakeFastLLM(), FakeTopLLM()
    fast.usage["output_tokens"] = 1_000_000
    top.usage["output_tokens"] = 1_000_000
    m.sync_llm(fast)
    m.sync_llm(top)
    assert m.llm_usd == pytest.approx(HAIKU_5_5.output + OPUS_5_5.output)
