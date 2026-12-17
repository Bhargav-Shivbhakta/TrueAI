// The app's side of the engine protocol (docs/APP_BRIDGE.md): one JSON object per line, requests with an id,
// events without one. Transports carry the lines; this file knows nothing about Tauri or sockets.

export interface Transport {
  send(line: string): void;
  onLine(cb: (line: string) => void): void;
  onClose(cb: () => void): void;
}

export class BridgeError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly data: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "BridgeError";
  }
}

export interface Hello {
  protocol: number;
  version: string;
  engine: "real" | "fake";
  demo: boolean;
  hotkey: string;
  consent_statement: string;
  free_minutes: number;
  demo_speed?: number;
}

type Handler = (data: any) => void;
interface Pending {
  resolve: (v: any) => void;
  reject: (e: BridgeError) => void;
  timer?: ReturnType<typeof setTimeout>;
}

export const PROTOCOL_VERSION = 1;
const DEFAULT_TIMEOUT_MS = 30_000;

export class Bridge {
  private nextId = 1;
  private pending = new Map<number, Pending>();
  private handlers = new Map<string, Set<Handler>>();
  private any = new Set<(name: string, data: any) => void>();
  private closed = false;
  readonly ready: Promise<Hello>;
  private resolveReady!: (h: Hello) => void;
  private rejectReady!: (e: BridgeError) => void;

  constructor(private t: Transport) {
    this.ready = new Promise((res, rej) => {
      this.resolveReady = res;
      this.rejectReady = rej;
    });
    this.ready.catch(() => undefined); // surfaced through request(), not as an unhandled rejection
    t.onLine((line) => this.receive(line));
    t.onClose(() => this.lost());
  }

  get isClosed(): boolean {
    return this.closed;
  }

  request<T = any>(method: string, params: Record<string, unknown> = {}, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<T> {
    if (this.closed) return Promise.reject(engineLost());
    const id = this.nextId++;
    return new Promise<T>((resolve, reject) => {
      const p: Pending = { resolve, reject };
      if (timeoutMs > 0) {
        p.timer = setTimeout(() => {
          this.pending.delete(id);
          reject(new BridgeError("timeout", "TrueAI's engine didn't answer in time. Try again; if it keeps happening, restart the app."));
        }, timeoutMs);
      }
      this.pending.set(id, p);
      this.t.send(JSON.stringify({ id, method, params }));
    });
  }

  /** Fire and forget (no response is sent): used for the microphone stream. */
  notify(method: string, params: Record<string, unknown> = {}): void {
    if (!this.closed) this.t.send(JSON.stringify({ method, params }));
  }

  on(event: string, h: Handler): () => void {
    const set = this.handlers.get(event) ?? new Set();
    set.add(h);
    this.handlers.set(event, set);
    return () => set.delete(h);
  }

  onAny(h: (name: string, data: any) => void): () => void {
    this.any.add(h);
    return () => this.any.delete(h);
  }

  private receive(line: string): void {
    let msg: any;
    try {
      msg = JSON.parse(line);
    } catch {
      return; // not ours (a stray log line): ignore
    }
    if (typeof msg !== "object" || msg === null) return;
    if (typeof msg.event === "string") {
      if (msg.event === "ready") {
        if (msg.data?.protocol !== PROTOCOL_VERSION) {
          this.rejectReady(new BridgeError("protocol", "This version of TrueAI's app and engine don't match. Update TrueAI."));
        } else {
          this.resolveReady(msg.data as Hello);
        }
      }
      this.handlers.get(msg.event)?.forEach((h) => h(msg.data ?? {}));
      this.any.forEach((h) => h(msg.event, msg.data ?? {}));
      return;
    }
    const p = typeof msg.id === "number" ? this.pending.get(msg.id) : undefined;
    if (!p) return;
    this.pending.delete(msg.id);
    if (p.timer) clearTimeout(p.timer);
    if (msg.ok) p.resolve(msg.result);
    else p.reject(new BridgeError(msg.error?.code ?? "internal", msg.error?.message ?? "Something went wrong.", msg.error?.data));
  }

  private lost(): void {
    if (this.closed) return;
    this.closed = true;
    const err = engineLost();
    this.rejectReady(err);
    for (const [id, p] of this.pending) {
      if (p.timer) clearTimeout(p.timer);
      p.reject(err);
      this.pending.delete(id);
    }
    this.handlers.get("engine.lost")?.forEach((h) => h({}));
    this.any.forEach((h) => h("engine.lost", {}));
  }
}

const engineLost = () =>
  new BridgeError("engine_lost", "TrueAI's engine stopped. Your profile and hours are safe. Restart the app to continue.");
