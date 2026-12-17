"""Answer modes: the detector's grounding, the tense rule's claim checker, and the candidate's views."""

from types import SimpleNamespace

import pytest

from live.answerer import STYLE_GUIDE, Answerer, unsourced_claims, views_block
from live.detector import GROUNDINGS, QuestionDetector, guess_grounding


@pytest.mark.parametrize("text,want", [
    ("Design a rate limiter for a payments API.", "knowledge"),
    ("What's the difference between a left join and an inner join?", "knowledge"),
    ("How do you calculate a patient's BMI?", "knowledge"),
    ("How would you handle a teammate who keeps missing deadlines?", "hypothetical"),
    ("If you found a coworker had falsified a chart, what would you do?", "hypothetical"),
    ("Imagine the client hates the first draft. What next?", "hypothetical"),
    ("Why do you want to work here?", "views"),
    ("Are you comfortable working nights?", "views"),
    ("Are you authorized to work in the US?", "views"),
    ("Tell me about a time you disagreed with your manager.", "experience"),
    ("Have you fine-tuned a language model before?", "experience"),
    ("What was the biggest incident you were part of?", "experience"),
    ("How many servers did you look after?", "experience"),
    ("Tell me about yourself.", "experience"),
])
def test_grounding_examples(text, want):
    assert guess_grounding(text) == want


def test_llm_cannot_loosen_an_experience_question():
    class SaysKnowledge:
        def complete_json(self, system, content, max_tokens=150, retries=0):
            return {"is_question": True, "type": "technical", "grounding": "knowledge", "question": "x"}

    det = QuestionDetector(llm=SaysKnowledge()).detect("Have you used Kubernetes in production?")
    assert det.grounding == "experience"


def test_llm_grounding_used_when_valid_and_safe():
    class SaysViews:
        def complete_json(self, system, content, max_tokens=150, retries=0):
            return {"is_question": True, "type": "other", "grounding": "views", "question": "q"}

    det = QuestionDetector(llm=SaysViews()).detect("What draws you to this kind of work?")
    assert det.grounding == "views" and det.used_llm


def test_llm_bad_grounding_falls_back():
    class SaysNonsense:
        def complete_json(self, system, content, max_tokens=150, retries=0):
            return {"is_question": True, "type": "technical", "grounding": "banana", "question": "q"}

    det = QuestionDetector(llm=SaysNonsense()).detect("Explain how DNS works.")
    assert det.grounding in GROUNDINGS and det.grounding == "knowledge"


def test_unsourced_claims_catches_invented_past():
    answer = "\n".join([
        "- I built the cache layer for the orders API [Project: Cache Service]",
        "- At my last job we handled 50k requests a second",
        "- I'd start by load-testing to find the real number [Approach]",
        "- Write-through trades write latency for fresh reads [General knowledge]",
        "- Not in your profile: requests per second.",
        "- I've led a team of five engineers",
    ])
    bad = unsourced_claims(answer)
    assert bad == ["At my last job we handled 50k requests a second", "I've led a team of five engineers"]


def test_unsourced_claims_allows_would_and_sourced_lines():
    ok = "- I would ask them one on one first [Approach]\n- I led the migration [Experience: Acme]"
    assert unsourced_claims(ok) == []


def test_views_block():
    assert views_block({}) == ""
    assert views_block({"why this job": "  "}) == ""
    block = views_block({"why this job": "I like payments", "strengths": "finding slow code"})
    assert block.startswith("# The candidate's own views")
    assert "- why this job: I like payments" in block and "- strengths: finding slow code" in block


def test_style_guide_has_the_tense_rule_and_every_grounding():
    assert "The tense rule" in STYLE_GUIDE
    for g in GROUNDINGS:
        assert f"- {g}:" in STYLE_GUIDE
    for tag in ("[General knowledge]", "[Approach]", "[Your views]", "[Honest answer]"):
        assert tag in STYLE_GUIDE


def test_answerer_sends_the_grounding():
    _, content = Answerer(SimpleNamespace(), "ctx").build("Why here?", "other", [], grounding="views")
    assert "Grounding: views" in content[-1]["text"]


def test_session_records_grounding_and_unsourced(tmp_path):
    from live.consent import ConsentLog
    from live.events import INTERVIEWER, Utterance
    from live.session import LiveSession

    class Det:
        def detect(self, text, recent):
            return SimpleNamespace(is_question=True, question=text, qtype="behavioral", grounding="experience")

    class Ans:
        def stream(self, question, qtype, recent, grounding="experience"):
            assert grounding == "experience"
            yield "- At my last job we shipped weekly\n"

    log = ConsentLog(tmp_path / "c.jsonl")
    s = LiveSession(detector=Det(), answerer=Ans(), consent_log=log)
    log.record(s.session_id, True)
    rec = s.handle_utterance(Utterance(INTERVIEWER, "How often did you ship?", 0, 1))
    assert rec.grounding == "experience"
    assert rec.unsourced == ["At my last job we shipped weekly"]


def test_rules_alone_still_work_without_a_model():
    from live.detector import rule_grounding
    assert rule_grounding("Tell me about a time you failed.") == "experience"
    assert rule_grounding("Why do you want to work here?") == "views"


def test_shipped_model_loads_and_reports_its_own_score():
    from live.grounding_model import GroundingModel
    m = GroundingModel.load()
    assert m is not None, "live/grounding_model.json is missing: run python eval/train_grounding.py"
    assert m.meta["cv"].startswith("5 folds")
    assert m.meta["cv_recall"]["experience"] >= 0.96
    p = m.proba("Is your NREMT certification current?")
    assert abs(sum(p.values()) - 1) < 1e-6
    assert m.predict("Is your NREMT certification current?") == "experience"


def test_numpy_model_matches_scikit_learn_terms():
    pytest.importorskip("sklearn")
    from sklearn.feature_extraction.text import TfidfVectorizer

    from live.grounding_model import WORD_PATTERN, char_terms, word_terms
    text = "How would you  size a header over a 6-foot opening?"
    w = TfidfVectorizer(ngram_range=(1, 2), token_pattern=WORD_PATTERN).build_analyzer()
    c = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).build_analyzer()
    assert word_terms(text) == w(text)
    assert char_terms(text) == c(text)
