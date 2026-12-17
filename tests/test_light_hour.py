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
    # 120 Haiku detections: (150 x $0.10 + 10 x $0.50 + 1,500 x $0.01) per million, plus 12 cache writes of 1,500
    assert b["question_detection"] == pytest.approx(120 * 35e-6 + 12 * 1500 * 0.125 / 1e6)
    # 15 Opus answers: (800 x $4 + 250 x $20 + 6,000 x $0.20) per million, plus 6 cache writes of 6,000 at $5
    assert b["answers"] == pytest.approx(15 * (800 * 4 + 250 * 20 + 6000 * 0.2) / 1e6 + 6 * 6000 * 5 / 1e6)
    assert light_live_hour_usd() == 1.26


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
