"""A live session: utterances in, detected questions and streamed answers out, with timings.

Every answer records the four timestamps the quality metrics need:
question end -> detected -> first token on screen -> answer done.
"""

import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from . import problem_input
from .answerer import Answerer, unsourced_claims
from .capture import Capturer
from .coding_help import (
    CodingHelp,
    CodingHelper,
    CodingHelpError,
    found_sections,
    prose_unsourced,
    resolve_language,
)
from .consent import ConsentLog, require_consent
from .detector import QuestionDetector
from .events import (
    CANDIDATE,
    CAPTURE_REQUEST,
    INTERVIEWER,
    PASTE_IMAGE_REQUEST,
    PASTE_TEXT_REQUEST,
    UPLOAD_REQUEST,
    CodingRequest,
    TranscriptEvent,
    Utterance,
)
from .segmenter import UtteranceSegmenter


@dataclass
class AnswerRecord:
    question: str
    qtype: str
    text: str
    t_question_end: float
    t_detected: float
    t_first_token: float | None
    t_done: float
    grounding: str = "experience"
    unsourced: list[str] = field(default_factory=list)  # "I did..." lines with no profile source: shown as warnings

    @property
    def detect_latency(self) -> float:
        return self.t_detected - self.t_question_end

    @property
    def first_token_latency(self) -> float | None:
        return None if self.t_first_token is None else self.t_first_token - self.t_question_end

    @property
    def total_latency(self) -> float:
        return self.t_done - self.t_question_end


@dataclass
class LiveSession:
    detector: QuestionDetector
    answerer: Answerer
    consent_log: ConsentLog
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    on_token: Callable[[str], None] | None = None
    on_answer: Callable[[AnswerRecord], None] | None = None
    clock: Callable[[], float] = time.monotonic
    transcript: list[Utterance] = field(default_factory=list)
    answers: list[AnswerRecord] = field(default_factory=list)
    started_at: float | None = None
    ended_at: float | None = None
    stt_errors: list[str] = field(default_factory=list)  # shown to the user, never swallowed
    # live coding help (all optional: a session without them simply has no coding help)
    capturer: Capturer | None = None
    coding_helper: CodingHelper | None = None
    clipboard: problem_input.ClipboardReader | None = None
    on_coding_token: Callable[[str], None] | None = None
    coding_help: list[CodingHelp] = field(default_factory=list)

    def recent_lines(self, n: int = 12) -> list[str]:
        return [f"{'Interviewer' if u.speaker == INTERVIEWER else 'Me'}: {u.text}" for u in self.transcript[-n:]]

    def handle_utterance(self, utt: Utterance, t_question_end: float | None = None) -> AnswerRecord | None:
        """Process one finished utterance. Returns an AnswerRecord if it was a question."""
        t_end = self.clock() if t_question_end is None else t_question_end
        self.transcript.append(utt)
        if utt.speaker != INTERVIEWER:
            return None
        recent = [u.text for u in self.transcript[:-1] if u.speaker == INTERVIEWER]
        det = self.detector.detect(utt.text, recent)
        t_detected = self.clock()
        if not det.is_question:
            return None
        parts, t_first = [], None
        grounding = getattr(det, "grounding", "experience")
        for token in self.answerer.stream(det.question, det.qtype, self.recent_lines(), grounding=grounding):
            if t_first is None:
                t_first = self.clock()
            parts.append(token)
            if self.on_token:
                self.on_token(token)
        text = "".join(parts).strip()
        rec = AnswerRecord(det.question, det.qtype, text, t_end, t_detected, t_first, self.clock(),
                           grounding=grounding, unsourced=unsourced_claims(text))
        self.answers.append(rec)
        if self.on_answer:
            self.on_answer(rec)
        return rec

    def handle_coding_request(self, req: CodingRequest) -> CodingHelp:
        """Get a problem in (capture, upload, clipboard image or text) and stream the coding help.

        Locked until consent is recorded for this session; nothing is captured or read before that.
        """
        require_consent(self.session_id, self.consent_log)
        if self.coding_helper is None:
            raise RuntimeError("Coding help is not set up for this session.")
        language = resolve_language(req.language)  # fail on a bad language before touching the screen
        if req.kind == CAPTURE_REQUEST:
            if self.capturer is None:
                raise RuntimeError("Capture is not set up for this session.")
            if self.capturer.session_id != self.session_id or self.capturer.consent_log is not self.consent_log:
                raise RuntimeError("Capture is set up for a different session. Restart live mode and try again.")
            problem = problem_input.from_capture(self.capturer.trigger(), req.text)
        elif req.kind == UPLOAD_REQUEST:
            problem = problem_input.from_file(req.path or "", req.text)
        elif req.kind == PASTE_IMAGE_REQUEST:
            if self.clipboard is None:
                raise RuntimeError("Clipboard is not set up for this session.")
            problem = problem_input.from_clipboard(self.clipboard, req.text)
        elif req.kind == PASTE_TEXT_REQUEST:
            problem = problem_input.from_text(req.text)
        else:
            raise ValueError(f"Unknown coding request: {req.kind}")
        parts = []
        try:
            for token in self.coding_helper.stream(problem, language):
                parts.append(token)
                if self.on_coding_token:
                    self.on_coding_token(token)
        except Exception as e:  # network drop, rate limit, API outage: say so, never fail silently
            raise CodingHelpError(f"Coding help stopped part way ({type(e).__name__}). Check your connection "
                                  "and press capture (or send) again.") from e
        text = "".join(parts).strip()
        help_ = CodingHelp(text, language, problem.source, unsourced=prose_unsourced(text),
                           sections=found_sections(text))
        self.coding_help.append(help_)
        return help_

    def hours_used(self) -> float:
        if self.started_at is None:
            return 0.0
        end = self.ended_at if self.ended_at is not None else self.clock()
        return max(0.0, end - self.started_at) / 3600


def start_live_session(session: LiveSession, events: Iterable[TranscriptEvent],
                       segmenter: UtteranceSegmenter | None = None) -> LiveSession:
    """Run a session over a stream of transcript events. Locked until consent is recorded."""
    require_consent(session.session_id, session.consent_log)
    seg = segmenter or UtteranceSegmenter()
    session.started_at = session.clock()
    for ev in events:
        for utt in seg.feed(ev):
            session.handle_utterance(utt)
    for utt in seg.flush_all():
        session.handle_utterance(utt)
    session.ended_at = session.clock()
    return session


__all__ = ["CANDIDATE", "INTERVIEWER", "AnswerRecord", "CodingRequest", "LiveSession", "start_live_session"]
