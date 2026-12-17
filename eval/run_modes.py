"""Score the question detector's grounding (knowledge / hypothetical / views / experience) on every job area.

  python eval/run_modes.py                 # heuristic detector, all areas
  python eval/run_modes.py --live          # real Haiku 5.5 (needs ANTHROPIC_API_KEY)
  python eval/run_modes.py --misses        # also list every wrong label

The number that matters most is experience recall: an "I did..." question labeled anything else lets the
answer drift from the candidate's real profile. The answer writer's tense rule is the second safety net.
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from live.detector import GROUNDINGS, QuestionDetector, guess_grounding  # noqa: E402

QDIR = ROOT / "eval/data/questions"


def load(qdir: Path = QDIR) -> list[tuple[str, str, str]]:
    rows = []
    for path in sorted(qdir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for grounding, questions in data["questions"].items():
            rows += [(data["area"], grounding, q) for q in questions]
    return rows


def score(rows, predict) -> dict:
    by_label = defaultdict(lambda: [0, 0])
    by_area = defaultdict(lambda: [0, 0])
    confusion = defaultdict(int)
    misses = []
    for area, label, q in rows:
        got = predict(q)
        ok = got == label
        by_label[label][0] += ok
        by_label[label][1] += 1
        by_area[area][0] += ok
        by_area[area][1] += 1
        confusion[(label, got)] += 1
        if not ok:
            misses.append((area, label, got, q))
    total = sum(n for _, n in by_label.values())
    right = sum(k for k, _ in by_label.values())
    return {
        "total": total,
        "accuracy": right / total if total else 0.0,
        "recall": {g: (by_label[g][0] / by_label[g][1] if by_label[g][1] else None) for g in GROUNDINGS},
        "by_area": {a: k / n for a, (k, n) in by_area.items()},
        "confusion": {f"{a}->{b}": n for (a, b), n in sorted(confusion.items()) if a != b},
        "misses": misses,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--misses", action="store_true")
    args = ap.parse_args(argv)
    if args.live:
        from copilot_core import config
        from copilot_core.llm import LLM
        det = QuestionDetector(llm=LLM(model=config.MODEL_FAST))

        def predict(q):
            return det.detect(q).grounding
    else:
        predict = guess_grounding
    rows = load()
    r = score(rows, predict)
    print(f"{r['total']} questions in {len(r['by_area'])} job areas, accuracy {r['accuracy']:.1%}")
    for g in GROUNDINGS:
        rec = r["recall"][g]
        print(f"  {g:13} recall {rec:.1%}" if rec is not None else f"  {g:13} (none)")
    worst = sorted(r["by_area"].items(), key=lambda kv: kv[1])[:8]
    print("  weakest areas: " + ", ".join(f"{a} {v:.0%}" for a, v in worst))
    print("  most common mistakes: " + ", ".join(f"{k} x{n}" for k, n in
                                               sorted(r["confusion"].items(), key=lambda kv: -kv[1])[:6]))
    if args.misses:
        for area, want, got, q in r["misses"]:
            print(f"    {area:32} want {want:12} got {got:12} | {q}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
