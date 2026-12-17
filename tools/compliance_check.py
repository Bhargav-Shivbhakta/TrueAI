"""Legal & Compliance gate. Runs on every PR; exits 1 on any violation.

Checks:
  1. Network hosts - code may only call approved hosts. Our own backend may receive
     account/billing/usage data only, never user content.
  2. Banned product claims - no "undetectable", "stealth", "cheat" ... in code, UI text or docs.
  3. Consent gate - any code that starts a live session must call require_consent().
  4. Dependency licenses - no GPL/AGPL/SSPL dependencies in the shipped app.
  5. Capture flags - the app never hides its window from screen capture or sharing, and never ships a
     click-through overlay.
"""

import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ["copilot_core", "live", "mock_interview", "app", "backend", "app_bridge"]
TEXT_DIRS = SOURCE_DIRS + ["docs"]
TEXT_FILES = ["README.md"]

ALLOWED_HOSTS = {
    "api.github.com", "github.com",               # reading the user's repos
    "api.anthropic.com",                          # Claude
    "api.deepgram.com",                           # speech-to-text
    "streaming.assemblyai.com", "api.assemblyai.com",
    "api.trueai.app",                             # our backend: accounts, billing, usage, keys ONLY
    # Deliberately NOT listed: api.stripe.com and the credential-issuer host. backend/ reaches Stripe through the
    # `stripe` SDK (no URL literal in our code) and its only literal host is api.deepgram.com (minters.py). Add a
    # host here only in the PR whose code contains it as a literal; tests/test_compliance_hosts.py enforces that.
    "localhost", "127.0.0.1",
}
URL_RE = re.compile(r"""(?:https?|wss?)://([a-zA-Z0-9.-]+)""")

BANNED_CLAIMS = re.compile(
    r"\b(undetectable|stealth(?:y)?|invisible to (?:the )?interviewer|cheat(?:ing)?|bypass (?:proctor|detection)"
    r"|hide from screen ?shar(?:e|ing))\b",
    re.IGNORECASE,
)
# Lines that discuss the rule itself are allowed
CLAIM_ALLOW_MARKER = "compliance: allow-claim"

# APIs and settings that hide a window from screen capture/sharing, or make it click-through. Each one is named
# precisely, so ordinary UI code (a transparent or rounded window, a panel that does not steal focus, reading
# a window's sharing state) still passes:
#   Windows   SetWindowDisplayAffinity / WDA_EXCLUDEFROMCAPTURE / WDA_MONITOR (the only capture-exclusion API).
#   macOS     any write of NSWindow.sharingType (setSharingType:, setSharingType_(0), .sharingType = .none,
#             objc2 NSWindowSharingType::None, NSWindowSharingNone).
#   Tauri     set_content_protected / setContentProtected / "contentProtected" / the allow-set-content-protected
#             capability (all call the two APIs above);
#   Electron  setContentProtection (same).
#   Any       generic exclude-from-capture / exclude-from-share flags.
#   Click-through overlays: WS_EX_TRANSPARENT, Tauri set_ignore_cursor_events, Electron setIgnoreMouseEvents.
BANNED_CAPTURE_FLAGS = re.compile(
    r"SetWindowDisplayAffinity|WDA_EXCLUDEFROMCAPTURE|WDA_MONITOR"
    r"|NSWindowSharingNone|NSWindowSharingType\s*::\s*None|set_?sharing_?type|\.sharingType\s*=(?!=)"
    r"|content[_-]?protect(?:ed|ion)"
    r"|exclude[_-]?from[_-]?(?:screen[_-]?)?(?:capture|shar(?:e|ing))"
    r"|WS_EX_TRANSPARENT|set_?ignore_?cursor_?events|set_?ignore_?mouse_?events",
    re.IGNORECASE,
)
CAPTURE_FLAG_DIRS = SOURCE_DIRS + ["src-tauri", "src"]
CAPTURE_FLAG_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".rs", ".json", ".toml", ".swift",
                         ".m", ".mm", ".c", ".cc", ".cpp", ".h", ".hpp", ".cs", ".html", ".plist"}
# A capture flag may only be *mentioned* in a comment line that carries this marker; code never passes.
CAPTURE_ALLOW_MARKER = "compliance: allow-capture-flag-mention"
COMMENT_LINE = re.compile(r"^\s*(?:#|//|/\*|\*|<!--)")

# Build output, installed packages and generated Tauri schemas (which list every permission, including
# set-content-protected) are not our code. Skipped by every check, at any depth. Capability files in
# src-tauri/capabilities are still checked.
SKIP_DIR_NAMES = {"node_modules", "dist", "__pycache__", ".venv"}
SKIP_DIR_PATHS = (("src-tauri", "target"), ("src-tauri", "gen"))

LIVE_START_RE = re.compile(r"def\s+(start_live_session|start_live|begin_live_session)\s*\(")
# Extras that ship in the app (desktop build: audio capture, screen capture, backend, on-device voice).
# `dev` and `voice-torch` (development-only PyTorch path) are not shipped, so they are not checked.
SHIPPED_EXTRAS = ("backend", "voice", "capture", "windows")
BLOCKED_LICENSES = re.compile(
    r"\bA?GPL|\bGNU (?:Affero )?General Public License|\bSSPL\b|Commons Clause"
    r"|Proprietary|NVIDIA|LicenseRef-NVIDIA",  # e.g. the CUDA wheels PyTorch drags in
    re.IGNORECASE,
)
LICENSE_EXCEPTIONS = {"LGPL"}  # LGPL is fine for dynamic linking; reviewed case by case


def _is_skipped(parts) -> bool:
    """True when a path (relative parts) is inside build output or a vendored dependency folder."""
    if SKIP_DIR_NAMES.intersection(parts[:-1]):
        return True
    return any(parts[i:i + len(sk)] == sk for sk in SKIP_DIR_PATHS for i in range(len(parts) - len(sk)))


def iter_files(dirs, suffixes):
    for d in dirs:
        base = ROOT / d
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix in suffixes and not _is_skipped(p.relative_to(ROOT).parts):
                yield p


def check_hosts():
    errors = []
    for p in iter_files(SOURCE_DIRS, {".py", ".ts", ".tsx", ".js", ".rs", ".json", ".toml"}):
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for host in URL_RE.findall(line):
                if host.lower() not in ALLOWED_HOSTS:
                    errors.append(f"{p.relative_to(ROOT)}:{n}: network host not approved: {host}")
    return errors


def check_claims():
    errors = []
    files = list(iter_files(TEXT_DIRS, {".py", ".ts", ".tsx", ".js", ".md", ".json", ".html"}))
    files += [ROOT / f for f in TEXT_FILES if (ROOT / f).exists()]
    for p in files:
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if CLAIM_ALLOW_MARKER in line:
                continue
            m = BANNED_CLAIMS.search(line)
            if m:
                errors.append(f"{p.relative_to(ROOT)}:{n}: banned product claim: '{m.group(0)}'")
    return errors


def check_consent_gate():
    errors = []
    for p in iter_files(SOURCE_DIRS, {".py"}):
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in LIVE_START_RE.finditer(text):
            # the function body = text until the next top-level def/class
            body = text[m.end():]
            nxt = re.search(r"\n(?:def|class|async def)\s", body)
            body = body[: nxt.start()] if nxt else body
            if "require_consent(" not in body:
                line = text[: m.start()].count("\n") + 1
                errors.append(f"{p.relative_to(ROOT)}:{line}: {m.group(1)}() must call require_consent()")
    return errors


def check_capture_flags():
    errors = []
    for p in iter_files(CAPTURE_FLAG_DIRS, CAPTURE_FLAG_SUFFIXES):
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if CAPTURE_ALLOW_MARKER in line and COMMENT_LINE.match(line):
                continue
            m = BANNED_CAPTURE_FLAGS.search(line)
            if m:
                errors.append(f"{p.relative_to(ROOT)}:{n}: hides the window from capture or sharing: '{m.group(0)}'")
    return errors


def _req_name(req: str) -> str:
    return re.split(r"[\s;<>=!~\[(]", req.strip(), maxsplit=1)[0]


def _req_extras(req: str) -> set:
    m = re.match(r"\s*[^\s\[;<>=!~(]+\s*\[([^\]]*)\]", req)
    return {e.strip().lower() for e in m.group(1).split(",") if e.strip()} if m else set()


def _applies(req: str, extras=frozenset()) -> bool:
    """False for extras nobody asked for and for packages only needed on other platforms/Pythons."""
    if ";" not in req:
        return True
    try:
        from packaging.requirements import Requirement
        marker = Requirement(req).marker
        return marker is None or any(marker.evaluate({"extra": e}) for e in (sorted(extras) or [""]))
    except Exception:
        return "extra ==" not in req


def runtime_dependencies(notes=None) -> list:
    """Every package the shipped app pulls in: pyproject dependencies, the SHIPPED_EXTRAS, and their dependencies.

    Core dependencies that are not installed come back as (name, None) and fail the licence check. Packages that
    only an optional extra needs are skipped with a line appended to `notes` (when given)."""
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    extras_table = project.get("optional-dependencies", {})
    # queue items: (requirement, extra it came from or None)
    queue = [(d, None) for d in project["dependencies"]]
    for extra in SHIPPED_EXTRAS:
        queue += [(d, extra) for d in extras_table.get(extra, []) if _applies(d, _req_extras(d))]
    queue.reverse()
    seen = {}
    while queue:
        req, origin = queue.pop()
        name = _req_name(req)
        key = name.lower().replace("_", "-")
        if key in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            if origin is None:
                seen[key] = None
            else:
                seen[key] = False
                if notes is not None:
                    notes.append(f"{name} is not installed (needed by the '{origin}' extra), so its licence "
                                 f"was not checked: pip install -e \".[{origin}]\"")
            continue
        seen[key] = dist
        wanted = _req_extras(req)
        for sub in dist.requires or []:
            if _applies(sub, wanted):
                queue.append((sub, origin))
    return [(k, d) for k, d in seen.items() if d is not False]


def license_text(dist) -> str:
    md = dist.metadata
    raw = md.get("License-Expression") or md.get("License") or ""
    expr = raw.splitlines()[0][:120] if raw.strip() else ""
    classifiers = [c for c in (md.get_all("Classifier") or []) if c.startswith("License ::")]
    return " | ".join(x for x in [expr, *classifiers] if x)


def check_licenses(deps=None, notes=None):
    errors = []
    for name, dist in deps if deps is not None else runtime_dependencies(notes):
        if dist is None:
            errors.append(f"dependency {name} is not installed: run pip install -e .")
            continue
        lic = license_text(dist)
        if BLOCKED_LICENSES.search(lic) and not any(x in lic for x in LICENSE_EXCEPTIONS):
            errors.append(f"dependency {name} has a blocked license: {lic}")
    return errors


def main():
    checks = {"network hosts": check_hosts, "product claims": check_claims,
              "consent gate": check_consent_gate, "licenses": check_licenses,
              "capture flags": check_capture_flags}
    failed = False
    notes = []
    checks["licenses"] = lambda: check_licenses(notes=notes)
    for name, fn in checks.items():
        errs = fn()
        status = "PASS" if not errs else "FAIL"
        print(f"[{status}] {name}")
        for e in errs:
            print(f"    {e}")
        if name == "licenses":
            for n in notes:
                print(f"    [NOTE] {n}")
        failed |= bool(errs)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
