"""Fail the build if a GPL speech component (or a proprietary NVIDIA library) would ship with the app.

Our on-device voice must never load GPL-3 code into the app process (see THIRD_PARTY_NOTICES.md): stock kokoro and
`misaki[en]` pull in phonemizer / phonemizer-fork and espeakng-loader, which bundles libespeak-ng; piper-phonemize
bundles libespeak-ng too; classic eSpeak is GPL-3 as well; the Chatterbox stack pulls in pykakasi. PyPI's Linux
torch pulls in nvidia-* / cuda-* wheels under NVIDIA's proprietary licence, which we may not redistribute.
This check is separate from tools/compliance_check.py on purpose.

    python tools/check_no_gpl.py                  # the current environment (GPL only: dev machines have torch)
    python tools/check_no_gpl.py --shipping       # the environment the installer is built from: NVIDIA too
    python tools/check_no_gpl.py --bundle dist/   # also scan an unpacked installer or frozen app folder, zips
                                                  # inside it included (GPL and NVIDIA)

Exit code 1 and a list of findings if anything is installed or importable, 0 otherwise. Limits: a PyInstaller
PYZ archive is not a zip and is not opened; scan the build's TOC / warn file or use a one-folder build.
"""

import argparse
import importlib.util
import re
import sys
import zipfile
from importlib import metadata
from pathlib import Path

BANNED_DISTRIBUTIONS = ("phonemizer", "phonemizer-fork", "espeakng-loader", "pykakasi", "piper-phonemize",
                        "espeakng", "py-espeak-ng")
BANNED_MODULES = ("phonemizer", "espeakng_loader", "pykakasi", "piper_phonemize", "espeakng")
# libespeak-ng.so.1, espeak-ng.dll, espeak-ng.exe, classic libespeak.so.1 / espeak.dll ... but not Python source
# such as misaki/espeak.py (Apache-2.0; it only loads GPL code if phonemizer is installed, which is checked above)
BANNED_FILES = re.compile(r"^(?!.*\.pyc?$)(lib)?espeak(-ng)?([._-]|$)", re.IGNORECASE)
BANNED_DIRS = frozenset({"phonemizer", "espeakng_loader", "pykakasi", "piper_phonemize", "espeak-ng-data",
                         "espeak-data"})
# NVIDIA CUDA runtime libraries (Linux lib*.so, Windows *64_NN.dll) and the nvidia/ wheel namespace folder
NVIDIA_FILES = re.compile(r"^(lib)?(cudart|cublas|cudnn|cufft|curand|cusolver|cusparse|nccl|nvrtc|nvjitlink|"
                          r"nvtoolsext|cupti|cufile|nvshmem|nvtx)", re.IGNORECASE)
NVIDIA_DIRS = frozenset({"nvidia"})
NVIDIA_DIST_PREFIXES = ("nvidia-", "cuda-")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_distributions() -> list[str]:
    return [d for d in BANNED_DISTRIBUTIONS if _find_distribution(d)]


def _find_distribution(name: str) -> bool:
    try:
        metadata.distribution(name)
        return True
    except metadata.PackageNotFoundError:
        return False


def importable_modules() -> list[str]:
    found = []
    for mod in BANNED_MODULES:
        try:
            if importlib.util.find_spec(mod) is not None:
                found.append(mod)
        except (ImportError, ValueError):
            continue
    return found


def espeak_files_in_distributions() -> list[str]:
    """libespeak-ng files shipped by ANY installed package (the loader is MIT but carries the GPL library)."""
    hits = []
    for dist in metadata.distributions():
        for f in dist.files or []:
            if BANNED_FILES.match(Path(str(f)).name) or "espeak-ng-data" in Path(str(f)).parts:
                hits.append(f"{dist.metadata['Name']}: {f}")
                break
    return hits


def _zip_hits(path: Path) -> list[str]:
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
    except (zipfile.BadZipFile, OSError):
        return []
    hits, seen = [], set()
    for name in names:
        parts = Path(name).parts
        banned = next((d for d in parts if d in BANNED_DIRS), None) or (
            parts[-1] if parts and BANNED_FILES.match(parts[-1]) else None)
        if banned and banned not in seen:
            seen.add(banned)
            hits.append(f"{path}!{name}")
    return hits


def scan_bundle(root: Path) -> list[str]:
    hits = []
    for p in root.rglob("*"):
        if p.is_dir() and p.name in BANNED_DIRS:
            hits.append(str(p))
        elif p.is_file() and BANNED_FILES.match(p.name):
            hits.append(str(p))
        elif p.is_file() and p.suffix.lower() == ".zip":
            hits += _zip_hits(p)
    return sorted(hits)


def scan_proprietary(root: Path) -> list[str]:
    hits = []
    for p in root.rglob("*"):
        if (p.is_dir() and p.name in NVIDIA_DIRS) or (p.is_file() and NVIDIA_FILES.match(p.name)):
            hits.append(str(p))
    return sorted(hits)


def proprietary_distributions() -> list[str]:
    names = {str(d.metadata["Name"]).lower() for d in metadata.distributions() if d.metadata["Name"]}
    return sorted(n for n in names if n.startswith(NVIDIA_DIST_PREFIXES))


def check(bundles: list[Path] | None = None, shipping: bool = False) -> list[str]:
    errors = [f"installed package: {d}" for d in installed_distributions()]
    errors += [f"importable module: {m}" for m in importable_modules()]
    errors += [f"GPL library file in package {h}" for h in espeak_files_in_distributions()]
    if shipping:
        errors += [f"proprietary NVIDIA package installed: {d}" for d in proprietary_distributions()]
    for b in bundles or []:
        errors += [f"in bundle {b}: {h}" for h in scan_bundle(b)]
        errors += [f"proprietary NVIDIA file in bundle {b}: {h}" for h in scan_proprietary(b)]
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bundle", action="append", type=Path, default=[], help="folder to scan for GPL files")
    ap.add_argument("--shipping", action="store_true", help="also fail on NVIDIA proprietary packages")
    args = ap.parse_args(argv)
    errors = check(args.bundle, args.shipping)
    if errors:
        print("[FAIL] GPL speech components or proprietary NVIDIA libraries found:")
        for e in errors:
            print(f"    {e}")
        print("Remove them: install misaki without the [en] extra, do not install kokoro, and build the installer from "
              "the 'voice' (ONNX) extra without PyTorch (THIRD_PARTY_NOTICES.md).")
        return 1
    print("[PASS] no GPL speech components (phonemizer, espeakng-loader, libespeak-ng, espeak, piper-phonemize, "
          "pykakasi)" + (" and no NVIDIA proprietary packages" if args.shipping else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
