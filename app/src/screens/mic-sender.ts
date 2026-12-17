import type { Ctx } from "../ctx";

/** Sends each 100 ms microphone chunk to the engine. Chunks are not kept anywhere on this side. */
export const bridgeMicSender = (ctx: Ctx) => (b64: string) => ctx.bridge.notify("mock.mic", { pcm_b64: b64 });
