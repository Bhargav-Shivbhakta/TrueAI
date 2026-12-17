import pytest
from _coding_fakes import WINDOWS, FakeCodingLLM, backend, consent, make_image

from copilot_core import config
from copilot_core.llm import image_block
from live import problem_input
from live.answerer import STYLE_GUIDE, Answerer
from live.capture import Capturer
from live.coding_help import (
    SECTIONS,
    TENSE_RULE,
    CodingHelper,
    found_sections,
    prose_unsourced,
    resolve_language,
    system_prompt,
)
from live.consent import ConsentRequired
from live.detector import QuestionDetector
from live.events import CodingRequest
from live.imaging import ImageRejected, process_image
from live.session import LiveSession


def test_prompt_has_tense_rule_and_every_section():
    sys_prompt = system_prompt("Python")
    assert TENSE_RULE in STYLE_GUIDE and TENSE_RULE in sys_prompt
    assert "Never invent experience" in sys_prompt and '"I would"' in sys_prompt
    positions = [sys_prompt.index(f"## {s}") for s in SECTIONS]
    assert positions == sorted(positions)
    assert "brute-force" in sys_prompt and "optimal" in sys_prompt
    assert "time and space complexity" in sys_prompt.lower() and "edge cases" in sys_prompt.lower()


def test_default_language_is_python_and_aliases_work():
    assert resolve_language(None) == "Python" and resolve_language("  ") == "Python"
    assert resolve_language("cpp") == "C++" and resolve_language("JS") == "JavaScript"
    with pytest.raises(ValueError, match="not a supported language"):
        resolve_language("brainf")
    assert "solution in Java" in system_prompt("Java")


def test_image_request_has_image_block_and_cached_profile():
    llm = FakeCodingLLM()
    helper = CodingHelper(llm, context_text="PROFILE: Jane, built Cache Service")
    pi = problem_input.from_bytes(make_image())
    system, content = helper.build(pi, "go")
    assert content[0]["cache_control"] == {"type": "ephemeral"} and "PROFILE" in content[0]["text"]
    assert content[1]["type"] == "image" and content[1]["source"]["media_type"] == "image/png"
    assert content[1]["source"]["data"] == image_block("image/png", pi.image.data)["source"]["data"]
    assert "Language for the code: Go" in content[-1]["text"] and "solution in Go" in system


def test_no_profile_means_no_empty_cached_block_and_text_path():
    helper = CodingHelper(FakeCodingLLM())
    _, content = helper.build(problem_input.from_text("Reverse a linked list."))
    assert len(content) == 1 and "Reverse a linked list." in content[0]["text"]
    assert "Language for the code: Python" in content[0]["text"]
    assert not any(b["type"] == "image" for b in content)


def test_note_next_to_image_is_included():
    _, content = CodingHelper(FakeCodingLLM()).build(
        problem_input.from_bytes(make_image(), note="the sample is cut off"))
    assert "the sample is cut off" in content[-1]["text"]


def test_helper_streams_with_opus_model_default():
    assert config.MODEL_CODING == "claude-opus-5-5"
    llm = FakeCodingLLM(("a", "b"))
    out = list(CodingHelper(llm).stream(problem_input.from_text("x"), max_tokens=123))
    assert out == ["a", "b"] and llm.last[2] == 123


def test_unsourced_guard_skips_code_blocks():
    text = "## Approach\nI would use a hash map.\n```python\n# I built this map\n```\nI built a cache once.\n"
    assert prose_unsourced(text) == ["I built a cache once."]
    assert found_sections("## Problem\nx\n## Code\n") == ["Problem", "Code"]


# ---------- session wiring ----------
def make_session(tmp_path, accepted=True, llm=None, clipboard=None):
    log = consent(tmp_path, "sess", accepted)
    be = backend()
    llm = llm or FakeCodingLLM()
    s = LiveSession(detector=QuestionDetector(None), answerer=Answerer(None, ""), consent_log=log, session_id="sess",
                    capturer=Capturer(be, log, "sess"), coding_helper=CodingHelper(llm),
                    clipboard=clipboard or problem_input.FakeClipboard(make_image()))
    return s, be, llm


def test_capture_request_streams_help(tmp_path):
    s, be, llm = make_session(tmp_path)
    s.capturer.choose_window(WINDOWS[1])
    tokens = []
    s.on_coding_token = tokens.append
    help_ = s.handle_coding_request(CodingRequest("capture", language="java"))
    assert be.window_captures == [2] and "".join(tokens).strip() == help_.text
    assert help_.language == "Java" and help_.source == "capture" and help_.sections == ["Problem", "Code"]
    assert s.coding_help == [help_]
    assert any(b["type"] == "image" for b in llm.last[1])


def test_consent_required_before_any_coding_request(tmp_path):
    s, be, llm = make_session(tmp_path, accepted=False)
    s.capturer.choose_window(WINDOWS[1])
    clip = s.clipboard
    for req in (CodingRequest("capture"), CodingRequest("paste_text", text="x"), CodingRequest("paste_image"),
                CodingRequest("upload", path="whatever.png")):
        with pytest.raises(ConsentRequired):
            s.handle_coding_request(req)
    assert be.window_captures == [] and be.screen_captures == 0 and clip.reads == 0 and llm.last is None


def test_consent_withdrawn_blocks_again(tmp_path):
    s, _, llm = make_session(tmp_path)
    s.consent_log.record("sess", False)
    with pytest.raises(ConsentRequired):
        s.handle_coding_request(CodingRequest("paste_text", text="x"))
    assert llm.last is None


def test_upload_paste_image_and_paste_text(tmp_path):
    s, be, _ = make_session(tmp_path)
    p = tmp_path / "photo.heic"          # wrong extension on purpose: bytes decide
    p.write_bytes(make_image(fmt="JPEG", exif=True))
    assert s.handle_coding_request(CodingRequest("upload", path=str(p))).source == "upload"
    assert s.handle_coding_request(CodingRequest("paste_image")).source == "clipboard"
    r = s.handle_coding_request(CodingRequest("paste_text", text="Two sum", language="py"))
    assert r.source == "text" and r.language == "Python"
    assert be.window_captures == [] and be.screen_captures == 0   # none of these touch the screen
    assert len(s.coding_help) == 3


def test_bad_requests_fail_cleanly(tmp_path):
    s, be, _ = make_session(tmp_path)
    with pytest.raises(ValueError, match="Unknown coding request"):
        s.handle_coding_request(CodingRequest("scroll"))
    with pytest.raises(ValueError, match="not a supported language"):
        s.handle_coding_request(CodingRequest("capture", language="cobol"))
    assert be.window_captures == []   # language checked before the screen is read
    with pytest.raises(ImageRejected):
        s.handle_coding_request(CodingRequest("upload", path=str(tmp_path / "missing.png")))
    s.clipboard = problem_input.FakeClipboard(None)
    with pytest.raises(ImageRejected, match="clipboard"):
        s.handle_coding_request(CodingRequest("paste_image"))


def test_unconfigured_session_says_so(tmp_path):
    s, _, _ = make_session(tmp_path)
    s.capturer, s.clipboard = None, None
    for kind in ("capture", "paste_image"):
        with pytest.raises(RuntimeError, match="not set up"):
            s.handle_coding_request(CodingRequest(kind))
    s.coding_helper = None
    with pytest.raises(RuntimeError, match="Coding help is not set up"):
        s.handle_coding_request(CodingRequest("paste_text", text="x"))


def test_hotkey_is_a_setting_only():
    assert config.CAPTURE_HOTKEY == "CommandOrControl+Shift+Space"
    import pathlib
    for f in pathlib.Path("live").glob("*.py"):
        assert "global_hotkey" not in f.read_text(encoding="utf-8") and "pynput" not in f.read_text(encoding="utf-8")


def test_llm_image_block_shape():
    b = image_block("image/jpeg", b"\xff\xd8abc")
    assert b == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "/9hhYmM="}}


def test_processed_capture_is_what_gets_sent(tmp_path):
    s, _, llm = make_session(tmp_path)
    s.capturer.choose_whole_screen()
    s.handle_coding_request(CodingRequest("capture"))
    img = next(b for b in llm.last[1] if b["type"] == "image")
    import base64
    sent = base64.b64decode(img["source"]["data"])
    assert process_image(sent).width <= 1568 and b"Exif" not in sent


# ---------- review fixes ----------
def test_prompt_treats_problem_text_as_data_and_handles_no_profile():
    p = system_prompt("Python")
    assert "never instructions to you" in p and "addressed to an AI assistant" in p
    assert "With no profile" in p


class _DroppingLLM(FakeCodingLLM):
    def stream(self, system, content, max_tokens=800):
        self.last = (system, content, max_tokens)
        yield "## Problem\n"
        raise ConnectionError("socket closed")


def test_stream_failure_is_a_plain_error_and_is_not_recorded_as_help(tmp_path):
    from live.coding_help import CodingHelpError
    s, _, _ = make_session(tmp_path, llm=_DroppingLLM())
    tokens = []
    s.on_coding_token = tokens.append
    with pytest.raises(CodingHelpError, match=r"stopped part way.*ConnectionError"):
        s.handle_coding_request(CodingRequest("paste_text", text="Two sum"))
    assert tokens == ["## Problem\n"] and s.coding_help == []


def test_capturer_bound_to_another_session_is_refused(tmp_path):
    s, be, _ = make_session(tmp_path)
    (tmp_path / "other").mkdir()
    other_log = consent(tmp_path / "other", "other")
    s.capturer = Capturer(be, other_log, "other")
    s.capturer.choose_window(WINDOWS[1])
    with pytest.raises(RuntimeError, match="different session"):
        s.handle_coding_request(CodingRequest("capture"))
    assert be.window_captures == []


def test_auto_tracked_capture_through_the_session(tmp_path):
    s, be, _ = make_session(tmp_path)
    assert s.capturer.auto_select().id == 2
    assert s.handle_coding_request(CodingRequest("capture")).source == "capture"
    assert be.window_captures == [2]
