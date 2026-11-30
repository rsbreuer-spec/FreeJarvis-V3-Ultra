/* Gemini Live plugin: AudioWorklet of the wake word. Collects 80 ms of 16 kHz audio (16 bit values) and posts them to
   the port the page hands over, which leads straight into weckwort-worker.js. The page gets the same sound as
   {pcm, pegel} chunks of 40 ms (like mikro.js): after a hit they go into the Live call. */
class WeckwortMikro extends AudioWorkletProcessor {
  constructor() {
    super();
    this.schritt = sampleRate / 16000;      // 1 when the AudioContext runs at 16 kHz, as the page asks for
    this.pos = 0;
    this.puffer = new Int16Array(1280);
    this.n = 0;
    this.ziel = null;
    this.port.onmessage = (e) => { this.ziel = e.data.ziel; };
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch || !this.ziel) return true;
    for (; this.pos < ch.length; this.pos += this.schritt) {
      const v = Math.max(-1, Math.min(1, ch[Math.floor(this.pos)]));
      this.puffer[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.n % 640 === 0) {
        const teil = this.puffer.slice(this.n - 640, this.n);
        let pegel = 0;
        for (let i = 0; i < teil.length; i++) pegel = Math.max(pegel, Math.abs(teil[i]) / 0x8000);
        this.port.postMessage({ pcm: teil.buffer, pegel });
      }
      if (this.n === this.puffer.length) {
        this.ziel.postMessage(this.puffer.slice());
        this.n = 0;
      }
    }
    this.pos -= ch.length;
    return true;
  }
}
registerProcessor("weckwort-mikro", WeckwortMikro);
