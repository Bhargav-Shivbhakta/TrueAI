// Runs in the audio thread: turns the microphone into 16 kHz mono 16-bit chunks (100 ms each) for speech-to-text.
// Nothing is stored here; each chunk is posted to the page, which sends it to the engine and forgets it.
class MicDownsampler extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.pos = 0;
    this.buf = new Int16Array(1600);
    this.n = 0;
    this.sum = 0;
    this.sumSq = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      this.pos += 1;
      if (this.pos >= this.ratio) {
        this.pos -= this.ratio;
        const v = Math.max(-1, Math.min(1, ch[i]));
        this.buf[this.n++] = v < 0 ? v * 32768 : v * 32767;
        this.sumSq += v * v;
        if (this.n === this.buf.length) {
          this.port.postMessage({ pcm: this.buf.buffer, level: Math.sqrt(this.sumSq / this.n) }, [this.buf.buffer]);
          this.buf = new Int16Array(1600);
          this.n = 0;
          this.sumSq = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("mic-downsampler", MicDownsampler);
