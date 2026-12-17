"""Licence gate: shipped extras are resolved, proprietary wheels are blocked, missing extras are noted."""

import importlib.metadata as md
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import compliance_check as cc


class FakeMeta(dict):
    def get_all(self, key):
        return self.get("_classifiers", [])


def fake(license_text="MIT", classifiers=(), requires=(), expression=""):
    meta = FakeMeta({"License": license_text, "License-Expression": expression, "_classifiers": list(classifiers)})
    return SimpleNamespace(metadata=meta, requires=list(requires))


PYPROJECT = """
[project]
name = "x"
version = "0"
dependencies = ["corepkg>=1"]

[project.optional-dependencies]
backend = ["fastapi>=0.115", "PyJWT[crypto]>=2.8"]
voice = ["onnxruntime>=1.32", "en-core-web-sm @ https://example.test/m.whl"]
capture = ["mss>=9", "pyobjc-framework-Quartz>=10; sys_platform == 'darwin'"]
windows = ["PyAudioWPatch>=0.2"]
dev = ["pytest>=8"]
voice-torch = ["torch>=2.2"]
"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    monkeypatch.setattr(cc, "ROOT", tmp_path)

    def install(**dists):
        def distribution(name):
            key = name.lower().replace("_", "-")
            if key in dists:
                return dists[key]
            raise md.PackageNotFoundError(name)
        monkeypatch.setattr(cc.metadata, "distribution", distribution)
    return install


def names(deps):
    return {n for n, _ in deps}


def test_shipped_extras_are_resolved_and_dev_is_not(project):
    project(**{k: fake() for k in ["corepkg", "fastapi", "pyjwt", "cryptography", "onnxruntime", "en-core-web-sm",
                                   "mss", "pyaudiowpatch", "pytest", "torch"]})
    got = names(cc.runtime_dependencies())
    assert {"corepkg", "fastapi", "onnxruntime", "en-core-web-sm", "mss", "pyaudiowpatch", "pyjwt"} <= got
    assert "pytest" not in got and "torch" not in got
    assert "pyobjc-framework-quartz" not in got  # darwin-only on a Linux runner


def test_transitive_dependencies_of_extras_are_checked(project):
    project(corepkg=fake(), fastapi=fake(requires=["starlette>=0.4"]),
            starlette=fake(license_text="GPL-3.0-only"), pyjwt=fake(), onnxruntime=fake(),
            **{"en-core-web-sm": fake(), "mss": fake(), "pyaudiowpatch": fake()})
    errors = cc.check_licenses()
    assert len(errors) == 1 and "starlette" in errors[0]


def test_requested_extras_of_a_dependency_are_followed(project):
    jwt = fake(requires=["cryptography>=3; extra == 'crypto'"])
    project(corepkg=fake(), fastapi=fake(), pyjwt=jwt, cryptography=fake(license_text="GPL-3.0"),
            onnxruntime=fake(), **{"en-core-web-sm": fake(), "mss": fake(), "pyaudiowpatch": fake()})
    assert any("cryptography" in e for e in cc.check_licenses())


def test_missing_extra_is_noted_not_failed(project):
    project(corepkg=fake(), fastapi=fake(), pyjwt=fake(), mss=fake())
    notes = []
    deps = cc.runtime_dependencies(notes)
    assert cc.check_licenses(deps) == []
    text = "\n".join(notes).lower()
    assert "onnxruntime" in text and "not installed" in text and "voice" in text
    assert "pyaudiowpatch" in text and "windows" in text


def test_missing_core_dependency_still_fails(project):
    project(fastapi=fake())
    errors = cc.check_licenses(cc.runtime_dependencies([]))
    assert any("corepkg" in e and "not installed" in e for e in errors)


@pytest.mark.parametrize("lic,classifiers,expression", [
    ("Proprietary", [], ""),
    ("", ["License :: Other/Proprietary License"], ""),
    ("", [], "LicenseRef-NVIDIA-Proprietary"),
    ("", [], "LicenseRef-NVIDIA"),
    ("NVIDIA Software License", [], ""),
    ("", ["License :: Other/Proprietary License"], "MIT"),
    ("", [], "NVIDIA-Open-Model-License"),
])
def test_proprietary_licences_are_blocked(lic, classifiers, expression):
    errors = cc.check_licenses([("wheel", fake(lic, classifiers, expression=expression))])
    assert len(errors) == 1 and "blocked license" in errors[0]


@pytest.mark.parametrize("lic,classifiers,expression", [
    ("MIT", [], ""), ("", ["License :: OSI Approved :: Apache Software License"], ""),
    ("", [], "Apache-2.0 OR BSD-3-Clause"), ("LGPL-2.1", [], ""),
])
def test_permissive_licences_still_pass(lic, classifiers, expression):
    assert cc.check_licenses([("ok", fake(lic, classifiers, expression=expression))]) == []


def test_notes_are_printed_by_main(project, capsys, monkeypatch):
    project(corepkg=fake(), fastapi=fake(), pyjwt=fake())
    monkeypatch.setattr(cc, "check_hosts", list)
    monkeypatch.setattr(cc, "check_claims", list)
    monkeypatch.setattr(cc, "check_consent_gate", list)
    monkeypatch.setattr(cc, "check_capture_flags", list)
    with pytest.raises(SystemExit) as e:
        cc.main()
    out = capsys.readouterr().out
    assert e.value.code == 0 and "[PASS] licenses" in out and "[NOTE]" in out and "onnxruntime" in out
