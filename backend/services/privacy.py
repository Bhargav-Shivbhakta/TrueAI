"""The privacy text the app shows, in plain words. Every claim here must stay true of the code and the schema."""

PRIVACY_VERSION = "2026-12-17"


def privacy_text() -> str:
    return (
        "What we keep: your email address, your sign-in sessions, your pass and payment records, and how many "
        "hours you used. That is all.\n\n"
        "What we never keep: audio, transcripts, resumes, project cards, prompts, answers and screenshots stay "
        "on your device. Our servers never store them.\n\n"
        "When you delete your account we delete your email address, sessions, passes and hours. We keep payment "
        "records, without any link to you, because tax law requires it. After you delete your account we keep a "
        "one-way code made from your email address, which cannot be turned back into it, only to stop a second "
        "free mock interview."
    )


def privacy_payload() -> dict:
    return {"version": PRIVACY_VERSION, "text": privacy_text()}
