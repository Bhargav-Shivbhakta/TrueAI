"""Provider-credential leases for one session (POST /v1/session/credentials).

Each lease is billed pass time on the server, so the session asks for a new one only when the backend says to
(`renew_after_seconds`). The keys live in memory only.
"""

import time
from collections.abc import Callable

from mock_interview.pricing import llm_cost_usd

from .backend_client import BackendClient, BackendRefused, BackendUnavailable, SessionCredentials


class Lease:
    def __init__(self, backend: BackendClient, session_id: str, kind: str, clock: Callable[[], float] = time.monotonic):
        self.backend, self.session_id, self.kind, self.clock = backend, session_id, kind, clock
        self.creds: SessionCredentials = backend.session_credentials(session_id, kind)
        self.taken_at = clock()
        self.renewals = 0

    def renew_if_due(self) -> bool:
        """Ask for the next lease once the current one is due. If the backend can't be reached or says no,
        keep the current keys."""
        if self.clock() - self.taken_at < self.creds.renew_after_seconds:
            return False
        try:
            self.creds = self.backend.session_credentials(self.session_id, self.kind)
        except (BackendUnavailable, BackendRefused):
            return False   # offline, or the session's time is up: the session's own clock ends it
        self.taken_at = self.clock()
        self.renewals += 1
        return True


def measured_cost_usd(llms, stt_seconds: float, stt_usd_per_minute: float) -> float:
    """What a session cost in AI services: the tokens each LLM reports, plus speech-to-text for the time."""
    total = stt_seconds / 60 * stt_usd_per_minute
    for llm in llms:
        usage = getattr(llm, "usage", None)
        if isinstance(usage, dict):
            total += llm_cost_usd(getattr(llm, "model", ""), usage)
    return round(total, 6)
