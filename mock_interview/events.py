"""Events the interviewer emits for the UI: captions, lip sync, timer, state."""

from dataclasses import dataclass, field

from .models import WordTiming

CAPTION = "caption"                  # text of what the interviewer is about to say
SPEAKING_START = "speaking_start"    # words carries the timings that drive lip sync
SPEAKING_STOP = "speaking_stop"
LISTENING = "listening"
TIMER = "timer"                      # data: elapsed_s, remaining_s
STATE = "state"
ENDED = "ended"                      # data: reason


@dataclass
class Event:
    kind: str
    t: float                          # seconds since the session started
    text: str = ""
    words: tuple[WordTiming, ...] = ()
    data: dict = field(default_factory=dict)
