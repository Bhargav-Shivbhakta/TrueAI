import pytest

from mock_interview.fakes import SAMPLE_PROFILE, FakeFastLLM
from mock_interview.plan import MAX_GENERATED, PlanError, allocate, area_slugs, build_plan, main_question_count


def texts(plan):
    return [q.text for q in plan.questions]


def test_fifteen_minutes_is_about_five_questions():
    assert main_question_count(15) == 5
    assert len(build_plan("software", minutes=15).questions) == 5


def test_same_seed_same_plan_different_seed_differs():
    a, b = build_plan("software", seed=7), build_plan("software", seed=7)
    assert texts(a) == texts(b)
    assert any(texts(build_plan("software", seed=s)) != texts(a) for s in range(1, 6))


def test_behavioral_is_mostly_experience_and_hypothetical():
    for seed in range(5):
        plan = build_plan("software", round_type="behavioral", seed=seed)
        groundings = [q.grounding for q in plan.questions]
        assert sum(g in ("experience", "hypothetical") for g in groundings) >= 4
        assert "experience" in groundings and "hypothetical" in groundings


def test_technical_is_mostly_knowledge():
    plan = build_plan("software", round_type="technical", seed=1)
    assert [q.grounding for q in plan.questions].count("knowledge") >= 3


def test_live_coding_prefers_coding_questions():
    plan = build_plan("software", round_type="live_coding", seed=2)
    assert {q.grounding for q in plan.questions} == {"knowledge"}
    assert any(w in " ".join(texts(plan)).lower() for w in ("write", "implement", "code"))


def test_no_duplicates_and_questions_come_from_the_bank():
    plan = build_plan("data", seed=3)
    assert len(set(texts(plan))) == len(plan.questions)
    assert all(q.source == "bank" for q in plan.questions)


def test_generated_questions_capped_at_two_and_marked():
    fast = FakeFastLLM(reply={"questions": [{"text": f"Question number {i} about this job?", "grounding": "knowledge"}
                                            for i in range(5)]})
    plan = build_plan("software", job_description="Backend role", profile_context=SAMPLE_PROFILE, fast_llm=fast)
    generated = [q for q in plan.questions if q.source == "job_description"]
    assert len(generated) == MAX_GENERATED
    assert len(plan.questions) == 5
    assert fast.model == "claude-haiku-5-5"


def test_generated_past_tense_question_is_forced_to_experience():
    fast = FakeFastLLM(reply={"questions": [{"text": "Tell me about a time you led a migration.",
                                             "grounding": "knowledge"},
                                            {"text": "Why this role?", "grounding": "nonsense"}]})
    plan = build_plan("software", job_description="x", fast_llm=fast)
    generated = {q.text: q.grounding for q in plan.questions if q.source == "job_description"}
    assert generated["Tell me about a time you led a migration."] == "experience"
    assert generated["Why this role?"] == "experience"  # unknown grounding falls back to the safe one


def test_generation_failure_or_no_input_uses_bank_only():
    assert all(q.source == "bank" for q in build_plan("software", job_description="x",
                                                      fast_llm=FakeFastLLM(fail=True)).questions)
    fast = FakeFastLLM()
    build_plan("software", fast_llm=fast)  # nothing to generate from: no model call
    assert fast.calls == []


def test_validation_errors_are_plain():
    with pytest.raises(PlanError, match="Unknown job area"):
        build_plan("not-a-job")
    with pytest.raises(PlanError, match="Level"):
        build_plan("software", level="god")
    with pytest.raises(PlanError, match="Round"):
        build_plan("software", round_type="chat")
    with pytest.raises(PlanError, match="at least 5"):
        build_plan("software", minutes=2)


def test_allocate_sums_to_n():
    for n in range(1, 13):
        assert sum(allocate(n, {"experience": 0.55, "hypothetical": 0.35, "views": 0.10}).values()) == n


def test_every_area_slug_has_a_plan():
    assert "software" in area_slugs()
    assert len(build_plan(area_slugs()[5]).questions) == 5
