/* Gemini Live plugin: the wake word "Hey Jarvis" in a Web Worker (openWakeWord models on onnxruntime-web, one WASM
   thread). All files come from this PC; the audio never leaves the browser.
   From the page: {typ:"laden", schwelle} · {typ:"schwelle", wert} · {typ:"ton", port} (1280 samples per message from
   weckwort-mikro.js) · {typ:"halt"}
   To the page:   {typ:"bereit"} · {typ:"fehler", text} · {typ:"treffer", wert} ·
                  {typ:"stand", spitze, ms, anteil} every 2 s: best score, time per block, share of blocks computed */
import * as ort from "./vendor/onnxruntime/ort.wasm.bundle.min.js";
import { erkenner, sparsam } from "./weckwort-pipeline.js";

const datei = (pfad) => new URL("./vendor/" + pfad, import.meta.url).href;
const MAX_STAU = 12;                          // about 1 s: older audio is dropped if the PC cannot keep up
const BERICHT = 25;                           // blocks per status message (2 s)

ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = { wasm: datei("onnxruntime/ort-wasm-simd-threaded.wasm") };
ort.env.logLevel = "error";

let suche = null, port = null, schwelle = 0.5, schlange = [], laeuft = false, nr = 0;
let bericht = { n: 0, ms: 0, gerechnet: 0, spitze: 0 };

async function laden() {
  const modell = async (name) => {
    const r = await fetch(datei("openwakeword/" + name));
    if (!r.ok) throw new Error(name + ": HTTP " + r.status);
    return ort.InferenceSession.create(new Uint8Array(await r.arrayBuffer()),
      { executionProviders: ["wasm"], intraOpNumThreads: 1, interOpNumThreads: 1 });
  };
  suche = sparsam(erkenner(ort, {
    mel: await modell("melspectrogram.onnx"),
    einbettung: await modell("embedding_model.onnx"),
    wort: await modell("hey_jarvis_v0.1.onnx"),
  }));
}

async function abarbeiten() {
  if (laeuft) return;
  laeuft = true;
  while (schlange.length) {
    const [meine, block] = schlange.shift();
    if (meine !== nr) continue;
    try {
      const start = performance.now(), wert = await suche.verarbeiten(block);
      if (meine !== nr) { suche.reset(); continue; }              // stopped or restarted meanwhile
      bericht.n++; bericht.ms += performance.now() - start;
      if (!suche.ruht()) bericht.gerechnet++;
      if (wert !== null) bericht.spitze = Math.max(bericht.spitze, wert);
      if (wert !== null && wert >= schwelle) {
        anhalten();                                               // one hit per listening phase
        self.postMessage({ typ: "treffer", wert });
      } else if (bericht.n >= BERICHT) {
        self.postMessage({ typ: "stand", spitze: bericht.spitze, ms: bericht.ms / bericht.n, anteil: bericht.gerechnet / bericht.n });
        bericht = { n: 0, ms: 0, gerechnet: 0, spitze: 0 };
      }
    } catch (e) { anhalten(); self.postMessage({ typ: "fehler", text: String(e.message || e) }); }
  }
  laeuft = false;
}

function anhalten() {
  nr++;
  schlange = [];
  bericht = { n: 0, ms: 0, gerechnet: 0, spitze: 0 };
  if (port) { port.onmessage = null; port.close(); port = null; }
}

self.onmessage = async (e) => {
  const m = e.data;
  if (m.typ === "laden") {
    schwelle = m.schwelle;
    try { await laden(); self.postMessage({ typ: "bereit" }); }
    catch (x) { self.postMessage({ typ: "fehler", text: String(x.message || x) }); }
  } else if (m.typ === "schwelle") schwelle = m.wert;
  else if (m.typ === "halt") anhalten();
  else if (m.typ === "ton" && suche) {
    anhalten();
    suche.reset();
    port = m.port;
    port.onmessage = (x) => {
      schlange.push([nr, x.data]);
      if (schlange.length > MAX_STAU) schlange.shift();
      abarbeiten();
    };
  }
};
