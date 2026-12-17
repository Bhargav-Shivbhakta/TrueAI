import type { Transport } from "./bridge";

// Imported only behind import.meta.env.DEV (main.ts), so a production bundle doesn't contain it at all; the
// app's CSP (connect-src = 'self') would refuse the socket anyway.
/** Development only (never in a production build): the engine over a localhost WebSocket with a token. */
export function devWebSocketTransport(url: string): Transport {
  const ws = new WebSocket(url);
  const lineCbs: Array<(l: string) => void> = [];
  const closeCbs: Array<() => void> = [];
  const queue: string[] = [];
  ws.onopen = () => queue.splice(0).forEach((l) => ws.send(l));
  ws.onmessage = (e) => lineCbs.forEach((cb) => cb(String(e.data)));
  ws.onclose = () => closeCbs.forEach((cb) => cb());
  return {
    send: (line) => (ws.readyState === WebSocket.OPEN ? ws.send(line) : queue.push(line)),
    onLine: (cb) => lineCbs.push(cb),
    onClose: (cb) => closeCbs.push(cb),
  };
}
