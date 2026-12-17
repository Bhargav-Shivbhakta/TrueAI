// A hash router that moves keyboard focus and screen-reader attention to the new screen's heading on every change.

export type Cleanup = void | (() => void);
export type Screen = (root: HTMLElement, params: string[], query: URLSearchParams) => Cleanup | Promise<Cleanup>;

export interface Route {
  pattern: string; // "projects/:id"
  title: string;
  screen: Screen;
}

export function match(pattern: string, path: string): string[] | null {
  const a = pattern.split("/").filter(Boolean);
  const b = path.split("/").filter(Boolean);
  if (a.length !== b.length) return null;
  const params: string[] = [];
  for (let i = 0; i < a.length; i++) {
    if (a[i].startsWith(":")) params.push(decodeURIComponent(b[i]));
    else if (a[i] !== b[i]) return null;
  }
  return params;
}

export function parseHash(hash: string): { path: string; query: URLSearchParams } {
  const raw = hash.replace(/^#\/?/, "");
  const [path, q = ""] = raw.split("?");
  return { path, query: new URLSearchParams(q) };
}

export class Router {
  private cleanup: (() => void) | null = null;
  private token = 0;
  constructor(
    private root: HTMLElement,
    private routes: Route[],
    private fallback: string,
    private announce: (msg: string) => void,
    /** Return false to stay: the address goes back to the current screen. */
    private beforeLeave: (from: string, to: string) => boolean | void = () => undefined,
  ) {}
  private current = "";

  start(): void {
    window.addEventListener("hashchange", () => void this.render());
    void this.render();
  }

  async render(): Promise<void> {
    const { path, query } = parseHash(location.hash);
    if (this.current && path !== this.current && this.beforeLeave(this.current, path) === false) {
      location.replace(`#/${this.current}`);
      return;
    }
    const my = ++this.token;
    this.cleanup?.();
    this.cleanup = null;
    for (const r of this.routes) {
      const params = match(r.pattern, path);
      if (!params) continue;
      this.current = path;
      document.title = `${r.title} - TrueAI`;
      this.root.replaceChildren();
      const c = await r.screen(this.root, params, query);
      if (my !== this.token) {
        if (typeof c === "function") c();
        return;
      }
      this.cleanup = typeof c === "function" ? c : null;
      this.focusHeading(r.title);
      return;
    }
    location.replace(`#/${this.fallback}`);
  }

  private focusHeading(title: string): void {
    const h = this.root.querySelector<HTMLElement>("h1") ?? this.root.querySelector<HTMLElement>("main");
    if (h) {
      h.setAttribute("tabindex", "-1");
      h.focus({ preventScroll: false });
    }
    this.announce(title);
  }
}
