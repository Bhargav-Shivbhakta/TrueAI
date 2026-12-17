import type { Point } from "../lib/points";
import { type Raw, html } from "../lib/html";

const QTYPE: Record<string, string> = {
  technical: "Technical question", behavioral: "Behavioral question", design: "System design question",
  coding: "Coding question", situational: "Situational question",
};
export const qtypeLabel = (t: string): string => QTYPE[t] ?? "Question";

/** Talking points with the source in the margin (the design's margin device). An honest line is one ochre box. */
export function renderPoints(points: Point[], style = "column-gap:12px", txtStyle = "padding-left:12px;font-size:17px;line-height:1.45"): Raw {
  const out: Raw[] = [];
  for (let i = 0; i < points.length; i++) {
    const p = points[i];
    if (p.kind === "honest") {
      const next = points[i + 1];
      const line = next && next.source.toLowerCase() === "honest answer" ? next : null;
      if (line) i++;
      const gap = p.text.replace(/^not in your profile:?\s*/i, "");
      out.push(html`<div class="flag" style="font-size:14px"><strong>Not in your profile:</strong> ${gap}${line ? html` An honest line: <span class="serif" style="font-size:16px">“${line.text}”</span>` : ""}</div>`);
    } else if (p.kind === "draft") {
      out.push(html`<div class="flag" style="font-size:14px"><strong>Make this yours:</strong> <span class="serif" style="font-size:16px">${p.text.replace(/^make this yours:?\s*/i, "")}</span></div>`);
    } else {
      out.push(html`<div class="m" style="${style}"><div class="src">${p.source}</div><div class="txt serif" style="${txtStyle}">${p.warn ? html`<span class="warn-tag">Check this: </span>` : ""}${p.text}</div></div>`);
    }
  }
  return html`${out}`;
}
