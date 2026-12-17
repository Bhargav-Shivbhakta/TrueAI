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
