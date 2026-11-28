/* Gemini Live plugin: AudioWorklet that turns mic audio into 16 kHz PCM16 chunks (~40 ms each). */
class Mikro extends AudioWorkletProcessor {
  constructor() {
    super();
    this.schritt = sampleRate / 16000;
    this.pos = 0;
    this.puffer = new Int16Array(640);
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    let pegel = 0;
    for (; this.pos < ch.length; this.pos += this.schritt) {
      const v = Math.max(-1, Math.min(1, ch[Math.floor(this.pos)]));
      pegel = Math.max(pegel, Math.abs(v));
      this.puffer[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.n === this.puffer.length) {
        this.port.postMessage({ pcm: this.puffer.buffer.slice(0), pegel });
        this.n = 0;
      }
    }
    this.pos -= ch.length;
    return true;
  }
}
registerProcessor("mikro", Mikro);
