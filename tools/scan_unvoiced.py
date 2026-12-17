"""List the words in the question bank that the on-device voice cannot sound out.

Run it after changing eval/data/questions/*.json or mock_interview/tech_lexicon.py. It needs the `voice`
extra. Exit code 1 when any word is left unvoiced, so it can run in CI. With --raw it ignores the lexicon
and fallbacks and prints what misaki alone cannot read (how the lexicon candidates were found).
"""

import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def bank_lines(data_dir: Path = ROOT / "eval" / "data" / "questions"):
    for f in sorted(data_dir.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        yield d["title"]
        yield from d.get("topics", [])
        for qs in d["questions"].values():
            yield from qs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", action="store_true", help="ignore the lexicon and fallbacks")
    args = ap.parse_args(argv)
    from mock_interview.local_g2p import UNK, Phonemizer, load_g2p

    g2p = load_g2p()
    counts: collections.Counter = collections.Counter()
    if args.raw:
        for line in bank_lines():
            counts.update(tk.text for tk in g2p(line)[1] if tk.phonemes is None or UNK in tk.phonemes)
    else:
        ph = Phonemizer(g2p)
        for line in bank_lines():
            counts.update(ph(line).unvoiced)
    for word, n in counts.most_common():
        print(f"{n:4d}  {word}")
    print(f"{len(counts)} unvoiced word(s)")
    return 1 if counts and not args.raw else 0


if __name__ == "__main__":
    sys.exit(main())
