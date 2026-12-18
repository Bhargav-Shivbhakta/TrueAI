"""The account half of FakeBackendClient: checkout, refund, sign-out and account deletion, following the backend's
rules (backend/services/passes.py, refunds.py, auth.py). Demo mode and tests use it; nothing here touches a network.

Checkout in demo mode: `start_checkout` opens a payment that the fake "pays" after `checkout_polls` calls to
`current_pass()`, so the waiting screen can be shown end to end. Tests set `checkout_polls=None` and call
`complete_checkout()` themselves."""

import datetime as dt

from . import backend_client as bc  # imported as a module: backend_client imports this file

CHECKOUT_URL = "https://checkout.stripe.com/c/pay/cs_test_demo"


class FakeAccountMixin:
    # fields live on FakeBackendClient (it is a dataclass): checkout_pending, checkout_polls, polls_seen, deleted

    def start_checkout(self, terms_version: str) -> "bc.Checkout":
        self._check()
        if terms_version != self.terms().version:
            raise bc.BackendRefused(409, "terms_changed", "The pass terms have changed. Read them again before paying.")
        if self.has_pass:
            raise bc.BackendRefused(409, "already_active", "You already have an active pass.")
        if self.checkout_pending:
            raise bc.BackendRefused(409, "checkout_pending",
                                 "You already started a checkout. Finish paying in the tab you opened, or wait 35 "
                                 "minutes and start again.")
        self.checkout_pending, self.polls_seen = True, 0
        return bc.Checkout(CHECKOUT_URL, "cs_test_demo")

    def complete_checkout(self) -> None:
        """The webhook: the payment went through."""
        self.checkout_pending, self.has_pass = False, True
        self.hours_used, self.ai_cost_usd = 0.0, 0.0
        self.pass_ends = (dt.date.today() + dt.timedelta(days=21)).isoformat()

    def expire_checkout(self) -> None:
        self.checkout_pending = False

    def _tick_checkout(self) -> None:
        if self.checkout_pending and self.checkout_polls is not None:
            self.polls_seen += 1
            if self.polls_seen > self.checkout_polls:
                self.complete_checkout()

    def request_refund(self) -> "bc.RefundResult":
        self._check()
        q = self.refund_quote()
        if q is None:
            raise bc.BackendRefused(404, "no_pass", "You don't have an open pass to refund.")
        self.has_pass, self.hours_used, self.ai_cost_usd = False, 0.0, 0.0
        return bc.RefundResult(q.paid_cents, q.ai_cost_micro_usd, q.refund_cents, True)

    def sign_out(self) -> None:
        self._check()

    def delete_account(self) -> None:
        self._check()
        if self.has_pass:
            raise bc.BackendRefused(409, "pass_open",
                                 "You still have an open pass. Ask for a refund or let it end, then delete your "
                                 "account.")
        if self.ended_refund_cents > 0:    # the same rules as backend/services/passes.py
            until = dt.date.today() + dt.timedelta(days=7)
            raise bc.BackendRefused(409, "refund_available",
                                 f"You can still get a refund of ${self.ended_refund_cents / 100:,.2f} for your pass "
                                 f"until {until:%B} {until.day}, {until.year} (UTC). Ask for your refund first, then "
                                 "delete your account.",
                                 {"refund_cents": self.ended_refund_cents,
                                  "refund_open_until": f"{until.isoformat()}T00:00:00+00:00"})
        if self.checkout_pending:
            raise bc.BackendRefused(409, "payment_in_progress",
                                 "A payment for a pass is still going through. Wait until it is confirmed or has "
                                 "failed, then delete your account. Until then deleting could lose track of your "
                                 "money.")
        self.deleted = True
