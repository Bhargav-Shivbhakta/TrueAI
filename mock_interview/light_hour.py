"""What one *light, honest* hour of use costs us in AI, from the prices in pricing.py.

The refund counts at least this much per hour used (backend/services/usage.py), so a modified app cannot report
a tiny cost and get nearly everything back. It is a floor, not an estimate of a typical hour: every number below
is deliberately modest. Change an assumption here and the terms text, the refund quote and the tests follow.

A call that writes the prompt cache pays the cache-write price for those tokens and does not also pay a cache
read for them: of N calls, `writes` are charged a write and N - writes are charged a read.
"""

import math
from dataclasses import dataclass

from .pricing import HAIKU_5_5, OPUS_5_5, STT_USD_PER_MINUTE, ClaudeRate

LIVE_HOUR_AI_COST_TARGET_USD = 3.11   # docs/QUALITY_METRICS.md: the most an hour of live help may cost us


def _refuse_more_writes_than_calls(calls: int, writes: int) -> None:
    if writes > calls:
        raise ValueError(f"{writes} cache writes cannot be more than the {calls} calls that make them")


def _call_usd(rate: ClaudeRate, *, input_tokens=0, output_tokens=0, cache_read=0, cache_write=0) -> float:
    return (input_tokens * rate.input + output_tokens * rate.output
            + cache_read * rate.cache_read + cache_write * rate.cache_write) / 1e6


@dataclass(frozen=True)
class LightLiveHour:
    """Live help for one hour: both speakers transcribed, a cheap Haiku call per utterance, and an Opus answer
    for a modest number of questions, with the profile prompt cached."""
    stt_speakers: int = 2
    utterances: int = 120               # one every 30 seconds: someone speaks, Haiku decides if it is a question
    detect_cached_prompt_tokens: int = 1_500
    detect_new_tokens: int = 150
    detect_output_tokens: int = 10
    detect_cache_writes: int = 12       # the 5-minute cache has gone cold twelve times in the hour
    questions: int = 15                 # one every four minutes
    answer_cached_prompt_tokens: int = 6_000   # confirmed profile and cards
    answer_new_tokens: int = 800        # the question and the last minute of talk
    answer_output_tokens: int = 250     # 3-6 short talking points
    answer_cache_writes: int = 6        # cold every ten minutes on average

    def __post_init__(self):
        _refuse_more_writes_than_calls(self.utterances, self.detect_cache_writes)
        _refuse_more_writes_than_calls(self.questions, self.answer_cache_writes)

    def breakdown_usd(self) -> dict[str, float]:
        stt = self.stt_speakers * 60 * STT_USD_PER_MINUTE
        detect = (self.utterances * _call_usd(HAIKU_5_5, input_tokens=self.detect_new_tokens,
                                              output_tokens=self.detect_output_tokens)
                  + (self.utterances - self.detect_cache_writes)
                  * _call_usd(HAIKU_5_5, cache_read=self.detect_cached_prompt_tokens)
                  + self.detect_cache_writes * _call_usd(HAIKU_5_5, cache_write=self.detect_cached_prompt_tokens))
        answers = (self.questions * _call_usd(OPUS_5_5, input_tokens=self.answer_new_tokens,
                                              output_tokens=self.answer_output_tokens)
                   + (self.questions - self.answer_cache_writes)
                   * _call_usd(OPUS_5_5, cache_read=self.answer_cached_prompt_tokens)
                   + self.answer_cache_writes * _call_usd(OPUS_5_5, cache_write=self.answer_cached_prompt_tokens))
        return {"speech_to_text": stt, "question_detection": detect, "answers": answers}


@dataclass(frozen=True)
class LightMockHour:
    """A mock interview for one hour: only the candidate is transcribed, the interviewer's voice runs on the
    device (no cost), Haiku writes the follow-ups, and Opus writes one debrief."""
    stt_speakers: int = 1
    turns: int = 40                     # one answer every 90 seconds
    followup_cached_prompt_tokens: int = 3_000
    followup_new_tokens: int = 400
    followup_output_tokens: int = 120
    followup_cache_writes: int = 12
    debriefs: int = 1
    debrief_input_tokens: int = 10_000
    debrief_output_tokens: int = 1_200

    def __post_init__(self):
        _refuse_more_writes_than_calls(self.turns, self.followup_cache_writes)

    def breakdown_usd(self) -> dict[str, float]:
        stt = self.stt_speakers * 60 * STT_USD_PER_MINUTE
        follow = (self.turns * _call_usd(HAIKU_5_5, input_tokens=self.followup_new_tokens,
                                         output_tokens=self.followup_output_tokens)
                  + (self.turns - self.followup_cache_writes)
                  * _call_usd(HAIKU_5_5, cache_read=self.followup_cached_prompt_tokens)
                  + self.followup_cache_writes * _call_usd(HAIKU_5_5, cache_write=self.followup_cached_prompt_tokens))
        debrief = self.debriefs * _call_usd(OPUS_5_5, input_tokens=self.debrief_input_tokens,
                                            output_tokens=self.debrief_output_tokens)
        return {"speech_to_text": stt, "voice_on_device": 0.0, "follow_ups": follow, "debrief": debrief}


def _round_up_cent(usd: float) -> float:
    return math.ceil(round(usd * 100, 6)) / 100


def light_live_hour_usd() -> float:
    """The refund floor for an hour of live sessions, rounded up to the next cent."""
    return _round_up_cent(sum(LightLiveHour().breakdown_usd().values()))


def light_mock_hour_usd() -> float:
    """The refund floor for an hour of mock interviews, rounded up to the next cent."""
    return _round_up_cent(sum(LightMockHour().breakdown_usd().values()))
