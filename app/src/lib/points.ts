// Mirrors app_bridge/points.py for answer text that is still streaming. Both are tested with the same cases.

export interface Point {
  kind: "point" | "honest" | "draft";
  text: string;
  source: string;
  warn: boolean;
}

const TAG = /\[([^\]:]+)(?::\s*([^\]]+))?\]\s*$/;
const LABELS: Record<string, string> = {
  "general knowledge": "General knowledge",
  approach: "Approach",
  "your views": "Your views",
  "honest answer": "Honest answer",
};

export function parsePoints(text: string, unsourced: string[] = []): Point[] {
  const flagged = new Set(unsourced.map((u) => u.trim()));
  const out: Point[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim().replace(/^[-*\u2022\s]+/, "").trim();
    if (!line) continue;
    let source = "";
    let body = line;
    const m = TAG.exec(line);
    if (m) {
      const kind = m[1].trim();
      const name = (m[2] ?? "").trim();
      source = name || LABELS[kind.toLowerCase()] || kind;
      body = line.slice(0, m.index).trim();
    }
    const low = body.toLowerCase();
    const kind: Point["kind"] = low.startsWith("not in your profile") ? "honest" : low.startsWith("make this yours") ? "draft" : "point";
    out.push({ kind, text: body, source, warn: flagged.has(line) || flagged.has(body) });
  }
  return out;
}

/** While tokens stream, a line without its newline yet is shown as is; its tag is read once the line is complete. */
export function streamingPoints(text: string): Point[] {
  return parsePoints(text);
}
