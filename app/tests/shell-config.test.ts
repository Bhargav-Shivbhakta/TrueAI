// The app is visible by design (CONTRIBUTING.md): nothing in the shell may hide it from screen capture or sharing,
// make it click-through, or record the user's camera or microphone. These tests read the shell's files.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

const ROOT = join(__dirname, "..");
const SKIP = new Set(["node_modules", "dist", "target", "gen"]);
function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    if (SKIP.has(name)) continue;
    const p = join(dir, name);
    if (statSync(p).isDirectory()) walk(p, out);
    else out.push(p);
  }
  return out;
}
const read = (p: string) => readFileSync(p, "utf-8");
const TEXT = /\.(rs|toml|json|plist|ts|js|html|css)$/;

// The same names the repository's compliance gate looks for (tools/compliance_check.py). They are written in pieces
// so this file does not itself contain them (the gate scans every file under app/).
const piece = (...p: string[]) => p.join("");
const HIDING = new RegExp(
  [
    piece("SetWindow", "DisplayAffinity"), piece("WDA_", "EXCLUDE", "FROMCAPTURE"), piece("WDA_", "MONITOR"),
    piece("NSWindow", "SharingNone"), piece("set_?sharing", "_?type"), piece("\\.sharing", "Type\\s*=(?!=)"),
    piece("content[_-]?", "protect(?:ed|ion)"), piece("exclude[_-]?from[_-]?(?:screen[_-]?)?", "(?:capture|shar(?:e|ing))"),
    piece("WS_EX_", "TRANSPARENT"), piece("set_?ignore_?", "cursor_?events"), piece("set_?ignore_?", "mouse_?events"),
  ].join("|"),
  "i",
);

describe("the shell never hides the window", () => {
  const files = [...walk(join(ROOT, "src-tauri")), ...walk(join(ROOT, "src")), ...walk(join(ROOT, "public"))].filter(
    (p) => TEXT.test(p) && !p.endsWith("shell-config.test.ts"),
  );
  it("has files to check", () => {
    expect(files.length).toBeGreaterThan(20);
  });
  it("has no window-hiding or click-through setting anywhere in the shell or the pages", () => {
    const hits = files.filter((p) => HIDING.test(read(p))).map((p) => relative(ROOT, p));
    expect(hits).toEqual([]);
  });
  it("grants the window only the permissions it needs", () => {
    const cap = JSON.parse(read(join(ROOT, "src-tauri/capabilities/default.json")));
    const ids = cap.permissions.map((p: string | { identifier: string }) => (typeof p === "string" ? p : p.identifier));
    expect(ids.filter((i: string) => /protect|ignore-cursor|ignore-mouse|decorations|skip-taskbar|visible-on-all/.test(i))).toEqual([]);
    expect(ids.some((i: string) => i.includes("shell") || i.includes("fs:") || i.includes("http:"))).toBe(false);
    // least privilege: exactly what src/ uses, and no default bundles (core:default grants menus, tray, paths...)
    expect([...ids].sort()).toEqual([
      "core:event:allow-listen", "core:event:allow-unlisten", "core:window:allow-inner-size",
      "core:window:allow-scale-factor", "core:window:allow-set-always-on-top", "core:window:allow-set-focus",
      "core:window:allow-set-min-size", "core:window:allow-set-size", "global-shortcut:allow-register",
      "global-shortcut:allow-unregister", "opener:allow-open-url",
    ]);
  });
  it("opens only the system's privacy settings pages", () => {
    const cap = JSON.parse(read(join(ROOT, "src-tauri/capabilities/default.json")));
    const opener = cap.permissions.find((p: any) => typeof p === "object" && p.identifier === "opener:allow-open-url");
    expect(opener.allow.map((a: { url: string }) => a.url).sort()).toEqual(["ms-settings:*", "x-apple.systempreferences:*"]);
  });
  it("window settings are an ordinary window", () => {
    const conf = JSON.parse(read(join(ROOT, "src-tauri/tauri.conf.json")));
    const win = conf.app.windows[0];
    for (const key of ["transparent", "decorations", "skipTaskbar", "visibleOnAllWorkspaces", piece("content", "Protected"), "focus"])
      expect(win[key]).toBeUndefined();
    expect(JSON.stringify(conf)).not.toContain("$schema");
  });
});

describe("what the pages are allowed to load", () => {
  const conf = JSON.parse(read(join(ROOT, "src-tauri/tauri.conf.json")));
  const csp: string = conf.app.security.csp;
  it("loads everything from the app itself", () => {
    expect(csp).toContain("default-src 'self'");
    expect(csp).not.toMatch(/https?:|wss?:|\*/);
    expect(csp).not.toMatch(/'unsafe-eval'/);
  });
  it("allows WebAssembly only because the avatars need the meshopt decoder", () => {
    // 'wasm-unsafe-eval' lets three.js's MeshoptDecoder compile its WebAssembly (no JavaScript eval). The two
    // avatars are meshopt-compressed; if they ever stop being, drop 'wasm-unsafe-eval' from the CSP.
    expect(csp).toContain("'wasm-unsafe-eval'");
    for (const glb of ["female.glb", "male.glb"]) {
      const buf = readFileSync(join(ROOT, "public/avatars", glb));
      const json = JSON.parse(buf.subarray(20, 20 + buf.readUInt32LE(12)).toString("utf-8"));
      expect(json.extensionsRequired).toContain("EXT_meshopt_compression");
    }
  });
  it("can't reach the development WebSocket from a production build", () => {
    // connect-src falls back to default-src 'self': ws://127.0.0.1 is refused in the app, and the page only
    // builds the dev transport when Vite's import.meta.env.DEV is true (main.ts).
    expect(csp).not.toMatch(/connect-src/);
    const main = read(join(ROOT, "src/main.ts"));
    expect(main).toMatch(/if \(import\.meta\.env\.DEV && ws\) \{\s*const \{ devWebSocketTransport \} = await import\("\.\/lib\/dev-transport"\)/);
    expect(read(join(ROOT, "src/lib/transport.ts"))).not.toContain("WebSocket");
  });
  it("has no CDN or remote address in the source", () => {
    const files = walk(join(ROOT, "src")).filter((p) => /\.(ts|css|html)$/.test(p));
    const urls = files.flatMap((p) => (read(p).match(/https?:\/\/[^\s"'`)]+/g) ?? []).map((u) => `${relative(ROOT, p)} ${u}`));
    expect(urls.filter((u: string) => !/ (https?:\/\/(127\.0\.0\.1|localhost))/.test(u))).toEqual([]);
  });
});

describe("the camera and microphone are never recorded", () => {
  it("uses no recorder or capture-to-file API", () => {
    const files = walk(join(ROOT, "src")).filter((p) => p.endsWith(".ts"));
    const hits = files.filter((p) => /MediaRecorder|captureStream|ImageCapture|createMediaStreamDestination.*record/.test(read(p)));
    // createMediaStreamDestination is used by the interviewer's own voice (player.ts), never for the user's devices.
    expect(hits.map((p) => relative(ROOT, p))).toEqual([]);
  });
  it("macOS asks for the microphone and camera with plain explanations", () => {
    const plist = read(join(ROOT, "src-tauri/Info.plist"));
    expect(plist).toContain("NSMicrophoneUsageDescription");
    expect(plist).toContain("never recorded");
  });
});
