import inspect

import pytest
from _coding_fakes import WINDOWS, backend, consent

import live.capture as capture_module
from live.capture import CaptureError, Capturer, FakeCaptureBackend, NoCaptureTarget
from live.consent import ConsentRequired


def capturer(tmp_path, accepted=True, be=None):
    be = be or backend()
    return be, Capturer(be, consent(tmp_path, accepted=accepted), "s1")


def test_nothing_is_captured_until_trigger(tmp_path):
    be, cap = capturer(tmp_path)
    cap.windows()
    cap.candidates()
    cap.auto_select()
    cap.choose_window(WINDOWS[1])
    assert be.window_captures == [] and be.screen_captures == 0
    img = cap.trigger()
    assert be.window_captures == [2] and be.screen_captures == 0
    assert img.media_type == "image/png"


def test_each_trigger_is_one_capture_and_no_timer_exists(tmp_path):
    be, cap = capturer(tmp_path)
    cap.choose_window(WINDOWS[1])
    cap.trigger()
    cap.trigger()
    assert len(be.window_captures) == 2
    src = inspect.getsource(capture_module)
    for forbidden in ("threading", "Timer", "sched", "asyncio", "while True", "time.sleep"):
        assert forbidden not in src


def test_no_target_means_no_capture_not_whole_screen(tmp_path):
    be, cap = capturer(tmp_path)
    with pytest.raises(NoCaptureTarget):
        cap.trigger()
    assert be.screen_captures == 0 and be.window_captures == []


def test_whole_screen_only_when_chosen_explicitly(tmp_path):
    be, cap = capturer(tmp_path)
    cap.choose_whole_screen()
    cap.trigger()
    assert be.screen_captures == 1 and be.window_captures == []
    cap.choose_window(WINDOWS[2])           # picking a window switches back to window-only
    cap.trigger()
    assert be.screen_captures == 1 and be.window_captures == [3]


def test_auto_select_follows_platform_but_never_picks_whole_screen(tmp_path):
    be, cap = capturer(tmp_path)
    assert cap.auto_select().id == 2        # LeetCode beats Zoom for coding help
    assert cap.target_source == "auto" and not cap.whole_screen
    be.windows = [WINDOWS[0]]               # platform gone, only mail left
    assert cap.auto_select() is None
    with pytest.raises(NoCaptureTarget):
        cap.trigger()


def test_auto_select_follows_to_a_new_window(tmp_path):
    be, cap = capturer(tmp_path)
    cap.auto_select()
    be.windows = [WINDOWS[2]]
    assert cap.auto_select().id == 3


def test_auto_select_does_not_override_users_choice(tmp_path):
    be, cap = capturer(tmp_path)
    cap.choose_window(WINDOWS[2])
    assert cap.auto_select().id == 3 and cap.target_source == "user"
    cap.choose_whole_screen()
    assert cap.auto_select() is None and cap.whole_screen
    # user's window closed -> auto may look again
    cap.choose_window(WINDOWS[2])
    be.windows = [WINDOWS[1]]
    assert cap.auto_select().id == 2


def test_consent_required_before_capture(tmp_path):
    be, cap = capturer(tmp_path, accepted=False)
    cap.choose_window(WINDOWS[1])
    with pytest.raises(ConsentRequired):
        cap.trigger()
    assert be.window_captures == [] and be.screen_captures == 0


def test_candidates_pair_ranking_with_windows(tmp_path):
    _, cap = capturer(tmp_path)
    pairs = cap.candidates()
    assert [(c.platform, w.id) for c, w in pairs] == [("Zoom", 3), ("LeetCode", 2)]


def test_closed_window_gives_plain_error(tmp_path):
    be, cap = capturer(tmp_path)
    cap.choose_window(WINDOWS[1])
    be.windows = []
    with pytest.raises(CaptureError, match="closed or minimized"):
        cap.trigger()


def test_capture_is_downscaled_and_capped(tmp_path):
    import io

    from PIL import Image
    _, cap = capturer(tmp_path)
    cap.choose_window(WINDOWS[1])
    out = cap.trigger()                      # fake window image is 2000x1200
    assert max(out.width, out.height) == 1568
    assert Image.open(io.BytesIO(out.data)).size == (out.width, out.height)


def test_fake_backend_defaults():
    be = FakeCaptureBackend()
    assert be.list_windows() == [] and be.capture_screen() == b""


# ---------- review fixes ----------
def test_window_titles_are_not_listed_before_consent(tmp_path):
    be, cap = capturer(tmp_path, accepted=False)
    for call in (cap.windows, cap.candidates, cap.auto_select):
        with pytest.raises(ConsentRequired):
            call()
    assert be.list_calls == 0


def test_auto_select_never_picks_a_plain_browser_tab(tmp_path):
    from live.capture import WindowRef
    gmail = WindowRef(9, "Inbox (3) - Gmail - Google Chrome", "chrome.exe", (0, 0, 900, 700))
    be, cap = capturer(tmp_path, be=FakeCaptureBackend([WINDOWS[0], gmail]))
    assert cap.auto_select() is None
    with pytest.raises(NoCaptureTarget):
        cap.trigger()
    assert be.window_captures == [] and be.screen_captures == 0


def test_auto_target_is_rechecked_at_trigger_when_the_tab_changes(tmp_path):
    from live.capture import WindowRef
    be, cap = capturer(tmp_path)
    assert cap.auto_select().id == 2                       # LeetCode tab in Chrome
    # same Chrome window (same id), but the user switched to their inbox
    be.windows = [WindowRef(2, "Inbox - Gmail - Google Chrome", "chrome.exe", (0, 0, 1000, 700))]
    with pytest.raises(NoCaptureTarget):
        cap.trigger()
    assert be.window_captures == []
    be.windows = [WINDOWS[1], WINDOWS[2]]
    cap.auto_select()
    be.windows = [WINDOWS[2]]                              # LeetCode closed, Zoom still open
    cap.trigger()
    assert be.window_captures == [3]


def test_a_window_the_user_chose_is_captured_as_chosen(tmp_path):
    from live.capture import WindowRef
    be, cap = capturer(tmp_path)
    notes = WindowRef(1, "Inbox - Mail", "outlook.exe")
    cap.choose_window(notes)                              # explicit choice: respected, not second-guessed
    cap.trigger()
    assert be.window_captures == [1]
