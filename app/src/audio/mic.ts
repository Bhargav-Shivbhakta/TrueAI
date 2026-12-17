import { bytesToB64 } from "./pcm";

export type MicProblem = "denied" | "none" | "busy" | "other";
export class MicError extends Error {
  constructor(readonly problem: MicProblem, message: string) {
    super(message);
  }
}

/** Plain-language reasons for the errors getUserMedia can give. */
export function micError(e: unknown): MicError {
  const name = (e as DOMException)?.name ?? "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return new MicError("denied", "TrueAI can't use your microphone. Allow it in your system's privacy settings, then try again.");
  if (name === "NotFoundError" || name === "OverconstrainedError")
    return new MicError("none", "No microphone was found. Plug one in or pick one in your system settings.");
  if (name === "NotReadableError" || name === "AbortError")
    return new MicError("busy", "Another app is using your microphone. Close it and try again.");
  return new MicError("other", "The microphone didn't start. Check it in your system settings and try again.");
}

/** The user's own microphone, streamed to the engine in 100 ms chunks while a mock interview runs. */
export class MicStreamer {
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  level = 0;

  async start(send: (b64: string) => void): Promise<void> {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      });
    } catch (e) {
      throw micError(e);
    }
    this.ctx = new AudioContext();
    await this.ctx.audioWorklet.addModule(new URL("mic-worklet.js", document.baseURI).href);
    const src = this.ctx.createMediaStreamSource(this.stream);
    const node = new AudioWorkletNode(this.ctx, "mic-downsampler");
    node.port.onmessage = (e) => {
      this.level = e.data.level;
      send(bytesToB64(new Uint8Array(e.data.pcm)));
    };
    src.connect(node); // not connected to the speakers: the user never hears themselves
  }

  stop(): void {
    this.stream?.getTracks().forEach((t) => t.stop());
    void this.ctx?.close();
    this.stream = this.ctx = null;
    this.level = 0;
  }
}

/** The user's own camera preview. Local only: the picture is shown in a <video> and never read, saved or sent. */
export class CameraPreview {
  private stream: MediaStream | null = null;
  async start(video: HTMLVideoElement): Promise<void> {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false });
    } catch (e) {
      const err = micError(e);
      throw new MicError(err.problem, err.message.replace("microphone", "camera"));
    }
    video.srcObject = this.stream;
    video.muted = true;
    await video.play().catch(() => undefined);
  }
  stop(video?: HTMLVideoElement): void {
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    if (video) video.srcObject = null;
  }
  get on(): boolean {
    return this.stream !== null;
  }
}
