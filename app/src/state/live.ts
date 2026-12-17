import { type Point, parsePoints } from "../lib/points";

export interface LiveAnswer {
  id: number;
  text: string;
  points: Point[];
  done: boolean;
  firstTokenS: number | null;
}
export interface Banner {
  kind: string;
  message: string;
}
export interface LiveState {
  phase: "idle" | "starting" | "listening" | "paused" | "ended";
  banner: Banner | null;
  question: { id: number; text: string; qtype: string; grounding: string } | null;
  answer: LiveAnswer | null;
  pinned: boolean;
  waiting: LiveAnswer | null; // an answer that arrived while the current one is pinned
  hoursLeft: number | null;
  ended: { sessionId: string; usageReported: boolean; reason: string } | null;
}

export const initialLive = (): LiveState => ({
  phase: "idle", banner: null, question: null, answer: null, pinned: false, waiting: null, hoursLeft: null, ended: null,
});

const blank = (id: number): LiveAnswer => ({ id, text: "", points: [], done: false, firstTokenS: null });

/** Where an answer with this id lives right now: on screen, or waiting behind a pinned one. */
function slot(s: LiveState, id: number): "answer" | "waiting" {
  if (s.waiting?.id === id) return "waiting";
  if (s.answer?.id === id) return "answer";
  return s.pinned && s.answer?.done ? "waiting" : "answer";
}

function patch(s: LiveState, id: number, fn: (a: LiveAnswer) => LiveAnswer): LiveState {
  const where = slot(s, id);
  const cur = (where === "answer" ? s.answer : s.waiting) ?? blank(id);
  return { ...s, [where]: fn(cur.id === id ? cur : blank(id)) };
}

export function reduceLive(s: LiveState, name: string, d: any): LiveState {
  switch (name) {
    case "live.started":
      return { ...initialLive(), phase: "listening", hoursLeft: d.hours_left ?? null };
    case "live.question": {
      const question = { id: d.id, text: d.text, qtype: d.qtype, grounding: d.grounding };
      if (s.pinned && s.answer?.done) return { ...s, question, waiting: blank(d.id) };
      return { ...s, question, answer: blank(d.id), waiting: null };
    }
    case "live.token":
      return patch(s, d.id, (a) => {
        const text = d.restart ? d.text : a.text + d.text;
        return { ...a, text, points: parsePoints(text), done: false };
      });
    case "live.answer":
      return patch(s, d.id, (a) => ({ ...a, points: d.points, done: true, firstTokenS: d.first_token_s ?? null }));
    case "live.status": {
      if (d.kind === "paused") return { ...s, phase: "paused", banner: { kind: "paused", message: d.message } };
      if (d.kind === "listening") return { ...s, phase: "listening", banner: null };
      return { ...s, banner: d.message ? { kind: d.kind, message: d.message } : null };
    }
    case "live.tick":
      return { ...s, hoursLeft: d.hours_left };
    case "live.ended":
      return { ...s, phase: "ended", ended: { sessionId: d.session_id, usageReported: d.usage_reported, reason: d.reason } };
    default:
      return s;
  }
}

export function setPinned(s: LiveState, pinned: boolean): LiveState {
  if (pinned || !s.waiting) return { ...s, pinned };
  return { ...s, pinned, answer: s.waiting, waiting: null };
}

export function showWaiting(s: LiveState): LiveState {
  return s.waiting ? { ...s, answer: s.waiting, waiting: null } : s;
}
