"""AI review gate: Verifier, Security or Legal reviewer on a PR diff.

  python tools/ai_review.py --role verifier --base origin/main

Uses Claude Opus 5.5 (a different, stronger model than the Sonnet builder).
Posts findings as a PR comment when GH_TOKEN and PR_NUMBER are set.
Exits 1 only on BLOCKING findings. With no ANTHROPIC_API_KEY it skips (exit 0).
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = os.getenv("REVIEW_MODEL", "claude-opus-5-5")
MAX_DIFF_CHARS = 300_000

ROLES = {
    "verifier": (
        "You are the Verifier for TrueAI. Check the diff against the design rules: tests ship with code, "
        "correct cross-platform behavior (Windows paths, UTF-8), error handling, provider calls go through "
        "one interface, live answers are grounded in confirmed profile data, readable small modules. "
        "Look for real bugs, missing tests and broken behavior, not style nits (linters handle style)."
    ),
    "security": (
        "You are the Security reviewer for TrueAI. Check the diff for: secrets or keys in code, keys logged or "
        "stored in plain files, injection (shell, path traversal, prompt injection from repo or resume content "
        "reaching tool calls), unsafe deserialization, TLS disabled, overly broad permissions in CI, audio or "
        "transcripts leaving the device to anything other than approved providers, weak auth on backend routes."
    ),
    "legal": (
        "You are the Legal & Compliance reviewer for TrueAI (you flag issues for a human lawyer; you do not "
        "give legal advice). Check the diff for: user content sent to our own backend (only account, billing "
        "and hours are allowed), live transcription that can start without the consent checkbox, removal or "
        "weakening of the consent gate, data retained longer than needed, training on user data, marketing or "
        "UI text that promises stealth, undetectability or cheating, refund or auto-renewal terms that are "
        "unclear, and new dependencies with restrictive licenses."  # compliance: allow-claim
    ),
}

FORMAT = (
    "Reply with one JSON object only: {\"summary\": \"one sentence\", \"findings\": [{\"severity\": "
    "\"blocking|warning|note\", \"file\": \"path\", \"line\": 0, \"issue\": \"what is wrong\", "
    "\"fix\": \"how to fix it\"}]}. Use blocking only for problems that must not reach main."
)


def get_diff(base: str) -> str:
    out = subprocess.run(["git", "diff", f"{base}...HEAD", "--", ".", ":(exclude)*.lock"],
                         capture_output=True, text=True, cwd=ROOT, check=True).stdout
    return out[:MAX_DIFF_CHARS]


def load_rules() -> str:
    p = ROOT / "CONTRIBUTING.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def review(role: str, diff: str, client=None) -> dict:
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    content = [
        {"type": "text", "text": f"# Project rules\n{load_rules()}", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": f"# Pull request diff\n```diff\n{diff}\n```"},
    ]
    msg = client.messages.create(model=MODEL, max_tokens=4000, system=ROLES[role] + "\n\n" + FORMAT,
                                 messages=[{"role": "user", "content": content}])
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def to_markdown(role: str, result: dict) -> str:
    lines = [f"### {role.title()} review ({MODEL})", result.get("summary", "")]
    for f in result.get("findings", []):
        lines.append(f"- **{f.get('severity', 'note').upper()}** `{f.get('file', '')}:{f.get('line', '')}`: "
                     f"{f.get('issue', '')} - *Fix:* {f.get('fix', '')}")
    if not result.get("findings"):
        lines.append("No findings.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=ROLES, required=True)
    ap.add_argument("--base", default="origin/main")
    args = ap.parse_args(argv)

    if not os.getenv("ANTHROPIC_API_KEY"):
        print(f"[SKIP] {args.role} AI review: add an ANTHROPIC_API_KEY repo secret to enable it.")
        return 0
    diff = get_diff(args.base)
    if not diff.strip():
        print(f"[PASS] {args.role}: empty diff")
        return 0

    result = review(args.role, diff)
    body = to_markdown(args.role, result)
    print(body)
    pr = os.getenv("PR_NUMBER")
    if pr and os.getenv("GH_TOKEN"):
        subprocess.run(["gh", "pr", "comment", pr, "--body", body], cwd=ROOT, check=False)
    blocking = [f for f in result.get("findings", []) if f.get("severity") == "blocking"]
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
