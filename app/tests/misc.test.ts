import { describe, expect, it } from "vitest";
import { match, parseHash } from "../src/lib/router";
import { esc, html, raw } from "../src/lib/html";
import { hours, money, plural } from "../src/lib/format";
import { prettyKeys } from "../src/tauri/platform";
import { renderHelp, prose } from "../src/components/code-help";
import { b64ToBytes, bytesToB64, pcm16ToFloat } from "../src/audio/pcm";
import { micError } from "../src/audio/mic";
import { greeting } from "../src/screens/home";

describe("router", () => {
  it("matches patterns and parameters", () => {
    expect(match("projects/:id", "projects/abc")).toEqual(["abc"]);
    expect(match("projects", "projects/abc")).toBeNull();
    expect(match("home", "home")).toEqual([]);
  });
  it("reads the hash and its query", () => {
    const r = parseHash("#/mock/setup?free=1");
    expect(r.path).toBe("mock/setup");
    expect(r.query.get("free")).toBe("1");
  });
});

describe("html escaping", () => {
  it("escapes what the AI, a resume or a window title could contain", () => {
    expect(html`<p>${"<img src=x onerror=alert(1)>"}</p>`.value).toBe("<p>&lt;img src=x onerror=alert(1)&gt;</p>");
    expect(html`${raw("<b>ok</b>")}`.value).toBe("<b>ok</b>");
    expect(esc(`"'&`)).toBe("&quot;&#39;&amp;");
    expect(html`${[html`<i>${"<"}</i>`, false, null]}`.value).toBe("<i>&lt;</i>");
  });
  it("escapes streamed help, including inside code blocks", () => {
    const out = renderHelp("## Code\n```python\nif a < b: print('<script>')\n```").value;
    expect(out).not.toContain("<script>");
    expect(out).toContain("&lt;script&gt;");
  });
});

describe("help text", () => {
  it("joins lines of one paragraph and keeps lists apart", () => {
    const out = prose("one\ntwo\n\n- a\n- b", false).value;
    expect(out).toContain("<p class=\"\">one two</p>");
    expect(out).toContain("<li>a</li><li>b</li>");
  });
});

describe("format", () => {
  it("formats hours, money and plurals", () => {
    expect(hours(38.5)).toBe("38.5");
    expect(hours(40)).toBe("40.0");
    expect(money(250)).toBe("$250");
    expect(money(214.234)).toBe("$214.23");
    expect(plural(1, "minute")).toBe("1 minute");
    expect(plural(2, "minute")).toBe("2 minutes");
  });
  it("greets by the time of day", () => {
    expect(greeting(9, "Alex")).toBe("Good morning, Alex.");
    expect(greeting(14, "")).toBe("Good afternoon.");
    expect(greeting(20, "A")).toBe("Good evening, A.");
  });
});

describe("shortcut text", () => {
  it("shows Ctrl on Windows and Cmd on a Mac", () => {
    expect(prettyKeys("CommandOrControl+Shift+Space", "windows")).toBe("Ctrl+Shift+Space");
    expect(prettyKeys("CommandOrControl+Shift+Space", "macos")).toBe("Cmd+Shift+Space");
  });
});

describe("audio helpers", () => {
  it("round-trips base64 and reads 16-bit samples", () => {
    const bytes = new Uint8Array([0, 0, 255, 127, 0, 128, 7]);
    expect(Array.from(b64ToBytes(bytesToB64(bytes)))).toEqual(Array.from(bytes));
    const f = pcm16ToFloat(bytes);
    expect(f.length).toBe(3); // the odd last byte is dropped
    expect(f[0]).toBe(0);
    expect(f[2]).toBe(-1);
  });
  it("explains microphone problems in plain words", () => {
    expect(micError({ name: "NotAllowedError" }).problem).toBe("denied");
    expect(micError({ name: "NotFoundError" }).message).toMatch(/No microphone/);
    expect(micError({ name: "NotReadableError" }).problem).toBe("busy");
    expect(micError(new Error("x")).problem).toBe("other");
  });
});

describe("counts read naturally", () => {
  it("says 1 minute, not 1 minutes", async () => {
    const { minutesLeftLabel, secondsLabel, hoursLeftLabel } = await import("../src/lib/format");
    expect(minutesLeftLabel(60)).toBe("1 minute left");
    expect(minutesLeftLabel(59.9)).toBe("1 minute left");
    expect(minutesLeftLabel(120)).toBe("2 minutes left");
    expect(minutesLeftLabel(90)).toBe("2 minutes left");
    expect(minutesLeftLabel(0)).toBe("");
    expect(secondsLabel(1)).toBe("1 second");
    expect(secondsLabel(0.9)).toBe("0.9 seconds");
    expect(hoursLeftLabel(1)).toBe("1 hour left");
    expect(hoursLeftLabel(38.5)).toBe("38.5 hours left");
    expect(hoursLeftLabel(0)).toBe("0 hours left");
  });
});

describe("dates", () => {
  it("reads a pass end date as written", async () => {
    const { dateLabel } = await import("../src/lib/format");
    expect(dateLabel("2027-01-07")).toBe("Jan 7, 2027");
    expect(dateLabel("2027-01-07T00:00:00+00:00")).toBe("Jan 7, 2027");
    expect(dateLabel("soon")).toBe("soon");
  });
});

describe("the hours chip", () => {
  it("shows only with a pass, or during the free mock interview", async () => {
    const { chipLabel } = await import("../src/components/chrome");
    const usage = { has_pass: true, hours_total: 50, hours_used: 11.5, hours_left: 38.5, pass_ends: "2027-01-07" };
    expect(chipLabel({ usage, refund: null, error: "" })).toBe("38.5 hours left");
    const none = { usage: { ...usage, has_pass: false, hours_left: 0, hours_total: 0 }, refund: null, error: "" };
    expect(chipLabel(none)).toBe("");
    expect(chipLabel({ usage: null, refund: null, error: "offline" })).toBe("");
    expect(chipLabel(none, true)).toBe("Free mock interview");
  });
});

describe("what the screens promise", () => {
  it("makes no claim the product can't keep (the pass has a 50-hour cap; answers can be flagged)", async () => {
    const { readFileSync, readdirSync } = await import("node:fs");
    const { join } = await import("node:path");
    const dir = join(__dirname, "../src/screens");
    const text = readdirSync(dir).map((f) => readFileSync(join(dir, f), "utf-8")).join("\n");
    for (const claim of [/unlimited/i, /under a second/i, /never made up/i, /best AI models?/i, /stay on your computer/i])
      expect(text).not.toMatch(claim);
  });
});

describe("router guard", () => {
  it("keeps the current screen when leaving isn't allowed (a running live session)", async () => {
    const { Router } = await import("../src/lib/router");
    const root = document.createElement("div");
    const shown: string[] = [];
    const screen = (name: string) => (r: HTMLElement) => { r.innerHTML = `<h1>${name}</h1>`; shown.push(name); };
    location.hash = "#/live";
    let running = true;
    const router = new Router(root, [{ pattern: "live", title: "Live", screen: screen("live") },
      { pattern: "home", title: "Home", screen: screen("home") }, { pattern: "debrief/:id", title: "D", screen: screen("debrief") }],
      "home", () => undefined, (from, to) => !(from === "live" && running && !to.startsWith("debrief/")));
    await router.render();
    location.hash = "#/home";
    await router.render();
    expect(location.hash).toBe("#/live");
    expect(shown).toEqual(["live"]);
    location.hash = "#/debrief/x";
    await router.render();
    expect(shown).toEqual(["live", "debrief"]);
    running = false;
  });
});
