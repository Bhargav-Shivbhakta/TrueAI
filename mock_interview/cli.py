"""Command line: `python -m mock_interview run --area software --minutes 15 --fake`."""

import argparse
import sys

from .debrief import build_debrief, format_debrief
from .fakes import SAMPLE_PROFILE, FakeClock, FakeFastLLM, FakeTopLLM, ScriptedListener
from .interviewer import Interviewer
from .models import LEVELS, ROUNDS
from .plan import PlanError, build_plan
from .quota import DEFAULT_COST_CAP_USD, CostMeter, InMemoryQuotaStore, QuotaError, claim_free_session, new_session_id
from .voice import PERSONAS, FakeVoice, get_persona


def run_fake(args) -> int:
    clock = FakeClock()
    fast, top = FakeFastLLM(), FakeTopLLM()
    store = InMemoryQuotaStore(verified={"demo-account"})
    sid = new_session_id()
    try:
        plan = build_plan(args.area, args.level, args.round, args.minutes, args.job_description,
                          SAMPLE_PROFILE, args.seed, fast)
        claim_free_session(store, "demo-account", sid, plan.minutes)
    except (PlanError, QuotaError) as e:
        print(e, file=sys.stderr)
        return 2
    meter = CostMeter(cap_usd=args.cap)
    meter.sync_llm(fast)
    voice = FakeVoice(on_speak=lambda _t, secs: clock.advance(secs))
    persona = get_persona(args.persona)
    def show(e):
        if args.verbose and e.text and e.kind != "state":
            print(f"[{e.t:7.1f}s] {e.kind}: {e.text}")

    session = Interviewer(plan, persona, voice, ScriptedListener(clock), fast, meter, clock=clock, on_event=show)
    try:
        result = session.run()
    except Exception:
        # The session broke before it could finish: give the free session back so the user can try again.
        store.release_free_session("demo-account", sid)
        print("The mock interview stopped because of an error. Your free session was not used; try again.",
              file=sys.stderr)
        return 1
    debrief = build_debrief(result, SAMPLE_PROFILE, top, meter)
    print(debrief.to_json() if args.json else format_debrief(debrief))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m mock_interview", description="TrueAI mock interviews")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run one mock interview")
    r.add_argument("--area", required=True, help="job area slug from eval/data/job_areas.json")
    r.add_argument("--minutes", type=int, default=15)
    r.add_argument("--level", choices=LEVELS, default="mid")
    r.add_argument("--round", choices=ROUNDS, default="behavioral")
    r.add_argument("--persona", choices=list(PERSONAS), default="maya")
    r.add_argument("--job-description", default="", help="pasted job description text")
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--cap", type=float, default=DEFAULT_COST_CAP_USD, help="AI cost cap in USD")
    r.add_argument("--fake", action="store_true", help="scripted session with fakes: no network, no audio")
    r.add_argument("--json", action="store_true", help="print the full debrief as JSON")
    r.add_argument("--verbose", action="store_true", help="print captions as they happen")
    args = ap.parse_args(argv)
    if not args.fake:
        print("Live mock interviews need the desktop app's microphone and speaker loop (Phase 4). "
              "Run with --fake to try a scripted session.", file=sys.stderr)
        return 2
    return run_fake(args)
