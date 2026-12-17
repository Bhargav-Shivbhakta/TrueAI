"""Profile, projects, the job and the user's own views. Everything is read from and written to the local store."""

import base64
import binascii
import tempfile
from pathlib import Path

from copilot_core import config

from .protocol import BridgeError
from .service import Bridge, require

YES_NO = ["Yes", "Partly", "No"]
ASK_PREFIX = ("did ", "do ", "does ", "were ", "was ", "are ", "is ", "have ", "has ", "can ", "could ")
RESUME_SUFFIXES = {".pdf", ".docx", ".txt", ".md"}


def _period(start: str, end: str) -> str:
    if start and end:
        return f"{start} to {end}"
    return start or end or ""


def profile_view(p: dict) -> dict:
    if not p:
        return {"exists": False}
    skills = [s for group in (p.get("skills") or {}).values() for s in group] if isinstance(
        p.get("skills"), dict) else list(p.get("skills") or [])
    return {"exists": True, "name": p.get("name", ""), "headline": p.get("headline", ""),
            "source_file": p.get("source_file", ""), "confirmed": bool(p.get("confirmed_by_user")),
            "experience": [{"period": _period(e.get("start", ""), e.get("end", "")),
                            "title": ", ".join(x for x in (e.get("title"), e.get("company")) if x),
                            "bullets": e.get("bullets", [])} for e in p.get("experience", [])],
            "education": [{"period": e.get("end") or e.get("start", ""),
                           "title": ", ".join(x for x in (" ".join(y for y in (e.get("degree"), e.get("field")) if y),
                                                          e.get("school")) if x)} for e in p.get("education", [])],
            "skills": skills}


def _need(item) -> dict:
    """A thing the card could not find. Cards from the engine hold plain questions; richer entries may add choices."""
    if isinstance(item, str):
        item = {"question": item}
    q = item.get("question", "")
    options = item.get("options") or (YES_NO if q.lower().startswith(ASK_PREFIX) else None)
    return {"question": q, "hint": item.get("hint", ""), "placeholder": item.get("placeholder", ""),
            "options": options}


def project_view(card: dict) -> dict:
    answers = card.get("user_answers", {})
    needs = [{**_need(n), "answer": answers.get(_need(n)["question"], "")} for n in card.get("needs_confirmation", [])]
    stack = [x for group in (card.get("stack") or {}).values() for x in group]
    src = card.get("source", {})
    fs = card.get("fact_sources", {})
    facts = []
    if stack:
        facts.append({"src": fs.get("stack", "Code and configs"), "label": "Built with", "text": ", ".join(stack)})
    if card.get("candidate_role") and card["candidate_role"].lower() != "unknown":
        facts.append({"src": fs.get("role", "Your commits" if src.get("candidate_commits") else "Needs your check"),
                      "label": "Your part", "text": card["candidate_role"]})
    for h in card.get("hard_problems", []):
        text = f"{h.get('problem', '').rstrip('.')}. {h.get('solution', '')}"
        facts.append({"src": h.get("evidence", ""), "label": "", "text": text})
    for d in card.get("design_decisions", []):
        facts.append({"src": "Design decision", "label": "", "text": d.get("why") or d.get("decision", "")})
    for m in card.get("metrics", []):
        if m.get("source") != "unknown":
            facts.append({"src": m.get("source", ""), "label": "", "text": f"{m.get('metric')}: {m.get('value')}"})
    unanswered = sum(1 for n in needs if not n["answer"])
    if card.get("confirmed_by_user"):
        status = "Confirmed"
    elif needs:
        status = f"{len(needs)} thing{'s' if len(needs) != 1 else ''} to confirm"
    else:
        status = "Ready to confirm"
    read = ""
    if src.get("repo"):
        read = (f"Read from {src['repo']}: {src.get('files_read', 0)} files and "
                f"{src.get('candidate_commits', 0)} of your commits.")
    return {"id": card["id"], "name": card.get("name", card["id"]), "one_liner": card.get("one_liner", ""),
            "read_line": read, "status": status, "confirmed": bool(card.get("confirmed_by_user")),
            "needs_count": len(needs), "unanswered": unanswered, "facts": facts, "needs": needs,
            "questions": [q.get("question", "") for q in card.get("likely_questions", [])]}


def register(b: Bridge) -> None:
    def card_or_404(cid: str) -> dict:
        path = b.store.card_path(cid)
        if not path.exists() or path.parent != b.store.cards_dir:
            raise BridgeError("not_found", "That project isn't here any more. Go back to the list.")
        import json
        return json.loads(path.read_text(encoding="utf-8"))

    def profile_get(_p):
        return profile_view(b.store.load_profile())

    def profile_update(p):
        prof = b.store.load_profile()
        if not prof:
            raise BridgeError("no_profile", "Add your resume first.")
        for k in ("name", "headline"):
            if isinstance(p.get(k), str):
                prof[k] = p[k].strip()
        skill = (p.get("add_skill") or "").strip()
        if skill:
            sk = prof.setdefault("skills", {})
            if isinstance(sk, dict):
                sk.setdefault("other", [])
                if skill.lower() not in [s.lower() for g in sk.values() for s in g]:
                    sk["other"].append(skill)
        prof["confirmed_by_user"] = False   # edited after review: ask again
        b.store.save_profile(prof)
        return profile_view(prof)

    def profile_confirm(_p):
        if not b.store.load_profile():
            raise BridgeError("no_profile", "Add your resume first.")
        b.store.confirm(None)
        return profile_view(b.store.load_profile())

    def profile_import(p):
        name = Path(require(p, "name")).name
        suffix = Path(name).suffix.lower()
        if suffix not in RESUME_SUFFIXES:
            raise BridgeError("invalid_input", "TrueAI reads PDF, Word (.docx), text and Markdown resumes. "
                              "Pick one of those.")
        try:
            data = base64.b64decode(require(p, "data_b64"), validate=True)
        except (binascii.Error, ValueError):
            raise BridgeError("invalid_input", "That file didn't arrive intact. Pick it again.") from None
        if not data or len(data) > config.UPLOAD_MAX_BYTES:
            raise BridgeError("invalid_input", "That file is empty or over 25 MB. Pick another resume.")
        with tempfile.TemporaryDirectory(prefix="trueai-resume-") as tmp:
            path = Path(tmp) / name
            path.write_bytes(data)
            profile = b.engine.import_resume(path)
        profile["source_file"] = name
        b.store.save_profile(profile)
        return profile_view(profile)

    def projects_list(_p):
        return {"projects": [project_view(c) for c in b.store.load_cards()]}

    def projects_get(p):
        return project_view(card_or_404(require(p, "id")))

    def projects_answer(p):
        card = card_or_404(require(p, "id"))
        answers = require(p, "answers", dict)
        known = {_need(n)["question"] for n in card.get("needs_confirmation", [])}
        card.setdefault("user_answers", {}).update({q: str(a).strip() for q, a in answers.items() if q in known})
        b.store.save_card(card)
        return project_view(card)

    def projects_confirm(p):
        card = card_or_404(require(p, "id"))
        answered = {q: a for q, a in card.get("user_answers", {}).items() if a}
        metrics = card.setdefault("metrics", [])
        have = {m.get("metric") for m in metrics}
        for q, a in answered.items():   # what the user typed becomes a fact with source "you"
            if q not in have:
                metrics.append({"metric": q, "value": a, "source": "you"})
        card["needs_confirmation"] = [n for n in card.get("needs_confirmation", [])
                                      if _need(n)["question"] not in answered]
        card["confirmed_by_user"] = True
        b.store.save_card(card)
        return project_view(card)

    def projects_update(p):
        card = card_or_404(require(p, "id"))
        for key in ("one_liner", "candidate_role"):
            if isinstance(p.get(key), str) and p[key].strip():
                card[key] = p[key].strip()
        card["confirmed_by_user"] = False   # changed after review: ask again
        b.store.save_card(card)
        return project_view(card)

    def projects_add(p):
        source = require(p, "source").strip()
        profile = b.store.load_profile()
        card = b.engine.import_project(source, profile)
        b.store.save_card(card)
        return project_view(card)

    def job_get(_p):
        return b.data.job()

    def job_save(p):
        return b.data.save_job(require(p, "title"), p.get("description") if isinstance(p.get("description"), str)
                               else None, p.get("views") if isinstance(p.get("views"), dict) else {})

    b.methods.update({
        "profile.get": profile_get, "profile.update": profile_update, "profile.confirm": profile_confirm,
        "profile.import_resume": profile_import, "projects.list": projects_list, "projects.get": projects_get,
        "projects.answer": projects_answer, "projects.confirm": projects_confirm, "projects.add": projects_add,
        "projects.update": projects_update,
        "job.get": job_get, "job.save": job_save})
