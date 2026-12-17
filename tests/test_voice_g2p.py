import importlib.util
import sys

import pytest

from mock_interview import local_g2p
from mock_interview.local_g2p import Phonemizer, VoiceSetupError, apply_lexicon, chunk_phonemized
from mock_interview.tech_lexicon import EXACT, LEXICON
from tests._voice_fakes import FakeG2P

# misaki's American-English phoneme set (misaki.en.US_VOCAB, 0.9.4); copied so this test needs no install
US_VOCAB = set("AIOWYbdfhijklmnpstuvwzæðŋɑɔəɛɜɡɪɹɾʃʊʌʒʔʤʧˈˌθᵊᵻ")


def test_lexicon_is_big_and_well_formed():
    assert len(LEXICON) + len(EXACT) >= 150
    for term, ps in {**LEXICON, **EXACT}.items():
        assert ps and set(ps) <= US_VOCAB | {" "}, f"{term!r}: bad phoneme symbols {set(ps) - US_VOCAB - {' '}}"
        assert "  " not in ps and ps == ps.strip()
    assert all(k == k.lower() for k in LEXICON), "case-insensitive keys must be lower case"
    for term in ("kubernetes", "postgresql", "redis", "p99", "oauth", "grpc", "json", "sql", "api", "ci/cd",
                 "typescript", "kafka", "leetcode"):
        assert term in LEXICON
    assert "STAR" in EXACT


@pytest.mark.skipif(importlib.util.find_spec("misaki") is None, reason="misaki not installed")
def test_lexicon_symbols_match_misakis_own_set():
    from misaki import en
    assert US_VOCAB == set(en.US_VOCAB)


def test_apply_lexicon_marks_words_ignoring_case_and_punctuation():
    out = apply_lexicon("Do you know (kafka), REDIS and p99?")
    assert "[kafka](/" in out and "[REDIS](/" in out and "[p99](/" in out
    assert out.startswith("Do you know (")


def test_apply_lexicon_does_not_touch_words_inside_longer_words_or_existing_markup():
    assert apply_lexicon("a restful kafkaesque story") == "a restful kafkaesque story"
    marked = "[Kafka](/kˈɑfkə/) and kafka"
    out = apply_lexicon(marked)
    assert out.startswith("[Kafka](/kˈɑfkə/) and [kafka](/")


def test_exact_case_terms_only_match_exactly():
    assert apply_lexicon("the 5 Cs of credit").count("](/") == 1
    assert apply_lexicon("the 5 cs of credit").count("](/") == 0
    assert "[STAR](/" in apply_lexicon("Use the STAR method")
    assert "](/" not in apply_lexicon("a bright star")


def test_phonemizer_uses_lexicon_markup_and_skips_nothing_it_knows():
    r = Phonemizer(FakeG2P())("Tell me about Kubernetes, hello.")
    assert LEXICON["kubernetes"] in r.phonemes and r.unvoiced == ()
    assert r.phonemes.endswith("həlˈO.")
    assert [t.text for t in r.tokens][-2:] == ["hello", "."]


def test_unknown_words_are_reported_not_hidden():
    r = Phonemizer(FakeG2P())("Tell me about zorblax and hello.")
    assert r.unvoiced == ("zorblax",)
    assert "zorblax" not in r.phonemes and "❓" not in r.phonemes
    assert r.phonemes.split()[:3] == ["tˈɛl", "mˌi", "əbˈWt"]


def test_parts_misaki_marks_unknown_inside_a_joined_word_are_reported_not_silently_dropped():
    # misaki merges "walk-zorblax" into one token: walk's phonemes + the unk marker; that part vanished unreported
    r = Phonemizer(FakeG2P())("Tell me about walk-zorblax.")
    assert r.unvoiced == ("walk-zorblax",)
    assert "❓" not in r.phonemes and "wˈɔk" in r.phonemes


def test_joined_words_whose_parts_are_all_known_are_rebuilt_from_the_parts():
    # misaki cannot read "QPC" inside "hello/QPC"; our acronym fallback can, so the word is said whole
    r = Phonemizer(FakeG2P())("A walk-through and hello/QPC.")
    assert r.unvoiced == () and "❓" not in r.phonemes
    assert [t.phonemes for t in r.tokens if "-" in t.text or "/" in t.text] == ["wˈɔkθɹˈu", "həlˈO kjˈu pˈi sˈi"]


def test_letter_names_are_found_in_upper_case_entries_as_misaki_stores_them():
    # misaki stores letter names in upper case only ("B", not "b"); the fallbacks used to look up lower case
    class UpperLexicon:
        golds = {"B": "bˈi", "D": "dˈi", "walk": "wˈɔk"}  # noqa: RUF012
        silvers: dict = {}  # noqa: RUF012

    g2p = FakeG2P()
    g2p.lexicon = UpperLexicon()
    r = Phonemizer(g2p)("walk-BD now")
    assert r.unvoiced == ("now",)
    assert r.tokens[0].phonemes == "wˈɔk bˈi dˈi"


def test_a_skipped_word_leaves_no_double_space_and_does_not_shift_later_words():
    ph = Phonemizer(FakeG2P())
    for text in ("zorblax hello world", "hello zorblax world"):
        r = ph(text)
        assert "  " not in r.phonemes and r.phonemes == r.phonemes.strip()
        assert r.phonemes == "həlˈO wˈɜɹld"
        spans = local_g2p.token_spans(r.tokens)
        assert [r.phonemes[a:b] for a, b in spans if b > a] == ["həlˈO", "wˈɜɹld"]


def test_compound_words_are_split_into_known_parts():
    r = Phonemizer(FakeG2P())("A walkthrough and backpressure")
    assert r.unvoiced == ()
    assert "wˈɔk" in r.phonemes and "θɹˌu" in r.phonemes   # second half keeps only secondary stress
    assert "bˈæk" in r.phonemes and "pɹˌɛʃəɹ" in r.phonemes


def test_short_acronyms_are_spelled_and_lone_slash_is_or():
    r = Phonemizer(FakeG2P())("QPC hello / world")
    assert r.unvoiced == ()
    assert r.phonemes.startswith("kjˈu pˈi sˈi ")
    assert " ɔɹ " in r.phonemes
    # not spelled: lower case, too long, or a letter nobody can name
    assert Phonemizer(FakeG2P())("QPCRXYZ qpc QZ").unvoiced == ("QPCRXYZ", "qpc", "QZ")


def test_chunking_splits_long_text_at_punctuation_then_anywhere():
    p = Phonemizer(FakeG2P())("hello world, hello world. hello world; hello world, hello world")
    assert chunk_phonemized(p, limit=1000) == [p]
    pieces = chunk_phonemized(p, limit=40)
    assert len(pieces) > 1 and all(len(c.phonemes) <= 40 for c in pieces)
    assert "".join(c.phonemes + " " for c in pieces).split() == p.phonemes.split()
    assert pieces[0].phonemes.endswith((",", ".", ";"))
    # a single word longer than the limit is cut too: the model must never get more than `limit` phonemes
    long = Phonemizer(FakeG2P())("hello")
    assert [c.phonemes for c in chunk_phonemized(long, limit=3)] == ["həl", "ˈO"]


def test_no_piece_is_ever_longer_than_the_limit():
    import random

    from mock_interview.local_g2p import Phonemized, Token, join_tokens
    rnd = random.Random(1)
    for _ in range(500):
        toks = tuple(Token(",", ",", " ") if rnd.random() < 0.1 else Token("w", "a" * rnd.randint(1, 40), " ")
                     for _ in range(rnd.randint(1, 120)))
        p = Phonemized(join_tokens(toks), toks, ())
        pieces = chunk_phonemized(p, limit=100)
        assert all(0 < len(c.phonemes) <= 100 for c in pieces), [len(c.phonemes) for c in pieces]
        assert "".join(c.phonemes for c in pieces).replace(" ", "") == p.phonemes.replace(" ", "")


def test_load_g2p_never_downloads(monkeypatch):
    spacy = pytest.importorskip("spacy")
    monkeypatch.setattr(spacy.util, "is_package", lambda name: False)
    monkeypatch.setattr(spacy.cli, "download", lambda *a, **k: pytest.fail("downloaded at run time"), raising=False)
    pytest.importorskip("misaki")
    with pytest.raises(VoiceSetupError, match="en_core_web_sm"):
        local_g2p.load_g2p()


# ---- the real misaki G2P (skipped when the voice extra or the spaCy model is not installed) -----------------

def _real_phonemizer():
    pytest.importorskip("misaki")
    spacy = pytest.importorskip("spacy")
    if not spacy.util.is_package(local_g2p.SPACY_MODEL):
        pytest.skip("en_core_web_sm not installed")
    return Phonemizer()


def _sample_lines():
    import json
    from pathlib import Path

    from mock_interview.interviewer import intro_text, wrapup_text
    from mock_interview.models import COMPLETED, TIME_LIMIT
    from mock_interview.plan import area_slugs, build_plan
    from mock_interview.voice import PERSONAS, get_persona

    root = Path(__file__).resolve().parents[1] / "eval" / "data" / "questions"
    lines = []
    for i, slug in enumerate(area_slugs()):
        d = json.loads((root / f"{slug}.json").read_text(encoding="utf-8"))
        qs = [q for g in d["questions"].values() for q in g]
        lines += qs[i % 5::13] + [d["title"]] + d.get("topics", [])[:2]
    plan = build_plan(area_slugs()[0], "mid", "mixed", seed=1)
    lines += [intro_text(plan, get_persona(p)) for p in PERSONAS] + [wrapup_text(COMPLETED), wrapup_text(TIME_LIMIT)]
    return lines


def test_every_word_of_a_sample_of_interviewer_lines_gets_phonemes():
    ph = _real_phonemizer()
    lines = _sample_lines()
    assert len(lines) > 300
    bad = {}
    for line in lines:
        r = ph(line)
        if r.unvoiced:
            bad[line] = r.unvoiced
    assert not bad, f"words with no phonemes: {bad}"


def test_real_g2p_reads_tech_terms_from_the_lexicon():
    ph = _real_phonemizer()
    r = ph("PostgreSQL, Kubernetes and Redis at p99 over gRPC with OAuth")
    assert r.unvoiced == ()
    for term in ("postgresql", "kubernetes", "redis", "p99", "grpc", "oauth"):
        assert LEXICON[term] in r.phonemes


def test_two_sessions_never_run_the_g2p_at_the_same_time():
    # spaCy and misaki keep per-call state on shared objects and are not documented as thread-safe
    import threading
    import time

    class SlowG2P(FakeG2P):
        def __init__(self):
            super().__init__()
            self.inside, self.overlap = 0, False

        def __call__(self, text):
            self.inside += 1
            self.overlap |= self.inside > 1
            time.sleep(0.01)
            try:
                return super().__call__(text)
            finally:
                self.inside -= 1

    g2p = SlowG2P()
    ph = Phonemizer(g2p)
    threads = [threading.Thread(target=lambda: [ph("hello world") for _ in range(5)]) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not g2p.overlap and len(g2p.seen) == 20


def test_one_sql_rule_and_the_review_corrections_hold():
    # bare SQL and generic dialects: "sequel"; products with a published letter name keep it
    for generic in ("sql", "nosql", "plsql", "pl/sql", "t-sql"):
        assert LEXICON[generic].endswith("sˈikwəl"), generic
    for product in ("mysql", "postgresql", "sqlite"):
        assert "skjˌuˈɛl" in LEXICON[product], product
    assert LEXICON["nginx"] == "ˈɛnʤɪnˌɛks"
    for term, ps in {**LEXICON, **EXACT}.items():   # no doubled-letter typos (recloser had "kk")
        assert "kk" not in ps and "ˈˈ" not in ps, term


@pytest.mark.parametrize("module", ["phonemizer", "espeakng_loader", "phonemizer.backend.espeak.wrapper",
                                    "piper_phonemize", "pykakasi"])
def test_the_voice_refuses_to_start_if_gpl_speech_code_is_loaded_in_the_process(monkeypatch, module):
    import types
    monkeypatch.setitem(sys.modules, module, types.ModuleType(module))
    with pytest.raises(VoiceSetupError, match="GPL"):
        Phonemizer(FakeG2P())
