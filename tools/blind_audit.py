"""Blind label audit: label questions without seeing the file's labels, then compare.

  python tools/blind_audit.py dump OUT.json FILE...      # questions only, shuffled, with ids
  python tools/blind_audit.py compare OUT.json LABELS.json  # LABELS.json: {"<id>": "<grounding>", ...}

The dump holds no labels. After labeling every id, compare prints each disagreement with the file's label,
so the auditor can decide who is right under SPEC.md and fix the file if the file is wrong.
"""

import hashlib
import json
import random
import sys
from pathlib import Path

GROUNDINGS = ("knowledge", "hypothetical", "views", "experience")


def _id(area: str, q: str) -> str:
    return hashlib.sha1(f"{area}|{q}".encode()).hexdigest()[:10]


def dump(out: Path, files: list[Path]) -> None:
    items, key = [], {}
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        for label, qs in d["questions"].items():
            for q in qs:
                i = _id(d["area"], q)
                items.append({"id": i, "area": d["area"], "question": q})
                key[i] = {"area": d["area"], "label": label, "question": q, "file": str(f)}
    random.Random(7).shuffle(items)
    out.write_text(json.dumps(items, indent=1), encoding="utf-8")
    Path(str(out) + ".key").write_text(json.dumps(key), encoding="utf-8")  # do not read this before labeling
    print(f"{len(items)} questions written to {out} (labels hidden)")


def compare(out: Path, labels_path: Path) -> int:
    key = json.loads(Path(str(out) + ".key").read_text(encoding="utf-8"))
    mine = json.loads(labels_path.read_text(encoding="utf-8"))
    missing = [i for i in key if i not in mine]
    bad = [i for i, v in mine.items() if v not in GROUNDINGS]
    if missing or bad:
        print(f"{len(missing)} ids not labeled, {len(bad)} invalid labels; label every id first")
        return 1
    diff = [i for i in key if mine[i] != key[i]["label"]]
    print(f"{len(key) - len(diff)}/{len(key)} agree ({(len(key) - len(diff)) / len(key):.1%})")
    for i in diff:
        k = key[i]
        print(f"- [{k['area']}] file says {k['label']}, blind says {mine[i]}: {k['question']}")
    return 0


if __name__ == "__main__":
    cmd, out, *rest = sys.argv[1:]
    if cmd == "dump":
        dump(Path(out), [Path(r) for r in rest])
    elif cmd == "compare":
        sys.exit(compare(Path(out), Path(rest[0])))
