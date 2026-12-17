"""Guards on .github/workflows/ci.yml: new jobs must block merges and the app jobs must skip cleanly."""

import re
from pathlib import Path

CI = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def _job(name):
    m = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  [\w-]+:\n|\Z)", CI, re.S | re.M)
    assert m, f"job {name} missing"
    return m.group(1)


def test_new_jobs_block_the_ci_passed_gate():
    needs = re.search(r"needs: \[([^\]]*)\]", _job("ci-passed")).group(1)
    for job in ("voice", "detect-app", "app", "app-native"):
        assert job in [n.strip() for n in needs.split(",")], job


def test_ci_passed_rejects_failed_new_jobs():
    body = _job("ci-passed")
    for job in ("voice", "app", "app-native"):
        assert f"needs.{job}.result" in body, job


def test_voice_job_runs_the_voice_checks():
    body = _job("voice")
    assert 'pip install -e ".[dev,voice]"' in body and '"3.12"' in body
    assert "tools/check_no_gpl.py --shipping" in body and "tools/scan_unvoiced.py" in body
    for t in ("test_voice_g2p", "test_voice_local", "test_check_no_gpl", "test_audio_mark"):
        assert f"tests/{t}.py" in body
        assert (Path(__file__).parent / f"{t}.py").exists()


def test_app_jobs_skip_when_app_is_missing():
    assert "hashFiles" not in re.sub(r"#.*", "", CI)  # not allowed in a job-level `if`
    assert "app/package.json" in _job("detect-app")
    for job in ("app", "app-native"):
        assert "needs.detect-app.outputs.present == 'true'" in _job(job)


def test_app_jobs_cover_node_and_cargo_on_every_os():
    app, native = _job("app"), _job("app-native")
    assert 'node-version: "22"' in app and "npm ci" in app and "npm test" in app and "npm run build" in app
    assert "cargo check" in native and "cargo test" in native and "working-directory: app/src-tauri" in native
    for os_name in ("ubuntu-latest", "windows-latest", "macos-latest"):
        assert os_name in native
    assert "libwebkit2gtk-4.1-dev" in native


def test_onnxruntime_telemetry_is_off_everywhere():
    assert re.search(r'^env:\n  ORT_DISABLE_TELEMETRY: "1"', CI, re.M)
