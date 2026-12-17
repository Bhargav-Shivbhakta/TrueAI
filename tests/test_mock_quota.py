import threading

import pytest

from mock_interview.fakes import FakeFastLLM, FakeTopLLM
from mock_interview.pricing import (
    FLUX_TTS_USD_PER_1K_CHARS,
    HAIKU_5_5,
    OPUS_5_5,
    STT_USD_PER_MINUTE,
    TTS_USD_PER_1K_CHARS,
    llm_cost_usd,
    worst_case_llm_usd,
)
from mock_interview.quota import (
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


def test_prices_checked_2026_12_17():
    assert (HAIKU_5_5.input, HAIKU_5_5.output, HAIKU_5_5.cache_read, HAIKU_5_5.cache_write) == (0.10, 0.50, 0.01, 0.125)
    assert (OPUS_5_5.input, OPUS_5_5.output) == (4.0, 20.0)
    assert STT_USD_PER_MINUTE == 0.0077 and FLUX_TTS_USD_PER_1K_CHARS == 0.045


def test_haiku_long_prompt_tier_is_five_times_every_rate():
    short = {"input_tokens": 100_000, "output_tokens": 1_000}
    assert llm_cost_usd("claude-haiku-5-5", short) == pytest.approx((100_000 * 0.10 + 1_000 * 0.50) / 1e6)
    # 100,001 prompt tokens counting cache reads and writes: everything at 5x, output included
    long = {"input_tokens": 50_000, "cache_read_input_tokens": 40_000, "cache_creation_input_tokens": 10_001,
            "output_tokens": 1_000}
    base = (50_000 * 0.10 + 40_000 * 0.01 + 10_001 * 0.125 + 1_000 * 0.50) / 1e6
    assert llm_cost_usd("claude-haiku-5-5", long) == pytest.approx(5 * base)
    assert llm_cost_usd("claude-opus-5-5", long) == pytest.approx(
        (50_000 * 4 + 40_000 * 0.2 + 10_001 * 5 + 1_000 * 20) / 1e6)  # no tier for Opus


def test_worst_case_is_never_below_the_real_bill():
    prompt = "x" * 12_000  # about 3,000 real tokens
    real = llm_cost_usd("claude-opus-5-5", {"input_tokens": 3_000, "output_tokens": 800})
    assert worst_case_llm_usd("claude-opus-5-5", len(prompt), 800) >= real


def test_two_sessions_started_at_once_get_one_free_session_between_them():
    store = InMemoryQuotaStore(verified={"a"})
    store.free_session_used = lambda _a: False  # a stale read must not matter: the claim itself decides
    gate = threading.Barrier(8)
    real_verified = store.is_verified

    def verified_together(account):
        gate.wait()  # every thread reaches the claim at the same moment
        return real_verified(account)

    store.is_verified = verified_together
    wins, losses = [], []

    def go(i):
        try:
            claim_free_session(store, "a", f"s{i}")
            wins.append(i)
        except FreeSessionUsed:
            losses.append(i)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert len(wins) == 1 and len(losses) == 7


def test_meter_headroom_and_stt_cost():
    m = CostMeter(cap_usd=1.0)
    m.add_tts("x" * 10_000)  # $0.30
    assert m.headroom_usd() == pytest.approx(0.70)
    assert CostMeter.stt_cost(60) == pytest.approx(STT_USD_PER_MINUTE)
