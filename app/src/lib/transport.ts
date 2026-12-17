import type { Transport } from "./bridge";

/** Inside the desktop app: the Rust side owns the sidecar and forwards lines as events. */
export async function tauriTransport(): Promise<Transport> {
  const { invoke } = await import("@tauri-apps/api/core");
  const { listen } = await import("@tauri-apps/api/event");
  const lineCbs: Array<(l: string) => void> = [];
  const closeCbs: Array<() => void> = [];
  await listen<string>("bridge://line", (e) => lineCbs.forEach((cb) => cb(e.payload)));
  await listen("bridge://closed", () => closeCbs.forEach((cb) => cb()));
  await invoke("bridge_start"); // starts the engine once the listeners are in place, so "ready" is never missed
  return {
    send: (line) => {
      void invoke("bridge_send", { line }).catch(() => closeCbs.forEach((cb) => cb()));
    },
    onLine: (cb) => lineCbs.push(cb),
    onClose: (cb) => closeCbs.push(cb),
  };
}

export const inTauri = (): boolean => typeof (window as any).__TAURI_INTERNALS__ !== "undefined";
