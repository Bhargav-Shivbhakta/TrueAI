"""Check question files against eval/data/questions/SPEC.md (format and counts; a person or agent judges quality).

  python tools/check_questions.py                 # every file
  python tools/check_questions.py path/to/x.json  # just these
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QDIR = ROOT / "eval/data/questions"
GROUNDINGS = ("knowledge", "hypothetical", "views", "experience")
PER_GROUNDING = 8


def known_slugs() -> set[str]:
    data = json.loads((ROOT / "eval/data/job_areas.json").read_text(encoding="utf-8"))
    return {a["slug"] for g in data["groups"] for a in g["areas"]}


def check(path: Path, slugs: set[str]) -> list[str]:
    problems = []
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"not valid JSON: {exc}"]
    if d.get("area") != path.stem:
        problems.append(f"area {d.get('area')!r} does not match file name {path.stem!r}")
    if path.stem not in slugs:
        problems.append(f"{path.stem!r} is not in job_areas.json")
    for key in ("title", "soc", "notes"):
        if not isinstance(d.get(key), str) or not d[key].strip():
            problems.append(f"missing {key}")
    sources = d.get("sources") or []
    if len(sources) < 2:
        problems.append("needs at least 2 sources")
    for s in sources:
        if not str(s.get("url", "")).startswith("https://") or not s.get("title"):
            problems.append(f"bad source: {s}")
    topics = d.get("topics") or []
    if not 6 <= len(topics) <= 10:
        problems.append(f"needs 6 to 10 topics, has {len(topics)}")
    qs = d.get("questions") or {}
    seen = set()
    for g in GROUNDINGS:
        items = qs.get(g) or []
        if len(items) != PER_GROUNDING:
            problems.append(f"{g}: needs {PER_GROUNDING} questions, has {len(items)}")
        for q in items:
            if not isinstance(q, str) or len(q.split()) < 3:
                problems.append(f"{g}: too short or not text: {q!r}")
                continue
            key = q.strip().lower()
            if key in seen:
                problems.append(f"duplicate: {q!r}")
            seen.add(key)
    extra = set(qs) - set(GROUNDINGS)
    if extra:
        problems.append(f"unknown groundings: {sorted(extra)}")
    return problems


def main(argv: list[str]) -> int:
    slugs = known_slugs()
    paths = [Path(a) for a in argv] or sorted(QDIR.glob("*.json"))
    bad = 0
    for p in paths:
        problems = check(p, slugs)
        if problems:
            bad += 1
            print(f"[FAIL] {p.name}")
            for x in problems:
                print(f"   - {x}")
        else:
            print(f"[PASS] {p.name}")
    missing = slugs - {p.stem for p in sorted(QDIR.glob("*.json"))}
    if not argv and missing:
        print(f"[INFO] {len(missing)} areas have no file yet")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
