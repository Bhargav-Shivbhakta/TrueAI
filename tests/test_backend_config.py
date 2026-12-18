import pytest

from backend.config import (
    MIN_AI_COST_PER_HOUR_MOCK_USD,
    MIN_AI_COST_PER_HOUR_USD,
    REFUND_GRACE_DAYS,
    ConfigError,
    Settings,
)
from mock_interview.light_hour import LIVE_HOUR_AI_COST_TARGET_USD, light_live_hour_usd, light_mock_hour_usd

GOOD = {"TRUEAI_SECRET_KEY": "k" * 32, "TRUEAI_ELIGIBILITY_KEY": "e" * 32,
        "TRUEAI_PUBLIC_BASE_URL": "https://api.trueai.example"}


def test_approved_defaults():
    assert REFUND_GRACE_DAYS == 7
    assert MIN_AI_COST_PER_HOUR_USD == light_live_hour_usd() == 1.25
    assert MIN_AI_COST_PER_HOUR_MOCK_USD == light_mock_hour_usd() == 0.54
    s = Settings.from_env(GOOD)
    assert (s.refund_grace_days, s.min_ai_cost_per_hour_usd, s.min_ai_cost_per_hour_mock_usd) == (7, 1.25, 0.54)


def test_settings_from_env_needs_a_secret():
    with pytest.raises(ConfigError, match="TRUEAI_SECRET_KEY"):
        Settings.from_env({})


@pytest.mark.parametrize("bad", [None, "", "short", "é" * 15])  # 15 two-byte characters are 30 bytes
def test_production_refuses_a_missing_or_short_eligibility_key(bad):
    env = {k: v for k, v in GOOD.items() if k != "TRUEAI_ELIGIBILITY_KEY"}
    if bad is not None:
        env["TRUEAI_ELIGIBILITY_KEY"] = bad
    with pytest.raises(ConfigError, match=r"TRUEAI_ELIGIBILITY_KEY.*32"):
        Settings.from_env(env)


def test_production_is_the_default_and_a_32_byte_key_passes():
    s = Settings.from_env(GOOD)
    assert s.production and s.eligibility_key_bytes == b"e" * 32
    assert Settings.from_env({**GOOD, "TRUEAI_ELIGIBILITY_KEY": "é" * 16}).eligibility_key_bytes == ("é" * 16).encode()


def test_eligibility_key_must_differ_from_the_secret_key():
    with pytest.raises(ConfigError, match="different"):
        Settings.from_env({**GOOD, "TRUEAI_ELIGIBILITY_KEY": GOOD["TRUEAI_SECRET_KEY"]})


def test_development_mode_derives_a_key_so_local_runs_need_no_extra_setup():
    env = {"TRUEAI_SECRET_KEY": "k" * 32, "TRUEAI_ENV": "development"}
    s = Settings.from_env(env)
    assert not s.production and len(s.eligibility_key_bytes) == 32
    assert s.eligibility_key_bytes != b"k" * 32
    assert s.public_base_url == "http://localhost:8000"


def test_unknown_environment_name_is_refused():
    with pytest.raises(ConfigError, match="TRUEAI_ENV"):
        Settings.from_env({**GOOD, "TRUEAI_ENV": "prod"})


def test_public_base_url_builds_the_checkout_urls():
    s = Settings.from_env({**GOOD, "TRUEAI_PUBLIC_BASE_URL": "https://api.trueai.example/"})
    assert s.checkout_success_url == "https://api.trueai.example/checkout/done"
    assert s.checkout_cancel_url == "https://api.trueai.example/checkout/cancelled"


@pytest.mark.parametrize("url", ["", "http://api.trueai.example", "https://", "ftp://x", "https://a.example/x?y=1"])
def test_production_needs_a_plain_https_public_base_url(url):
    with pytest.raises(ConfigError, match="TRUEAI_PUBLIC_BASE_URL"):
        Settings.from_env({**GOOD, "TRUEAI_PUBLIC_BASE_URL": url})


def test_policy_values_can_be_overridden_and_are_checked():
    s = Settings.from_env({**GOOD, "TRUEAI_REFUND_GRACE_DAYS": "14", "TRUEAI_MIN_AI_COST_PER_HOUR_USD": "2.00",
                           "TRUEAI_MIN_AI_COST_PER_HOUR_MOCK_USD": "0.80"})
    assert (s.refund_grace_days, s.min_ai_cost_per_hour_usd, s.min_ai_cost_per_hour_mock_usd) == (14, 2.0, 0.8)
    for var, val in (("TRUEAI_REFUND_GRACE_DAYS", "-1"), ("TRUEAI_REFUND_GRACE_DAYS", "x"),
                     ("TRUEAI_MIN_AI_COST_PER_HOUR_USD", "-0.5"), ("TRUEAI_MIN_AI_COST_PER_HOUR_USD", "nan"),
                     ("TRUEAI_MIN_AI_COST_PER_HOUR_MOCK_USD", "abc")):
        with pytest.raises(ConfigError, match=var):
            Settings.from_env({**GOOD, var: val})


def test_a_live_floor_over_the_cost_target_is_refused():
    assert LIVE_HOUR_AI_COST_TARGET_USD == 3.11
    with pytest.raises(ConfigError, match=r"3\.11"):
        Settings.from_env({**GOOD, "TRUEAI_MIN_AI_COST_PER_HOUR_USD": "3.12"})
    with pytest.raises(ConfigError, match=r"3\.11"):
        Settings.from_env({**GOOD, "TRUEAI_MIN_AI_COST_PER_HOUR_MOCK_USD": "3.12"})
