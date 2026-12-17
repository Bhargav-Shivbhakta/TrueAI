"""Per-unit prices for the mock-interview cost meter. This is the ONE place to change them.

Each constant says where it comes from. Anything marked UNCONFIRMED is a placeholder that a human must
check against the provider's price page before the free session ships; the cap still works with a
wrong number, it just trips earlier or later than it should.
"""

from dataclasses import dataclass

# Deepgram Aura-2 text-to-speech: $0.030 per 1,000 characters (source: product brief for this feature).
TTS_USD_PER_1K_CHARS = 0.030

# Deepgram Nova-3 streaming speech-to-text, per audio minute.
# UNCONFIRMED: recalled from Deepgram's pay-as-you-go list price; the repo does not record an STT price.
STT_USD_PER_MINUTE = 0.0077


@dataclass(frozen=True)
class ClaudeRate:
    """USD per 1M tokens."""
    input: float
    output: float
    cache_read: float
    cache_write: float


# Opus 5.5: the same numbers copilot_core/cli.py uses in _cost()
# ($4 in, $20 out, $0.20 cache hit, cache write 1.25x input = $5).
OPUS_5_5 = ClaudeRate(input=4.0, output=20.0, cache_read=0.20, cache_write=5.0)

# Haiku 5.5: UNCONFIRMED placeholder. Nothing in the repo lists it; these are Haiku 4.5's list prices.
HAIKU_5_5 = ClaudeRate(input=1.0, output=5.0, cache_read=0.10, cache_write=1.25)

CLAUDE_RATES = {
    "claude-opus-5-5": OPUS_5_5,
    "claude-haiku-5-5": HAIKU_5_5,
}


def claude_rate(model: str) -> ClaudeRate:
    """Unknown models are billed at the Opus rate, so the cap errs on the safe side."""
    return CLAUDE_RATES.get(model, OPUS_5_5)


def llm_cost_usd(model: str, usage: dict) -> float:
    r = claude_rate(model)
    return (usage.get("input_tokens", 0) * r.input + usage.get("output_tokens", 0) * r.output
            + usage.get("cache_read_input_tokens", 0) * r.cache_read
            + usage.get("cache_creation_input_tokens", 0) * r.cache_write) / 1e6
