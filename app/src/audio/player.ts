import { b64ToBytes, pcm16ToFloat } from "./pcm";

/**
 * The interviewer's voice. Chunks of 24 kHz PCM from the engine are queued back to back on a Web Audio clock and
 * come out as a MediaStream (for the avatar, which plays it and moves its mouth) and an analyser (for the waveform
 * on the fallback card). In fallback mode the same audio is played through the speakers here.
 */
export class InterviewerAudio {
  readonly ctx: AudioContext;
  readonly stream: MediaStream;
  readonly analyser: AnalyserNode;
  private dest: MediaStreamAudioDestinationNode;
  private nextAt = 0;
  private monitor = false;

  constructor() {
    this.ctx = new AudioContext();
    this.dest = this.ctx.createMediaStreamDestination();
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 128;
    this.analyser.connect(this.dest);
    this.stream = this.dest.stream;
  }

  async resume(): Promise<void> {
    if (this.ctx.state === "suspended") await this.ctx.resume();
  }

  /** Play through the speakers here. Off while an avatar plays the stream itself, so nothing is heard twice. */
  setMonitor(on: boolean): void {
    if (on === this.monitor) return;
    this.monitor = on;
    if (on) this.analyser.connect(this.ctx.destination);
    else this.analyser.disconnect(this.ctx.destination);
  }

  push(b64: string, sampleRate: number): void {
    const samples = pcm16ToFloat(b64ToBytes(b64));
    if (!samples.length) return;
    const buf = this.ctx.createBuffer(1, samples.length, sampleRate);
    buf.copyToChannel(samples, 0);
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.connect(this.analyser);
    const at = Math.max(this.ctx.currentTime + 0.02, this.nextAt);
    src.start(at);
    this.nextAt = at + buf.duration;
  }

  /** Current loudness 0..1, for the waveform. */
  level(): number {
    const data = new Uint8Array(this.analyser.frequencyBinCount);
    this.analyser.getByteTimeDomainData(data);
    let peak = 0;
    for (const v of data) peak = Math.max(peak, Math.abs(v - 128));
    return peak / 128;
  }

  close(): void {
    void this.ctx.close();
  }
}
