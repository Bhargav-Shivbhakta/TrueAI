"""Quality metrics from the architecture doc, computed from a replayed session.

Targets (release gates for the live engine):
  detection p50 <= 0.4 s, p95 <= 0.7 s | first words p50 <= 1.2 s, p95 <= 2.0 s | full p95 <= 4 s
  recall >= 0.97 | precision >= 0.95 | type accuracy >= 0.90 | tone pass rate >= 0.95, zero cliches
"""

from dataclasses import dataclass, field

from .tone import check_tone

TARGETS = {
    "detect_p50": ("<=", 0.4), "detect_p95": ("<=", 0.7),
    "first_token_p50": ("<=", 1.2), "first_token_p95": ("<=", 2.0), "total_p95": ("<=", 4.0),
    "recall": (">=", 0.97), "precision": (">=", 0.95), "type_accuracy": (">=", 0.90),
    "tone_pass_rate": (">=", 0.95), "cliches": ("<=", 0),
}


def percentile(values: list[float], p: float) -> float | None:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    k = (len(vals) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


@dataclass
class Report:
    values: dict = field(default_factory=dict)
    failures: list = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.failures

    def to_markdown(self) -> str:
        lines = ["| Metric | Value | Target | Result |", "| --- | --- | --- | --- |"]
        for name, (op, target) in TARGETS.items():
            v = self.values.get(name)
            ok = "n/a" if v is None else ("PASS" if name not in self.failures else "FAIL")
            shown = "n/a" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
            lines.append(f"| {name} | {shown} | {op} {target} | {ok} |")
        return "\n".join(lines)


def evaluate(labels: list[dict], detections: list[dict], answers: list) -> Report:
    """labels: [{'text', 'is_question', 'type'}]; detections: [{'text', 'is_question', 'type'}] same order;
    answers: AnswerRecord list."""
    tp = sum(1 for lab, det in zip(labels, detections, strict=True) if lab["is_question"] and det["is_question"])
    fp = sum(1 for lab, det in zip(labels, detections, strict=True)
             if not lab["is_question"] and det["is_question"])
    fn = sum(1 for lab, det in zip(labels, detections, strict=True)
             if lab["is_question"] and not det["is_question"])
    typed = [(lab, det) for lab, det in zip(labels, detections, strict=True)
             if lab["is_question"] and det["is_question"]]
    tones = [check_tone(a.text) for a in answers]
    r = Report()
    r.values = {
        "recall": tp / (tp + fn) if tp + fn else None,
        "precision": tp / (tp + fp) if tp + fp else None,
        "type_accuracy": (sum(1 for lab, det in typed if lab["type"] == det["type"]) / len(typed)) if typed else None,
        "detect_p50": percentile([a.detect_latency for a in answers], 50),
        "detect_p95": percentile([a.detect_latency for a in answers], 95),
        "first_token_p50": percentile([a.first_token_latency for a in answers], 50),
        "first_token_p95": percentile([a.first_token_latency for a in answers], 95),
        "total_p95": percentile([a.total_latency for a in answers], 95),
        "tone_pass_rate": (sum(t["passes"] for t in tones) / len(tones)) if tones else None,
        "cliches": sum(len(t["cliches"]) for t in tones),
    }
    for name, (op, target) in TARGETS.items():
        v = r.values.get(name)
        if v is None:
            continue
        if (op == "<=" and v > target) or (op == ">=" and v < target):
            r.failures.append(name)
    return r
