"""Turn the answer text from the live engine into the lines the Live panel shows.

The engine writes one talking point per line and ends each claim about the candidate with a source tag, for
example "I wrote through on every update. [Project: Cache Service]". The panel shows the source in the margin.
The same rules are mirrored in app/src/lib/points.ts for text that is still streaming; both are tested with the
same cases.
"""

import re

TAG = re.compile(r"\[([^\]:]+)(?::\s*([^\]]+))?\]\s*$")
HONEST_PREFIX = "not in your profile"
DRAFT_PREFIX = "make this yours"
SOURCE_LABELS = {"general knowledge": "General knowledge", "approach": "Approach", "your views": "Your views",
                 "honest answer": "Honest answer"}


def parse_points(text: str, unsourced: list[str] | None = None) -> list[dict]:
    """[{"kind": "point" | "honest" | "draft", "text": ..., "source": ..., "warn": bool}] in order."""
    flagged = {u.strip() for u in (unsourced or [])}
    out = []
    for raw in text.splitlines():
        line = raw.strip().lstrip("-*\u2022 ").strip()
        if not line:
            continue
        source, body = "", line
        m = TAG.search(line)
        if m:
            kind, name = m.group(1).strip(), (m.group(2) or "").strip()
            source = name or SOURCE_LABELS.get(kind.lower(), kind)
            body = line[: m.start()].strip()
        low = body.lower()
        if low.startswith(HONEST_PREFIX):
            point_kind = "honest"
        elif low.startswith(DRAFT_PREFIX):
            point_kind = "draft"
        else:
            point_kind = "point"
        out.append({"kind": point_kind, "text": body, "source": source, "warn": line in flagged or body in flagged})
    return out
