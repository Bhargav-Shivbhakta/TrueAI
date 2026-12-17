export interface CodingTarget {
  kind: "window" | "screen" | "none";
  title: string;
  process: string;
  source: string;
  id: number | string | null;
}
export interface CodingState {
  phase: "idle" | "confirming" | "capturing" | "thinking" | "streaming" | "done" | "error";
  requestId: string;
  kind: string;
  title: string;
  text: string;
  language: string;
  sections: string[];
  unsourced: string[];
  error: string;
  sourceLabel: string;
}

export const initialCoding = (): CodingState => ({
  phase: "idle", requestId: "", kind: "", title: "", text: "", language: "", sections: [], unsourced: [], error: "",
  sourceLabel: "",
});

export const SOURCE_LABELS: Record<string, string> = {
  capture: "From a capture", upload: "From a photo", clipboard: "From the clipboard", text: "From pasted text",
};

export function reduceCoding(s: CodingState, name: string, d: any): CodingState {
  if (d?.request_id && s.requestId && d.request_id !== s.requestId) return s; // an older request: ignore
  switch (name) {
    case "coding.begin":
      return { ...initialCoding(), phase: d.kind === "capture" ? "capturing" : "thinking", requestId: d.request_id, kind: d.kind, title: d.title ?? "" };
    case "coding.status":
      return { ...s, phase: d.phase === "capturing" ? "capturing" : s.phase === "streaming" ? s.phase : "thinking", title: d.title || s.title };
    case "coding.token":
      return { ...s, phase: "streaming", text: s.text + d.text };
    case "coding.done":
      return {
        ...s, phase: "done", text: d.text, language: d.language, sections: d.sections, unsourced: d.unsourced,
        title: d.title || s.title, sourceLabel: SOURCE_LABELS[d.source] ?? "",
      };
    case "coding.failed":
      return { ...s, phase: "error", error: d.message };
    default:
      return s;
  }
}

/** The six sections the engine always returns, in order, split out of the streamed markdown. */
export interface Section {
  heading: string;
  body: string;
}
export function splitSections(md: string): Section[] {
  const out: Section[] = [];
  let cur: Section | null = null;
  let fence = false;
  for (const line of md.split(/\r?\n/)) {
    if (line.startsWith("```")) fence = !fence;
    const m = !fence && /^##\s+(.*)$/.exec(line);
    if (m) {
      cur = { heading: m[1].trim(), body: "" };
      out.push(cur);
    } else if (cur) {
      cur.body += (cur.body ? "\n" : "") + line;
    }
  }
  return out.map((s) => ({ ...s, body: s.body.trim() }));
}
