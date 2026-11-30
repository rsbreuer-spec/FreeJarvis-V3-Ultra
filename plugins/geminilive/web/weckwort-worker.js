/* Gemini Live plugin: the wake word "Hey Jarvis" in a Web Worker (openWakeWord models on onnxruntime-web, one WASM
   thread). All files come from this PC; the audio never leaves the browser.
   From the page: {typ:"laden", schwelle} · {typ:"schwelle", wert} · {typ:"ton", port} (1280 samples per message from
   weckwort-mikro.js) · {typ:"halt"} · {typ:"profil", modell} (the own voice, or null: weckwort-verifier.js)
   Teaching the voice (setup assistant, weckwort-lernen.js): {typ:"lernton", port} · {typ:"aufnahme", art, schwelle} ·
   {typ:"zurueck"} · {typ:"lernen"}; answers {typ:"aufnahme", ...result or rest} · {typ:"gelernt", modell}
   To the page:   {typ:"bereit"} · {typ:"fehler", text} · {typ:"treffer", wert, stimme} ·
                  {typ:"stand", spitze, ms, anteil} every 2 s: best score, time per block, share of blocks computed ·
                  {typ:"log", e, d} entries of the diagnostic log (weckwort-log.js) */
import * as ort from "./vendor/onnxruntime/ort.wasm.bundle.min.js";
import { erkenner, sparsam, lautstaerke, messung } from "./weckwort-pipeline.js";
import { stimmwache } from "./weckwort-verifier.js";
import { lerner } from "./weckwort-lernen.js";

const log = (e, d) => self.postMessage({ typ: "log", e, d });
log("laden.onnxruntime-fertig", { ms: Math.round(performance.now()) });       // since the worker was started
const mess = messung(log);
const wache = stimmwache((d) => log("weckwort.verifier", d));       // "only my voice"

const datei = (pfad) => new URL("./vendor/" + pfad, import.meta.url).href;
const MAX_STAU = 12;                          // about 1 s: older audio is dropped if the PC cannot keep up
const BERICHT = 25;                           // blocks per status message (2 s)

ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = { wasm: datei("onnxruntime/ort-wasm-simd-threaded.wasm") };
ort.env.logLevel = "error";

let suche = null, port = null, schwelle = 0.5, schlange = [], laeuft = false, nr = 0;
let kern = null, lern = null;                          // lern: only in the setup assistant
let bericht = { n: 0, ms: 0, gerechnet: 0, spitze: 0 };
let tonAb = 0, ersterBlock = false, ersterWert = false, verworfen = 0;           // diagnostic log

async function laden() {
  const beginn = performance.now(), seit = (t) => Math.round(performance.now() - t);
  log("laden.modelle-start");
  const modell = async (name) => {
    const start = performance.now();
    const r = await fetch(datei("openwakeword/" + name));
    if (!r.ok) throw new Error(name + ": HTTP " + r.status);
    const bytes = new Uint8Array(await r.arrayBuffer()), kb = Math.round(bytes.length / 1024), geholt = performance.now();
    const sitzung = await ort.InferenceSession.create(bytes,
      { executionProviders: ["wasm"], intraOpNumThreads: 1, interOpNumThreads: 1 });
    // the first model also loads and compiles the WASM file
    log("laden.modell", { name, kb, holen_ms: Math.round(geholt - start), starten_ms: seit(geholt) });
    return sitzung;
  };
  kern = erkenner(ort, {
    mel: await modell("melspectrogram.onnx"),
    einbettung: await modell("embedding_model.onnx"),
    wort: await modell("hey_jarvis_v0.1.onnx"),
  });
  const warm = performance.now();
  await kern.vorwaermen();
  log("laden.vorgewaermt", { ms: seit(warm) });
  suche = sparsam(kern);
  log("laden.modelle-fertig", { ms: seit(beginn) });
}

async function abarbeiten() {
  if (laeuft) return;
  laeuft = true;
  while (schlange.length) {
    const [meine, block] = schlange.shift();
    if (meine !== nr) continue;
    try {
      if (lern) {
        const x = await lern.block(block);
        if (x) self.postMessage(Object.assign({ typ: "aufnahme" }, x));
        continue;
      }
      const pegel = lautstaerke(block), ruhte = suche.ruht();
      const start = performance.now(), wert = await suche.verarbeiten(block);
      if (meine !== nr) { suche.reset(); wache.ende(); continue; }  // stopped or restarted meanwhile
      const dauer = performance.now() - start;
      bericht.n++; bericht.ms += dauer;
      if (!suche.ruht()) bericht.gerechnet++;
      if (wert !== null) bericht.spitze = Math.max(bericht.spitze, wert);
      if (ruhte && !suche.ruht()) log("ton.aufgewacht", { nachrechnen_ms: Math.round(dauer), wartend: schlange.length });
      if (wert !== null && !ersterWert) {                          // from here on the wake word can be found
        ersterWert = true;
        log("erkennung.aktiv", { nach_ms: Math.round(performance.now() - tonAb) });
      }
      mess.block({ pegel, wert, ms: dauer, ruht: suche.ruht(), verworfen, schwelle });
      verworfen = 0;
      const urteil = wache.block(wert, schwelle);                 // with a voice profile: was that the owner?
      if (urteil.treffer) {
        anhalten();                                               // one hit per listening phase
        self.postMessage({ typ: "treffer", wert, stimme: urteil.stimme });
      } else if (bericht.n >= BERICHT) {
        self.postMessage({ typ: "stand", spitze: bericht.spitze, ms: bericht.ms / bericht.n, anteil: bericht.gerechnet / bericht.n });
        bericht = { n: 0, ms: 0, gerechnet: 0, spitze: 0 };
      }
    } catch (e) { anhalten(); self.postMessage({ typ: "fehler", text: String(e.message || e) }); }
  }
  laeuft = false;
}

function anhalten() {
  mess.ende();
  wache.ende();
  verworfen = 0;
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
  else if (m.typ === "profil") wache.setzen(m.modell);
  else if (m.typ === "halt") anhalten();
  else if (m.typ === "lernton" && kern) {
    anhalten();
    lern = lerner(kern);
    port = m.port;
    port.onmessage = (x) => {
      schlange.push([nr, x.data]);
      if (schlange.length > MAX_STAU) schlange.shift();
      abarbeiten();
    };
  } else if (lern && (m.typ === "aufnahme" || m.typ === "zurueck" || m.typ === "lernen")) {
    try {
      schlange = [];                                            // sound from before this command does not count
      if (m.typ === "aufnahme") lern.start(m.art, m.schwelle);
      else if (m.typ === "zurueck") lern.zurueck();
      else self.postMessage({ typ: "gelernt", modell: lern.lernen() });
    } catch (x) { self.postMessage({ typ: "fehler", text: String(x.message || x) }); }
  }
  else if (m.typ === "ton" && suche) {
    anhalten();
    kern.beobachten((wert) => wache.gesehen(wert, schwelle, kern.merkmale));
    suche.reset();
    port = m.port;
    tonAb = performance.now();
    ersterBlock = ersterWert = false;
    port.onmessage = (x) => {
      if (!ersterBlock) {
        ersterBlock = true;
        log("erkennung.erster-ton", { nach_ms: Math.round(performance.now() - tonAb) });
      }
      schlange.push([nr, x.data]);
      if (schlange.length > MAX_STAU) { schlange.shift(); verworfen++; }
      abarbeiten();
    };
  }
};
