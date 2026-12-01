/* Run by test_geminilive_weckwort.py with node: what happens between "Hey Jarvis" and hanging up. The real
   live-kern.js, auflegen.js, weckwort.js and weckwort-mikro.js in a stand-in browser with its own clock and a fake
   socket; Google is never called. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WEB = path.join(path.dirname(__dirname), "plugins", "geminilive", "web");
const warten = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const lade = (w, name) => vm.runInContext(fs.readFileSync(path.join(WEB, name), "utf8"), w, { filename: name });
const plain = (x) => JSON.parse(JSON.stringify(x));                 // values come from another realm

async function browser(opt = {}) {
  const t = { sockets: [], worker: [], lauscher: [], spuren: [], quellen: [], log: [], enden: [], zeilen: [], klaenge: 0, weck: [] };
  const ereignisse = {};
  let uhr = 1000000, nummer = 0, seq = 0;
  const timer = new Map();
  const element = () => ({ kinder: [], className: "", title: "", textContent: "", addEventListener() {}, appendChild(x) { this.kinder.push(x); }, remove() {} });
  const leiste = element();
  const w = {
    console: { log: () => {}, warn: () => {}, debug: () => {}, error: console.error },
    btoa, atob, Blob, AbortController,
    Date: { now: () => uhr },
    setTimeout: (fn, ms) => { timer.set(++nummer, { fn, um: uhr + (ms || 0) }); return nummer; },
    setInterval: (fn, ms) => { timer.set(++nummer, { fn, um: uhr + ms, alle: ms }); return nummer; },
    clearTimeout: (id) => timer.delete(id), clearInterval: (id) => timer.delete(id),
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    addEventListener: (n, fn) => (ereignisse[n] = ereignisse[n] || []).push(fn), localStorage: { getItem: () => null },
    dispatchEvent: (e) => (ereignisse[e.type] || []).forEach((fn) => fn(e)),
    CustomEvent: class { constructor(type, o) { this.type = type; this.detail = (o || {}).detail; } },
    document: { body: element(), querySelector: (q) => (q === ".live-leiste" ? leiste : null) },
    navigator: { mediaDevices: { getUserMedia: async () => {
      const spur = { label: "Testmikrofon", muted: false, zu: false, stop() { this.zu = true; } };
      t.spuren.push(spur);
      return { getTracks: () => [spur] };
    } } },
    Worker: class {
      constructor() { t.worker.push(this); }
      postMessage(m) { if (m.typ === "laden") setImmediate(() => this.onmessage({ data: { typ: "bereit" } })); }
      terminate() {}
    },
    MessageChannel: class { constructor() { this.port1 = {}; this.port2 = {}; } },
    AudioWorkletNode: class { constructor(ctx, name) { this.port = { postMessage: () => {} }; if (name === "weckwort-mikro") t.lauscher.push(this.port); } },
    AudioContext: class {
      constructor() { this.state = "running"; this.currentTime = 0; this.destination = {}; this.audioWorklet = { addModule: async () => {} }; }
      createMediaStreamSource() { return { connect: () => {} }; }
      createAnalyser() { return { connect: () => {} }; }
      createBuffer(a, laenge, rate) { return { duration: laenge / rate, copyToChannel: () => {} }; }
      createBufferSource() { const q = { connect: () => {}, start: () => {}, stop: () => {} }; t.quellen.push(q); return q; }
      createOscillator() { t.klaenge++; return { frequency: {}, connect: () => {}, start: () => {}, stop: () => {} }; }
      createGain() { return { gain: { setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} }, connect: () => {} }; }
      async resume() {}
      close() {}
    },
    WebSocket: class {
      constructor() { this.readyState = 1; this.gesendet = []; t.sockets.push(this); }
      send(x) { this.gesendet.push(JSON.parse(x)); }
      close() { this.readyState = 3; }
    },
  };
  w.window = w;
  w.Jarvis = {
    el: element, mikroErsatz: { an: () => true },
    api: async (pfad) => {
      if (pfad === "/api/status") return { ok: true, geraet: null };
      if (pfad === "/api/plugin/geminilive/start") return { ok: true, token: "t", sitzung: "s", modell: "m", stimme: "v", anweisung: "", werkzeuge: [], mund: !!opt.mund };
      return { ok: true, bereit: true, weckwort: { an: true, schwelle: 0.5, nur_anwesend: false }, auflegen: { stille: 30, saetze: [] } };
    },
  };
  w.JarvisWeckLog = { an: () => {}, log: (e, d) => t.log.push([e, d || {}]) };
  if (opt.wach) {                                            // app/wach.js: the chosen model is still waking up
    let laedt = true;
    w.JarvisWach = { MOMENT: "Moment, ich werd grad wach …", laedt: () => laedt, gesagt: () => t.weck.push("gesagt"),
      pruefen: (anlass) => { t.weck.push(anlass); return Promise.resolve(); } };
    t.wachFertig = () => { laedt = false; w.dispatchEvent(new w.CustomEvent("jarvis-gehirn-wach", { detail: { zustand: "bereit" } })); };
  }
  vm.createContext(w);
  lade(w, "live-kern.js");
  lade(w, "auflegen.js");
  lade(w, "weckwort.js");
  w.JarvisLive.on("ende", (e) => t.enden.push(e.text));
  w.JarvisLive.on("transkript", (x) => t.zeilen.push(x.wer));
  await warten();

  const sock = () => t.sockets[t.sockets.length - 1];
  const server = async (m) => { await sock().onmessage({ data: JSON.stringify(m) }); await warten(); };
  Object.assign(t, {
    L: w.JarvisLive, w, sock, server,
    // n chunks of the microphone; the first sample of each is its running number
    ton: (n, pegel) => { for (let i = 0; i < n; i++) t.lauscher[t.lauscher.length - 1].onmessage({ data: { pcm: new Int16Array(640).fill(++seq).buffer, pegel } }); },
    treffer: async () => { t.worker[0].onmessage({ data: { typ: "treffer", wert: 0.9 } }); await warten(); },
    verbunden: async () => { sock().onopen(); await server({ setupComplete: {} }); },
    audio: () => sock().gesendet.filter((m) => m.realtimeInput && m.realtimeInput.audio)
      .map((m) => Buffer.from(m.realtimeInput.audio.data, "base64").readInt16LE(0)),
    auftraege: () => t.sockets.flatMap((s) => s.gesendet).filter((m) => m.clientContent).map((m) => m.clientContent),
    // Jarvis says something, then playback ends
    spricht: async () => { await server({ serverContent: { modelTurn: { parts: [{ inlineData: { mimeType: "audio/pcm;rate=24000", data: "AAA=" } }] }, outputTranscription: { text: "Ja?" } } }); },
    ausgesprochen: async () => { t.quellen.splice(0).forEach((q) => q.onended()); await warten(); },
    vor: async (ms) => {
      const bis = uhr + ms;
      for (;;) {
        let id = 0, x = null;
        for (const [k, v] of timer) if (v.um <= bis && (!x || v.um < x.um)) { id = k; x = v; }
        if (!x) break;
        uhr = x.um;
        if (x.alle) x.um += x.alle; else timer.delete(id);
        x.fn();
        await new Promise((r) => setImmediate(r));
      }
      uhr = bis;
      await warten();
    },
    eintrag: (name) => (t.log.find((e) => e[0] === name) || [null, null])[1],
  });
  return t;
}
const zahlen = (von, bis) => Array.from({ length: bis - von + 1 }, (_, i) => von + i);

// "Hey Jarvis" and then nothing
async function stillerRuf(opt) {
  const t = await browser(opt);
  t.ton(25, 0.4);                                              // the room before the hit, with the wake word at the end
  await t.treffer();
  t.ton(30, 0.01);
  await t.verbunden();
  return t;
}

const FAELLE = {
  async "tone and microphone at once, greeting when Gemini listens, the wake word is not answered twice"() {
    const t = await browser();
    t.ton(25, 0.4);
    await t.treffer();
    assert.strictEqual(t.klaenge, 2, "two notes at the hit, before anything from Google");
    assert.strictEqual(t.spuren.length, 1, "no second microphone");
    assert.strictEqual(t.spuren[0].zu, false, "the call took it over");
    t.ton(30, 0.01);
    assert.deepStrictEqual(t.auftraege(), []);
    await t.verbunden();
    assert.deepStrictEqual(t.audio(), zahlen(36, 55), "only the quiet part after the tail of the wake word");
    const [gruss] = t.auftraege();
    assert.strictEqual(t.auftraege().length, 1);
    assert.strictEqual(gruss.turnComplete, true);
    assert.strictEqual(gruss.turns[0].role, "user");
    assert.ok(/nicht vom Nutzer gesprochen/.test(gruss.turns[0].parts[0].text) && /Hey Jarvis/.test(gruss.turns[0].parts[0].text));
    assert.deepStrictEqual(t.zeilen, [], "never shown as something the user said");
    assert.strictEqual(t.klaenge, 2, "no second tone");
    assert.deepStrictEqual(plain(t.eintrag("live.puffer.nachgesendet")),
      { nach_ms: 0, ms: 800, bytes: 25600, weggelassen_ms: 800, laut_ms: 0, gesprochen: false });
    assert.ok(t.eintrag("bestaetigung.ton") && t.eintrag("live.bestaetigung.gruss-gesendet"));
    t.ton(2, 0.01);
    assert.deepStrictEqual(t.audio().slice(-2), [56, 57], "live sound goes on");
    t.sock().onclose({ code: 1011, reason: "" }); await warten();
    await t.verbunden();
    assert.strictEqual(t.auftraege().length, 1, "no second greeting after a reconnect");
  },
  async "said in one breath: all of it is sent in order and Jarvis answers instead of greeting"() {
    const t = await browser();
    t.ton(25, 0.4);
    await t.treffer();
    t.ton(10, 0.01); t.ton(20, 0.3);                            // "... wie ist das Wetter"
    await t.verbunden();
    assert.deepStrictEqual(t.audio(), zahlen(16, 55), "0.4 s before the hit and everything after it");
    t.ton(3, 0.01);
    assert.deepStrictEqual(t.audio(), zahlen(16, 58));
    assert.strictEqual(t.eintrag("live.puffer.nachgesendet").gesprochen, true);
    assert.strictEqual(t.eintrag("live.ws.setup-complete").verloren_ms, 0);
    await t.server({ serverContent: { inputTranscription: { text: "wie ist das Wetter" } } });
    await t.vor(20000);
    assert.deepStrictEqual(t.auftraege(), []);
    assert.strictEqual(t.L.aktiv(), true, "the user spoke: the normal 30 s apply");
  },
  async "noise without any reaction of Gemini: greets once it is quiet, in a loud room after 6 s"() {
    const t = await browser();
    await t.treffer();
    t.ton(10, 0.01); t.ton(8, 0.3);
    await t.verbunden();
    await t.vor(2250);
    assert.strictEqual(t.auftraege().length, 0);
    await t.vor(750);
    assert.strictEqual(t.auftraege().length, 1);
    await t.vor(5000);
    assert.strictEqual(t.auftraege().length, 1);

    const laut = await browser();
    await laut.treffer();
    laut.ton(30, 0.3);
    await laut.verbunden();
    for (let i = 0; i < 5; i++) { await laut.vor(1000); laut.ton(1, 0.3); }
    assert.strictEqual(laut.auftraege().length, 0);
    await laut.vor(1500);
    assert.strictEqual(laut.auftraege().length, 1);
  },
  async "nothing asked: about 10 s after the greeting Jarvis says goodbye, then hangs up"() {
    const t = await stillerRuf();
    await t.spricht();
    await t.vor(3000);
    await t.ausgesprochen();
    await t.vor(9500);
    assert.strictEqual(t.auftraege().length, 1, "not yet");
    await t.vor(1000);
    assert.strictEqual(t.auftraege().length, 2);
    assert.ok(t.auftraege()[1].turns[0].parts[0].text.includes("Ich bin da, wenn du mich brauchst."));
    assert.strictEqual(t.L.aktiv(), true, "first the line");
    await t.spricht();
    await t.vor(2000);
    assert.strictEqual(t.L.aktiv(), true, "still talking");
    await t.ausgesprochen();
    await t.vor(1500);
    assert.strictEqual(t.L.aktiv(), false);
    assert.deepStrictEqual(t.enden, ["Aufgelegt: 10 Sekunden Stille."]);
    assert.strictEqual(t.spuren[0].zu, true, "the handed over microphone is released");
    assert.strictEqual(t.eintrag("stille.kurze-frist").frist_s, 10);
    assert.strictEqual(t.eintrag("stille.frist-um").ansage_gesendet, true);
    await t.vor(600);
    assert.strictEqual(t.spuren.length, 2, "listening for Hey Jarvis again after half a second");
  },
  async "the chosen model sleeps: the wake word wakes it, Jarvis says so instead of a greeting, the call stays open while it loads"() {
    const t = await stillerRuf({ mund: true, wach: true });
    assert.deepStrictEqual(t.weck, ["weckwort", "gesagt"]);
    const [ansage] = t.auftraege();
    assert.strictEqual(t.auftraege().length, 1);
    assert.ok(/wörtlich/.test(ansage.turns[0].parts[0].text) && ansage.turns[0].parts[0].text.endsWith("Moment, ich werd grad wach …"));
    assert.ok(t.eintrag("live.bestaetigung.wach-gesendet"));
    t.w.dispatchEvent(new t.w.CustomEvent("jarvis-gehirn-wach", { detail: { zustand: "laedt" } }));
    await t.vor(25000);
    assert.strictEqual(t.L.aktiv(), true, "no hanging up while the model loads");
    assert.strictEqual(t.auftraege().length, 1, "and no goodbye line");
    t.wachFertig();
    await t.vor(10500);
    assert.strictEqual(t.auftraege().length, 2, "ready and still silent: now the usual goodbye line");
  },
  async "no answer to the goodbye line: hangs up anyway; talking during it keeps the call"() {
    const stumm = await stillerRuf();
    await stumm.vor(10500);
    assert.strictEqual(stumm.auftraege().length, 2);
    await stumm.vor(5500);
    assert.strictEqual(stumm.L.aktiv(), false);

    const t = await stillerRuf();
    await t.vor(10500);
    await t.server({ serverContent: { inputTranscription: { text: "warte mal" } } });
    await t.vor(20000);
    assert.strictEqual(t.L.aktiv(), true);
    assert.ok(t.eintrag("stille.ansage-abgebrochen"));
    await t.vor(11000);
    assert.strictEqual(t.auftraege().length, 3, "a later silence is announced again, now after 30 s");
  },
  async "a call by click: own microphone, no greeting, no short window"() {
    const t = await browser();
    t.L.start(); await warten();
    await t.verbunden();
    await t.vor(29000);
    assert.deepStrictEqual(t.auftraege(), []);
    assert.strictEqual(t.klaenge, 0);
    await t.vor(1500);
    assert.strictEqual(t.auftraege().length, 1, "the goodbye line only");
    await t.vor(6000);
    assert.deepStrictEqual(t.enden, ["Aufgelegt: 30 Sekunden Stille."]);
  },
  async "hung up while connecting, or a second start: the handed over microphone is closed"() {
    const t = await browser();
    await t.treffer();
    t.L.stop("Aufgelegt.");
    assert.strictEqual(t.spuren[0].zu, true);
    let zu = 0;
    t.L.start(); t.L.start({ weckruf: true, mikro: { vorlauf: 0, anschliessen: () => {}, schliessen: () => zu++ } });
    assert.strictEqual(zu, 1);
  },
  async "the worklet gives the recogniser 80 ms blocks and the page the same sound in 40 ms chunks"() {
    let klasse = null;
    const w = { sampleRate: 16000, AudioWorkletProcessor: class { constructor() { this.port = { post: [], postMessage(m) { this.post.push(m); } }; } },
      registerProcessor: (n, k) => (klasse = k) };
    vm.createContext(w);
    lade(w, "weckwort-mikro.js");
    const k = new klasse(), erkenner = [];
    k.port.onmessage({ data: { ziel: { postMessage: (b) => erkenner.push(b) } } });
    let n = 0;
    for (let i = 0; i < 20; i++) k.process([[Float32Array.from({ length: 128 }, () => (++n % 1000) / 32767)]]);
    assert.strictEqual(erkenner.length, 2);
    assert.strictEqual(k.port.post.length, 4);
    const seite = k.port.post.flatMap((p) => Array.from(new Int16Array(p.pcm)));
    assert.deepStrictEqual(seite, erkenner.flatMap((b) => Array.from(b)));
    assert.ok(Math.abs(k.port.post[0].pegel - 640 / 32768) < 0.001, String(k.port.post[0].pegel));
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    try { await fall(); } catch (e) { console.error("FAILED: " + name + "\n" + e.stack); process.exit(1); }
    console.log("ok: " + name);
  }
  process.exit(0);
})();
