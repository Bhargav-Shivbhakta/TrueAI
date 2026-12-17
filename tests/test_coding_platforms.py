from live.platforms import BROWSER, CODING, MEETING, classify, rank_candidates, suggest_target

CHROME, EDGE = "chrome.exe", "msedge.exe"


def test_meeting_apps_by_process():
    assert classify("Zoom Meeting", "Zoom.exe")[:2] == ("Zoom", MEETING)
    assert classify("zoom", "zoom.us")[0] == "Zoom"
    assert classify("Weekly sync | Microsoft Teams", "ms-teams.exe")[0] == "Microsoft Teams"
    assert classify("Cisco Webex Meetings", "CiscoCollabHost.exe")[0] == "Webex"


def test_google_meet_in_browser_tab():
    assert classify("Meet - abc-defg-hij - Google Chrome", CHROME)[0] == "Google Meet"
    assert classify("Meet \u2013 abc-defg-hij - Microsoft Edge", EDGE)[0] == "Google Meet"


def test_coding_platforms_in_browser_tabs():
    cases = {
        "Two Sum - LeetCode - Google Chrome": "LeetCode",
        "HackerRank | Technical Interview - Microsoft Edge": "HackerRank",
        "CoderPad - Interview Pad - Mozilla Firefox": "CoderPad",
        "CodeSignal - General Coding Assessment - Google Chrome": "CodeSignal",
        "Codility - Task: MaxCounters - Google Chrome": "Codility",
        "Karat Interview - Google Chrome": "Karat",
        "main.py - interview - Replit - Google Chrome": "Replit",
    }
    for title, platform in cases.items():
        hit = classify(title, CHROME)
        assert hit and hit[0] == platform and hit[1] == CODING, title


def test_generic_browser_fallback_and_ignored_windows():
    assert classify("Inbox - Gmail - Google Chrome", CHROME) == ("Browser", BROWSER, 10)
    assert classify("notes.txt - Notepad", "notepad.exe") is None
    assert classify("", "zoom.exe") is None                 # untitled helper frame
    assert classify("TrueAI - Live", "trueai.exe") is None  # our own window is never offered
    assert classify("Karate lessons - Google Chrome", CHROME)[0] == "Browser"  # word match, not substring


def test_a_text_editor_named_like_a_platform_is_not_a_platform():
    assert classify("zoom_notes.md - Notepad", "notepad.exe") is None
    assert classify("leetcode_solutions.py - Visual Studio Code", "Code.exe") is None


def test_ranking_and_suggestion_prefers_coding():
    windows = [
        ("Inbox - Gmail - Google Chrome", CHROME),
        ("Zoom Meeting", "Zoom.exe"),
        ("Two Sum - LeetCode - Google Chrome", CHROME),
        ("Notepad", "notepad.exe"),
    ]
    ranked = rank_candidates(windows)
    assert [c.platform for c in ranked] == ["Zoom", "LeetCode", "Browser"]
    assert ranked[0].index == 1
    assert suggest_target(windows).platform == "LeetCode"
    assert suggest_target(windows, prefer=MEETING).platform == "Zoom"


def test_suggestion_falls_back_and_handles_nothing():
    assert suggest_target([("Zoom Meeting", "zoom.us")]).platform == "Zoom"
    assert suggest_target([("Inbox", CHROME)]).kind == BROWSER
    assert suggest_target([("Notepad", "notepad.exe")]) is None
    assert suggest_target([]) is None


def test_ties_keep_original_order():
    ranked = rank_candidates([("Zoom Meeting", "zoom.exe"), ("Webex Meeting", "webex.exe")])
    assert [c.index for c in ranked] == [0, 1]
