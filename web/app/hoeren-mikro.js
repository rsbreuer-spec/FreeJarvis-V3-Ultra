/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* AudioWorklet of the offline fallback voice (app/hoeren-lokal.js): hands the microphone samples to the page in blocks
   of 512 (32 ms at 16 kHz). */
class Hoeren extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(512);
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      this.block[this.n++] = ch[i];
      if (this.n === this.block.length) {
        this.port.postMessage(this.block.slice());
        this.n = 0;
      }
    }
    return true;
  }
}
registerProcessor("jarvis-hoeren", Hoeren);
