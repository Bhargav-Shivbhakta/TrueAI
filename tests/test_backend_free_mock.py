import threading

from fastapi.testclient import TestClient

from backend.services.free_mock import DbQuotaStore


def test_one_free_mock_per_account(env):
    h, _ = env.sign_in()
    assert env.client.get("/v1/free-mock", headers=h).json()["available"] is True
    assert env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m1"}).status_code == 200
    r = env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m2"})
    assert r.status_code == 409 and "already used" in r.json()["error"]["message"]
    assert env.client.get("/v1/free-mock", headers=h).json()["used"] is True


def test_free_mock_longer_than_15_minutes_refused(env):
    h, _ = env.sign_in()
    r = env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m1", "minutes": 20})
    assert r.status_code == 409 and "15" in r.json()["error"]["message"]


def test_given_back_only_under_two_minutes(env):
    h, _ = env.sign_in()
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m1"})
    r = env.client.post("/v1/free-mock/finish", headers=h, json={"session_id": "m1", "seconds_used": 119}).json()
    assert r["given_back"] is True
    assert env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m2"}).status_code == 200
    r = env.client.post("/v1/free-mock/finish", headers=h, json={"session_id": "m2", "seconds_used": 120}).json()
    assert r["given_back"] is False
    assert env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m3"}).status_code == 409


def test_finish_with_wrong_session_id(env):
    h, _ = env.sign_in()
    r = env.client.post("/v1/free-mock/finish", headers=h, json={"session_id": "nope", "seconds_used": 5})
    assert r.status_code == 404


def test_free_mock_race_only_one_wins(env):
    _, account_id = env.sign_in()
    store = DbQuotaStore(env.app.state.session_factory, env.clock, env.settings.eligibility_key_bytes)
    results, barrier = [], threading.Barrier(12)

    def go(i):
        barrier.wait()
        results.append(store.try_claim_free_session(account_id, f"s{i}", 15))

    threads = [threading.Thread(target=go, args=(i,)) for i in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count(True) == 1 and results.count(False) == 11


def test_free_mock_race_through_http(env):
    h, _ = env.sign_in()
    codes, barrier = [], threading.Barrier(6)

    def go(i):
        c = TestClient(env.app)
        barrier.wait()
        codes.append(c.post("/v1/free-mock/claim", headers=h, json={"session_id": f"s{i}"}).status_code)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes) == [200] + [409] * 5


def test_unverified_account_cannot_claim(env):
    from backend import models as m
    from backend.db import utcnow
    store = DbQuotaStore(env.app.state.session_factory, env.clock, env.settings.eligibility_key_bytes)
    with env.app.state.session_factory() as db:
        db.add(m.Account(id="u1", email="u@example.com", created_at=utcnow()))
        db.commit()
    assert store.is_verified("u1") is False and store.is_verified("ghost") is False
