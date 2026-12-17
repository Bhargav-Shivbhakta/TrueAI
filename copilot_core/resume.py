"""Resume -> structured, editable profile."""

import base64
from pathlib import Path

PROFILE_SCHEMA = """{
  "name": "", "headline": "", "location": "", "links": {"github": "", "linkedin": "", "portfolio": ""},
  "summary": "2-3 sentences in the candidate's own framing",
  "education": [{"school": "", "degree": "", "field": "", "start": "", "end": "", "highlights": []}],
  "experience": [{"company": "", "title": "", "start": "", "end": "", "location": "",
                  "bullets": [], "skills_used": [], "metrics": []}],
  "projects": [{"name": "", "description": "", "stack": [], "links": [], "metrics": []}],
  "skills": {"languages": [], "frameworks": [], "tools": [], "cloud": [], "other": []},
  "certifications": [], "awards": [], "publications": [],
  "github_username": ""
}"""

SYSTEM = (
    "You extract a candidate profile from a resume for an interview-preparation tool. "
    "Copy facts exactly as written: names, dates, numbers, technologies. "
    "Never add, infer or embellish anything that is not on the resume; leave fields empty instead. "
    f"Use exactly this JSON shape:\n{PROFILE_SCHEMA}"
)


def resume_content(path: Path) -> list:
    """Turn a resume file into Claude content blocks."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        data = base64.standard_b64encode(path.read_bytes()).decode()
        return [{"type": "document",
                 "source": {"type": "base64", "media_type": "application/pdf", "data": data}}]
    if suffix == ".docx":
        import docx
        doc = docx.Document(str(path))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return [{"type": "text", "text": "\n".join(parts)}]
    if suffix in {".txt", ".md"}:
        return [{"type": "text", "text": path.read_text(encoding="utf-8", errors="replace")}]
    raise ValueError(f"Unsupported resume format: {suffix} (use PDF, DOCX, TXT or MD)")


def parse_resume(llm, path: Path) -> dict:
    content = resume_content(path) + [{"type": "text", "text": "Extract the profile from this resume."}]
    profile = llm.complete_json(SYSTEM, content)
    profile["source_file"] = Path(path).name
    profile["confirmed_by_user"] = False
    return profile
