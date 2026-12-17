"""Thin wrapper around the Claude API: JSON outputs, prompt caching, streaming."""

import json
import re

from . import config


class LLMError(RuntimeError):
    pass


def cached_text(text: str) -> dict:
    """A text block marked for prompt caching (use for big, repeated context)."""
    return {"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}


def image_block(media_type: str, data: bytes) -> dict:
    """An image content block for Claude vision. Bytes go straight to the Claude API, never to our servers."""
    import base64
    return {"type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode("ascii")}}


def extract_json(text: str):
    """Pull the first JSON object out of a model reply (tolerates ```json fences)."""
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(candidate)
    except (json.JSONDecodeError, ValueError) as e:
        raise LLMError(f"Model did not return valid JSON: {e}\n---\n{text[:500]}") from e


class LLM:
    def __init__(self, client=None, model=None):
        if client is None:
            import anthropic
            if not config.ANTHROPIC_API_KEY:
                raise LLMError("Set the ANTHROPIC_API_KEY environment variable.")
            client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        self.client = client
        self.model = model or config.MODEL_TOP
        self.usage = {"input_tokens": 0, "output_tokens": 0,
                      "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}

    def _track(self, usage):
        for k in self.usage:
            self.usage[k] += getattr(usage, k, 0) or 0

    def complete(self, system: str, content: list, max_tokens: int = 4000) -> str:
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
        )
        self._track(msg.usage)
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")

    def complete_json(self, system: str, content: list, max_tokens: int = 6000, retries: int = 1):
        text = self.complete(system + "\n\nReply with one JSON object only.", content, max_tokens)
        try:
            return extract_json(text)
        except LLMError:
            if retries <= 0:
                raise
            fix = content + [{"type": "text", "text": "Your last reply was not valid JSON. "
                              "Reply again with only the JSON object."}]
            return self.complete_json(system, fix, max_tokens, retries - 1)

    def stream(self, system, content, max_tokens=800):
        """Yield text as it arrives (used by live answers)."""
        with self.client.messages.stream(model=self.model, max_tokens=max_tokens, system=system,
                                         messages=[{"role": "user", "content": content}]) as s:
            yield from s.text_stream
            self._track(s.get_final_message().usage)
