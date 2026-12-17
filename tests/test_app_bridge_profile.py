import base64

from app_bridge.handlers_profile import project_view
from tests._bridge_helpers import error_code, make_bridge


def test_profile_view_matches_the_screen(tmp_path):
    b, _ = make_bridge(tmp_path)
    p = b.call("profile.get", {})
    assert p["name"] == "Alex Rivera" and p["experience"][0]["period"] == "Jun 2023 to Sep 2023"
    assert p["experience"][0]["title"] == "Software Engineer Intern, Acme"
    assert p["education"][0] == {"period": "Expected May 2027", "title": "MS Computer Science, State University"}
    assert "Redis" in p["skills"] and p["source_file"] == "alex_resume.pdf"


def test_empty_profile_and_errors(tmp_path):
    b, _ = make_bridge(tmp_path, seed=False)
    assert b.call("profile.get", {}) == {"exists": False}
    assert error_code(b, "profile.update", {"name": "x"}) == "no_profile"
    assert error_code(b, "profile.confirm") == "no_profile"
    assert b.call("projects.list", {}) == {"projects": []}
    assert error_code(b, "projects.get", {"id": "nope"}) == "not_found"
    assert error_code(b, "projects.get", {"id": "../profile"}) == "not_found"


def test_profile_edit_unconfirms_and_confirm_sticks(tmp_path):
    b, _ = make_bridge(tmp_path)
    b.call("profile.confirm", {})
    assert b.call("profile.get", {})["confirmed"] is True
    out = b.call("profile.update", {"name": " Alex R ", "headline": "Backend", "add_skill": "Go"})
    assert out["name"] == "Alex R" and "Go" in out["skills"] and out["confirmed"] is False
    b.call("profile.update", {"add_skill": "go"})   # no duplicate, any case
    assert b.call("profile.get", {})["skills"].count("Go") == 1


def test_import_resume_validates_the_file(tmp_path):
    b, _ = make_bridge(tmp_path, seed=False)
    good = base64.b64encode(b"Alex Rivera resume").decode()
    assert error_code(b, "profile.import_resume", {"name": "x.exe", "data_b64": good}) == "invalid_input"
    assert error_code(b, "profile.import_resume", {"name": "r.pdf", "data_b64": "***"}) == "invalid_input"
    assert error_code(b, "profile.import_resume", {"name": "r.pdf", "data_b64": ""}) == "invalid_input"
    out = b.call("profile.import_resume", {"name": "../../r.pdf", "data_b64": good})
    assert out["exists"] and out["source_file"] == "r.pdf" and b.store.load_profile()["name"] == "Alex Rivera"


def test_project_view_needs_and_choices(tmp_path):
    b, _ = make_bridge(tmp_path)
    v = b.call("projects.get", {"id": "course-scheduler"})
    assert v["status"] == "2 things to confirm" and v["needs"][0]["placeholder"].startswith("For example")
    assert v["needs"][1]["options"] == ["Yes, all of it", "Part of it", "No, a teammate did"]
    assert v["facts"][0] == {"src": "package.json, Dockerfile", "label": "Built with",
                             "text": "Python, TypeScript, React, FastAPI, Docker, PostgreSQL"}
    assert v["read_line"].startswith("Read from github.com/alex/course-scheduler: 46 files and 31")
    plain = project_view({"id": "x", "name": "X", "needs_confirmation": ["Did you lead it?", "How many users?"]})
    assert plain["needs"][0]["options"] == ["Yes", "Partly", "No"] and plain["needs"][1]["options"] is None
    assert plain["facts"] == [] and plain["status"] == "2 things to confirm"
    assert project_view({"id": "y", "name": "Y"})["status"] == "Ready to confirm"


def test_answers_become_facts_only_on_confirm(tmp_path):
    b, _ = make_bridge(tmp_path)
    b.call("projects.answer", {"id": "course-scheduler", "answers": {
        "How many people used it?": " 30 professors ", "not a question on the card": "ignored"}})
    card = b.store.load_cards()[1]
    assert card["user_answers"] == {"How many people used it?": "30 professors"} and not card["confirmed_by_user"]
    out = b.call("projects.confirm", {"id": "course-scheduler"})
    assert out["confirmed"] and out["needs_count"] == 1   # the unanswered one stays flagged, never guessed
    saved = next(c for c in b.store.load_cards() if c["id"] == "course-scheduler")
    assert {"metric": "How many people used it?", "value": "30 professors", "source": "you"} in saved["metrics"]
    assert "30 professors" in b.store.context()


def test_add_project_and_job(tmp_path):
    b, _ = make_bridge(tmp_path)
    out = b.call("projects.add", {"source": "https://github.com/alex/new-thing"})
    assert out["name"] == "New Thing" and out["confirmed"] is False
    job = b.call("job.save", {"title": "SRE, Acme", "views": {"why_job": "reliability"}})
    assert job["title"] == "SRE, Acme" and job["views"][0]["text"] == "reliability"
    assert b.call("job.get", {})["description_lines"] == 41   # description kept when not sent
    assert error_code(b, "job.save", {"title": " "}) == "invalid_input"


def test_editing_a_project_asks_for_confirmation_again(tmp_path):
    b, _ = make_bridge(tmp_path)
    out = b.call("projects.update", {"id": "cache-service", "one_liner": " A cache. ", "candidate_role": "I wrote it"})
    assert out["one_liner"] == "A cache." and out["confirmed"] is False
    assert out["facts"][1]["text"] == "I wrote it"
    assert error_code(b, "projects.update", {"id": "nope"}) == "not_found"
