"""Replay a labeled interview through the live engine and score it against the quality targets.

  python eval/run_eval.py                       # offline: heuristic detector, canned answers (pipeline check)
  python eval/run_eval.py --live --enforce      # real Haiku 5.5 + Opus 5.5, fails if a target is missed

Offline mode checks detection quality and plumbing for free; latency and tone only mean
something with --live.
"""

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from live.answerer import Answerer  # noqa: E402
from live.consent import ConsentLog  # noqa: E402
from live.detector import QuestionDetector  # noqa: E402
from live.events import INTERVIEWER, TranscriptEvent  # noqa: E402
from live.metrics import evaluate  # noqa: E402
from live.session import LiveSession, start_live_session  # noqa: E402

CANNED = ("- I built the cache layer for the orders API [Project: Cache Service]\n"
          "- We chose write-through so reads never saw stale data [Project: Cache Service]\n"
          "- It took p95 latency from 220ms to 40ms [Experience: Acme]\n")


class CannedLLM:
    def stream(self, system, content, max_tokens=500):
        yield from CANNED.splitlines(keepends=True)


class RecordingDetector:
    def __init__(self, inner):
        self.inner, self.log = inner, []

    def detect(self, text, recent=None):
        det = self.inner.detect(text, recent)
        self.log.append({"text": text, "is_question": det.is_question, "type": det.qtype})
        return det


def build(live: bool, context: str):
    if live:
        from copilot_core import config
        from copilot_core.llm import LLM
        detector = QuestionDetector(llm=LLM(model=config.MODEL_FAST))
        answerer = Answerer(LLM(model=config.MODEL_TOP), context)
    else:
        detector = QuestionDetector(llm=None)
        answerer = Answerer(CannedLLM(), context)
    return RecordingDetector(detector), answerer


def run(dataset: Path, live: bool):
    data = json.loads(dataset.read_text(encoding="utf-8"))
    context = data["profile_context"] + f"\n# Target job\n{data.get('job', '')}"
    detector, answerer = build(live, context)
    log = ConsentLog(Path(tempfile.mkdtemp()) / "consent.jsonl")
    session = LiveSession(detector=detector, answerer=answerer, consent_log=log, clock=time.monotonic)
    log.record(session.session_id, True)  # eval sessions are pre-recorded test data
    events = [TranscriptEvent(INTERVIEWER, u["text"], i * 5.0, i * 5.0 + 3.0, speech_final=True)
              for i, u in enumerate(data["utterances"])]
    start_live_session(session, events)
    report = evaluate(data["utterances"], detector.log, session.answers)
    return data, report, session


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "eval/data/sample_interview.json"))
    ap.add_argument("--live", action="store_true", help="use real Haiku 5.5 / Opus 5.5 (needs ANTHROPIC_API_KEY)")
    ap.add_argument("--enforce", action="store_true", help="exit 1 if any target is missed")
    ap.add_argument("--out", default=str(ROOT / "eval/reports"))
    args = ap.parse_args(argv)

    data, report, _session = run(Path(args.data), args.live)
    mode = "live models" if args.live else "offline (heuristic detector, canned answers)"
    md = f"# Eval: {data['name']}\nMode: {mode}\n\n{report.to_markdown()}\n"
    if not args.live:
        md += "\nLatency and tone are only meaningful with --live.\n"
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(md, encoding="utf-8")
    (out / "report.json").write_text(json.dumps({"values": report.values, "failures": report.failures}, indent=2),
                                     encoding="utf-8")
    print(md)
    return 1 if (args.enforce and not report.passed) else 0


if __name__ == "__main__":
    sys.exit(main())
