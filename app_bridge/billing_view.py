"""What the screens show about hours and refunds, built from the backend's numbers (seconds, cents)."""

from .backend_client import Hours, RefundQuote, refund_formula


def usage_view(h: Hours) -> dict:
    return {"has_pass": h.has_pass, "hours_total": h.hours_total, "hours_used": h.hours_used,
            "hours_left": h.hours_left, "pass_ends": (h.expires_at or "")[:10] or None}


def refund_view(q: RefundQuote | None) -> dict | None:
    if q is None:
        return None
    paid = q.paid_cents / 100
    rows = [{"kind": b.kind, "hours": round(b.seconds / 3600, 2), "reported_usd": round(b.reported_micro_usd / 1e6, 2),
             "counted_usd": round(b.counted_micro_usd / 1e6, 2), "floor_usd_per_hour": b.floor_usd_per_hour,
             "floor_applied": b.counted_micro_usd > b.reported_micro_usd} for b in q.breakdown if b.seconds > 0]
    floors = {b.kind: b.floor_usd_per_hour for b in q.breakdown}
    return {"paid_usd": paid, "ai_cost_usd": round(q.ai_cost_micro_usd / 1_000_000, 2),
            "refund_usd": q.refund_cents / 100, "formula": refund_formula(paid, floors if len(floors) == 2 else None),
            "breakdown": rows, "pass_open": q.pass_open, "open_until": (q.refund_open_until or "")[:10] or None,
            "final": q.final}


def billing(backend) -> dict:
    """{"usage", "refund"} for the hours dialog. Raises BackendUnavailable when offline."""
    return {"usage": usage_view(backend.hours()), "refund": refund_view(backend.refund_quote())}
