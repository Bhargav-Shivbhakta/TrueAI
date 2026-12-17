from backend.services.privacy import PRIVACY_VERSION, privacy_text

SENTENCE = ("After you delete your account we keep a one-way code made from your email address, "
            "which cannot be turned back into it, only to stop a second free mock interview.")


def test_privacy_text_has_the_approved_sentence_exactly():
    assert SENTENCE in privacy_text()


def test_privacy_endpoint_needs_no_sign_in(env):
    r = env.client.get("/v1/privacy")
    assert r.status_code == 200 and r.json() == {"version": PRIVACY_VERSION, "text": privacy_text()}


def test_privacy_text_says_what_stays_on_the_device_and_what_payments_keep():
    t = privacy_text()
    assert "audio, transcripts, resumes" in t and "payment records" in t


def test_privacy_text_says_exactly_what_the_eligibility_row_holds():
    """The row holds the code, the day, whether it is in use and how often it was given back: say all of it."""
    from backend import models as m
    assert [c.name for c in m.FreeMockEligibility.__table__.columns] == [
        "email_key", "created_at", "in_use", "give_backs"]
    t = privacy_text()
    assert ("The code is made when you start your free mock interview. Next to it we keep only the day it was "
            "made and whether your free mock was given back.") in t
    assert "a secret key that is not stored with it" in t
