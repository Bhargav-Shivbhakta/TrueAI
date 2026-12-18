"""What a wrong code and a rate limit tell the app: tries left, expired, and when to try again. Nothing that
tells an unknown address from a known one, and nothing that loosens the five-tries limit."""

from backend.services.auth import MAX_WRONG_TRIES


def _ask(env, email):
    return env.client.post("/v1/auth/request-code", json={"email": email})


def _try(env, email, code):
    return env.client.post("/v1/auth/verify-code", json={"email": email, "code": code})


def _wrong(env, email):
    right = env.email.last_code(email)
    return "000000" if right != "000000" else "111111"


def test_a_wrong_code_says_how_many_tries_are_left(env):
    _ask(env, "a@example.com")
    bad = _wrong(env, "a@example.com")
    for left in range(MAX_WRONG_TRIES - 1, -1, -1):
        r = _try(env, "a@example.com", bad)
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "bad_code"
        assert r.json()["error"]["tries_left"] == left and r.json()["error"]["expired"] is False
    r = _try(env, "a@example.com", env.email.last_code("a@example.com"))      # the limit still holds
    assert r.status_code == 429 and r.json()["error"]["tries_left"] == 0


def test_an_unknown_address_and_a_known_one_without_a_live_code_answer_the_same(env):
    env.sign_in("known@example.com")                       # an account exists; its code is used up
    _ask(env, "old@example.com")
    env.clock.advance(minutes=11)                          # this one's code expired
    replies = [_try(env, e, "123456") for e in ("nobody@example.com", "known@example.com", "old@example.com")]
    assert {r.status_code for r in replies} == {401}
    assert len({r.content for r in replies}) == 1
    assert replies[0].json()["error"] == {"code": "bad_code", "expired": True, "tries_left": 0,
                                          "message": replies[0].json()["error"]["message"]}
    assert "new code" in replies[0].json()["error"]["message"]


def test_the_error_body_holds_only_numbers_and_booleans_besides_code_and_message(env):
    _ask(env, "a@example.com")
    err = _try(env, "a@example.com", _wrong(env, "a@example.com")).json()["error"]
    assert set(err) == {"code", "message", "tries_left", "expired"}
    assert isinstance(err["tries_left"], int) and isinstance(err["expired"], bool)


def test_too_many_codes_for_an_address_says_when_to_try_again(env):
    assert _ask(env, "a@example.com").status_code == 202
    env.clock.advance(seconds=10)
    r = _ask(env, "a@example.com")                         # 30 s between codes: 20 s to go
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_codes"
    assert r.json()["error"]["retry_after_seconds"] == 20 and r.headers["Retry-After"] == "20"
    env.clock.advance(seconds=20)
    assert _ask(env, "a@example.com").status_code == 202


def test_the_hourly_code_limit_says_when_the_oldest_code_drops_out(env):
    for _ in range(5):
        assert _ask(env, "a@example.com").status_code == 202
        env.clock.advance(minutes=1)
    r = _ask(env, "a@example.com")
    assert r.status_code == 429
    assert r.json()["error"]["retry_after_seconds"] == 55 * 60 and r.headers["Retry-After"] == str(55 * 60)


def test_too_many_codes_from_one_address_says_when_to_try_again(env):
    limiter = env.app.state.ip_limiter
    for _ in range(20):
        assert limiter.allow("testclient", 20, 3600)
    r = _ask(env, "z@example.com")
    assert r.status_code == 429 and 3500 <= r.json()["error"]["retry_after_seconds"] <= 3600
    assert r.headers["Retry-After"] == str(r.json()["error"]["retry_after_seconds"])
