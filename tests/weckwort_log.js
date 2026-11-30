/* Run by test_geminilive_diagnose.py with node: the diagnostic log of the wake word path. The log itself
   (weckwort-log.js), the measuring helper of the worker (weckwort-pipeline.js), and what weckwort.js and live-kern.js
   write down while a stand-in browser goes from "Hey Jarvis" to Gemini's first answer. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const { pathToFileURL } = require("url");
const WEB = path.join(path.dirname(__dirname), "plugins", "geminilive", "web");
const warten = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const lade = (w, name) => vm.runInContext(fs.readFileSync(path.join(WEB, name), "utf8"), w, { filename: name });
const plain = (x) => JSON.parse(JSON.stringify(x));                 // values come from another realm

// A page with only what weckwort-log.js needs
function seite(opt = {}) {
  const t = { gesendet: [], ausgaben: [], timer: [], antwort: opt.antwort || (() => ({ ok: true, status: 200 })) };
  const hoerer = {}, dok = {};
  let uhr = 0;
  const w = {
    console: { debug: (...a) => t.ausgaben.push(a), log: () => {}, warn: () => {} },
    performance: { now: () => (uhr += 5) },
    setTimeout: (fn) => { t.timer.push(fn); return t.timer.length; }, clearTimeout: () => {},
    addEventListener: (n, fn) => (hoerer[n] = hoerer[n] || []).push(fn),
    document: { readyState: "loading", visibilityState: "visible", addEventListener: (n, fn) => (dok[n] = fn) },
    navigator: { userActivation: { hasBeenActive: false }, permissions: { query: async () => (t.freigabe = { state: "prompt" }) } },
    fetch: async (ziel, o) => {
      t.gesendet.push({ ziel, o, koerper: JSON.parse(o.body) });
      return t.antwort();
    },
  };
  w.window = w;
  vm.createContext(w);
  lade(w, "weckwort-log.js");
  Object.assign(t, {
    w, J: w.JarvisWeckLog,
    namen: () => plain(w.JarvisWeckLog.eintraege()).map((x) => x.e),
    takt: async () => { const f = t.timer.splice(0); f.forEach((fn) => fn()); await warten(); },
    ereignis: async (n, e) => { (hoerer[n] || []).forEach((fn) => fn(e || { type: n })); await warten(); },
    sichtbar: (v) => { w.document.visibilityState = v; dok.visibilitychange(); },
  });
  return t;
}

// A browser with a fake socket: the real weckwort.js, live-kern.js and weckwort-log.js
async function anruf(opt = {}) {
  const t = { sockets: [], worker: [], mikros: [], lauscher: [], uhrzeit: 1700000000000 };
  const s = seite();
  const w = s.w;
  const element = () => ({ kinder: [], className: "", title: "", textContent: "", addEventListener() {}, appendChild(x) { this.kinder.push(x); }, remove() {} });
  const leiste = element();
  Object.assign(w.document, { body: element(), querySelector: (q) => (q === ".live-leiste" ? leiste : null) });
  Object.assign(w, {
    btoa, atob, Blob, AbortController, setInterval: () => 0, clearInterval: () => {},
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    localStorage: { getItem: () => null },
    Worker: class {
      constructor() { this.post = []; t.worker.push(this); }
      postMessage(m) {
        this.post.push(m);
        if (m.typ === "laden") setImmediate(() => { this.onmessage({ data: { typ: "log", e: "laden.modelle-fertig", d: { ms: 7 } } }); this.onmessage({ data: { typ: "bereit" } }); });
      }
      terminate() {}
    },
    MessageChannel: class { constructor() { this.port1 = {}; this.port2 = {}; } },
    AudioWorkletNode: class { constructor(ctx, name) { this.port = { postMessage: () => {} }; (name === "mikro" ? t.mikros : t.lauscher).push(this.port); } },
    AudioContext: class {
      constructor() { this.state = "running"; this.currentTime = 0; this.destination = {}; this.audioWorklet = { addModule: async () => {} }; }
      createMediaStreamSource() { return { connect: () => {} }; }
      createAnalyser() { return { connect: () => {} }; }
      createBuffer(a, laenge, rate) { return { duration: laenge / rate, copyToChannel: () => {} }; }
      createBufferSource() { return { connect: () => {}, start: () => {} }; }
      createOscillator() { return { frequency: {}, connect: () => {}, start: () => {}, stop: () => {} }; }
      createGain() { return { gain: { setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} }, connect: () => {} }; }
      async resume() {}
      close() {}
    },
    WebSocket: class {
      constructor(url) { this.url = url; this.readyState = 1; t.sockets.push(this); }
      send() {}
      close() { this.readyState = 3; }
    },
  });
  w.navigator.mediaDevices = { getUserMedia: async () => ({ getTracks: () => [{ label: "Testmikrofon", muted: false, stop() {} }] }) };
  w.Jarvis = {
    el: element, mikroErsatz: { an: () => true },
    api: async (pfad) => {
      if (pfad === "/api/status") return { ok: true, geraet: null };
      if (pfad === "/api/plugin/geminilive/start") {
        return opt.start || { ok: true, _status: 200, token: "auth_tokens/streng-geheim", sitzung: "s", modell: "m", stimme: "v", anweisung: "", werkzeuge: [] };
      }
      return { ok: true, bereit: true, diagnose: true, weckwort: { an: true, schwelle: 0.5, nur_anwesend: false } };
    },
  };
  lade(w, "live-kern.js");
  lade(w, "weckwort.js");
  await warten();
  const sock = () => t.sockets[t.sockets.length - 1];
  Object.assign(t, s, {
    L: w.JarvisLive,
    alle: () => plain(w.JarvisWeckLog.eintraege()),
    treffer: async (wert) => { t.worker[0].onmessage({ data: { typ: "treffer", wert } }); await warten(); },
    // the microphone of a call by click, else the one the wake word listener handed over
    paket: (pegel) => (t.mikros.length ? t.mikros : t.lauscher).slice(-1)[0].onmessage({ data: { pcm: new ArrayBuffer(1280), pegel } }),
    server: async (m) => { await sock().onmessage({ data: JSON.stringify(m) }); await warten(); },
    sock,
  });
  return t;
}

const FAELLE = {
  async "entries carry both times, go to the console and wait until the setting is known"() {
    const t = seite();
    await warten();
    t.J.log("test.eins", { wert: 1 });
    assert.ok(t.namen().includes("seite.start") && t.namen().includes("mikro.freigabe"), t.namen().join());
    const x = t.J.eintraege().find((e) => e.e === "test.eins");
    assert.ok(x.t > 0 && x.u > 1600000000000, JSON.stringify(x));
    assert.ok(t.ausgaben.some((a) => String(a[0]).startsWith("[weckwort] +") && String(a[0]).endsWith("test.eins")));
    assert.strictEqual(t.timer.length, 0, "nothing is sent before the setting is read");
    t.J.an(true);
    await t.takt();
    assert.strictEqual(t.gesendet.length, 1);
    const g = t.gesendet[0];
    assert.strictEqual(g.ziel, "/api/plugin/geminilive/diagnose");
    assert.deepStrictEqual([g.o.method, g.o.headers["X-Jarvis"], g.o.keepalive], ["POST", "1", false]);
    assert.ok(/^[a-z0-9]{4}$/.test(g.koerper.seite), g.koerper.seite);
    assert.deepStrictEqual(g.koerper.eintraege.map((e) => e.e), t.namen());
  },
  async "page events: first input once, visibility, permission changes, leaving flushes at once"() {
    const t = seite();
    await warten();
    t.J.an(true);
    await t.ereignis("pointerdown"); await t.ereignis("keydown"); await t.ereignis("load");
    t.sichtbar("hidden");
    t.freigabe.state = "denied"; t.freigabe.onchange();
    assert.strictEqual(t.namen().filter((n) => n === "seite.erste-eingabe").length, 1);
    for (const n of ["seite.geladen", "seite.sichtbarkeit"]) assert.ok(t.namen().includes(n), n);
    assert.strictEqual(t.J.eintraege().pop().d.stand, "denied");
    await t.ereignis("pagehide");
    const g = t.gesendet[t.gesendet.length - 1];
    assert.strictEqual(g.o.keepalive, true);
    assert.strictEqual(g.koerper.eintraege.pop().e, "seite.verlassen");
  },
  async "ring buffer and batches"() {
    const t = seite();
    await warten();
    for (let i = 0; i < 700; i++) t.J.log("n", { i });
    assert.strictEqual(t.J.eintraege().length, 500);
    assert.strictEqual(t.J.eintraege()[0].d.i, 200);
    t.J.an(true);
    for (let i = 0; i < 10 && t.timer.length; i++) await t.takt();
    assert.deepStrictEqual(t.gesendet.map((g) => g.koerper.eintraege.length), [100, 100, 100, 100, 100]);
    assert.strictEqual(t.gesendet[4].koerper.eintraege[99].d.i, 699);
  },
  async "unreachable Jarvis keeps the entries, a refused batch is dropped"() {
    const t = seite();
    await warten();
    t.antwort = () => { throw new Error("offline"); };
    t.J.an(true);
    await t.takt();
    t.antwort = () => ({ ok: true, status: 200 });
    await t.takt();
    assert.deepStrictEqual(t.gesendet[1].koerper.eintraege, t.gesendet[0].koerper.eintraege);
    t.antwort = () => ({ ok: false, status: 403 });
    t.J.log("abgelehnt");
    await t.takt();
    await t.takt();
    assert.strictEqual(t.gesendet.length, 3);
  },
  async "switched off: nothing is kept, printed or sent"() {
    const t = seite();
    t.J.an(false);
    const vorher = t.ausgaben.length;
    t.J.log("x");
    await t.ereignis("pagehide");
    await t.takt();
    assert.deepStrictEqual([t.J.eintraege().length, t.gesendet.length, t.ausgaben.length], [0, 0, vorher]);
    t.J.an(true);
    t.J.log("y");
    await t.takt();
    assert.deepStrictEqual(t.gesendet[0].koerper.eintraege.map((e) => e.e), ["y"]);
  },
  async "the worker reports every stretch of sound, near misses and a pulse"() {
    const P = await import(pathToFileURL(path.join(WEB, "weckwort-pipeline.js")).href);
    const t = [];
    const m = P.messung((e, d) => t.push([e, d]));
    const b = (pegel, wert) => m.block({ pegel, wert, ms: 10, ruht: false, verworfen: 0, schwelle: 0.5 });
    for (let i = 0; i < 5; i++) b(5, null);
    assert.deepStrictEqual(t, [], "a quiet room writes nothing");
    b(900, 0.01); b(1200, 0.12); b(800, 0.47);
    for (let i = 0; i < 10; i++) b(5, 0.02);
    assert.deepStrictEqual(t, [["score", { score: 0.47, schwelle: 0.5, pegel: 800 }],
      ["ton.phase", { dauer_ms: 240, pegel_max: 1200, score_max: 0.47, schwelle: 0.5 }]]);
    t.length = 0;
    b(700, 0.2); m.ende();                                       // stopped while somebody talks
    assert.deepStrictEqual(t.map((x) => x[0]), ["ton.phase"]);
    t.length = 0;
    for (let i = 0; i < 125; i++) b(2000, 0.1);                  // a noisy room
    assert.deepStrictEqual(t.map((x) => x[0]), ["ton.phase", "ton.phase", "ton.puls"]);
    assert.deepStrictEqual(t[2][1], { bloecke: 125, pegel_max: 2000, score_max: 0.1, ms_pro_block: 10, gerechnet: 125, verworfen: 0 });
  },
  async "hey jarvis to the first answer: every step, no token, no words"() {
    const t = await anruf();
    await t.treffer(0.912345);
    t.paket(0.4); t.paket(0.01);                                 // said before Gemini listens: kept
    t.sock().onopen();
    await t.server({ setupComplete: {} });
    t.paket(0.3); t.paket(0.3);
    await t.server({ serverContent: { inputTranscription: { text: "mein geheimer Satz" } } });
    await t.server({ serverContent: { modelTurn: { parts: [{ inlineData: { mimeType: "audio/pcm;rate=24000", data: "AAA=" } }] } } });
    t.L.start();                                                 // a second hit while the call runs
    t.sock().onclose({ code: 1011, reason: "" }); await warten();
    t.L.stop("Aufgelegt.");
    const namen = t.alle().map((e) => e.e);
    const reihe = ["hoeren.start", "laden.worker-start", "laden.modelle-fertig", "laden.fertig", "mikro.offen", "audio.kontext",
      "hoeren.verbunden", "treffer", "bestaetigung.ton", "treffer.startet-live", "hoeren.uebergabe", "live.start", "live.mikro.uebernommen",
      "live.wiedergabe.warten", "live.wiedergabe.bereit", "live.token.start", "live.token.antwort", "live.ws.aufbau",
      "live.mikro.erstes-paket", "live.ws.offen", "live.ws.setup-gesendet", "live.ws.setup-complete",
      "live.audio.erstes-gesendet", "live.puffer.nachgesendet", "live.transkript.erstes-gehoert", "live.audio.erstes-empfangen",
      "live.start-ignoriert", "live.ws.zu", "live.neuverbinden", "live.ende"];
    let ab = 0;
    for (const n of reihe) {
      const i = namen.indexOf(n, ab);
      assert.ok(i >= 0, n + " fehlt oder kommt zu früh: " + namen.join(", "));
      ab = i + 1;
    }
    const einer = (n) => t.alle().find((e) => e.e === n);
    assert.deepStrictEqual([einer("treffer").d.score, einer("treffer").d.schwelle], [0.912, 0.5]);
    assert.deepStrictEqual([einer("live.ws.setup-complete").d.verloren_ms, einer("live.ws.setup-complete").d.davon_laut_ms], [0, 0]);
    assert.deepStrictEqual([einer("live.puffer.nachgesendet").d.ms, einer("live.puffer.nachgesendet").d.bytes], [80, 2560]);
    assert.strictEqual(namen.filter((n) => n === "live.audio.erstes-gesendet").length, 1);
    assert.strictEqual(einer("live.ws.zu").d.code, 1011);
    await t.takt();
    const alles = JSON.stringify(t.alle()) + JSON.stringify(t.gesendet) + JSON.stringify(t.ausgaben);
    for (const nie of ["streng-geheim", "access_token", "wss://", "geheimer Satz", "\"pcm\""]) assert.ok(!alles.includes(nie), nie);
    assert.ok(t.sock().url.includes("streng-geheim"), "the socket itself still gets the token");
    assert.ok(t.gesendet.length > 0);
  },
  async "a call by click still counts the sound that came too early"() {
    const t = await anruf();
    t.L.start(); await warten();
    t.paket(0.4); t.paket(0.01);
    t.sock().onopen();
    await t.server({ setupComplete: {} });
    const d = t.alle().find((e) => e.e === "live.ws.setup-complete").d;
    assert.deepStrictEqual([d.verloren_ms, d.davon_laut_ms], [80, 40]);
    assert.ok(t.alle().some((e) => e.e === "live.mikro.offen") && !t.alle().some((e) => e.e === "live.puffer.nachgesendet"));
  },
  async "a hit that is not acted on says why"() {
    const t = await anruf();
    await t.ereignis("jarvis-zustand", { detail: { zustand: "sprechen" } });
    await t.treffer(0.8);
    const grund = () => t.alle().filter((e) => e.e === "treffer.ignoriert").pop().d.grund;
    assert.strictEqual(grund(), "Jarvis liest gerade vor");
    await t.ereignis("jarvis-zustand", { detail: { zustand: "bereit" } });
    await t.treffer(0.8);
    await t.treffer(0.8);                                        // the call runs already
    assert.strictEqual(grund(), "es wird gerade nicht zugehört");
    assert.ok(t.alle().some((e) => e.e === "weckwort.lage" && e.d.grund === "Gespräch läuft"));
  },
  async "a refused token is written down"() {
    const t = await anruf({ start: { ok: false, _status: 502, fehler: "Token von Google nicht erhalten: x", art: "" } });
    await t.treffer(0.8);
    const a = t.alle().find((e) => e.e === "live.token.antwort");
    assert.deepStrictEqual([a.d.ok, a.d.status, a.d.fehler], [false, 502, "Token von Google nicht erhalten: x"]);
    assert.strictEqual(t.alle().filter((e) => e.e === "live.ende").length, 1);
    assert.strictEqual(t.sockets.length, 0);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    try { await fall(); } catch (e) { console.error("FAILED: " + name + "\n" + e.stack); process.exit(1); }
    console.log("ok: " + name);
  }
  process.exit(0);
})();
