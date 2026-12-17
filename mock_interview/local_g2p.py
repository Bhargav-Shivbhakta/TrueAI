"""Text to phonemes for the on-device voice, without espeak-ng.

Uses misaki's English G2P (Apache-2.0) with `fallback=None`, so nothing GPL (phonemizer, espeakng-loader,
libespeak-ng) is imported. Words misaki cannot sound out are handled in this order:

  1. the hand-written tech lexicon (tech_lexicon.py), applied with misaki's `[word](/phonemes/)` markup;
  2. compound splitting at run time ("walkthrough" = "walk" + "through") from misaki's own dictionary;
  3. letter names for short all-capital acronyms ("QPCR" = Q-P-C-R);
  4. a spoken "or" for a lone slash.

misaki joins words written with "-", "/" or camel case into one token and puts its `unk` marker where it cannot
read a part ("lockout/tagout" -> phonemes for "lockout" then the marker). Such a token is rebuilt from its parts
with the same fallbacks; a part nobody can read is reported like a whole unknown word, never dropped silently.

Anything still unknown is skipped and reported through `Phonemizer.unvoiced`, so a missing word is visible in
logs and tests instead of silently vanishing.
"""

import logging
import re
import sys
import threading
from dataclasses import dataclass

from .tech_lexicon import EXACT, LEXICON

log = logging.getLogger(__name__)

SPACY_MODEL = "en_core_web_sm"
MAX_PHONEMES = 510  # Kokoro's context is 512 tokens including the start and end markers
UNK = "❓"  # what misaki puts in place of a part of a word it cannot read (passed explicitly to G2P)
# parts of a joined word: "DevSecOps" -> Dev Sec Ops, "MHz" -> M Hz, "lockout/tagout" -> lockout / tagout
_PART = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[^\W\d_]+|\d+|[^\w\s]|_")


class VoiceSetupError(RuntimeError):
    """The on-device voice is not installed correctly. The message says what to install."""


# GPL-3 speech code that must never be in our process (THIRD_PARTY_NOTICES.md section 7; tools/check_no_gpl.py)
GPL_MODULES = frozenset({"phonemizer", "espeakng_loader", "piper_phonemize", "espeakng", "pykakasi"})


def assert_no_gpl_loaded() -> None:
    """Defence in depth behind the build check: refuse to speak if a GPL speech module was imported anyway."""
    loaded = sorted(m for m in list(sys.modules) if m.split(".")[0] in GPL_MODULES)
    if loaded:
        log.error("GPL speech modules loaded in the app process: %s", ", ".join(loaded))
        raise VoiceSetupError(
            "The on-device voice found GPL speech code in this install (" + ", ".join(loaded) + ") and will not "
            "start. Please reinstall the app."
        )


@dataclass
class Token:
    text: str
    phonemes: str
    whitespace: str = ""


@dataclass(frozen=True)
class Phonemized:
    phonemes: str  # what the model reads: words joined by single spaces, punctuation kept
    tokens: tuple[Token, ...]
    unvoiced: tuple[str, ...]  # words nobody could sound out (skipped)


def _term_regex(terms, flags) -> re.Pattern | None:
    if not terms:
        return None
    alts = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.compile(rf"(?<![\w\[])({alts})(?![\w\]])", flags)


_INSENSITIVE = _term_regex(LEXICON, re.IGNORECASE)
_EXACT = _term_regex(EXACT, 0)
_LOWER = {k.lower(): v for k, v in LEXICON.items()}
_MARKUP = re.compile(r"\[[^\]]*\]\(/[^)]*/\)")


def apply_lexicon(text: str) -> str:
    """Wrap every lexicon word in misaki's `[word](/phonemes/)` markup. Existing markup is left alone."""
    out, last = [], 0
    for m in list(_MARKUP.finditer(text)) + [None]:
        end = m.start() if m else len(text)
        out.append(_mark(text[last:end]))
        if m:
            out.append(m.group(0))
            last = m.end()
    return "".join(out)


def _mark(chunk: str) -> str:
    def exact(m):
        return f"[{m.group(1)}](/{EXACT[m.group(1)]}/)"

    def loose(m):
        return f"[{m.group(1)}](/{_LOWER[m.group(1).lower()]}/)"

    if _EXACT:
        chunk = _EXACT.sub(exact, chunk)
    # the exact pass leaves markup behind; the loose pass must not touch what is inside it
    parts = re.split(f"({_MARKUP.pattern})", chunk)
    return "".join(p if _MARKUP.fullmatch(p) else (_INSENSITIVE.sub(loose, p) if _INSENSITIVE else p) for p in parts)


def load_g2p():
    """Build misaki's G2P. Never downloads: the spaCy model must already be installed."""
    try:
        import spacy
        from misaki import en
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise VoiceSetupError(
            "The on-device voice is not installed (the 'voice' extra). Please reinstall the app."
        ) from exc
    if not spacy.util.is_package(SPACY_MODEL):
        # misaki would call spacy.cli.download() here; we never download at run time.
        raise VoiceSetupError(
            f"The spaCy model '{SPACY_MODEL}' is missing from this install. It ships inside the app; reinstall the app."
        )
    return en.G2P(trf=False, british=False, fallback=None, unk=UNK)


# spaCy pipelines and misaki's G2P are not documented as thread-safe; two interview sessions (or a session and a
# preview) may speak at once, so G2P calls are serialised. A call takes a few milliseconds per sentence.
_G2P_LOCK = threading.Lock()


class Phonemizer:
    def __init__(self, g2p=None):
        self.g2p = g2p if g2p is not None else load_g2p()
        assert_no_gpl_loaded()

    # ---- fallbacks for words misaki returned nothing for ----------------------------------------------
    def _known(self, word: str) -> str | None:
        """misaki's own dictionary entry for `word`. Letters are stored in upper case ("B"), words mostly lower."""
        lex = getattr(self.g2p, "lexicon", None)
        for key in dict.fromkeys((word.lower(), word, word.upper(), word.capitalize())):
            for table in (getattr(lex, "golds", {}), getattr(lex, "silvers", {})):
                v = table.get(key)
                if isinstance(v, dict):
                    v = v.get("DEFAULT")
                if isinstance(v, str) and v:
                    return v
        return None

    def _compound(self, word: str) -> str | None:
        w = word.lower()
        if not w.isalpha():
            return None
        for i in range(3, len(w) - 2):
            a, b = self._known(w[:i]), self._known(w[i:])
            if a and b:
                return _join_compound(a, b)
        return None

    def _spell(self, word: str) -> str | None:
        if not (word.isalpha() and word.isupper() and len(word) <= 6):
            return None
        letters = [self._known(c) for c in word]
        return " ".join(letters) if all(letters) else None

    def _rescue(self, word: str) -> str | None:
        if word == "/":
            return "ɔɹ"
        return self._compound(word) or self._spell(word)

    def _part(self, part: str) -> str | None:
        hit = EXACT.get(part) or _LOWER.get(part.lower())
        return hit or self._known(part) or self._compound(part) or self._spell(part)

    def _repair(self, text: str, ps: str) -> tuple[str, bool]:
        """A token misaki only partly read (`ps` holds UNK). Returns (phonemes, every letter part was read)."""
        parts = _PART.findall(text)
        words = [w for w in parts if w.isalpha()]
        read = [self._part(w) for w in words]
        ok = all(read)
        if ok and words and not any(c.isdigit() for c in text):
            return " ".join(read), True  # rebuilt from the parts (misaki's own reading of digits is kept)
        return ps.replace(UNK, ""), ok

    # ---- public ---------------------------------------------------------------------------------------
    def __call__(self, text: str) -> Phonemized:
        with _G2P_LOCK:
            _, raw = self.g2p(apply_lexicon(text))
        tokens, unvoiced = [], []
        for tk in raw:
            ps = tk.phonemes
            if ps is None:
                ps = self._rescue(tk.text)
                if ps is None:
                    unvoiced.append(tk.text)
                    ps = ""
            elif UNK in ps:
                ps, ok = self._repair(tk.text, ps)
                if not ok:
                    unvoiced.append(tk.text)
            tokens.append(Token(tk.text, ps, tk.whitespace))
        return Phonemized(join_tokens(tokens), tuple(tokens), tuple(unvoiced))


def token_spans(tokens) -> list[tuple[int, int]]:
    """(start, end) of each token's phonemes inside `join_tokens(tokens)`. A skipped token gets an empty span.

    Words are separated by one space; a token with no phonemes adds no space of its own, so a skipped word leaves
    no double space and does not shift the words after it.
    """
    spans, pos, gap = [], 0, False
    for tk in tokens:
        if tk.phonemes:
            if gap and pos:
                pos += 1
            spans.append((pos, pos + len(tk.phonemes)))
            pos += len(tk.phonemes)
            gap = False
        else:
            spans.append((pos, pos))
        gap = gap or bool(tk.whitespace)
    return spans


def join_tokens(tokens) -> str:
    """The phoneme string the model reads, built by the same rule as `token_spans`."""
    out, gap = [], False
    for tk in tokens:
        if tk.phonemes:
            if gap and out:
                out.append(" ")
            out.append(tk.phonemes)
            gap = False
        gap = gap or bool(tk.whitespace)
    return "".join(out)


def _join_compound(a: str, b: str) -> str:
    """First half keeps its main stress; the second half's main stress becomes secondary."""
    return a + b.replace("ˈ", "ˌ")


def chunk_phonemized(p: Phonemized, limit: int = MAX_PHONEMES) -> list[Phonemized]:
    """Split one phonemized sentence into pieces of at most `limit` phoneme characters, at punctuation first.

    Every piece is within the limit, whatever the input: a run-on sentence whose only break is early is cut again,
    and a single word longer than the limit is cut inside the word.
    """
    if len(p.phonemes) <= limit:
        return [p]
    pieces: list[list[Token]] = []
    cur: list[Token] = []
    for tk in (part for t in p.tokens for part in _split_token(t, limit)):
        if cur and len(join_tokens([*cur, tk])) > limit:
            cut = _last_break(cur)
            pieces.append(cur[:cut])
            cur = cur[cut:]
            if cur and len(join_tokens([*cur, tk])) > limit:  # what is left after the break still does not fit
                pieces.append(cur)
                cur = []
        cur.append(tk)
    pieces.append(cur)
    out = [Phonemized(join_tokens(c), tuple(c), ()) for c in pieces]
    return [c for c in out if c.phonemes]


def _split_token(tk: Token, limit: int) -> list[Token]:
    if len(tk.phonemes) <= limit:
        return [tk]
    n = len(tk.phonemes)
    cuts = range(0, n, limit)
    return [
        Token(tk.text if i == 0 else "", tk.phonemes[a : a + limit], tk.whitespace if a + limit >= n else "")
        for i, a in enumerate(cuts)
    ]


def _last_break(tokens: list[Token]) -> int:
    for marks in ("!.?…", ":;", ",—"):
        for i in range(len(tokens) - 1, 0, -1):
            if tokens[i - 1].phonemes and tokens[i - 1].phonemes in marks:
                return i
    return len(tokens)
