// The live panel's coding help: once help is on screen, the ways to add a problem fold into one line.
import { describe, expect, it } from "vitest";
import { mountCodeHelp } from "../src/components/code-help";
import { Store } from "../src/state/store";
import { initialCoding, reduceCoding } from "../src/state/coding";
import { defaultPrefs } from "../src/ctx";

function fakeCtx() {
  const coding = new Store(initialCoding());
  const requests: Array<[string, any]> = [];
  const bridge = {
    request: async (method: string, params: any) => {
      requests.push([method, params]);
      if (method === "coding.target") return { kind: "window", title: "Two Sum - LeetCode", process: "chrome", source: "auto", id: 2 };
      return {};
    },
  };
  return { ctx: { coding, prefs: new Store(defaultPrefs()), hello: { hotkey: "CommandOrControl+Shift+Space" }, bridge } as any, requests };
}

describe("coding help layout", () => {
  it("shows every way to add a problem before any help", () => {
    const host = document.createElement("section");
    const { ctx } = fakeCtx();
    mountCodeHelp(host, ctx);
    expect((host.querySelector("#inputs") as HTMLElement).hidden).toBe(false);
    expect((host.querySelector("#again") as HTMLElement).hidden).toBe(true);
  });

  it("folds them into one 'New capture' line once help arrives, and opens them again on request", () => {
    const host = document.createElement("section");
    document.body.appendChild(host);
    const { ctx } = fakeCtx();
    mountCodeHelp(host, ctx);
    ctx.coding.update((s: any) => reduceCoding(s, "coding.begin", { request_id: "r1", kind: "text", title: "" }));
    ctx.coding.update((s: any) => reduceCoding(s, "coding.done", { request_id: "r1", text: "## Problem\nAdd two numbers.", language: "Python", sections: ["Problem"], unsourced: [], source: "text" }));
    const inputs = host.querySelector("#inputs") as HTMLElement;
    const more = host.querySelector("#more-ways") as HTMLButtonElement;
    expect(inputs.hidden).toBe(true);
    expect((host.querySelector("#again") as HTMLElement).hidden).toBe(false);
    expect(host.querySelector("#new-capture")?.textContent).toBe("New capture");
    expect(more.getAttribute("aria-expanded")).toBe("false");
    // the "New capture" line comes before the help in reading and tab order
    const help = host.querySelector("#help") as HTMLElement;
    expect(host.querySelector("#again")!.compareDocumentPosition(help) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    more.click();
    expect(inputs.hidden).toBe(false);
    expect(more.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement?.id).toBe("capture");
    more.click();
    expect(inputs.hidden).toBe(true);
    host.remove();
  });

  it("joins a paragraph that the AI wrapped across lines", async () => {
    const { renderHelp } = await import("../src/components/code-help");
    const out = renderHelp("## Approach\nI would walk the list once and keep a map of\nthe numbers I have seen.").value;
    expect(out).toContain("keep a map of the numbers I have seen.");
    expect(out.match(/<p/g)?.length).toBe(1);
  });
});
