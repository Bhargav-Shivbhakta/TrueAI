"""Per-unit prices for the mock-interview cost meter. This is the ONE place to change them.

Prices checked against the providers' price pages on 2026-12-17 (verified by web search).
Re-check before every release; the cap still works with a wrong number, it just trips earlier or later.
"""

from dataclasses import dataclass

# Deepgram Aura-2 text-to-speech: $0.030 per 1,000 characters (checked 2026-12-17). Default voice provider.
TTS_USD_PER_1K_CHARS = 0.030

# Deepgram Flux TTS: $0.045 per 1,000 characters (checked 2026-12-17). Deepgram's docs now call Aura-2 the
# previous generation and recommend Flux for new work. Not wired up yet; switch TTS_USD_PER_1K_CHARS to this
# if the voice adapter moves to Flux.
FLUX_TTS_USD_PER_1K_CHARS = 0.045

# Deepgram Nova-3 monolingual streaming speech-to-text: $0.0077 per audio minute, regular pay-as-you-go
# (checked 2026-12-17). A lower promotional rate exists with no end date; we keep the regular price so the
# cap errs on the safe side.
STT_USD_PER_MINUTE = 0.0077


@dataclass(frozen=True)
class ClaudeRate:
    """USD per 1M tokens. Above `long_context_tokens` prompt tokens, every rate is `long_context_multiplier` x."""
    input: float
    output: float
    cache_read: float
    cache_write: float           # 5-minute cache write
    long_context_tokens: int | None = None
    long_context_multiplier: float = 1.0


# Opus 5.5: $4 in, $20 out per 1M tokens (checked 2026-12-17); cache hit $0.20 and 5-minute cache write
# 1.25x input = $5, as copilot_core/cli.py uses in _cost().
OPUS_5_5 = ClaudeRate(input=4.0, output=20.0, cache_read=0.20, cache_write=5.0)

# Haiku 5.5 (checked 2026-12-17): prompts up to 100K tokens $0.10 in, $0.50 out, $0.01 cache read,
# $0.125 cache write (5-minute). Above 100K prompt tokens every rate is 5x ($0.50 / $2.50 / $0.05 / $0.625).
HAIKU_5_5 = ClaudeRate(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125,
                       long_context_tokens=100_000, long_context_multiplier=5.0)

CLAUDE_RATES = {
    "claude-opus-5-5": OPUS_5_5,
    "claude-haiku-5-5": HAIKU_5_5,
}

USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def claude_rate(model: str) -> ClaudeRate:
    """Unknown models are billed at the Opus rate, so the cap errs on the safe side."""
    return CLAUDE_RATES.get(model, OPUS_5_5)


def prompt_tokens(usage: dict) -> int:
    """Everything the model read: uncached input plus cache reads and writes (Anthropic reports them apart)."""
    return (usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
            + usage.get("cache_creation_input_tokens", 0))


def llm_cost_usd(model: str, usage: dict) -> float:
    """Cost of one call's usage. Given the sum of several calls, the long-context tier is judged on the sum,
    which can only over-count: the meter errs on the safe side."""
    r = claude_rate(model)
    k = r.long_context_multiplier if r.long_context_tokens and prompt_tokens(usage) > r.long_context_tokens else 1.0
    return k * (usage.get("input_tokens", 0) * r.input + usage.get("output_tokens", 0) * r.output
                + usage.get("cache_read_input_tokens", 0) * r.cache_read
                + usage.get("cache_creation_input_tokens", 0) * r.cache_write) / 1e6


def worst_case_llm_usd(model: str, prompt_chars: int, max_tokens: int) -> float:
    """Upper bound for one call before it is made: about 3 characters a token (English runs nearer 4), every
    prompt token billed as a cache write (the dearest input rate) and the full max_tokens of output."""
    tokens = prompt_chars // 3 + 1
    return llm_cost_usd(model, {"cache_creation_input_tokens": tokens, "output_tokens": max_tokens})
