import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from copilot_core import config
from copilot_core.cards import generate_card, render_card, match_resume_project, card_id
from copilot_core.github_ingest import (GitHubClient, fetch_local, parse_repo_url, score_path,
                                        select_files)
from copilot_core.llm import LLM, LLMError, extract_json
from copilot_core.resume import parse_resume, resume_content
from copilot_core.store import ProfileStore


# ---------- fakes ----------
class FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        text = self.replies.pop(0)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=500))


def fake_llm(*replies):
    client = SimpleNamespace(messages=FakeMessages(replies))
    return LLM(client=client, model="test-model"), client.messages


class FakeResp:
    def __init__(self, status=200, data=None, content=b"", headers=None):
        self.status_code, self._data, self.content, self.headers = status, data, content, headers or {}

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for path, text in files.items():
            z.writestr(f"me-proj-abc123/{path}", text)
    return buf.getvalue()


class FakeSession:
    def __init__(self, files):
        self.headers = {}
        self.zip = make_zip(files)
        self.urls = []

    def get(self, url, params=None, timeout=None):
        self.urls.append(url)
        base = "https://api.github.com/repos/me/proj"
        if url == base:
            return FakeResp(data={"full_name": "me/proj", "default_branch": "main",
                                  "html_url": "https://github.com/me/proj", "description": "A demo",
                                  "stargazers_count": 3})
        if url.endswith("/zipball/main"):
            return FakeResp(content=self.zip)
        if url.endswith("/languages"):
            return FakeResp(data={"Python": 1200})
        if url.endswith("/commits"):
            return FakeResp(data=[{"sha": "s1", "commit": {"message": "Add caching layer\n\nbody",
                                                           "author": {"date": "2026-03-01T00:00:00Z"}}}])
        if url.endswith("/commits/s1"):
            return FakeResp(data={"files": [{"filename": "src/cache.py"}]})
        return FakeResp(status=404)


REPO_FILES = {
    "README.md": "# Proj\nA fast API with caching. p95 latency 40ms.",
    "requirements.txt": "fastapi\nredis",
    "src/main.py": "from fastapi import FastAPI\napp = FastAPI()",
    "src/cache.py": "import redis\n# my cache",
    "src/util.py": "def f(): pass",
    "node_modules/junk.js": "x",
    "package-lock.json": "{}",
    "logo.png": "\x89PNG",
    "tests/test_main.py": "def test(): pass",
}

CARD_JSON = json.dumps({
    "name": "Proj", "one_liner": "A FastAPI service with a Redis cache",
    "problem": "slow API", "stack": {"languages": ["Python"], "frameworks": ["FastAPI"]},
    "architecture": "API + cache", "components": [],
    "candidate_role": "Built the caching layer",
    "candidate_contributions": [{"claim": "built the Redis caching layer", "evidence": "commit s1"}],
    "hard_problems": [{"problem": "cache invalidation", "solution": "TTL + write-through", "evidence": "src/cache.py"}],
    "design_decisions": [], "metrics": [{"metric": "p95 latency", "value": "40ms", "source": "README"},
                                        {"metric": "users", "value": "?", "source": "unknown"}],
    "limitations_and_next_steps": [], "likely_questions": [],
    "needs_confirmation": ["How many users?"],
})


# ---------- llm ----------
def test_extract_json_handles_fences_and_prose():
    assert extract_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here: {"a": {"b": 2}} done') == {"a": {"b": 2}}
    with pytest.raises(LLMError):
        extract_json("no json here")


def test_complete_json_retries_once_then_tracks_usage():
    llm, msgs = fake_llm("oops not json", '{"ok": true}')
    assert llm.complete_json("sys", [{"type": "text", "text": "hi"}]) == {"ok": True}
    assert len(msgs.calls) == 2
    assert llm.usage["input_tokens"] == 2000


# ---------- resume ----------
def test_resume_content_formats(tmp_path):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    block = resume_content(pdf)[0]
    assert block["type"] == "document" and block["source"]["media_type"] == "application/pdf"

    import docx
    d = docx.Document()
    d.add_paragraph("Jane Doe - Software Engineer")
    d.save(tmp_path / "r.docx")
    assert "Jane Doe" in resume_content(tmp_path / "r.docx")[0]["text"]

    with pytest.raises(ValueError):
        resume_content(tmp_path / "r.xls")


def test_parse_resume_marks_unconfirmed(tmp_path):
    f = tmp_path / "r.txt"
    f.write_text("Jane Doe")
    llm, msgs = fake_llm('{"name": "Jane Doe", "projects": [{"name": "Proj"}]}')
    profile = parse_resume(llm, f)
    assert profile["name"] == "Jane Doe" and profile["confirmed_by_user"] is False
    assert "Never add, infer or embellish" in msgs.calls[0]["system"]


# ---------- github ----------
def test_parse_repo_url():
    assert parse_repo_url("https://github.com/me/proj.git") == ("me", "proj")
    assert parse_repo_url("github.com/me/proj/tree/main") == ("me", "proj")
    with pytest.raises(ValueError):
        parse_repo_url("https://gitlab.com/me/proj")


def test_scoring_priorities():
    assert score_path("node_modules/x.js", set()) == 0
    assert score_path("package-lock.json", set()) == 0
    assert score_path("logo.png", set()) == 0
    assert score_path("README.md", set()) > score_path("requirements.txt", set()) > score_path("src/util.py", set())
    assert score_path("src/main.py", set()) > score_path("src/util.py", set())
    assert score_path("src/util.py", {"src/util.py"}) > score_path("src/main.py", set())  # user's own work first
    assert score_path("tests/test_main.py", set()) < score_path("src/util.py", set())


def test_select_files_respects_budget():
    paths = [("README.md", 100), ("src/main.py", 500), ("src/util.py", 500)]
    chosen, skipped = select_files(paths, set(), budget=650)
    assert chosen == ["README.md", "src/main.py"] and skipped == 1


def test_github_fetch_uses_zip_and_finds_user_commits():
    session = FakeSession(REPO_FILES)
    bundle = GitHubClient(session=session).fetch("https://github.com/me/proj", github_user="me")
    assert "README.md" in bundle.files and "src/cache.py" in bundle.files
    assert "node_modules/junk.js" not in bundle.files and "logo.png" not in bundle.files
    assert bundle.user_commits[0]["files"] == ["src/cache.py"]
    assert not any("/contents/" in u for u in session.urls)  # no per-file requests
    prompt = bundle.to_prompt()
    assert "Add caching layer" in prompt and "### src/cache.py" in prompt


def test_fetch_local(tmp_path):
    for p, t in REPO_FILES.items():
        f = tmp_path / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(t, encoding="utf-8")
    bundle = fetch_local(tmp_path, "Proj")
    assert "src/main.py" in bundle.files and "node_modules/junk.js" not in bundle.files


def test_large_file_is_clipped(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "MAX_FILE_CHARS", 100)
    (tmp_path / "main.py").write_text("a" * 500)
    text = fetch_local(tmp_path).files["main.py"]
    assert "omitted" in text and len(text) < 200


# ---------- cards + store ----------
def test_generate_card_caches_repo_and_keeps_provenance():
    bundle = GitHubClient(session=FakeSession(REPO_FILES)).fetch("https://github.com/me/proj", github_user="me")
    llm, msgs = fake_llm(CARD_JSON)
    card = generate_card(llm, bundle, {"name": "Jane", "projects": [{"name": "Proj"}]})
    assert card["id"] == "proj" and card["confirmed_by_user"] is False
    assert card["source"]["candidate_commits"] == 1
    first_block = msgs.calls[0]["messages"][0]["content"][0]
    assert first_block["cache_control"] == {"type": "ephemeral"}
    assert "Never invent metrics" in msgs.calls[0]["system"]


def test_render_card_hides_unknown_metrics():
    text = render_card(json.loads(CARD_JSON))
    assert "p95 latency = 40ms" in text and "users = ?" not in text
    assert "Not yet confirmed" in text


def test_match_resume_project():
    profile = {"projects": [{"name": "Proj"}, {"name": "Other"}]}
    assert match_resume_project(profile, "me/proj")["name"] == "Proj"
    assert match_resume_project(profile, "me/zzz") == {}
    assert card_id("My Cool App!") == "my-cool-app"


def test_store_roundtrip_confirm_context_delete(tmp_path):
    store = ProfileStore(tmp_path / "data")
    store.save_profile({"name": "Jane", "experience": [{"title": "SWE", "company": "Acme", "bullets": ["shipped X"]}]})
    store.save_card(json.loads(CARD_JSON) | {"id": "proj", "confirmed_by_user": False})
    store.confirm()
    store.confirm("proj")
    assert store.load_profile()["confirmed_by_user"] is True
    assert store.load_cards()[0]["confirmed_by_user"] is True
    ctx = store.context(job="Backend engineer at Intuit")
    assert "Jane" in ctx and "SWE at Acme" in ctx and "Project: Proj" in ctx and "Target job" in ctx
    assert "Not yet confirmed" not in ctx
    store.delete_all()
    assert not (tmp_path / "data").exists()


def test_cli_show_and_confirm(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "d")
    from copilot_core import cli
    store = ProfileStore(tmp_path / "d")
    store.save_card(json.loads(CARD_JSON) | {"id": "proj", "confirmed_by_user": False})
    cli.main(["confirm", "proj"])
    cli.main(["show"])
    out = capsys.readouterr().out
    assert "card proj" in out and "confirmed: True" in out
