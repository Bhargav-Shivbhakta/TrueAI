import { describe, expect, it } from "vitest";
import { initialLive, reduceLive, setPinned, showWaiting } from "../src/state/live";
import { initialCoding, reduceCoding, splitSections } from "../src/state/coding";
import { clock, initialMock, reduceMock, wordAt } from "../src/state/mock";
import { parsePoints } from "../src/lib/points";
import { Store } from "../src/state/store";

describe("answer lines (same cases as tests/test_app_bridge_basic.py)", () => {
  it("reads sources, honest lines, drafts and flags", () => {
    const text = "I built it. [Project: Cache Service]\n- Write-through costs latency. [General knowledge]\nNot in your profile: rps.\nMake this yours: I like payments.\nI shipped it.";
    const pts = parsePoints(text, ["I shipped it."]);
    expect(pts.map((p) => [p.kind, p.source, p.warn])).toEqual([
      ["point", "Cache Service", false], ["point", "General knowledge", false], ["honest", "", false],
      ["draft", "", false], ["point", "", true],
    ]);
    expect(parsePoints("")).toEqual([]);
    expect(parsePoints("Use a map. [Approach]")[0].source).toBe("Approach");
  });
});

describe("live reducer", () => {
  const started = reduceLive(initialLive(), "live.started", { hours_left: 10 });
  it("streams tokens into the current answer", () => {
    let s = reduceLive(started, "live.question", { id: 1, text: "Q?", qtype: "own_work", grounding: "profile" });
    s = reduceLive(s, "live.token", { id: 1, text: "Hello " });
    s = reduceLive(s, "live.token", { id: 1, text: "world" });
    expect(s.answer?.text).toBe("Hello world");
    s = reduceLive(s, "live.answer", { id: 1, points: [{ kind: "point", text: "x", source: "", warn: false }], first_token_s: 0.8 });
    expect(s.answer?.done).toBe(true);
    expect(s.answer?.firstTokenS).toBe(0.8);
  });
  it("a restart replaces the text instead of adding to it", () => {
    let s = reduceLive(started, "live.question", { id: 1, text: "Q?", qtype: "x", grounding: "x" });
    s = reduceLive(s, "live.token", { id: 1, text: "old" });
    s = reduceLive(s, "live.token", { id: 1, text: "new", restart: true });
    expect(s.answer?.text).toBe("new");
  });
  it("keeps a pinned answer on screen and shows the new one only when asked", () => {
    let s = reduceLive(started, "live.question", { id: 1, text: "A?", qtype: "x", grounding: "x" });
    s = reduceLive(s, "live.token", { id: 1, text: "first" });
    s = reduceLive(s, "live.answer", { id: 1, points: [], first_token_s: null });
    s = setPinned(s, true);
    s = reduceLive(s, "live.question", { id: 2, text: "B?", qtype: "x", grounding: "x" });
    s = reduceLive(s, "live.token", { id: 2, text: "second" });
    expect(s.answer?.text).toBe("first");
    expect(s.waiting?.text).toBe("second");
    expect(showWaiting(s).answer?.text).toBe("second");
    expect(setPinned(s, false).answer?.text).toBe("second");
  });
  it("pauses, resumes and ends", () => {
    let s = reduceLive(started, "live.status", { kind: "paused", message: "Paused" });
    expect(s.phase).toBe("paused");
    s = reduceLive(s, "live.status", { kind: "listening" });
    expect(s.phase).toBe("listening");
    expect(s.banner).toBeNull();
    s = reduceLive(s, "live.tick", { hours_left: 9.5 });
    expect(s.hoursLeft).toBe(9.5);
    s = reduceLive(s, "live.ended", { session_id: "abc", usage_reported: true, reason: "user" });
    expect(s.phase).toBe("ended");
    expect(s.ended?.sessionId).toBe("abc");
  });
  it("ignores events it doesn't know", () => {
    expect(reduceLive(started, "live.nothing", {})).toBe(started);
  });
});

describe("coding reducer", () => {
  it("goes capture, stream, done, and ignores an older request", () => {
    let s = reduceCoding(initialCoding(), "coding.begin", { request_id: "r2", kind: "capture", title: "Two Sum" });
    expect(s.phase).toBe("capturing");
    s = reduceCoding(s, "coding.token", { request_id: "r2", text: "## Problem\nA" });
    expect(s.phase).toBe("streaming");
    expect(reduceCoding(s, "coding.token", { request_id: "r1", text: "stale" })).toBe(s);
    s = reduceCoding(s, "coding.done", { request_id: "r2", text: "## Problem\nAB", language: "Python", sections: [], unsourced: [], source: "capture" });
    expect(s.phase).toBe("done");
    expect(s.sourceLabel).toBe("From a capture");
  });
  it("shows a plain failure", () => {
    const s = reduceCoding(initialCoding(), "coding.failed", { message: "No window to capture." });
    expect(s.phase).toBe("error");
    expect(s.error).toBe("No window to capture.");
  });
  it("splits sections and keeps ## inside code fences", () => {
    const md = "## Problem\nText\n## Code\n```python\n## not a heading\nx = 1\n```";
    const secs = splitSections(md);
    expect(secs.map((s) => s.heading)).toEqual(["Problem", "Code"]);
    expect(secs[1].body).toContain("## not a heading");
  });
});

describe("mock reducer", () => {
  const started = reduceMock(initialMock(), "mock.started", {
    persona: { id: "maya", name: "Maya", role: "manager", avatar: "female" }, session_id: "s1", minutes: 15, questions: 5, demo: false,
  });
  it("starts with the full time", () => {
    expect(started.phase).toBe("running");
    expect(started.remaining).toBe(900);
  });
  it("follows the interviewer: caption, speaking with words, listening", () => {
    let s = reduceMock(started, "mock.event", { kind: "caption", text: "Hello there", data: { question_index: 0, total_questions: 5 } });
    expect(s.caption?.text).toBe("Hello there");
    s = reduceMock(s, "mock.event", { kind: "speaking_start", text: "Hello there", words: [{ word: "Hello", start: 0, end: 0.4 }, { word: "there", start: 0.5, end: 0.9 }] });
    expect(s.speaking).toBe(true);
    s = reduceMock(s, "mock.event", { kind: "listening" });
    expect(s.listening).toBe(true);
    expect(s.speaking).toBe(false);
  });
  it("notes when the voice isn't available", () => {
    const s = reduceMock(started, "mock.event", { kind: "state", text: "voice_unavailable", data: { message: "No voice." } });
    expect(s.voiceNote).toBe("No voice.");
  });
  it("ticks, finishes and fails", () => {
    expect(reduceMock(started, "mock.tick", { elapsed_s: 30, remaining_s: 870 }).remaining).toBe(870);
    expect(reduceMock(started, "mock.finished", { session_id: "s1", reason: "time" }).phase).toBe("finished");
    const f = reduceMock(started, "mock.failed", { message: "Stopped." });
    expect(f.phase).toBe("failed");
    expect(f.failMessage).toBe("Stopped.");
  });
  it("clock and word position", () => {
    expect(clock(905)).toBe("15:05");
    expect(clock(-4)).toBe("0:00");
    const words = [{ word: "a", start: 0, end: 1 }, { word: "b", start: 1, end: 2 }];
    expect(wordAt(words, -0.1)).toBe(-1);
    expect(wordAt(words, 1.2)).toBe(1);
  });
});

describe("store", () => {
  it("notifies on change, not on the same value", () => {
    const st = new Store(1);
    const seen: number[] = [];
    const off = st.subscribe((v) => seen.push(v));
    st.set(1);
    st.update((v) => v + 1);
    off();
    st.set(5);
    expect(seen).toEqual([2]);
  });
});
