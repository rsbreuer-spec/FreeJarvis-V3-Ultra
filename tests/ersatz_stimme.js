/* Run by test_ersatzstimme.py with node. Offline fallback voice in the browser: voice detection, wake word, local
   recording (app/hoeren-lokal.js), the microphone button (app/stimme.js) and sentence-by-sentence reading with Piper
   (kern/chat.js) - with a minimal stand-in for the browser. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WURZEL = path.dirname(__dirname);
const warten = async () => { for (let i = 0; i < 60; i++) await new Promise((r) => setImmediate(r)); };

const laut = (v) => Float32Array.from({ length: 512 }, (_, i) => (i % 2 ? v : -v));
const MS = 32;

class Element {
  constructor(tag) { this.tag = tag; this.kinder = []; this.hoerer = {}; this.eigen = ""; this.title = ""; this.className = ""; this.dataset = {}; }
  get classList() {
    const ohne = (c) => this.className.split(" ").filter((x) => x && x !== c);
    const setzen = (c, an) => { this.className = (an ? ohne(c).concat(c) : ohne(c)).join(" "); };
    return { add: (c) => setzen(c, true), remove: (c) => setzen(c, false), toggle: setzen, contains: (c) => this.className.split(" ").includes(c) };
  }
  get textContent() { return this.eigen + this.kinder.map((k) => (typeof k === "string" ? k : k.textContent)).join(""); }
  set textContent(v) { this.kinder = []; this.eigen = String(v); }
  append(...k) { this.kinder.push(...k); }
  appendChild(x) { this.append(x); return x; }
  replaceChildren(...k) { this.kinder = k; this.eigen = ""; }
  addEventListener(n, fn) { this.hoerer[n] = fn; }
  klick() { this.hoerer.click({ preventDefault() {} }); }
}

async function browser(opt = {}) {
  const t = { anfragen: [], gesagt: [], gespielt: [], gesendet: [], erkennung: 0, mikros: [], zustaende: [], hinweise: [], ende: 0, audios: [] };
  const elemente = {};
  const finde = (id) => (elemente[id] = elemente[id] || new Element("div"));
  const geladen = [], ereignisse = {};
  // sprechpause_ms 800: the silences below are measured against the short pause (setting of module stimme)
  const werte = Object.assign({ mikro: "aus", stimme: "browser", satzweise: true, weckwort: "Jarvis", sprechpause_ms: 800 }, opt.werte);
  const w = {
    console, btoa, setImmediate, setTimeout: (fn, ms) => (ms < 100 ? setImmediate(fn) : 0), clearTimeout: () => {},
    requestAnimationFrame: () => 1, Float32Array, TextDecoder, AbortController,
    CustomEvent: class { constructor(type, o) { this.type = type; this.detail = (o || {}).detail; } },
    addEventListener: (n, fn) => (ereignisse[n] = ereignisse[n] || []).push(fn),
    dispatchEvent: (e) => (ereignisse[e.type] || []).forEach((fn) => fn(e)),
    document: {
      getElementById: finde, createElement: (tag) => new Element(tag), createTextNode: (s) => String(s),
      querySelectorAll: () => [], addEventListener: (n, fn) => { if (n === "DOMContentLoaded") geladen.push(fn); },
    },
    navigator: { mediaDevices: { getUserMedia: async () => {
      if (opt.mikroFehler) throw Object.assign(new Error("denied"), { name: "NotAllowedError" });
      const spur = { zu: false, stop() { this.zu = true; } };
      t.mikros.push({ spur });
      return { getTracks: () => [spur] };
    } } },
    speechSynthesis: { cancel: () => {}, speak: (u) => { t.gesagt.push(u.text); setImmediate(() => u.onend && u.onend()); }, getVoices: () => [] },
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    SpeechRecognition: class { start() { t.erkennung++; if (this.onstart) this.onstart(); } abort() {} },
    AudioContext: class {
      constructor() { this.sampleRate = 16000; this.state = "running"; this.audioWorklet = { addModule: async () => {} }; }
      createMediaStreamSource() { return { connect: () => {} }; }
      createAnalyser() { return { connect: () => {}, getByteTimeDomainData: () => {} }; }
      close() {}
    },
    AudioWorkletNode: class { constructor() { this.port = {}; t.knoten = this; } },
    URL: { createObjectURL: (blob) => blob.text },
    Audio: class {
      constructor(src) { this.src = src; t.audios.push(this); }
      play() { t.gespielt.push(this.src); if (this.onplay) this.onplay(); if (!opt.audioHaengt) setImmediate(() => this.onended()); return Promise.resolve(); }
      pause() { if (this.onpause) this.onpause(); }
    },
    fetch: async (pfad, o) => {
      const daten = JSON.parse(o.body);
      t.anfragen.push([pfad, daten]);
      if (pfad === "/api/stimme") {
        const status = opt.stimmeStatus ? opt.stimmeStatus(daten) : 200;
        return { ok: status === 200, status, blob: async () => ({ text: daten.text }), headers: { get: () => "1" } };
      }
      if (o.signal && o.signal.aborted) throw Object.assign(new Error("aborted"), { name: "AbortError" });
      const status = opt.chatStatus ? opt.chatStatus(daten) : 200;
      if (status !== 200) return { ok: false, status, json: async () => ({ ok: false, fehler: "Gespräch nicht gefunden." }) };
      t.gesendet.push(daten.text);
      t.chat = (t.chat || []).concat([daten]);
      const zeilen = (opt.antwort || []).map((z) => JSON.stringify(z) + "\n");
      return { ok: true, body: { getReader: () => ({ read: async () => (zeilen.length ? { value: Buffer.from(zeilen.shift()), done: false } : { done: true }) }) } };
    },
  };
  w.window = w;
  w.Jarvis = {
    el: (tag, attrs, text) => { const e = new Element(tag); e.className = (attrs || {}).class || ""; if (text !== undefined) e.textContent = text; return e; },
    icon: () => new Element("span"), toast: (text) => t.hinweise.push(text),
    zustand: (zustand) => { t.zustaende.push(zustand); w.dispatchEvent(new w.CustomEvent("jarvis-zustand", { detail: { zustand } })); },
    api: async (pfad, daten) => {
      t.anfragen.push([pfad, daten]);
      if (pfad === "/api/einstellungen") return { ok: true, werte };
      if (pfad === "/api/hoeren" && daten === undefined) return Object.assign({ ok: true, erkennung: true, stimme: true, testen: false }, opt.stand);
      if (pfad === "/api/hoeren") return { ok: true, text: opt.verstanden === undefined ? "Hallo" : opt.verstanden };
      if (pfad === "/api/fuellsaetze") return { ok: true, an: false, saetze: {} };
      if (pfad === "/api/ki/modelle") return { ok: false };
      return { ok: true };
    },
  };
  vm.createContext(w);
  for (const s of opt.skripte || ["web/app/hoeren-lokal.js", "web/app/stimme.js"]) vm.runInContext(fs.readFileSync(path.join(WURZEL, s), "utf8"), w, { filename: s });
  w.addEventListener("jarvis-vorlesen-ende", () => t.ende++);
  if (!w.JarvisChat) {
    w.JarvisChat = {
      laeuft: () => false, senden: (text) => t.gesendet.push(text), vorlesen: (text) => t.gesagt.push(text), unterbrechen: () => {},
      hinweis: (text) => t.hinweise.push(text),
    };
  }
  for (const fn of geladen) await fn();
  await warten();
  Object.assign(t, {
    w, finde,
    // one utterance: speech, then enough silence to end it
    async sprich() {
      for (let i = 0; i < 20; i++) t.knoten.port.onmessage({ data: laut(0.2) });
      for (let i = 0; i < 40; i++) t.knoten.port.onmessage({ data: laut(0) });
      await warten();
    },
    aufnahmen: () => t.anfragen.filter(([p, d]) => p === "/api/hoeren" && d).length,
  });
  return t;
}

function liveAttrappe(t) {
  const hoerer = {};
  t.w.JarvisLive = { aktiv: () => false, on: (n, fn) => (hoerer[n] = hoerer[n] || []).push(fn) };
  t.w.Jarvis.mikroErsatz = { an: () => true, laeuft: () => false, titel: () => "Live", klick: () => (t.liveKlicks = (t.liveKlicks || 0) + 1) };
  t.w.dispatchEvent(new t.w.CustomEvent("jarvis-mikro"));
  return (name, daten) => (hoerer[name] || []).forEach((fn) => fn(daten));
}

const FAELLE = {
  async "end of a sentence: an unfinished early text gives the speaker a little longer"() {
    const t = await browser();
    const H = t.w.Jarvis.lokalHoeren;
    for (const x of ["Ich wollte fragen, ob", "Mach das und.", "Erst die Mail und dann den", "Also ähm.", "Weil …",
      "Ich hab da eine Idee, und", "Für den"]) assert.strictEqual(H.unfertig(x), true, x);
    for (const x of ["Mach das Licht an.", "Wie spät ist es?", "Ich mag es.", "Trag das ein.", "Danke!", "", null,
      "Schalte den Fernseher aus."]) assert.strictEqual(H.unfertig(x), false, String(x));
    // the pause is 800 ms; with an unfinished text it may last 1200 ms more
    const ende = (noch) => {
      const v = H.erkenner({ stille: 800, noch: () => noch });
      for (let i = 0; i < 30; i++) v.block(laut(0.2), MS);
      for (let i = 1; i < 200; i++) if (v.block(laut(0.002), MS).art === "satz") return i * MS;
      return null;
    };
    const normal = ende(0), laenger = ende(1200);
    assert.ok(normal >= 800 && normal < 900, String(normal));
    assert.ok(laenger >= 2000 && laenger < 2100, String(laenger));
  },
  async "voice detection: speech is cut out with its start, clicks and silence are not"() {
    const t = await browser();
    const v = t.w.Jarvis.lokalHoeren.erkenner();
    for (let i = 0; i < 50; i++) assert.strictEqual(v.block(laut(0.002), MS).art, "still");
    const arten = [];
    let satz;
    for (const x of [...Array(30).fill(0.2), ...Array(40).fill(0.002)]) {
      const r = v.block(laut(x), MS);
      arten.push(r.art);
      if (r.satz) { satz = r.satz; break; }
    }
    assert.strictEqual(arten.filter((a) => a === "anfang").length, 1);
    assert.strictEqual(arten[arten.length - 1], "satz");
    assert.ok(satz.length >= 30 + 8, "pre-roll and the speech itself: " + satz.length);
    assert.ok(satz.length < 70, "ends soon after the pause");
    const knack = [...Array(4).fill(0.3), ...Array(40).fill(0.002)].map((x) => v.block(laut(x), MS).art);
    assert.ok(knack.includes("verworfen") && !knack.includes("satz"), knack.join());
  },
  async "voice detection: a very long utterance is cut, a constant noise stops triggering"() {
    const t = await browser();
    const v = t.w.Jarvis.lokalHoeren.erkenner();
    let bloecke = 0, r;
    do { r = v.block(laut(0.2 + 0.1 * (bloecke % 2)), MS); bloecke++; } while (r.art !== "satz" && bloecke < 2000);
    assert.ok(bloecke * MS <= 55500, String(bloecke * MS));      // under the 60 s Whisper accepts (module hoeren)
    const w = t.w.Jarvis.lokalHoeren.erkenner();
    let enden = 0, letzte;
    for (let i = 0; i < 3000; i++) { letzte = w.block(laut(0.02), MS).art; if (letzte === "satz" || letzte === "verworfen") enden++; }
    assert.ok(enden <= 2, "noise floor adapts, " + enden);
    assert.strictEqual(letzte, "still");
  },
  async "wake word: near hits of the recogniser count, other words do not"() {
    const t = await browser();
    const f = (text) => t.w.Jarvis.lokalHoeren.ohneWeckwort(text, "jarvis");
    assert.strictEqual(f("Jarvis, wie spät ist es?"), "wie spät ist es?");
    assert.strictEqual(f("Javis, wie spät ist es?"), "wie spät ist es?");
    assert.strictEqual(f("Ja, vis, mach Licht an"), "mach Licht an");
    assert.strictEqual(f("Hey Jaris, hallo"), "Hey hallo");
    assert.strictEqual(f("Jarvis"), "");
    for (const nein of ["Ja, was ist los?", "Das war es schon.", "Jahres Abschluss machen", "Der Service war gut"]) assert.strictEqual(f(nein), null, nein);
  },
  async "wav: header and samples"() {
    const t = await browser();
    const b = Buffer.from(t.w.Jarvis.lokalHoeren.wav([Float32Array.from([0, 1, -1, 2])], 16000), "base64");
    assert.strictEqual(b.toString("latin1", 0, 4), "RIFF");
    assert.strictEqual(b.readUInt32LE(24), 16000);
    assert.strictEqual(b.readUInt32LE(40), 8);
    assert.deepStrictEqual([0, 1, 2, 3].map((i) => b.readInt16LE(44 + i * 2)), [0, 32767, -32768, 32767]);
  },
  async "the microphone button records locally, once, and releases the microphone"() {
    const t = await browser({ verstanden: "Wie spät ist es?" });
    assert.strictEqual(t.mikros.length, 0, "no microphone before the click");
    assert.ok(!t.anfragen.some(([p]) => p === "/api/hoeren/start"), "Whisper only on demand");
    t.finde("mikro").klick();
    await warten();
    assert.strictEqual(t.w.Jarvis.klassisch.hoert(), true);
    assert.ok(t.anfragen.some(([p]) => p === "/api/hoeren/start"));
    await t.sprich();
    assert.strictEqual(t.aufnahmen(), 1);
    assert.deepStrictEqual(t.gesendet, ["Wie spät ist es?"]);
    assert.strictEqual(t.erkennung, 0, "no browser speech recognition");
    assert.ok(t.mikros[0].spur.zu);
    assert.strictEqual(t.mikros.length, 1);
    assert.strictEqual(t.w.Jarvis.klassisch.hoert(), false);
  },
  async "always listening: only utterances with the wake word are sent, nothing while Jarvis speaks"() {
    const opt = { werte: { mikro: "immer", weckwort_an: true }, verstanden: "Nur so ein Gespräch im Raum" };
    const t = await browser(opt);
    assert.strictEqual(t.w.Jarvis.klassisch.hoert(), true);
    await t.sprich();
    assert.deepStrictEqual(t.gesendet, []);
    assert.strictEqual(t.w.Jarvis.klassisch.hoert(), true);
    opt.verstanden = "Javis, stell einen Timer";
    await t.sprich();
    assert.deepStrictEqual(t.gesendet, ["stell einen Timer"]);
    t.w.Jarvis.zustand("sprechen");
    assert.strictEqual(t.w.Jarvis.klassisch.hoert(), false);
    assert.ok(t.mikros[0].spur.zu);
    t.w.Jarvis.zustand("bereit");
    await warten();
    assert.strictEqual(t.mikros.length, 2);
  },
  async "stopping while Whisper works drops the result"() {
    const t = await browser();
    t.finde("mikro").klick();
    await warten();
    const alt = t.w.Jarvis.api;
    let fertig;
    t.w.Jarvis.api = (p, d) => (p === "/api/hoeren" && d ? new Promise((r) => { fertig = r; }) : alt(p, d));
    await t.sprich();
    t.w.Jarvis.klassisch.aufhoeren();
    fertig({ ok: true, text: "zu spät" });
    await warten();
    assert.deepStrictEqual(t.gesendet, []);
  },
  async "a blocked microphone is reported once, no restart loop"() {
    const t = await browser({ werte: { mikro: "immer" }, mikroFehler: true });
    await warten();
    assert.deepStrictEqual(t.hinweise, ["Mikrofon blockiert: links in der Adresszeile erlauben."]);
    assert.strictEqual(t.w.Jarvis.klassisch.hoert(), false);
  },
  async "fallback voice off or not set up: the browser recognition as before"() {
    const t = await browser({ stand: { erkennung: false, stimme: false }, werte: { mikro: "immer" } });
    assert.strictEqual(t.erkennung, 1);
    assert.strictEqual(t.aufnahmen(), 0);
    const u = await browser({ stand: { erkennung: false, stimme: false }, werte: { mikro: "immer", strikt_lokal: true } });
    assert.strictEqual(u.erkennung, 0);
    const v = await browser({ werte: { mikro: "immer", strikt_lokal: true } });
    assert.strictEqual(v.w.Jarvis.klassisch.hoert(), true, "the local way works with strictly local, too");
    assert.strictEqual(v.erkennung, 0);
  },
  async "Live mode: nothing listens on its own before or after the plugin takes the button over"() {
    for (const stand of [{ erkennung: false }, {}]) {
      for (const mikro of ["immer", "nach_antwort"]) {
        const t = await browser({ stand, werte: { mikro, sprachmodus: "gemini_live" } });
        t.w.dispatchEvent(new t.w.CustomEvent("jarvis-vorlesen-ende"));
        await warten();
        assert.deepStrictEqual([t.erkennung, t.mikros.length], [0, 0], "plugin not there yet");
        liveAttrappe(t);
        await warten();
        assert.deepStrictEqual([t.erkennung, t.mikros.length], [0, 0], "Live has the button");
      }
    }
    // the plugin says classic (no key, strictly local): the classic path listens as it is set up
    const u = await browser({ werte: { mikro: "immer", sprachmodus: "gemini_live" } });
    u.w.Jarvis.mikroErsatz = { an: () => false, laeuft: () => false, titel: () => "", klick: () => {} };
    u.w.dispatchEvent(new u.w.CustomEvent("jarvis-mikro"));
    await warten();
    assert.strictEqual(u.w.Jarvis.klassisch.hoert(), true);
  },
  async "Live stays first; the test switch sends the button the local way"() {
    const t = await browser();
    liveAttrappe(t);
    t.finde("mikro").klick();
    await warten();
    assert.strictEqual(t.liveKlicks, 1);
    assert.strictEqual(t.mikros.length, 0);
    const u = await browser({ stand: { testen: true } });
    liveAttrappe(u);
    u.finde("mikro").klick();
    await warten();
    assert.strictEqual(u.liveKlicks, undefined);
    assert.strictEqual(u.w.Jarvis.mikroErsatz.an(), false, "the wake word of the plugin pauses as well");
    assert.strictEqual(u.mikros.length, 1);
    assert.ok(u.hinweise.some((h) => h.startsWith("Test der Ersatz-Stimme")));
  },
  async "Live unreachable: Jarvis says so and listens locally until Live works again"() {
    const t = await browser();
    const live = liveAttrappe(t);
    live("ende", { text: "Aufgelegt.", fehler: false, grund: "" });
    live("ende", { text: "Kontingent", fehler: true, grund: "kontingent" });      // the plugin handles this one
    live("ende", { text: "Permission denied", fehler: true, grund: "" });
    assert.deepStrictEqual(t.gesagt, []);
    live("ende", { text: "Jarvis ist nicht erreichbar.", fehler: true, grund: "" });
    assert.deepStrictEqual(t.gesagt, ["Live ist nicht erreichbar, ich mache lokal weiter."]);
    assert.strictEqual(t.w.Jarvis.mikroErsatz.an(), false);
    t.w.dispatchEvent(new t.w.CustomEvent("jarvis-vorlesen-ende"));
    await warten();
    assert.strictEqual(t.w.Jarvis.klassisch.hoert(), true);
    t.w.Jarvis.klassisch.aufhoeren();
    live("zustand", "hoeren");
    assert.strictEqual(t.w.Jarvis.mikroErsatz.an(), true);
    t.finde("mikro").klick();
    await warten();
    assert.strictEqual(t.liveKlicks, 1);
  },
  async "a conversation that is gone (404) is not a dead end: the question goes on in a new one"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], antwort: [{ t: "gespraech", id: "g1" }, { t: "fertig", text: "Ja.", index: 1 }],
      chatStatus: (d) => (d.gespraech === "g1" ? 404 : 200) });
    await t.w.JarvisChat.senden("Eins");
    const r = await t.w.JarvisChat.senden("Zwei");
    assert.deepStrictEqual(JSON.parse(JSON.stringify(r)), { text: "Ja.", fehler: "" });
    assert.deepStrictEqual(t.chat.map((d) => [d.text, d.gespraech]), [["Eins", undefined], ["Zwei", undefined]]);
  },
  async "the chosen model wakes up: a spoken question waits, a second one does not cancel it, Gemini Live says the answers itself"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], antwort: [{ t: "fertig", text: "Ja, ich sehe dich.", index: 1 }] });
    let wach = null, laedt = true;
    const warten2 = new Promise((ok) => { wach = ok; });
    const zwischen = [];
    t.w.JarvisWach = { laedt: () => laedt, warten: (signal, z) => { if (z) z("Moment, ich werd grad wach …"); return warten2; } };
    const eins = t.w.JarvisChat.fragen("Siehst du mich?", { zwischen: (s) => zwischen.push(s) });
    await warten();
    const zwei = t.w.JarvisChat.fragen("Und jetzt?", {});
    await warten();
    assert.deepStrictEqual([t.gesendet, zwischen], [[], ["Moment, ich werd grad wach …"]], "nothing goes out before the model is awake");
    laedt = false; wach();
    assert.deepStrictEqual([await eins, await zwei], ["Ja, ich sehe dich.", "Ja, ich sehe dich."]);
    assert.deepStrictEqual(t.gesendet, ["Siehst du mich?", "Und jetzt?"], "both answered, in order");
    assert.deepStrictEqual(t.gesagt, [], "the asking voice reads it, not the page (no computer voice)");
  },
  async "reading out: Piper speaks sentence by sentence while the answer is still coming"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], antwort: [
      { t: "delta", text: "Das ist der erste Satz. Und hier " }, { t: "delta", text: "z. B. der zweite. Schluss" },
      { t: "fertig", text: "Das ist der erste Satz. Und hier z. B. der zweite. Schluss", index: 1 }] });
    await t.w.JarvisChat.senden("Erzähl");
    await warten();
    const stimme = t.anfragen.filter(([p]) => p === "/api/stimme").map(([, d]) => d);
    assert.deepStrictEqual(stimme.map((d) => d.text), ["Das ist der erste Satz.", "Und hier z. B. der zweite.", "Schluss"]);
    assert.ok(stimme.every((d) => d.ersatz === true));
    assert.deepStrictEqual(t.gespielt, ["Das ist der erste Satz.", "Und hier z. B. der zweite.", "Schluss"]);
    assert.deepStrictEqual(t.gesagt, [], "no browser voice");
    assert.strictEqual(t.ende, 1);
    assert.strictEqual(t.zustaende[t.zustaende.length - 1], "bereit");
  },
  async "voice by call: the called Phonon voice reads the conversation, then the chosen one again"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], stand: { stimme: false }, antwort: [
      { t: "delta", text: "Morgen wird es neblig. " }, { t: "fertig", text: "Morgen wird es neblig.", index: 1 }] });
    t.w.JarvisChat.zuruf("jette");
    assert.strictEqual(t.w.JarvisChat.zurufStimme(), "jette");
    await t.w.JarvisChat.senden("wie wird das Wetter?");
    await warten();
    const stimme = t.anfragen.filter(([p]) => p === "/api/stimme").map(([, d]) => d);
    assert.ok(stimme.length && stimme.every((d) => d.phonon_stimme === "jette"), JSON.stringify(stimme));
    assert.deepStrictEqual(t.gesagt, [], "never the browser voice");
    t.w.JarvisChat.zuruf(null);
    assert.strictEqual(t.w.JarvisChat.zurufStimme(), null);
  },
  async "reading out: an announcement uses Piper; a failing Piper falls back to the browser voice"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], stimmeStatus: (d) => (d.text.startsWith("Zwei") ? 502 : d.text.startsWith("```") ? 400 : 200) });
    t.w.JarvisChat.vorlesen("Eins ist da. Zwei geht schief. ```x```\nDrei.");
    await warten();
    assert.deepStrictEqual(t.gespielt, ["Eins ist da.", "Drei."]);
    assert.deepStrictEqual(t.gesagt, ["Zwei geht schief."]);
    assert.strictEqual(t.ende, 1);
  },
  async "reading out: interrupting is quiet at once and the rest stays unread"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], audioHaengt: true });
    t.w.JarvisChat.vorlesen("Erster Satz. Zweiter Satz. Dritter Satz.");
    await warten();
    assert.deepStrictEqual(t.gespielt, ["Erster Satz."]);
    t.w.JarvisChat.unterbrechen();
    await warten();
    assert.deepStrictEqual(t.gespielt, ["Erster Satz."]);
    assert.strictEqual(t.ende, 0);
  },
  async "reading out: a chosen Phonon voice also reads announcements, without the fallback voice"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], stand: { stimme: false }, werte: { stimme: "phonon" } });
    t.w.JarvisChat.vorlesen("Live ist nicht erreichbar.");
    await warten();
    assert.deepStrictEqual([t.gespielt, t.gesagt], [["Live ist nicht erreichbar."], []]);
    assert.strictEqual(t.ende, 1);
  },
  async "reading out: without the fallback voice the browser speaks as before"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], stand: { stimme: false } });
    t.w.JarvisChat.vorlesen("Hallo.");
    await warten();
    assert.deepStrictEqual(t.gesagt, ["Hallo."]);
    assert.ok(!t.anfragen.some(([p]) => p === "/api/stimme"));
  },
  async "reading out: the voice Phonon reads through the server, also without the fallback voice"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], stand: { stimme: false }, werte: { stimme: "phonon" }, antwort: [
      { t: "delta", text: "Hallo Ralph. " }, { t: "fertig", text: "Hallo Ralph. ", index: 1 }] });
    await t.w.JarvisChat.senden("Hallo");
    await warten();
    assert.deepStrictEqual(t.gespielt, ["Hallo Ralph."]);
    assert.deepStrictEqual(t.gesagt, []);
    assert.ok(t.anfragen.filter(([p]) => p === "/api/stimme").every(([, d]) => d.ersatz === undefined));
  },
  async "JarvisStimme: the local voice, the browser voice if it fails, silent while off or during Live"() {
    const t = await browser({ skripte: ["web/kern/chat.js"] });
    await t.w.JarvisStimme.sagen("Guten Morgen. Schön, dass du da bist.");
    assert.deepStrictEqual(t.gespielt, ["Guten Morgen.", "Schön, dass du da bist."]);
    assert.deepStrictEqual(t.gesagt, []);
    assert.strictEqual(t.ende, 1);
    const u = await browser({ skripte: ["web/kern/chat.js"], stimmeStatus: () => 409 });
    await u.w.JarvisStimme.sagen("Hallo.");
    assert.deepStrictEqual([u.gespielt, u.gesagt], [[], ["Hallo."]]);
    const ohne = await browser({ skripte: ["web/kern/chat.js"], stand: { stimme: false } });
    await ohne.w.JarvisStimme.sagen("Hallo.");
    assert.deepStrictEqual([ohne.gespielt, ohne.gesagt], [[], ["Hallo."]], "no local voice: the browser voice");
    const aus = await browser({ skripte: ["web/kern/chat.js"], werte: { stimme: "aus" } });
    await aus.w.JarvisStimme.sagen("Hallo.");
    aus.w.JarvisLive = { aktiv: () => true };
    await t.w.JarvisStimme.sagen("");
    assert.deepStrictEqual([aus.gespielt, aus.gesagt], [[], []]);
    t.w.JarvisLive = { aktiv: () => true };
    await t.w.JarvisStimme.sagen("Nicht dazwischenreden.");
    assert.strictEqual(t.gespielt.length, 2);
  },
  async "JarvisStimme: Gemini reads what may go to Google while it is the chosen voice, else the local voice"() {
    const t = await browser({ skripte: ["web/kern/chat.js"], werte: { stimme: "phonon", phonon_stimme: "anton" } });
    const gemini = [];
    let klappt = true, gewaehlt = true;
    t.w.JarvisLive = { aktiv: () => false, ansageStopp: () => {}, ansage: async (text) => (gemini.push(text), klappt) };
    t.w.Jarvis.liveIstStimme = () => gewaehlt;
    await t.w.JarvisStimme.sagen("Guten Abend.", { gewaehlt: true });
    assert.deepStrictEqual([gemini, t.gespielt, t.gesagt, t.ende], [["Guten Abend."], [], [], 1]);
    await t.w.JarvisStimme.sagen("Auf dem Bild ist eine Tasse.");               // not marked: stays on this PC
    assert.deepStrictEqual([gemini.length, t.gespielt], [1, ["Auf dem Bild ist eine Tasse."]]);
    klappt = false;                                                             // quota, no internet
    await t.w.JarvisStimme.sagen("Hallo Ralph.", { gewaehlt: true });
    assert.deepStrictEqual([gemini.length, t.gespielt.pop(), t.gesagt], [2, "Hallo Ralph.", []]);
    gewaehlt = false;                                                           // Phonon is chosen in the header
    await t.w.JarvisStimme.sagen("Hallo Chef.", { gewaehlt: true });
    assert.deepStrictEqual([gemini.length, t.gespielt.pop()], [2, "Hallo Chef."]);
    gewaehlt = true; t.w.JarvisChat.zuruf("jette");                             // a voice called by name speaks
    await t.w.JarvisStimme.sagen("Hallo du.", { gewaehlt: true });
    assert.deepStrictEqual([gemini.length, t.gespielt.pop(), t.anfragen.pop()[1].phonon_stimme], [2, "Hallo du.", "jette"]);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    try { await fall(); } catch (e) { console.error("FAILED: " + name + "\n" + e.stack); process.exit(1); }
    console.log("ok: " + name);
  }
})();
