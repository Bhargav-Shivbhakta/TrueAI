"""Read a GitHub repo (or a local folder) into a size-limited bundle for the model.

The bundle keeps what an interviewer would ask about: what it is (README, docs),
how it's built (manifests, configs, entry points, core source), and what THIS
user did (their own commits and the files they touched).
"""

import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import requests

from . import config

SKIP_DIRS = {"node_modules", "dist", "build", ".git", "vendor", "venv", ".venv", "__pycache__",
             ".next", "target", "out", "coverage", ".idea", ".vscode", "bin", "obj", "Pods"}
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".pdf", ".zip", ".gz", ".tar", ".jar",
            ".exe", ".dll", ".so", ".dylib", ".woff", ".woff2", ".ttf", ".mp4", ".mp3", ".wav",
            ".lock", ".min.js", ".map", ".pyc", ".class", ".o", ".bin", ".pt", ".onnx", ".h5",
            ".pkl", ".parquet", ".csv", ".ipynb_checkpoints"}
SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Cargo.lock",
              "composer.lock", "Gemfile.lock", "go.sum"}
MANIFESTS = {"package.json", "requirements.txt", "pyproject.toml", "setup.py", "go.mod", "Cargo.toml",
             "pom.xml", "build.gradle", "build.gradle.kts", "Gemfile", "composer.json", "Dockerfile",
             "docker-compose.yml", "docker-compose.yaml", "Makefile", "serverless.yml", "app.json",
             "tsconfig.json", "vite.config.ts", "next.config.js", "environment.yml"}
ENTRY_STEMS = {"main", "app", "index", "server", "cli", "__main__", "manage", "api", "routes",
               "model", "models", "train", "pipeline", "handler"}
SOURCE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt", ".swift", ".c",
              ".cpp", ".h", ".hpp", ".cs", ".rb", ".php", ".scala", ".sql", ".r", ".m", ".dart",
              ".vue", ".svelte", ".sh", ".yaml", ".yml", ".toml", ".ipynb", ".md"}


@dataclass
class RepoBundle:
    name: str
    url: str = ""
    description: str = ""
    languages: dict = field(default_factory=dict)
    tree: list = field(default_factory=list)          # all paths (for structure)
    files: dict = field(default_factory=dict)         # path -> text (selected)
    user_commits: list = field(default_factory=list)  # {"message", "date", "files"}
    stars: int = 0
    skipped_for_budget: int = 0

    def to_prompt(self) -> str:
        parts = [f"# Repository: {self.name}", f"URL: {self.url}" if self.url else "",
                 f"Description: {self.description}" if self.description else "",
                 f"Languages (bytes): {self.languages}" if self.languages else "",
                 "## File tree (truncated)", "\n".join(self.tree[:400])]
        if self.user_commits:
            parts.append("## Commits by the candidate (most recent first)")
            for c in self.user_commits[:80]:
                touched = ", ".join(c.get("files", [])[:8])
                parts.append(f"- {c.get('date', '')[:10]} {c['message'].splitlines()[0]}"
                             + (f"  [files: {touched}]" if touched else ""))
        parts.append("## Selected files")
        for path, text in self.files.items():
            parts.append(f"\n### {path}\n```\n{text}\n```")
        return "\n".join(p for p in parts if p)


def parse_repo_url(url: str):
    m = re.match(r"(?:https?://)?(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+)", url.strip())
    if not m:
        raise ValueError(f"Not a GitHub repo URL: {url}")
    return m.group(1), m.group(2).removesuffix(".git")


def _skip(path: str) -> bool:
    parts = path.split("/")
    name = parts[-1]
    low = name.lower()
    if any(p in SKIP_DIRS for p in parts[:-1]) or name in SKIP_NAMES:
        return True
    return any(low.endswith(ext) for ext in SKIP_EXT)


def score_path(path: str, user_touched: set) -> float:
    """Higher = more useful for understanding the project. 0 = don't read."""
    if _skip(path):
        return 0
    name = path.split("/")[-1]
    stem, _, ext = name.rpartition(".")
    stem = stem or name
    ext = "." + ext.lower() if ext and stem != name else ""
    depth = path.count("/")
    score = 0.0
    if name.lower().startswith("readme"):
        score = 100 - depth * 5
    elif name in MANIFESTS:
        score = 80 - depth * 5
    elif path.lower().startswith("docs/") and ext == ".md":
        score = 60
    elif ext in SOURCE_EXT:
        score = 30 - depth * 2
        if stem.lower() in ENTRY_STEMS:
            score += 25
        if "test" in path.lower():
            score -= 15
    else:
        return 0
    if path in user_touched:
        score += 40  # the candidate's own work matters most
    return max(score, 1)


def select_files(paths_with_size: list, user_touched: set, budget: int) -> tuple[list, int]:
    """Pick files in priority order until the character budget is used up."""
    ranked = sorted(((score_path(p, user_touched), p, s) for p, s in paths_with_size), reverse=True)
    chosen, used, skipped = [], 0, 0
    for score, path, size in ranked:
        if score <= 0:
            continue
        cost = min(size, config.MAX_FILE_CHARS)
        if used + cost > budget:
            skipped += 1
            continue
        chosen.append(path)
        used += cost
    return chosen, skipped


def _clip(text: str) -> str:
    if len(text) <= config.MAX_FILE_CHARS:
        return text
    half = config.MAX_FILE_CHARS // 2
    return text[:half] + "\n\n... [middle of file omitted] ...\n\n" + text[-half:]


class GitHubClient:
    API = "https://api.github.com"

    def __init__(self, token=None, session=None):
        self.s = session or requests.Session()
        self.s.headers.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        token = token or config.GITHUB_TOKEN
        if token:
            self.s.headers["Authorization"] = f"Bearer {token}"

    def _get(self, path, **params):
        r = self.s.get(f"{self.API}{path}", params=params, timeout=30)
        if r.status_code == 404:
            raise FileNotFoundError(f"GitHub: {path} not found (private repo? set GITHUB_TOKEN)")
        if r.status_code == 403 and r.headers.get("X-RateLimit-Remaining") == "0":
            raise RuntimeError("GitHub rate limit reached. Set GITHUB_TOKEN for 5,000 requests/hour.")
        r.raise_for_status()
        return r.json()

    def fetch(self, url: str, github_user: str = "", budget: int | None = None) -> RepoBundle:
        owner, repo = parse_repo_url(url)
        meta = self._get(f"/repos/{owner}/{repo}")
        branch = meta.get("default_branch", "main")
        # One download for the whole repo instead of one request per file
        r = self.s.get(f"{self.API}/repos/{owner}/{repo}/zipball/{branch}", timeout=120)
        r.raise_for_status()
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        entries = {}
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = info.filename.split("/", 1)[1] if "/" in info.filename else info.filename
            entries[rel] = info
        blobs = [(rel, info.file_size) for rel, info in entries.items()]

        commits = []
        touched = set()
        if github_user:
            for c in self._get(f"/repos/{owner}/{repo}/commits", author=github_user, per_page=100)[:100]:
                commits.append({"sha": c["sha"], "message": c["commit"]["message"],
                                "date": c["commit"]["author"]["date"], "files": []})
            for c in commits[:30]:  # file lists for the 30 most recent (1 request each)
                detail = self._get(f"/repos/{owner}/{repo}/commits/{c['sha']}")
                c["files"] = [f["filename"] for f in detail.get("files", [])]
                touched.update(c["files"])

        chosen, skipped = select_files(blobs, touched, budget or config.REPO_CHAR_BUDGET)
        files = {}
        for path in chosen:
            raw = zf.read(entries[path])
            if b"\x00" in raw[:2000]:
                continue  # binary
            files[path] = _clip(raw.decode("utf-8", errors="replace"))

        return RepoBundle(
            name=meta.get("full_name", f"{owner}/{repo}"), url=meta.get("html_url", url),
            description=meta.get("description") or "", stars=meta.get("stargazers_count", 0),
            languages=self._get(f"/repos/{owner}/{repo}/languages"),
            tree=[p for p, _ in blobs if not _skip(p)], files=files,
            user_commits=commits, skipped_for_budget=skipped,
        )


def fetch_local(folder: Path, name: str = "", budget: int | None = None) -> RepoBundle:
    """Same bundle from project files the user uploads instead of a GitHub link."""
    folder = Path(folder)
    paths = []
    for p in folder.rglob("*"):
        if p.is_file():
            rel = p.relative_to(folder).as_posix()
            if not _skip(rel):
                paths.append((rel, p.stat().st_size))
    chosen, skipped = select_files(paths, set(), budget or config.REPO_CHAR_BUDGET)
    files = {}
    for rel in chosen:
        raw = (folder / rel).read_bytes()
        if b"\x00" in raw[:2000]:
            continue
        files[rel] = _clip(raw.decode("utf-8", errors="replace"))
    return RepoBundle(name=name or folder.name, tree=[p for p, _ in paths], files=files,
                      skipped_for_budget=skipped)
