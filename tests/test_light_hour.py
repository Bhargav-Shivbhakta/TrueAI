import pytest

from mock_interview.light_hour import (
    LIVE_HOUR_AI_COST_TARGET_USD,
    LightLiveHour,
    LightMockHour,
    light_live_hour_usd,
    light_mock_hour_usd,
)
from mock_interview.pricing import STT_USD_PER_MINUTE


def test_live_floor_is_the_documented_model():
    b = LightLiveHour().breakdown_usd()
    assert b["speech_to_text"] == pytest.approx(2 * 60 * STT_USD_PER_MINUTE)
    # 120 Haiku detections: (150 x $0.10 + 10 x $0.50) per million each; 108 read the 1,500 cached tokens
    # at $0.01 and the other 12 write them at $0.125
    assert b["question_detection"] == pytest.approx(
        120 * 20e-6 + 108 * 1500 * 0.01 / 1e6 + 12 * 1500 * 0.125 / 1e6)
    # 15 Opus answers: (800 x $4 + 250 x $20) per million each; 9 read 6,000 cached tokens at $0.20, 6 write at $5
    assert b["answers"] == pytest.approx(15 * (800 * 4 + 250 * 20) / 1e6 + 9 * 6000 * 0.2 / 1e6
                                         + 6 * 6000 * 5 / 1e6)
    assert light_live_hour_usd() == 1.25


def test_a_call_that_writes_the_cache_is_not_also_charged_a_cache_read():
    """Hand-computed, in dollars (prices per million tokens: Haiku $0.10 in, $0.50 out, $0.01 read, $0.125 write;
    Opus $4 in, $20 out, $0.20 read, $5 write; speech-to-text $0.0077 a minute).

    Live hour, the old model charged every call a read AND 12 + 6 calls a write for the same tokens:
      speech-to-text  2 speakers x 60 min x 0.0077                                  = 0.924
      detection       120 calls x (150 x 0.10 + 10 x 0.50) / 1e6 = 120 x 20e-6      = 0.00240
                      108 calls that read the cache: 108 x 1,500 x 0.01 / 1e6      = 0.00162
                      12 calls that write it:        12 x 1,500 x 0.125 / 1e6      = 0.00225
                      detection total                                              = 0.00627
      answers         15 calls x (800 x 4 + 250 x 20) / 1e6 = 15 x 8,200e-6         = 0.12300
                      9 reads:   9 x 6,000 x 0.20 / 1e6                            = 0.01080
                      6 writes:  6 x 6,000 x 5 / 1e6                               = 0.18000
                      answers total                                                = 0.31380
      total 0.924 + 0.00627 + 0.3138 = 1.24407 -> $1.25 (the old model gave 1.25145 -> $1.26)

    Mock hour:
      speech-to-text  1 speaker x 60 min x 0.0077                                  = 0.462
      follow-ups      40 calls x (400 x 0.10 + 120 x 0.50) / 1e6 = 40 x 100e-6      = 0.00400
                      28 reads:  28 x 3,000 x 0.01 / 1e6                           = 0.00084
                      12 writes: 12 x 3,000 x 0.125 / 1e6                          = 0.00450
                      follow-ups total                                             = 0.00934
      debrief         (10,000 x 4 + 1,200 x 20) / 1e6                              = 0.06400
      total 0.462 + 0.00934 + 0.064 = 0.53534 -> $0.54 (the old model gave 0.5357 -> $0.54: unchanged)
    """
    live, mock = LightLiveHour().breakdown_usd(), LightMockHour().breakdown_usd()
    assert live["speech_to_text"] == pytest.approx(0.924)
    assert live["question_detection"] == pytest.approx(0.00627)
    assert live["answers"] == pytest.approx(0.3138)
    assert sum(live.values()) == pytest.approx(1.24407)
    assert mock["follow_ups"] == pytest.approx(0.00934)
    assert sum(mock.values()) == pytest.approx(0.53534)
    assert (light_live_hour_usd(), light_mock_hour_usd()) == (1.25, 0.54)


def test_more_cache_writes_than_calls_is_refused():
    with pytest.raises(ValueError, match="cache writes"):
        LightLiveHour(utterances=10, detect_cache_writes=11)
    with pytest.raises(ValueError, match="cache writes"):
        LightLiveHour(questions=5, answer_cache_writes=6)
    with pytest.raises(ValueError, match="cache writes"):
        LightMockHour(turns=3, followup_cache_writes=4)


def test_mock_floor_is_the_documented_model():
    b = LightMockHour().breakdown_usd()
    assert b["speech_to_text"] == pytest.approx(60 * STT_USD_PER_MINUTE)  # one speaker
    assert b["voice_on_device"] == 0.0                                    # the voice runs on the device
    assert b["debrief"] == pytest.approx((10_000 * 4 + 1_200 * 20) / 1e6)  # one Opus debrief
    assert light_mock_hour_usd() == 0.54


def test_floors_sit_under_the_live_hour_target_and_mock_is_cheaper():
    assert 0 < light_mock_hour_usd() < light_live_hour_usd() < LIVE_HOUR_AI_COST_TARGET_USD
    assert LIVE_HOUR_AI_COST_TARGET_USD == 3.11


def test_floor_is_rounded_up_to_a_whole_cent():
    for v in (light_live_hour_usd(), light_mock_hour_usd()):
        assert round(v, 2) == v
    assert light_live_hour_usd() >= sum(LightLiveHour().breakdown_usd().values())
