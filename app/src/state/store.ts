// A very small store: state, a reducer-style update, and subscribers.
export type Listener<T> = (s: T) => void;

export class Store<T> {
  private listeners = new Set<Listener<T>>();
  constructor(private state: T) {}
  get(): T {
    return this.state;
  }
  set(next: T): void {
    if (next === this.state) return;
    this.state = next;
    this.listeners.forEach((l) => l(next));
  }
  update(fn: (s: T) => T): void {
    this.set(fn(this.state));
  }
  subscribe(l: Listener<T>): () => void {
    this.listeners.add(l);
    return () => this.listeners.delete(l);
  }
}
