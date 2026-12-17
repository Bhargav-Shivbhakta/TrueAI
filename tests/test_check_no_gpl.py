import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import ClassVar

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_no_gpl", ROOT / "tools" / "check_no_gpl.py")
gpl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpl)


def test_clean_environment_passes():
    assert gpl.check() == []
    assert gpl.main([]) == 0


@pytest.mark.parametrize("name", gpl.BANNED_DISTRIBUTIONS)
def test_each_banned_distribution_fails_the_check(monkeypatch, name, capsys):
    real = gpl._find_distribution
    monkeypatch.setattr(gpl, "_find_distribution", lambda n: n == name or real(n))
    assert gpl.check() == [f"installed package: {name}"]
    assert gpl.main([]) == 1
    out = capsys.readouterr().out
    assert "[FAIL]" in out and name in out


@pytest.mark.parametrize("module", gpl.BANNED_MODULES)
def test_each_importable_banned_module_fails_the_check(monkeypatch, module):
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda n, *a: object() if n == module else real(n, *a))
    assert gpl.check() == [f"importable module: {module}"]


def test_find_spec_errors_are_ignored(monkeypatch):
    def boom(name, *a):
        raise ValueError(name)
    monkeypatch.setattr(importlib.util, "find_spec", boom)
    assert gpl.importable_modules() == []


def test_a_package_that_ships_libespeak_ng_is_caught_whatever_it_is_called(monkeypatch):
    class Dist:
        metadata: ClassVar[dict] = {"Name": "innocent-wrapper"}
        files: ClassVar[list | None] = [Path("pkg/__init__.py"), Path("pkg/libs/libespeak-ng.so.1.52.0")]

    class Other:
        metadata: ClassVar[dict] = {"Name": "data-only"}
        files: ClassVar[list | None] = [Path("pkg/espeak-ng-data/en_dict")]

    class Empty:
        metadata: ClassVar[dict] = {"Name": "x"}
        files: ClassVar[list | None] = None

    monkeypatch.setattr(gpl.metadata, "distributions", lambda: [Dist(), Other(), Empty()])
    hits = gpl.espeak_files_in_distributions()
    assert len(hits) == 2 and hits[0].startswith("innocent-wrapper") and "data-only" in hits[1]


def test_bundle_scan_finds_gpl_libraries_and_packages(tmp_path):
    (tmp_path / "app" / "lib").mkdir(parents=True)
    (tmp_path / "app" / "lib" / "libespeak-ng.so.1").write_bytes(b"")
    (tmp_path / "app" / "lib" / "espeak-ng.dll").write_bytes(b"")
    (tmp_path / "app" / "phonemizer").mkdir()
    (tmp_path / "app" / "espeak-ng-data").mkdir()
    (tmp_path / "app" / "kokoro_ok.py").write_text("x", encoding="utf-8")
    found = gpl.scan_bundle(tmp_path)
    assert len(found) == 4 and not any("kokoro_ok" in f for f in found)
    assert gpl.check([tmp_path])[0].startswith("in bundle")
    assert gpl.main(["--bundle", str(tmp_path)]) == 1


def test_script_runs_as_a_program():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_no_gpl.py")], capture_output=True, text=True,
                       check=False)
    assert r.returncode == 0 and "[PASS]" in r.stdout


def test_other_espeak_builds_and_wrappers_are_banned_too():
    # classic eSpeak (GPL-3) and piper-phonemize (bundles libespeak-ng) were not caught
    for name in ("piper-phonemize", "espeakng", "py-espeak-ng"):
        assert name in gpl.BANNED_DISTRIBUTIONS
    assert "piper_phonemize" in gpl.BANNED_MODULES and "espeakng" in gpl.BANNED_MODULES
    for f in ("libespeak.so.1", "libespeak.dylib", "espeak.dll", "libespeak-ng.so.1", "espeak-ng.exe"):
        assert gpl.BANNED_FILES.match(f), f
    for f in ("espeaker_notes.txt", "speak.py", "espeak.py", "espeak.cpython-312.pyc"):
        assert not gpl.BANNED_FILES.match(f), f


def test_bundle_scan_looks_inside_zip_archives(tmp_path):
    # frozen apps keep Python packages inside zips (base_library.zip, python312.zip)
    import zipfile
    with zipfile.ZipFile(tmp_path / "base_library.zip", "w") as z:
        z.writestr("phonemizer/__init__.py", "")
        z.writestr("json/__init__.py", "")
    found = gpl.scan_bundle(tmp_path)
    assert found == [f"{tmp_path / 'base_library.zip'}!phonemizer/__init__.py"]


def test_shipping_bundle_must_not_contain_nvidia_proprietary_libraries(tmp_path):
    # PyPI's Linux torch pulls nvidia-* / cuda-* wheels under NVIDIA's proprietary licence
    (tmp_path / "nvidia" / "cublas" / "lib").mkdir(parents=True)
    (tmp_path / "nvidia" / "cublas" / "lib" / "libcublas.so.13").write_bytes(b"")
    (tmp_path / "libcudart.so.12").write_bytes(b"")
    (tmp_path / "libonnxruntime.so").write_bytes(b"")
    found = gpl.scan_proprietary(tmp_path)
    assert len(found) == 3 and not any("onnxruntime" in f for f in found)
    assert any("proprietary" in e for e in gpl.check([tmp_path]))


def test_shipping_environment_check_flags_nvidia_wheels(monkeypatch):
    class Dist:
        files = None

        def __init__(self, name):
            self.metadata = {"Name": name}

    monkeypatch.setattr(gpl.metadata, "distributions", lambda: [Dist("nvidia-cublas"), Dist("cuda-toolkit"),
                                                                  Dist("numpy"), Dist("torch")])
    assert gpl.proprietary_distributions() == ["cuda-toolkit", "nvidia-cublas"]
    assert gpl.main(["--shipping"]) == 1
