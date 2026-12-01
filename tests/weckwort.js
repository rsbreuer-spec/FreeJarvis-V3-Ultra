/* Run by test_geminilive_weckwort.py with node: hanging up (auflegen.js), the wake word controller (weckwort.js) in a
   minimal stand-in for the browser, and the pipeline with the real models (weckwort-pipeline.js). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const { pathToFileURL } = require("url");
const WEB = path.join(path.dirname(__dirname), "plugins", "geminilive", "web");
const warten = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const lade = (w, name) => vm.runInContext(fs.readFileSync(path.join(WEB, name), "utf8"), w, { filename: name });
const SAETZE = ["danke das war's", "das war's danke", "tschüss Jarvis", "Jarvis, leg auf"];

function auflegen() {
  const w = { console, setInterval: () => 0, clearInterval: () => {} };
  w.window = w;
  vm.createContext(w);
  lade(w, "auflegen.js");
  return w.JarvisAuflegen;
}

// A browser with a fake Live core: enough for weckwort.js
async function browser(opt = {}) {
  const t = { start: 0, spuren: [], worker: [], blitze: 0, klaenge: 0, anfragen: [], timer: [] };
  t.status = { ok: true, bereit: true, grund: "", weckwort: { an: true, schwelle: 0.5, nur_anwesend: false } };
  t.raum = { ok: true, an: true, gesicht_an: true, da: true };
  t.live = true;
  t.stimme = opt.stimme || { ok: true, _status: 200, an: true, vorhanden: false };
  t.modell = { ok: true, id: "p1", mitte: [0], streuung: [1], vorlagen: "", schwelle: 0.8 };
  t.log = [];
  let aktiv = false, uhr = 1000000;
  const hoerer = {}, ereignisse = {};
  const element = (tag, attrs) => ({ tag, attrs: attrs || {}, kinder: [], hidden: !!(attrs || {}).hidden, className: "", title: "", textContent: "",
    addEventListener(n, fn) { this.klick = fn; }, appendChild(x) { this.kinder.push(x); if ((x.attrs || {}).class === "weck-blitz") t.blitze++; return x; }, remove() {} });
  const leiste = element("span"), body = element("body");
  const w = {
    console: { log: () => {}, warn: () => {}, debug: () => {} },
    Date: { now: () => uhr },
    setTimeout: (fn, ms) => { t.timer.push({ fn, um: uhr + ms }); return 0; }, setInterval: (fn) => { t.takt = fn; return 0; },
    addEventListener: (n, fn) => (ereignisse[n] = ereignisse[n] || []).push(fn),
    document: { body, querySelector: (s) => (s === ".live-leiste" ? leiste : null) },
    navigator: { mediaDevices: { getUserMedia: async () => {
      if (opt.mikroFehler) throw Object.assign(new Error("nein"), { name: opt.mikroFehler });
      const spur = { zu: false, stop() { this.zu = true; } };
      t.spuren.push(spur);
      return { getTracks: () => [spur] };
    } } },
    Worker: class {
      constructor(url, o) { this.url = url; this.art = o.type; this.post = []; this.tot = false; t.worker.push(this); }
      postMessage(m) { this.post.push(m); if (m.typ === "laden") setImmediate(() => this.onmessage({ data: { typ: "bereit" } })); }
      terminate() { this.tot = true; }
    },
    MessageChannel: class { constructor() { this.port1 = {}; this.port2 = {}; } },
    BroadcastChannel: class { constructor(name) { t.kanal = this; this.name = name; } },
    JarvisWeckLog: { log: (e, d) => t.log.push({ e, d }), an: () => {} },
    AudioWorkletNode: class { constructor() { this.port = { postMessage: () => {} }; t.port = this.port; } },
    AudioContext: class {
      constructor() { this.state = "running"; this.currentTime = 0; this.destination = {}; this.audioWorklet = { addModule: async () => {} }; }
      createMediaStreamSource() { return { connect: () => {} }; }
      createOscillator() { t.klaenge++; return { frequency: {}, connect: () => {}, start: () => {}, stop: () => {} }; }
      createGain() { return { gain: { setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} }, connect: () => {} }; }
      async resume() {}
      close() {}
    },
  };
  w.window = w;
  const melden = (n, x) => (hoerer[n] || []).forEach((fn) => fn(x));
  w.JarvisLive = {
    on: (n, fn) => (hoerer[n] = hoerer[n] || []).push(fn), aktiv: () => aktiv,
    start: (o) => { t.start++; t.ruf = o; aktiv = true; melden("zustand", "verbinden"); }, stop: () => {},
  };
  w.Jarvis = {
    el: element, mikroErsatz: { an: () => t.live }, liveWeckwort: (an) => { t.imTooltip = an; },
    api: async (pfad) => {
      t.anfragen.push(pfad);
      if (pfad === "/api/status") return { ok: true, geraet: opt.geraet || null };
      if (pfad === "/api/plugin/anwesenheit/status") return t.raum;
      if (pfad === "/api/stimmprofil") return t.stimme;
      if (pfad === "/api/stimmprofil/modell") return t.modell;
      return t.status;
    },
  };
  if (opt.klassisch) {                // a voice of this PC: app/stimme.js and kern/chat.js, as far as weckwort.js sees them
    Object.assign(t, { zuhoeren: 0, klassHoert: false, chatLaeuft: false, abgebrochen: 0, unterbrochen: 0, zustaende: [] });
    w.Jarvis.klassisch = { hoert: () => t.klassHoert, zuhoeren: () => { t.zuhoeren++; } };
    w.Jarvis.zustand = (z, text) => t.zustaende.push([z, text]);
    w.JarvisChat = { laeuft: () => t.chatLaeuft, abbrechen: () => { t.abgebrochen++; }, unterbrechen: () => { t.unterbrochen++; } };
  }
  vm.createContext(w);
  lade(w, "weckwort.js");
  await warten();
  Object.assign(t, {
    chip: () => leiste.kinder[0],
    hoert: () => !!t.spuren.length && !t.spuren[t.spuren.length - 1].zu,
    treffer: async () => { t.worker[t.worker.length - 1].onmessage({ data: { typ: "treffer", wert: 0.9 } }); await warten(); },
    zustand: async (x) => { if (x === "aus") aktiv = false; else aktiv = true; melden("zustand", x); await warten(); },
    spaeter: async (ms) => { uhr += ms; const faellig = t.timer.filter((x) => x.um <= uhr); t.timer = t.timer.filter((x) => x.um > uhr); faellig.forEach((x) => x.fn()); await warten(); },
    ereignis: async (name, detail) => { (ereignisse[name] || []).forEach((fn) => fn({ detail })); await warten(); },
  });
  t.taktRunde = async () => { await t.takt(); await warten(); };
  return t;
}

const FAELLE = {
  async "goodbye phrases: end of the sentence, any spelling"() {
    const A = auflegen();
    for (const text of ["Danke, das war's.", "danke das war es", "Okay, danke, das war’s für heute!", "Das wars, danke",
      "Tschüss, Jarvis.", "tschüss jarvis", "Super, danke das war's dann", "Jarvis, leg auf.", "Tschüss Jarvis, Boss",
      "Okay, Jarvis, das war's.", "Das war's", "Tschüss", "Jarvis, das war's. Danke.", "Gute Nacht, Jarvis"]) {
      assert.strictEqual(A.istAbschied(text, SAETZE), true, text);
    }
    for (const text of ["Danke", "Das war's noch nicht, danke dir für den Tipp", "Wie sagt man tschüss Jarvis auf Englisch?",
      "Anton Jarvis", "", "Jarvis", "Das war's schon mit dem Wetter?", "Ich sag tschüss zu Max und dann"]) {
      assert.strictEqual(A.istAbschied(text, SAETZE), false, text);
    }
    assert.strictEqual(A.istAbschied("irgendwas", ["", "  ", "!!"]), false, "empty phrases never match");
    assert.strictEqual(A.istAbschied("Bis morgen, Alter", ["bis morgen alter"]), true);
  },
  async "silence on both sides hangs up, talking and tools do not count as silence"() {
    const A = auflegen();
    const w = A.waechter(() => ({ stille: 30, saetze: SAETZE }));
    w.start(0);
    assert.strictEqual(w.tick(120000), "", "connecting is not silence");
    w.zustand("hoeren", 120000);
    assert.strictEqual(w.tick(149000), "");
    w.nutzer("Hallo", 149000);
    assert.strictEqual(w.tick(178000), "");
    w.zustand("sprechen", 178000);
    assert.strictEqual(w.tick(300000), "", "Jarvis is talking");
    w.zustand("hoeren", 300000);
    w.zustand("denken", 301000);
    w.werkzeug("a", true, 301000);
    assert.strictEqual(w.tick(400000), "", "a tool or an approval card");
    w.werkzeug("a", false, 400000);
    w.stumm(true, 401000);
    assert.strictEqual(w.tick(500000), "", "muted on purpose");
    w.stumm(false, 500000);
    assert.strictEqual(w.tick(529000), "");
    assert.strictEqual(w.tick(530000), "ansage", "first the goodbye line");
    w.zustand("sprechen", 531000);
    assert.strictEqual(w.tick(533000), "");
    w.zustand("hoeren", 533100);
    assert.strictEqual(w.tick(533500), "");
    assert.strictEqual(w.tick(533900), "stille");
    const aus = A.waechter(() => ({ stille: 0, saetze: [] }));
    aus.start(0);
    aus.zustand("hoeren", 0);
    aus.geweckt();
    assert.strictEqual(aus.tick(10000000), "", "0 = never, also after the wake word");
    const kurz = A.waechter(() => ({ stille: 5, saetze: [] }));
    kurz.start(0); kurz.geweckt();
    assert.strictEqual(kurz.frist(), 5, "a shorter setting wins");
  },
  async "a goodbye hangs up after the answer, going on talking cancels it"() {
    const A = auflegen();
    const neu = () => { const w = A.waechter(() => ({ stille: 30, saetze: SAETZE })); w.start(0); w.zustand("hoeren", 0); return w; };
    let w = neu();
    w.nutzer("Danke, ", 1000); w.nutzer("das war's.", 1400);
    assert.strictEqual(w.tick(3000), "");
    w.zustand("sprechen", 3000);
    assert.strictEqual(w.tick(3250), "");
    assert.strictEqual(w.tick(5000), "", "let Jarvis finish");
    w.zustand("hoeren", 5100);
    assert.strictEqual(w.tick(5200), "");
    assert.strictEqual(w.tick(6400), "abschied");
    w = neu();                                                   // no answer at all
    w.nutzer("Tschüss Jarvis", 1000);
    assert.strictEqual(w.tick(5900), "");
    assert.strictEqual(w.tick(6000), "abschied");
    w = neu();                                                   // he goes on
    w.nutzer("Tschüss Jarvis", 1000);
    w.nutzer(", ach nein, warte mal", 2000);
    assert.strictEqual(w.tick(9000), "");
    w = A.waechter(() => ({ stille: 30, saetze: ["bis morgen alter"] })); w.start(0); w.zustand("hoeren", 0);
    w.nutzer("bis morgen ", 1000); w.nutzer("alter", 9000);         // old words do not join a new sentence
    assert.strictEqual(w.tick(20000), "");
  },
  async "after an answer only the short follow-up time, shown as a countdown; a begun sentence may finish"() {
    // Ralph, 01.12. 22:46: a Live call stayed open 30 s and answered a dictation meant for another program
    const A = auflegen();
    const neu = (nach) => {
      const w = A.waechter(() => ({ stille: 30, saetze: [], nachhoeren: nach }));
      w.start(0); w.zustand("hoeren", 0);
      w.nutzer("Wie spät ist es?", 1000); w.zustand("denken", 2000);
      w.werkzeug("a", true, 2000); w.werkzeug("a", false, 4000);
      w.zustand("sprechen", 4000);
      assert.strictEqual(w.rest(5000), null, "no countdown while Jarvis speaks");
      assert.strictEqual(w.tick(6000), "");
      w.zustand("hoeren", 7000);
      return w;
    };
    let w = neu(8);
    assert.strictEqual(w.rest(7000), 8);
    assert.strictEqual(w.rest(10500), 5);
    assert.strictEqual(w.tick(14900), "");
    assert.strictEqual(w.tick(15000), "nachhoeren", "no goodbye line, no 30 s");
    w = neu(8);                                                  // the microphone hears him begin, the captions come late
    w.laut(14500);
    assert.strictEqual(w.tick(15000), "");
    assert.strictEqual(w.tick(16100), "nachhoeren", "it was only a noise");
    w = neu(8);
    for (let t = 14000; t < 40000; t += 500) w.laut(t);           // music never keeps it open for good
    assert.strictEqual(w.tick(24900), "");
    assert.strictEqual(w.tick(25000), "nachhoeren");
    w = neu(8);                                                  // a follow-up question: the next answer counts
    w.nutzer("Und morgen?", 12000);
    assert.strictEqual(w.rest(12000), null);
    assert.strictEqual(w.tick(20000), "");
    w.zustand("sprechen", 21000); w.zustand("hoeren", 23000);
    assert.strictEqual(w.tick(30900), "");
    assert.strictEqual(w.tick(31000), "nachhoeren");
    w = neu(0);
    assert.strictEqual(w.tick(7000), "nachhoeren", "0: hang up right after the answer");
    w = A.waechter(() => ({ stille: 30, saetze: [], nachhoeren: 8 }));   // before any answer: the long rule as before
    w.start(0); w.zustand("hoeren", 0);
    assert.strictEqual(w.rest(1000), null);
    assert.strictEqual(w.tick(29000), "");
    assert.strictEqual(w.tick(30000), "ansage");
  },
  async "reasons not to listen"() {
    const w = {};                                                // without a page only the pure function is defined
    w.window = w; vm.createContext(w); lade(w, "weckwort.js");
    const lage = { an: true, geraet: false, anruf: false, live: true, bereit: true, grund: "", nurAnwesend: false, anwesend: null };
    const nein = (x) => w.JarvisWeckwort.hindernis(Object.assign({}, lage, x));
    assert.strictEqual(nein({}), "");
    for (const x of [{ an: false }, { geraet: true }, { anruf: true }, { live: false }, { bereit: false },
      { nurAnwesend: true, anwesend: false }]) assert.ok(nein(x), JSON.stringify(x));
    assert.strictEqual(nein({ nurAnwesend: true, anwesend: true }), "");
    assert.strictEqual(nein({ nurAnwesend: true, anwesend: null }), "", "room watcher off: listen anyway");
    assert.strictEqual(nein({ nurAnwesend: false, anwesend: false }), "");
  },
  async "hey jarvis: one call, microphone released, listening again after it"() {
    const t = await browser();
    assert.strictEqual(t.worker.length, 1);
    assert.deepStrictEqual([t.worker[0].url, t.worker[0].art], ["/plugins/geminilive/web/weckwort-worker.js", "module"]);
    assert.deepStrictEqual(t.worker[0].post.map((m) => m.typ), ["laden", "ton"]);
    assert.strictEqual(t.hoert(), true);
    assert.strictEqual(t.chip().textContent, "Hey Jarvis");
    assert.strictEqual(t.imTooltip, true, "the orb mentions it");
    await t.treffer();
    assert.strictEqual(t.start, 1);
    assert.strictEqual(t.ruf.weckruf, true);
    assert.strictEqual(t.hoert(), true, "the microphone stays open and belongs to the call");
    assert.strictEqual(t.blitze, 1);
    assert.strictEqual(t.klaenge, 2, "two notes right at the hit");
    await t.zustand("hoeren");
    await t.zustand("sprechen"); await t.zustand("hoeren");
    assert.strictEqual(t.klaenge, 2);
    await t.treffer();                                           // a late hit during the call does nothing
    assert.strictEqual(t.start, 1);
    t.ruf.mikro.schliessen();                                    // the call ends and lets the microphone go
    assert.strictEqual(t.hoert(), false);
    await t.zustand("aus");
    await t.spaeter(400);
    assert.strictEqual(t.hoert(), false, "short pause after the call");
    await t.spaeter(200);
    assert.strictEqual(t.hoert(), true);
    assert.strictEqual(t.spuren.length, 2);
    assert.strictEqual(t.worker.length, 1, "the models stay loaded");
  },
  async "the call gets the sound from 0.4 s before the hit on, without a gap"() {
    const t = await browser();
    const ton = (n) => t.port.onmessage({ data: n });
    for (let i = 1; i <= 25; i++) ton(i);
    await t.treffer();
    ton(26); ton(27);                                            // before the call takes them
    const bekommen = [];
    t.ruf.mikro.anschliessen((x) => bekommen.push(x));
    ton(28);
    assert.strictEqual(t.ruf.mikro.vorlauf, 10);
    assert.deepStrictEqual(bekommen, Array.from({ length: 13 }, (_, i) => 16 + i));
    await t.taktRunde();                                         // the listener does not touch the call's microphone
    assert.strictEqual(t.hoert(), true);
    assert.strictEqual(t.spuren.length, 1);
    t.ruf.mikro.schliessen(); t.ruf.mikro.schliessen();
    ton(29);
    assert.strictEqual(bekommen.length, 13);
    assert.strictEqual(t.hoert(), false);
  },
  async "a call started with the button pauses the listener and makes no wake sound"() {
    const t = await browser();
    await t.zustand("verbinden"); await t.zustand("hoeren");
    assert.strictEqual(t.hoert(), false);
    assert.strictEqual(t.klaenge, 0);
  },
  async "no hit while Jarvis reads aloud, it keeps listening"() {
    const t = await browser();
    await t.ereignis("jarvis-zustand", { zustand: "sprechen" });
    await t.treffer();
    assert.strictEqual(t.start, 0);
    assert.strictEqual(t.hoert(), true);
  },
  async "switched off, classic fallback, empty room: microphone closed"() {
    const t = await browser();
    t.live = false; await t.ereignis("jarvis-mikro");
    assert.strictEqual(t.hoert(), false);
    t.live = true; await t.ereignis("jarvis-mikro");
    assert.strictEqual(t.hoert(), true);
    t.status = { ok: true, bereit: true, weckwort: { an: true, schwelle: 0.3, nur_anwesend: true } };
    t.raum = { ok: true, an: true, gesicht_an: true, da: false };
    await t.taktRunde();
    assert.strictEqual(t.hoert(), false);
    assert.ok(t.chip().title.includes("niemand im Raum"), t.chip().title);
    assert.ok(t.worker[0].post.some((m) => m.typ === "schwelle" && m.wert === 0.3), "new sensitivity at once");
    t.raum = { ok: true, an: true, gesicht_an: true, da: true };
    await t.taktRunde();
    assert.strictEqual(t.hoert(), true);
    t.raum = { ok: false };                                      // room watcher plugin off
    await t.taktRunde();
    assert.strictEqual(t.hoert(), true);
    t.status = { ok: true, bereit: true, weckwort: { an: false, schwelle: 0.5, nur_anwesend: false } };
    await t.taktRunde();
    assert.strictEqual(t.hoert(), false);
    assert.strictEqual(t.worker[0].tot, true);
    assert.strictEqual(t.chip().hidden, true);
    assert.strictEqual(t.imTooltip, false);
  },
  async "a voice of this PC: the hit opens the classic recognition, interrupting whatever Jarvis does"() {
    const t = await browser({ klassisch: true });
    t.live = false; await t.ereignis("jarvis-mikro");
    assert.strictEqual(t.hoert(), true, "listens for Hey Jarvis with Phonon, too");
    await t.ereignis("jarvis-zustand", { zustand: "sprechen" });
    t.chatLaeuft = true;
    const klaenge = t.klaenge;
    await t.treffer();
    assert.strictEqual(t.start, 0, "no Live call");
    assert.ok(t.klaenge > klaenge, "the same tone");
    assert.deepStrictEqual([t.zuhoeren, t.abgebrochen, t.unterbrochen], [1, 1, 1]);
    assert.deepStrictEqual(JSON.parse(JSON.stringify(t.zustaende)), [["hoeren", "Ja? Ich höre …"]]);
    assert.strictEqual(t.hoert(), false, "the microphone is handed to the recognition");
    t.klassHoert = true; t.chatLaeuft = false;
    await t.spaeter(2000);
    assert.strictEqual(t.hoert(), false, "never two microphones");
    assert.ok(t.chip().title.includes("Spracherkennung"), t.chip().title);
    t.klassHoert = false;
    await t.ereignis("jarvis-zustand", { zustand: "denken" });
    await t.spaeter(10);
    assert.strictEqual(t.hoert(), true, "listening again while Jarvis thinks, so he can be interrupted");
  },
  async "a voice profile goes to the worker once, before anything is judged"() {
    const t = await browser({ stimme: { ok: true, _status: 200, an: true, vorhanden: true, id: "p1" } });
    const profile = () => t.worker[0].post.filter((m) => m.typ === "profil");
    assert.deepStrictEqual(t.worker[0].post.map((m) => m.typ), ["laden", "profil", "ton"]);
    assert.strictEqual(profile()[0].modell.schwelle, 0.8);
    assert.ok(t.chip().title.includes("nur deine Stimme"), t.chip().title);
    await t.taktRunde(); await t.taktRunde();
    assert.strictEqual(t.anfragen.filter((p) => p === "/api/stimmprofil/modell").length, 1, "fetched once");
    t.worker[0].onmessage({ data: { typ: "treffer", wert: 0.9, stimme: 0.87 } });
    await warten();
    assert.strictEqual(t.start, 1);
    assert.strictEqual(t.log.find((x) => x.e === "treffer").d.stimme, 0.87);
    await t.zustand("aus"); await t.spaeter(600);
    t.stimme = { ok: false, _status: 500 };                      // Jarvis stumbles: the profile stays
    await t.taktRunde();
    assert.strictEqual(profile().length, 1);
    t.stimme = { ok: true, _status: 200, an: false, vorhanden: true, id: "p1" };       // switched off in the settings
    await t.taktRunde();
    assert.strictEqual(profile()[1].modell, null);
    assert.strictEqual(t.hoert(), true);
  },
  async "a profile that cannot be loaded keeps the microphone closed, an older Jarvis does not"() {
    const t = await browser();
    assert.strictEqual(t.hoert(), true);
    assert.ok(!t.worker[0].post.some((m) => m.typ === "profil"));
    t.stimme = { ok: true, _status: 200, an: true, vorhanden: true, id: "p1" };
    t.modell = { ok: false, _status: 500 };
    await t.taktRunde();
    assert.strictEqual(t.hoert(), false);
    assert.ok(t.chip().title.includes("Stimmprofil"), t.chip().title);
    t.modell = { ok: true, id: "p1", mitte: [0], streuung: [1], vorlagen: "", schwelle: 0.8 };
    await t.taktRunde();
    assert.strictEqual(t.hoert(), true);
    const alt = await browser({ stimme: { ok: false, _status: 404 } });
    assert.strictEqual(alt.hoert(), true);
  },
  async "paused while the setup assistant records, the new profile counts at once"() {
    const t = await browser();
    assert.strictEqual(t.kanal.name, "jarvis-weckwort");
    await t.kanal.onmessage({ data: { lernen: true } }); await warten();
    assert.strictEqual(t.hoert(), false);
    assert.ok(t.chip().title.includes("angelernt"), t.chip().title);
    await t.spaeter(4000);
    await t.kanal.onmessage({ data: { lernen: true } }); await warten();
    await t.spaeter(4000);
    assert.strictEqual(t.hoert(), false, "still recording");
    t.stimme = { ok: true, _status: 200, an: true, vorhanden: true, id: "p1" };
    await t.kanal.onmessage({ data: { lernen: false } }); await warten();
    assert.strictEqual(t.hoert(), true);
    assert.ok(t.worker[0].post.some((m) => m.typ === "profil" && m.modell));
    await t.kanal.onmessage({ data: { lernen: true } }); await warten();
    await t.spaeter(7000);                                       // the page vanished without a word
    assert.strictEqual(t.hoert(), true);
  },
  async "never on a paired phone"() {
    const t = await browser({ geraet: { name: "Handy" } });
    assert.strictEqual(t.spuren.length, 0);
    assert.strictEqual(t.worker.length, 0);
    assert.strictEqual(t.chip().hidden, true);
  },
  async "a blocked microphone is not retried until a click"() {
    const t = await browser({ mikroFehler: "NotAllowedError" });
    assert.strictEqual(t.chip().textContent, "Weckwort-Fehler");
    await t.spaeter(100000); await t.taktRunde();
    assert.strictEqual(t.chip().textContent, "Weckwort-Fehler");
    assert.strictEqual(t.timer.length, 0);
  },
  async "the real models: silence and noise give no hit, the quiet gate replays its history"() {
    const dir = path.join(WEB, "vendor");
    const url = (p) => pathToFileURL(path.join(WEB, p)).href;
    const ort = await import(url("vendor/onnxruntime/ort.wasm.bundle.min.js"));
    const P = await import(url("weckwort-pipeline.js"));
    ort.env.wasm.numThreads = 1;
    ort.env.wasm.wasmBinary = fs.readFileSync(path.join(dir, "onnxruntime", "ort-wasm-simd-threaded.wasm"));
    const modell = (n) => ort.InferenceSession.create(new Uint8Array(fs.readFileSync(path.join(dir, "openwakeword", n))));
    const roh = P.erkenner(ort, { mel: await modell("melspectrogram.onnx"), einbettung: await modell("embedding_model.onnx"),
      wort: await modell("hey_jarvis_v0.1.onnx") });
    let zufall = 1;
    const rauschen = (stark) => Int16Array.from({ length: P.BLOCK }, () => { zufall = (zufall * 48271) % 2147483647; return ((zufall / 2147483647) - 0.5) * stark; });
    const werte = [];
    for (let i = 0; i < 40; i++) werte.push(await roh.verarbeiten(rauschen(3000)));
    assert.ok(werte.slice(0, 24).every((x) => x === null) && werte[24] !== null, "warm-up");
    for (const x of werte.slice(24)) assert.ok(x >= 0 && x < 0.1, "score " + x);

    let gerechnet = 0;
    const zaehler = { reset: roh.reset, verarbeiten: (b) => { gerechnet++; return roh.verarbeiten(b); } };
    const tor = P.sparsam(zaehler);
    for (let i = 0; i < 100; i++) await tor.verarbeiten(new Int16Array(P.BLOCK));
    assert.strictEqual(gerechnet, 25, "2 s after the last sound the models stop");
    assert.strictEqual(tor.ruht(), true);
    const wert = await tor.verarbeiten(rauschen(3000));
    assert.strictEqual(gerechnet, 25 + 26, "history replayed");
    assert.strictEqual(tor.ruht(), false);
    assert.ok(wert !== null && wert < 0.1, "scores again at once: " + wert);

    await roh.vorwaermen();                                      // warm start: scores from the very first block
    for (let i = 0; i < 2; i++) {
      tor.reset();
      for (let j = 0; j < 30; j++) {
        const x = await tor.verarbeiten(rauschen(3000));
        assert.ok(x !== null && x < 0.1, "warm start, block " + j + ": " + x);
      }
      tor.reset();
      for (let j = 0; j < 40; j++) assert.ok((await tor.verarbeiten(new Int16Array(P.BLOCK)) || 0) < 0.1, "silence");
    }

    const wav = process.env.JARVIS_WECKWORT_WAV;                 // "Hey Jarvis" from the Windows voice, if there is one
    if (!wav) return;
    const b = fs.readFileSync(wav), ab = b.indexOf("data", 12) + 8;
    const pcm = new Int16Array(32000 + ((b.length - ab) >> 1) + 16000);                   // 2 s of silence before
    for (let i = ab, j = 32000; i + 1 < b.length; i += 2, j++) pcm[j] = b.readInt16LE(i);
    tor.reset();
    let bester = 0;
    for (let i = 0; i + P.BLOCK <= pcm.length; i += P.BLOCK) bester = Math.max(bester, await tor.verarbeiten(pcm.subarray(i, i + P.BLOCK)) || 0);
    assert.ok(bester > 0.8, "Hey Jarvis after a quiet room: " + bester);
    console.log("heard: Hey Jarvis " + bester.toFixed(3));
    tor.reset();                                                 // said right as listening starts, without the 2 s before
    let sofort = 0;
    for (let i = 32000; i + P.BLOCK <= pcm.length; i += P.BLOCK) sofort = Math.max(sofort, await tor.verarbeiten(pcm.subarray(i, i + P.BLOCK)) || 0);
    assert.ok(sofort > 0.8, "Hey Jarvis right at the start: " + sofort);
    console.log("heard at once: " + sofort.toFixed(3));
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    try { await fall(); } catch (e) { console.error("FAILED: " + name + "\n" + e.stack); process.exit(1); }
    console.log("ok: " + name);
  }
  process.exit(0);
})();
