export interface Word {
  word: string;
  start: number;
  end: number;
}
export interface MockState {
  phase: "idle" | "starting" | "running" | "finished" | "failed";
  persona: { id: string; name: string; role: string; avatar: "female" | "male" } | null;
  sessionId: string;
  speaking: boolean;
  listening: boolean;
  caption: { text: string; words: Word[]; seq: number } | null;
  voiceNote: string;
  heard: string;
  elapsed: number;
  remaining: number;
  questionIndex: number;
  totalQuestions: number;
  endedReason: string;
  failMessage: string;
  statusMessage: string;
  demo: boolean;
  free: boolean;
}

export const initialMock = (): MockState => ({
  phase: "idle", persona: null, sessionId: "", speaking: false, listening: false, caption: null, voiceNote: "", heard: "",
  elapsed: 0, remaining: 0, questionIndex: -1, totalQuestions: 0, endedReason: "", failMessage: "", statusMessage: "", demo: false, free: false,
});

export function reduceMock(s: MockState, name: string, d: any): MockState {
  switch (name) {
    case "mock.started":
      return {
        ...initialMock(), phase: "running", persona: d.persona, sessionId: d.session_id, remaining: d.minutes * 60,
        totalQuestions: d.questions, demo: !!d.demo, free: !!d.free,
      };
    case "mock.event":
      return reduceEvent(s, d);
    case "mock.tick":
      return { ...s, elapsed: d.elapsed_s, remaining: d.remaining_s };
    case "mock.heard":
      return { ...s, heard: d.text };
    case "mock.status":
      return { ...s, statusMessage: d.message };
    case "mock.finished":
      return { ...s, phase: "finished", speaking: false, listening: false, endedReason: d.reason, sessionId: d.session_id };
    case "mock.failed":
      return { ...s, phase: "failed", speaking: false, listening: false, failMessage: d.message };
    default:
      return s;
  }
}

function reduceEvent(s: MockState, e: any): MockState {
  switch (e.kind) {
    case "caption":
      return {
        ...s, heard: "", caption: { text: e.text, words: [], seq: (s.caption?.seq ?? 0) + 1 },
        questionIndex: e.data?.turn_kind === "intro" ? s.questionIndex : (e.data?.question_index ?? s.questionIndex),
        totalQuestions: e.data?.total_questions ?? s.totalQuestions,
      };
    case "speaking_start":
      return { ...s, speaking: true, listening: false, caption: { text: e.text || s.caption?.text || "", words: e.words ?? [], seq: s.caption?.seq ?? 1 } };
    case "speaking_stop":
      return { ...s, speaking: false };
    case "listening":
      return { ...s, listening: true, speaking: false };
    case "state":
      return e.text === "voice_unavailable" ? { ...s, voiceNote: e.data?.message ?? "" } : s;
    case "ended":
      return { ...s, listening: false, speaking: false, endedReason: e.text };
    default:
      return s;
  }
}

export const clock = (sec: number): string => {
  const s = Math.max(0, Math.round(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/** Index of the word being spoken `t` seconds after the speech started (-1 before the first word). */
export function wordAt(words: Word[], t: number): number {
  let idx = -1;
  for (let i = 0; i < words.length; i++) if (words[i].start <= t) idx = i;
  return idx;
}
