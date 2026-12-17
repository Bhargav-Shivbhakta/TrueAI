import { describe, expect, it, vi } from "vitest";
import { Bridge, BridgeError, type Transport } from "../src/lib/bridge";

function fake() {
  const sent: any[] = [];
  let line: (l: string) => void = () => undefined;
  let close: () => void = () => undefined;
  const t: Transport = { send: (l) => sent.push(JSON.parse(l)), onLine: (cb) => (line = cb), onClose: (cb) => (close = cb) };
  return { t, sent, push: (m: unknown) => line(JSON.stringify(m)), raw: (s: string) => line(s), close: () => close() };
}
const hello = { protocol: 1, version: "0", engine: "fake", demo: true, hotkey: "X", consent_statement: "", free_minutes: 15 };

describe("Bridge", () => {
  it("matches answers to requests by id", async () => {
    const f = fake();
    const b = new Bridge(f.t);
    const a = b.request("one");
    const c = b.request("two");
    f.push({ id: f.sent[1].id, ok: true, result: "second" });
    f.push({ id: f.sent[0].id, ok: true, result: "first" });
    expect(await a).toBe("first");
    expect(await c).toBe("second");
  });
  it("turns an error answer into a BridgeError with its code", async () => {
    const f = fake();
    const b = new Bridge(f.t);
    const p = b.request("x");
    f.push({ id: f.sent[0].id, ok: false, error: { code: "consent_required", message: "Ask first." } });
    await expect(p).rejects.toMatchObject({ code: "consent_required", message: "Ask first." });
  });
  it("is ready on the engine's hello, and refuses a different protocol", async () => {
    const f = fake();
    const b = new Bridge(f.t);
    f.push({ event: "ready", data: hello });
    expect((await b.ready).protocol).toBe(1);
    const g = fake();
    const b2 = new Bridge(g.t);
    g.push({ event: "ready", data: { ...hello, protocol: 99 } });
    await expect(b2.ready).rejects.toBeInstanceOf(BridgeError);
  });
  it("delivers events to listeners and to onAny", () => {
    const f = fake();
    const b = new Bridge(f.t);
    const one = vi.fn(), any = vi.fn();
    const off = b.on("live.token", one);
    b.onAny(any);
    f.push({ event: "live.token", data: { text: "a" } });
    off();
    f.push({ event: "live.token", data: { text: "b" } });
    expect(one).toHaveBeenCalledTimes(1);
    expect(any).toHaveBeenCalledTimes(2);
  });
  it("ignores stray lines that are not JSON", () => {
    const f = fake();
    const b = new Bridge(f.t);
    f.raw("some log line");
    f.raw("42");
    expect(b.isClosed).toBe(false);
  });
  it("sends notifications without an id", () => {
    const f = fake();
    const b = new Bridge(f.t);
    b.notify("mock.mic", { pcm_b64: "AA==" });
    expect(f.sent[0]).toEqual({ method: "mock.mic", params: { pcm_b64: "AA==" } });
  });
  it("times out a request with a plain message", async () => {
    vi.useFakeTimers();
    const f = fake();
    const b = new Bridge(f.t);
    const p = b.request("slow", {}, 1000);
    const check = expect(p).rejects.toMatchObject({ code: "timeout" });
    await vi.advanceTimersByTimeAsync(1001);
    await check;
    vi.useRealTimers();
  });
  it("fails waiting requests when the engine stops, and says so to listeners", async () => {
    const f = fake();
    const b = new Bridge(f.t);
    const lost = vi.fn();
    b.on("engine.lost", lost);
    const p = b.request("x");
    f.close();
    await expect(p).rejects.toMatchObject({ code: "engine_lost" });
    await expect(b.request("y")).rejects.toMatchObject({ code: "engine_lost" });
    expect(lost).toHaveBeenCalledTimes(1);
  });
});
