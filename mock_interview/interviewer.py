"""The interviewer: a turn-loop state machine with a hard time budget.

intro -> ask -> listen -> decide follow-up -> (ask follow-up | next question) -> wrap-up -> done

The interviewer says it is an AI in its first sentence, probes only what the candidate actually said
(at most `max_followups` per main question) and always stops cleanly: the closing line is reserved
inside the time budget, so a session never runs past its limit.
"""

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from . import events as ev
from .listener import Listener
from .models import COMPLETED, COST_CAP, STOPPED, TIME_LIMIT, Answer, Turn
from .plan import InterviewPlan
from .pricing import worst_case_llm_usd
from .quota import CostMeter
from .voice import Persona, Voice

INTRO, ASK, LISTEN, DECIDE, NEXT, WRAPUP, DONE = "intro", "ask", "listen", "decide", "next", "wrapup", "done"

FOLLOWUP_SYSTEM = (
    "You are an AI interviewer running a practice job interview. Decide whether to ask ONE short follow-up "
    "question about what the candidate just said.\n"
    "Rules:\n"
    "1. Probe only what they actually said. A vague answer: ask for the specific result, number or what they "
    "personally did. A skipped step: ask about it.\n"
    "2. If the answer is already specific and complete, off-topic, or empty, do not follow up.\n"
    "3. Never praise, criticise, hint at the answer or assume facts they did not state.\n"
    "4. Plain spoken English, one question, under 25 words, no preamble.\n"
    'Reply as JSON: {"followup": "the question" or null}'
)
_HAS_NUMBER = re.compile(r"\d|\b(one|two|three|four|five|ten|twenty|hundred|percent|half|double|triple)\b",
                         re.IGNORECASE)


@dataclass
class InterviewConfig:
    max_followups: int = 2          # per main question
    max_answer_s: float = 120.0
    wrapup_reserve_s: float = 20.0  # kept free so the closing line always fits
    min_question_s: float = 60.0    # do not start a new main question with less than this left (after the reserve)
    min_followup_s: float = 45.0
    min_answer_s: float = 15.0      # never ask anything that leaves less than this to answer it
    followup_timeout_s: float = 4.0  # a slower follow-up decision falls back to the rules
    followup_max_tokens: int = 120


@dataclass
class SessionResult:
    plan: InterviewPlan
    persona: Persona
    turns: list[Turn] = field(default_factory=list)
    answers: list[Answer] = field(default_factory=list)
    ended_reason: str = COMPLETED
    elapsed_s: float = 0.0
    questions_asked: int = 0
    cost: dict = field(default_factory=dict)


def intro_text(plan: InterviewPlan, persona: Persona) -> str:
    rnd = plan.round_type.replace("_", " ")
    return (f"Hi, I'm {persona.name}, an AI interviewer. For the next {plan.minutes} minutes I'll play the "
            f"{persona.role} in a practice {rnd} interview for {plan.area_title}, at the {plan.level} level. "
            "Answer the way you would in a real interview. Let's begin.")


def wrapup_text(reason: str) -> str:
    lead = {COMPLETED: "That's all my questions.", TIME_LIMIT: "We're out of time, so I'll stop here."}.get(
        reason, "I need to wrap up here.")
    return f"{lead} Thanks for your time today. I'll put your debrief together now."


def rule_followup(question_grounding: str, answers_text: str, asked: list[str]) -> str | None:
    """Fallback when the model is unavailable: two simple probes for the two most common weak answers."""
    probes = []
    if question_grounding == "experience" and not _HAS_NUMBER.search(answers_text):
        probes.append("What was the result, and how did you measure it?")
    if len(answers_text.split()) < 30:
        probes.append("Can you walk me through one specific example?" if question_grounding == "experience"
                      else "Can you say more about how you would approach that?")
    return next((p for p in probes if p not in asked), None)


class Interviewer:
    def __init__(self, plan: InterviewPlan, persona: Persona, voice: Voice, listener: Listener, fast_llm,
                 meter: CostMeter, clock: Callable[[], float] = time.monotonic,
                 on_event: Callable[[ev.Event], None] | None = None,
                 sink: Callable | None = None, config: InterviewConfig | None = None):
        self.plan, self.persona, self.voice, self.listener = plan, persona, voice, listener
        self.fast_llm, self.meter, self.clock = fast_llm, meter, clock
        self.on_event, self.sink = on_event, sink   # sink plays each SpeechChunk (None: captions only)
        self.cfg = config or InterviewConfig()
        self.total_s = plan.minutes * 60.0
        self.state = INTRO
        self.events: list[ev.Event] = []
        self.result = SessionResult(plan, persona)
        self._t0 = 0.0
        self._qi = -1
        self._followups = 0
        self._asked: list[str] = []      # follow-ups asked for the current main question
        self._stop = False
        self._pending_followup: str | None = None
        self._current_prompt = ""
        self._current_is_followup = False
        self._end_reason: str | None = None

    # ---- clock and events -------------------------------------------------
    def elapsed(self) -> float:
        return self.clock() - self._t0

    def remaining(self) -> float:
        return self.total_s - self.elapsed()

    def _emit(self, event: str, text: str = "", words=(), **data) -> None:
        e = ev.Event(event, round(self.elapsed(), 3), text, tuple(words), data)
        self.events.append(e)
        if self.on_event:
            self.on_event(e)

    def _tick(self) -> None:
        self._emit(ev.TIMER, elapsed_s=round(self.elapsed(), 1), remaining_s=round(max(0.0, self.remaining()), 1))

    def _speech_s(self, text: str) -> float:
        return len(text.split()) * 60.0 / max(self.persona.pace_wpm, 1)

    def stop(self) -> None:
        """The user pressed stop. Takes effect at the next turn boundary."""
        self._stop = True

    def _end(self, reason: str) -> None:
        self._end_reason = self._end_reason or reason

    # ---- main loop --------------------------------------------------------
    def run(self) -> SessionResult:
        self._t0 = self.clock()
        handlers = {INTRO: self._intro, ASK: self._ask, LISTEN: self._listen, DECIDE: self._decide,
                    NEXT: self._next, WRAPUP: self._wrapup}
        while self.state != DONE:
            self._emit(ev.STATE, self.state)
            self._tick()
            self.state = handlers[self.state]()
        r = self.result
        r.ended_reason, r.elapsed_s = self._end_reason or COMPLETED, round(self.elapsed(), 1)
        if self.fast_llm is not None:
            self.meter.sync_llm(self.fast_llm)  # a follow-up call that timed out may have finished since
        r.cost = self.meter.to_dict()
        self._emit(ev.ENDED, r.ended_reason)
        return r

    def _guard(self) -> str | None:
        """Why the session must wrap up now, if it must."""
        if self._stop:
            return STOPPED
        if self.meter.would_exceed():
            return COST_CAP
        if self.remaining() <= self.cfg.wrapup_reserve_s:
            return TIME_LIMIT
        return None

    def _speak(self, kind: str, text: str) -> bool:
        """Say one line. False if the time or cost budget blocks it.

        The closing line is exempt from both: the time reserve and the cost reserve exist for it. Any other
        line must leave room, after it is spoken, for an answer (STT for the longest listen) and the closing.
        """
        if kind != "wrapup":
            if kind != "intro" and self.remaining() - self._speech_s(text) < (self.cfg.wrapup_reserve_s
                                                                              + self.cfg.min_answer_s):
                self._end(TIME_LIMIT)  # e.g. a slow follow-up decision used up the time
                return False
            listen_s = min(self.cfg.max_answer_s, max(0.0, self.remaining() - self.cfg.wrapup_reserve_s))
            if self.meter.would_exceed(self.meter.tts_cost(text) + self.meter.stt_cost(listen_s)):
                self._end(COST_CAP)
                return False
        self._emit(ev.CAPTION, text, turn_kind=kind, question_index=self._qi, total_questions=len(self.plan.questions))
        start = self.elapsed()
        started = False
        try:
            for chunk in self.voice.synthesize_stream(text, self.persona):
                if not started:
                    self._emit(ev.SPEAKING_START, text, chunk.words)
                    started = True
                if self.sink and chunk.audio:
                    self.sink(chunk)
        except Exception:  # no voice: the caption is already on screen, so the interview goes on in text
            self._emit(ev.STATE, "voice_unavailable", message="The interviewer's voice isn't working, so "
                       "questions are shown as text. Check your connection; the interview continues.")
        if not started:
            self._emit(ev.SPEAKING_START, text)
        self._emit(ev.SPEAKING_STOP)
        self.meter.add_tts(text)
        self.result.turns.append(Turn("interviewer", kind, text, start, self.elapsed(),
                                      None if kind == "intro" else self._qi))
        return True

    # ---- states -----------------------------------------------------------
    def _intro(self) -> str:
        # No intro, no session: every line the user hears must come after the AI disclosure.
        return ASK if self._speak("intro", intro_text(self.plan, self.persona)) else DONE

    def _ask(self) -> str:
        if self._qi < 0:
            self._qi, self._followups, self._asked = 0, 0, []
        q = self.plan.questions[self._qi]
        kind, text = ("followup", self._pending_followup) if self._pending_followup else ("main", q.text)
        self._pending_followup = None
        if not self._speak(kind, text):
            return WRAPUP
        self._current_prompt, self._current_is_followup = text, kind == "followup"
        if kind == "main":
            self.result.questions_asked += 1
        return LISTEN

    def _listen(self) -> str:
        budget = min(self.cfg.max_answer_s, self.remaining() - self.cfg.wrapup_reserve_s)
        self._emit(ev.LISTENING, max_s=round(budget, 1))
        start = self.elapsed()
        res = self.listener.listen(max(budget, 0.0), start_s=start)
        self.meter.add_stt(res.listened_s)
        self.result.turns.append(Turn("candidate", "answer", res.text, start, self.elapsed(), self._qi))
        self.result.answers.append(Answer(self._qi, self._current_prompt, self._current_is_followup,
                                          res.text, res.spoken_s))
        if res.cut_off and budget < self.cfg.max_answer_s:
            self._end(TIME_LIMIT)  # ran into the end of the session, not just the per-answer limit
        return DECIDE

    def _answers_for_current(self) -> list[Answer]:
        return [a for a in self.result.answers if a.question_index == self._qi]

    def _decide(self) -> str:
        if (reason := self._guard()):
            self._end(reason)
            return WRAPUP
        current = self._answers_for_current()
        if (self._followups >= self.cfg.max_followups or not current[-1].text.strip()
                or self.remaining() < self.cfg.wrapup_reserve_s + self.cfg.min_followup_s):
            return NEXT
        text = self._followup_text(current)
        if not text:
            return NEXT
        self._followups += 1
        self._asked.append(text)
        self._pending_followup = text
        return ASK

    def _followup_text(self, current: list[Answer]) -> str | None:
        q = self.plan.questions[self._qi]
        if self.fast_llm is not None:
            transcript = "\n".join(f"Interviewer: {a.prompt}\nCandidate: {a.text}" for a in current)
            content = [{"type": "text", "text": f"Level: {self.plan.level}. Question type: {q.grounding}.\n"
                                                f"Follow-ups already asked: {len(self._asked)}\n\n{transcript}\n\n"
                                                "Your follow-up (or null):"}]
            worst = worst_case_llm_usd(getattr(self.fast_llm, "model", ""),
                                       len(FOLLOWUP_SYSTEM) + len(content[0]["text"]), self.cfg.followup_max_tokens)
            if not self.meter.would_exceed(worst):
                ok, out = self._call_with_timeout(content)
                self.meter.sync_llm(self.fast_llm)
                if ok:
                    text = out.get("followup") if isinstance(out, dict) else None
                    text = " ".join(text.split()) if isinstance(text, str) else None
                    return text if text and len(text.split()) <= 40 and text not in self._asked else None
                # model error, bad reply or too slow: the rules decide, the interview never stalls
        return rule_followup(q.grounding, " ".join(a.text for a in current), self._asked)

    def _call_with_timeout(self, content: list) -> tuple[bool, object]:
        """(True, reply) if the follow-up model answered in time with a JSON object, else (False, None)."""
        box: dict = {}

        def call():
            try:
                box["out"] = self.fast_llm.complete_json(FOLLOWUP_SYSTEM, content,
                                                         max_tokens=self.cfg.followup_max_tokens, retries=0)
            except Exception as e:  # reported as a fallback, never raised into the turn loop
                box["error"] = e

        worker = threading.Thread(target=call, daemon=True, name="mock-followup")
        worker.start()
        worker.join(self.cfg.followup_timeout_s)
        if worker.is_alive() or "error" in box or not isinstance(box.get("out"), dict):
            return False, None
        return True, box["out"]

    def _next(self) -> str:
        if (reason := self._guard()):
            self._end(reason)
            return WRAPUP
        if self._qi + 1 >= len(self.plan.questions):
            return WRAPUP
        if self.remaining() < self.cfg.wrapup_reserve_s + self.cfg.min_question_s:
            self._end(TIME_LIMIT)
            return WRAPUP
        self._qi += 1
        self._followups, self._asked = 0, []
        return ASK

    def _wrapup(self) -> str:
        reason = self._end_reason or COMPLETED
        if reason != STOPPED:
            self._speak("wrapup", wrapup_text(reason))
        return DONE
