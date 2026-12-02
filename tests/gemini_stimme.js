/* Run by test_gemini_tts.py with node. The voice "Gemini Flash" in the browser (kern/stimme-gemini.js, kern/chat.js),
   voice by call, the header list, and Whisper starting early (app/hoeren-lokal.js) - with a stand-in for the browser
   whose clock and timers the test moves itself. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WURZEL = path.dirname(__dirname);
const warten = async () => { for (let i = 0; i < 80; i++) await new Promise((r) => setImmediate(r)); };
const laut = (v) => Float32Array.from({ length: 512 }, (_, i) => (i % 2 ? v : -v));
const SEKUNDE = Buffer.alloc(48000).toString("base64");       // one second of Gemini's sound

class Element {
  constructor() { this.kinder = []; this.hoerer = {}; this.eigen = ""; this.className = ""; this.dataset = {}; }
  get classList() { return { add() {}, remove() {}, toggle() {}, contains: () => false }; }
  get textContent() { return this.eigen + this.kinder.map((k) => (typeof k === "string" ? k : k.textContent)).join(""); }
  set textContent(v) { this.kinder = []; this.eigen = String(v); }
  append(...k) { this.kinder.push(...k); }
  appendChild(x) { this.append(x); return x; }
  replaceChildren(...k) { this.kinder = k; this.eigen = ""; }
  addEventListener(n, fn) { this.hoerer[n] = fn; }
  klick() { this.hoerer.click({ preventDefault() {} }); }
}

async function browser(opt = {}) {
  const t = { gemini: [], lokal: [], gespielt: [], gesagt: [], zustaende: [], warnungen: [], ende: 0, quellen: [], hoeren: [], gesendet: [],
    uhr: 0, wecker: [], strom: [] };
  const elemente = {}, finde = (id) => (elemente[id] = elemente[id] || new Element());
  const geladen = [], ereignisse = {};
  // sprechpause_ms 800: the block counts below are measured against the short pause (setting of module stimme)
  const werte = Object.assign({ mikro: "aus", stimme: "gemini", gemini_tts_stimme: "Charon", satzweise: true, weckwort: "Jarvis",
    sprechpause_ms: 800 }, opt.werte);
  let weckerNr = 0;
  const w = {
    console: { log: console.log, error: console.error, warn: (x) => t.warnungen.push(x) },
    btoa, atob, setImmediate, Float32Array, TextDecoder, AbortController,
    setTimeout: (fn, ms) => { if (!ms || ms < 100) { setImmediate(fn); return 0; } t.wecker.push({ nr: ++weckerNr, um: t.uhr + ms, fn }); return weckerNr; },
    clearTimeout: (nr) => { t.wecker = t.wecker.filter((x) => x.nr !== nr); },
    requestAnimationFrame: () => 1,
    CustomEvent: class { constructor(type, o) { this.type = type; this.detail = (o || {}).detail; } },
    addEventListener: (n, fn) => (ereignisse[n] = ereignisse[n] || []).push(fn),
    dispatchEvent: (e) => (ereignisse[e.type] || []).forEach((fn) => fn(e)),
    document: { getElementById: finde, createElement: () => new Element(), createTextNode: (s) => String(s), querySelectorAll: () => [],
      addEventListener: (n, fn) => { if (n === "DOMContentLoaded") geladen.push(fn); } },
    navigator: { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) } },
    speechSynthesis: { cancel() {}, speak: (u) => { t.gesagt.push(u.text); setImmediate(() => u.onend && u.onend()); }, getVoices: () => [] },
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    AudioContext: class {
      constructor() { this.sampleRate = 16000; this.state = opt.tonGesperrt ? "suspended" : "running"; this.destination = {}; this.audioWorklet = { addModule: async () => {} }; }
      get currentTime() { return t.uhr / 1000; }
      resume() { return Promise.resolve(); }
      createBuffer(k, n, rate) { return { duration: n / rate, copyToChannel() {} }; }
      createGain() { return { gain: {}, connect() {} }; }
      createAnalyser() { return { connect() {}, getFloatTimeDomainData(d) { d.fill(0.1); } }; }
      createBufferSource() {
        const q = { connect() {}, gestoppt: false, start(ab) { q.ab = ab; q.bis = ab + q.buffer.duration; t.quellen.push(q); }, stop() { q.gestoppt = true; } };
        return q;
      }
      createMediaStreamSource() { return { connect() {} }; }
      close() {}
    },
    AudioWorkletNode: class { constructor() { this.port = {}; t.knoten = this; } },
    URL: { createObjectURL: (blob) => blob.text },
    Audio: class { constructor(src) { this.src = src; } play() { t.gespielt.push(this.src); if (this.onplay) this.onplay(); setImmediate(() => this.onended()); return Promise.resolve(); } pause() { if (this.onpause) this.onpause(); } },
    fetch: async (pfad, o) => {
      const daten = JSON.parse(o.body);
      if (pfad === "/api/stimme") { t.lokal.push(daten); return { ok: true, status: 200, blob: async () => ({ text: daten.text }), headers: { get: () => "1" } }; }
      if (pfad === "/api/stimme/gemini") {
        const nr = t.gemini.push(Object.assign({ signal: o.signal }, daten)) - 1;
        const plan = (opt.gemini && opt.gemini(daten, nr)) || { sekunden: 3 };
        if (plan.status) return { ok: false, status: plan.status, json: async () => ({ ok: false, fehler: plan.fehler }) };
        const zeilen = Array.from({ length: plan.sekunden }, () => ({ t: "ton", d: SEKUNDE })).concat(plan.dann || { t: "ende" });
        return { ok: true, body: { getReader: () => ({ read: async () => (plan.haengt ? new Promise((r, nein) => o.signal.addEventListener("abort", () => nein(new Error("abgebrochen"))))
          : zeilen.length ? { value: Buffer.from(JSON.stringify(zeilen.shift()) + "\n"), done: false } : { done: true }) }) } };
      }
      t.gesendet.push(daten);
      // the chat answer: lines of the test, then whatever it pushes later (t.strom)
      const zeilen = (opt.antwort || []).slice();
      return { ok: true, body: { getReader: () => ({ read: async () => {
        while (!zeilen.length && opt.offen) { if (t.strom.length) zeilen.push(t.strom.shift()); else await new Promise((r) => setImmediate(r)); if (zeilen.length && zeilen[0] === null) return { done: true }; }
        const z = zeilen.shift();
        return z ? { value: Buffer.from(JSON.stringify(z) + "\n"), done: false } : { done: true };
      } }) } };
    },
  };
  w.window = w;
  w.Jarvis = {
    el: () => new Element(), icon: () => new Element(), toast() {},
    zustand: (zustand) => { t.zustaende.push(zustand); w.dispatchEvent(new w.CustomEvent("jarvis-zustand", { detail: { zustand } })); },
    api: async (pfad, daten) => {
      if (pfad === "/api/einstellungen") return { ok: true, werte };
      if (pfad === "/api/hoeren" && daten === undefined) return { ok: true, erkennung: true, stimme: true, testen: false };
      if (pfad === "/api/hoeren") { t.hoeren.push(Buffer.from(daten.audio, "base64").length); return opt.hoeren ? opt.hoeren(t.hoeren.length) : { ok: true, text: "Text " + t.hoeren.length }; }
      if (pfad === "/api/hoeren/start") return { ok: true };
      if (pfad === "/api/fuellsaetze") return { ok: true, an: false, saetze: {} };
      return { ok: false };
    },
  };
  vm.createContext(w);
  for (const s of opt.skripte || ["web/kern/stimme-gemini.js", "web/kern/chat.js"]) vm.runInContext(fs.readFileSync(path.join(WURZEL, s), "utf8"), w, { filename: s });
  w.addEventListener("jarvis-vorlesen-ende", () => t.ende++);
  if (!w.JarvisChat) w.JarvisChat = { laeuft: () => false, senden: (text) => t.gesendet.push(text), vorlesen() {}, unterbrechen() {}, hinweis() {}, zuruf: (s) => (t.gerufen = s) };
  for (const fn of geladen) await fn();
  await warten();
  Object.assign(t, {
    w, finde,
    // move the clock: due timers run, finished sources say so
    async vor(ms) {
      for (const ziel = t.uhr + ms; t.uhr < ziel;) {
        t.uhr = Math.min(ziel, t.uhr + 100);
        for (const x of t.wecker.filter((y) => y.um <= t.uhr)) { t.wecker = t.wecker.filter((y) => y !== x); x.fn(); }
        for (const q of t.quellen) if (!q.vorbei && !q.gestoppt && q.bis <= t.uhr / 1000) { q.vorbei = true; if (q.onended) q.onended(); }
        await warten();
      }
    },
    texte: () => t.gemini.map((x) => x.text),
    block(pegel, n) { for (let i = 0; i < n; i++) t.knoten.port.onmessage({ data: laut(pegel) }); },
  });
  return t;
}

const delta = (text) => ({ t: "delta", text });
const ende = (text) => ({ t: "fertig", text, index: 1 });
const antwort = (...teile) => teile.map(delta).concat(ende(teile.join("")));

const FAELLE = {
  async "the first sentence is asked for at once, the rest in one request when the answer is complete"() {
    const t = await browser({ antwort: antwort("Satz eins ist da. ", "Satz zwei kommt. ", "Satz drei auch. ", "Schluss") });
    await t.w.JarvisChat.senden("Erzähl", { gesprochen: true });
    await warten();
    assert.deepStrictEqual(t.texte(), ["Satz eins ist da.", "Satz zwei kommt. Satz drei auch. Schluss"]);
    assert.ok(t.gemini.every((x) => x.zuruf === undefined));
    assert.strictEqual(t.gesendet[0].mund, "Gemini Flash TTS, Stimme Charon");
    assert.strictEqual(t.zustaende[t.zustaende.length - 1], "sprechen");
    assert.strictEqual(t.quellen.length, 3, "the second piece waits until the first is heard");
    await t.vor(3200);
    assert.strictEqual(t.quellen.length, 6);
    assert.ok(t.quellen.slice(1).every((q, i) => q.ab >= t.quellen[i].bis - 0.001), "one piece after the other, no overlap");
    assert.strictEqual(t.ende, 0);
    await t.vor(3500);
    assert.deepStrictEqual([t.ende, t.zustaende[t.zustaende.length - 1], t.lokal.length, t.gesagt.length], [1, "bereit", 0, 0]);
  },
  async "while the answer is still being written, what waits is asked for before the sound runs out"() {
    const t = await browser({ offen: true });
    const lauf = t.w.JarvisChat.senden("Erzähl");
    await warten();
    t.strom.push(delta("Der erste Satz. "), delta("Der zweite Satz. "));
    await warten();
    assert.deepStrictEqual(t.texte(), ["Der erste Satz."], "three seconds still to hear: the second one waits");
    await t.vor(600);
    assert.strictEqual(t.gemini.length, 1);
    await t.vor(900);
    assert.deepStrictEqual(t.texte(), ["Der erste Satz.", "Der zweite Satz."]);
    t.strom.push(delta("Und Ende."), ende("Der erste Satz. Der zweite Satz. Und Ende."), null);
    await lauf;
    await t.vor(8000);
    assert.deepStrictEqual([t.texte()[2], t.ende], ["Und Ende.", 1]);
  },
  async "without sentence-by-sentence reading the whole answer is one request"() {
    const t = await browser({ werte: { satzweise: false }, antwort: antwort("Eins ist da. ", "Zwei auch.") });
    await t.w.JarvisChat.senden("Erzähl");
    await warten();
    assert.deepStrictEqual(t.texte(), ["Eins ist da. Zwei auch."]);
  },
  async "a long rest is split into a few requests at sentence ends"() {
    const lang = Array.from({ length: 30 }, (_, i) => "Das hier ist der lange Satz Nummer " + (i + 100) + " von vielen. ");
    const t = await browser({ antwort: antwort("Los geht es. ", lang.join("")) });
    await t.w.JarvisChat.senden("Erzähl");
    await warten();
    assert.ok(t.gemini.length >= 3 && t.gemini.length <= 5, String(t.gemini.length));
    assert.ok(t.texte().every((x) => x.length <= 600 && /\.$/.test(x)), JSON.stringify(t.texte().map((x) => x.length)));
  },
  async "refused (limit, no key, private): the local voice reads this and the rest, with the reason"() {
    const t = await browser({ gemini: () => ({ status: 429, fehler: "Eigene Anfragegrenze erreicht" }), offen: true });
    const lauf = t.w.JarvisChat.senden("Erzähl");
    await warten();
    t.strom.push(delta("Satz eins ist da. "));
    await warten();
    t.strom.push(delta("Satz zwei kommt. "));
    await warten();
    t.strom.push(ende("Satz eins ist da. Satz zwei kommt. "), null);
    await lauf; await warten();
    assert.strictEqual(t.gemini.length, 1, "no further request for this answer");
    assert.deepStrictEqual(t.lokal.map((x) => x.text), ["Satz eins ist da.", "Satz zwei kommt."]);
    assert.deepStrictEqual(t.gespielt, ["Satz eins ist da.", "Satz zwei kommt."]);
    assert.ok(t.lokal.every((x) => x.phonon_stimme === undefined));
    assert.ok(t.warnungen[0].includes("lokale Stimme als Notnagel: Gemini Flash: Eigene Anfragegrenze erreicht"), t.warnungen[0]);
    assert.deepStrictEqual([t.ende, t.gesagt.length], [1, 0]);
    const naechste = await browser({ gemini: (d, nr) => (nr ? null : { status: 502, fehler: "weg" }), antwort: antwort("Hallo du.") });
    await naechste.w.JarvisChat.senden("a");
    await naechste.vor(100);
    await naechste.w.JarvisChat.senden("b");
    await naechste.vor(100);
    assert.strictEqual(naechste.gemini.length, 2, "the next answer tries Gemini again");
  },
  async "broken off after some sound: that piece is not repeated, the rest is local"() {
    const t = await browser({ gemini: () => ({ sekunden: 1, dann: { t: "fehler", text: "abgerissen" } }), offen: true });
    const lauf = t.w.JarvisChat.senden("Erzähl");
    await warten();
    t.strom.push(delta("Satz eins ist da. "));
    await t.vor(1500);
    t.strom.push(delta("Satz zwei kommt."), ende("Satz eins ist da. Satz zwei kommt."), null);
    await lauf; await t.vor(500);
    assert.deepStrictEqual([t.gemini.length, t.lokal.map((x) => x.text), t.ende], [1, ["Satz zwei kommt."], 1]);
    assert.ok(t.warnungen.some((x) => x.includes("abgerissen")));
  },
  async "no sound within six seconds, or a browser that allows none: the local voice"() {
    const t = await browser({ gemini: () => ({ sekunden: 0, haengt: true }), antwort: antwort("Hallo Ralph.") });
    await t.w.JarvisChat.senden("Hallo");
    await t.vor(5900);
    assert.strictEqual(t.lokal.length, 0);
    await t.vor(300);
    assert.deepStrictEqual([t.gespielt, t.gemini[0].signal.aborted, t.ende], [["Hallo Ralph."], true, 1]);
    const u = await browser({ tonGesperrt: true, antwort: antwort("Hallo Ralph.") });
    await u.w.JarvisChat.senden("Hallo");
    await u.vor(700);
    assert.deepStrictEqual([u.gespielt, u.quellen.length, u.ende], [["Hallo Ralph."], 0, 1]);
  },
  async "a private question: nothing goes to Gemini"() {
    const t = await browser({ antwort: [{ t: "privat", gruende: ["Gesundheit"], weiter: "lokal" }].concat(antwort("Dein Befund. ", "Alles gut.")) });
    await t.w.JarvisChat.senden("privat");
    await t.vor(200);
    assert.deepStrictEqual([t.gemini.length, t.gespielt, t.ende], [0, ["Dein Befund.", "Alles gut."], 1]);
  },
  async "interrupting is quiet at once: sources stop, open requests are dropped, the rest stays unread"() {
    const t = await browser({ gemini: (d, nr) => (nr ? { sekunden: 0, haengt: true } : { sekunden: 3 }), antwort: antwort("Satz eins ist da. ", "Satz zwei kommt.") });
    await t.w.JarvisChat.senden("Erzähl");
    await warten();
    t.w.JarvisChat.unterbrechen();
    await t.vor(8000);
    assert.ok(t.quellen.every((q) => q.gestoppt));
    assert.ok(t.gemini[1].signal.aborted);
    assert.deepStrictEqual([t.quellen.length, t.lokal.length, t.ende], [3, 0, 0]);
  },
  async "called by name: Flash reads although Phonon is chosen, and only for the conversation"() {
    const t = await browser({ werte: { stimme: "phonon", phonon_stimme: "anton" }, antwort: antwort("Morgen wird es neblig.") });
    t.w.JarvisChat.zuruf("flash");
    assert.strictEqual(t.w.JarvisChat.zurufStimme(), "flash");
    await t.w.JarvisChat.senden("wie wird das Wetter?", { gesprochen: true });
    await t.vor(4000);
    assert.deepStrictEqual([t.gemini.length, t.gemini[0].zuruf, t.lokal.length], [1, true, 0]);
    assert.strictEqual(t.gesendet[0].mund, "Gemini Flash TTS, Stimme Charon (auf Zuruf)");
    t.w.JarvisChat.zuruf(null);
    await t.w.JarvisChat.senden("und übermorgen?");
    await t.vor(200);
    assert.deepStrictEqual([t.gemini.length, t.lokal.length], [1, 1]);
    t.w.JarvisChat.zuruf("jette");                                          // and Flash chosen, Jette called
    const u = await browser({ antwort: antwort("Hallo.") });
    u.w.JarvisChat.zuruf("jette");
    await u.w.JarvisChat.senden("Hallo");
    await u.vor(200);
    assert.deepStrictEqual([u.gemini.length, u.lokal[0].phonon_stimme], [0, "jette"]);
  },
  async "announcements: Flash only for what may go to Google, everything else stays local"() {
    const t = await browser();
    await t.w.JarvisStimme.sagen("Auf dem Bild ist eine Tasse.");
    await t.w.JarvisChat.vorlesen("Live ist nicht erreichbar.");
    await t.vor(200);
    assert.deepStrictEqual([t.gemini.length, t.gespielt.length], [0, 2]);
    const fertig = t.w.JarvisStimme.sagen("Guten Abend.", { gewaehlt: true });
    await t.vor(3500);
    await fertig;
    assert.deepStrictEqual([t.texte(), t.ende], [["Guten Abend."], 3]);
  },
  async "voice by call: Flash is a name like Jette and Anton"() {
    const t = await browser({ skripte: ["web/app/hoeren-lokal.js", "web/app/stimme.js"] });
    for (const text of ["Flash, wie wird das Wetter?", "Hey Jarvis, Flasch: wie wird das Wetter?", "Flesch wie wird das Wetter?"]) {
      assert.deepStrictEqual(Object.assign({}, t.w.Jarvis.stimmeAusZuruf(text, "Jarvis")), { stimme: "flash", rest: "wie wird das Wetter?" }, text);
    }
    assert.strictEqual(t.w.Jarvis.stimmeAusZuruf("Zeig mir Flash Videos", "Jarvis").stimme, null);
  },
  async "header list: Gemini Flash with the chosen voice, written as the voice setting"() {
    const w = { Jarvis: {}, document: { addEventListener() {}, getElementById: () => null }, addEventListener() {} };
    w.window = w;
    vm.runInNewContext(fs.readFileSync(path.join(WURZEL, "web", "app", "shell.js"), "utf8"), w);
    const liste = (werte, live) => JSON.parse(JSON.stringify(w.Jarvis.stimmEintraege(werte, live)));
    const werte = { stimme: "gemini", phonon_stimme: "anton", ersatz_an: true, ersatz_stimme_lokal: true, gemini_tts_stimme: "Charon",
      sprachmodus: "klassisch", geminilive_stimme: "Charon" };
    const l = liste(werte, { modus: "klassisch", bereit: true, grund: "" });
    assert.deepStrictEqual(l.eintraege.map((e) => e.text), ["Gemini Live · Gespräch (Charon)", "Phonon · Anton", "Phonon · Jette", "Gemini Flash · Charon", "Browser"]);
    assert.deepStrictEqual([l.gewaehlt, l.mund], ["gemini", "Gemini Flash Charon"]);
    assert.deepStrictEqual(l.eintraege[3].werte, { stimme: "gemini", sprachmodus: "klassisch", ersatz_stimme_lokal: true });
    assert.strictEqual(liste(Object.assign({}, werte, { stimme: "phonon" }), null).gewaehlt, "anton", "not chosen on its own");
    assert.strictEqual(liste(Object.assign({}, werte, { strikt_lokal: true }), null).eintraege.find((e) => e.wert === "gemini").gesperrt, true);
    const alt = Object.assign({}, werte);
    delete alt.gemini_tts_stimme;
    assert.ok(!liste(alt, null).eintraege.some((e) => e.wert === "gemini"));
  },
  async "Whisper starts after a short pause; if nothing more is said, that text counts"() {
    const t = await browser({ skripte: ["web/app/hoeren-lokal.js", "web/app/stimme.js"] });
    t.finde("mikro").klick();
    await warten();
    t.block(0.2, 20);
    t.block(0, 9);                       // 288 ms of pause
    assert.strictEqual(t.hoeren.length, 0);
    t.block(0, 1);
    assert.strictEqual(t.hoeren.length, 1, "after 300 ms the recording is sent");
    t.block(0, 30);
    await warten();
    assert.deepStrictEqual([t.hoeren.length, t.gesendet], [1, ["Text 1"]], "no second request");
  },
  async "more speech after the pause: the early text is thrown away and the whole sentence is recognised"() {
    const t = await browser({ skripte: ["web/app/hoeren-lokal.js", "web/app/stimme.js"] });
    t.finde("mikro").klick();
    await warten();
    t.block(0.2, 20); t.block(0, 15);
    await warten();
    t.block(0.2, 20); t.block(0, 30);
    await warten();
    assert.strictEqual(t.hoeren.length, 2);
    assert.ok(t.hoeren[1] > t.hoeren[0] * 1.5, "the second one holds everything");
    assert.deepStrictEqual(t.gesendet, ["Text 2"]);
  },
  async "one early request at a time, and a failed one is asked again at the end"() {
    let frei;
    const t = await browser({ skripte: ["web/app/hoeren-lokal.js", "web/app/stimme.js"],
      hoeren: (nr) => (nr === 1 ? new Promise((r) => { frei = r; }) : { ok: true, text: "Text " + nr }) });
    t.finde("mikro").klick();
    await warten();
    t.block(0.2, 20); t.block(0, 12); t.block(0.2, 5); t.block(0, 12);
    assert.strictEqual(t.hoeren.length, 1, "the first is still being recognised");
    t.block(0, 20);
    await warten();
    assert.deepStrictEqual(t.gesendet, ["Text 2"], "the end of the sentence asks for the whole recording");
    frei({ ok: true, text: "veraltet" });
    await warten();
    assert.deepStrictEqual(t.gesendet, ["Text 2"]);
    const u = await browser({ skripte: ["web/app/hoeren-lokal.js", "web/app/stimme.js"],
      hoeren: (nr) => (nr === 1 ? { ok: false, fehler: "kurz weg" } : { ok: true, text: "Text " + nr }) });
    u.finde("mikro").klick();
    await warten();
    u.block(0.2, 20); u.block(0, 40);
    await warten();
    assert.deepStrictEqual([u.hoeren.length, u.gesendet], [2, ["Text 2"]]);
    const aus = await browser({ skripte: ["web/app/hoeren-lokal.js", "web/app/stimme.js"] });
    aus.w.Jarvis.lokalHoeren.frueh = 0;
    aus.finde("mikro").klick();
    await warten();
    aus.block(0.2, 20); aus.block(0, 20);
    assert.strictEqual(aus.hoeren.length, 0, "switched off: only at the end of the sentence");
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    try { await fall(); } catch (e) { console.error("FAILED: " + name + "\n" + e.stack); process.exit(1); }
    console.log("ok: " + name);
  }
  process.exit(0);
})();
