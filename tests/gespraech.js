/* Run by test_gespraech.py with node. Conversation mode of the classic voice path: after a spoken answer the
   microphone opens again without the wake word (app/stimme.js), with the real local recording (app/hoeren-lokal.js) and
   the real chat that reads the answer out (kern/chat.js). Minimal stand-in for the browser with its own clock. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WURZEL = path.dirname(__dirname);
const warten = async () => { for (let i = 0; i < 60; i++) await new Promise((r) => setImmediate(r)); };
const laut = (v) => Float32Array.from({ length: 512 }, (_, i) => (i % 2 ? v : -v));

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
  const t = { anfragen: [], fragen: [], gespielt: [], toene: [], mikros: [], zustaende: [], texte: [], logs: [], audios: [], jetzt: 1000000 };
  const elemente = {};
  const finde = (id) => (elemente[id] = elemente[id] || new Element("div"));
  const geladen = [], ereignisse = {};
  let uhren = [], nr = 0;
  const werte = Object.assign({ mikro: "aus", stimme: "phonon", satzweise: true, weckwort: "Jarvis", weckwort_an: true,
    gespraech_folge_sekunden: 8, gespraech_ton: true }, opt.werte);
  const w = {
    console: { log: () => {}, warn: () => {}, debug: () => {}, error: console.error }, btoa, setImmediate, Float32Array, TextDecoder, AbortController,
    Date: { now: () => t.jetzt },
    setTimeout: (fn, ms) => { if (!ms) { setImmediate(fn); return 0; } uhren.push({ id: ++nr, zeit: t.jetzt + ms, fn }); return nr; },
    clearTimeout: (id) => { uhren = uhren.filter((u) => u.id !== id); },
    setInterval: (fn, ms) => {
      const id = ++nr, wieder = () => uhren.push({ id, zeit: t.jetzt + ms, fn: () => { wieder(); fn(); } });
      wieder();
      return id;
    },
    clearInterval: (id) => { uhren = uhren.filter((u) => u.id !== id); },
    requestAnimationFrame: () => 1,
    CustomEvent: class { constructor(type, o) { this.type = type; this.detail = (o || {}).detail; } },
    addEventListener: (n, fn) => (ereignisse[n] = ereignisse[n] || []).push(fn),
    dispatchEvent: (e) => (ereignisse[e.type] || []).forEach((fn) => fn(e)),
    document: {
      getElementById: finde, createElement: (tag) => new Element(tag), createTextNode: (s) => String(s),
      querySelectorAll: () => [], addEventListener: (n, fn) => { if (n === "DOMContentLoaded") geladen.push(fn); },
    },
    navigator: { mediaDevices: { getUserMedia: async () => {
      if (t.mikroFehler) throw Object.assign(new Error("denied"), { name: "NotAllowedError" });
      const spur = { zu: false, stop() { this.zu = true; } };
      t.mikros.push({ spur });
      return { getTracks: () => [spur] };
    } } },
    speechSynthesis: { cancel: () => {}, speak: (u) => setImmediate(() => u.onend && u.onend()), getVoices: () => [] },
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    AudioContext: class {
      constructor() { this.sampleRate = 16000; this.state = "running"; this.currentTime = 0; this.destination = {}; this.audioWorklet = { addModule: async () => {} }; }
      createMediaStreamSource() { return { connect: () => {} }; }
      createAnalyser() { return { connect: () => {}, getByteTimeDomainData: () => {} }; }
      createOscillator() {
        const o = { frequency: { value: 0 }, connect: () => {}, start: () => t.toene.push(o.frequency.value), stop: () => {} };
        return o;
      }
      createGain() { return { gain: { setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} }, connect: () => {} }; }
      close() {}
    },
    AudioWorkletNode: class { constructor() { this.port = {}; t.knoten = this; } },
    URL: { createObjectURL: (blob) => blob.text },
    // the voice: ends by itself, or only when the test says so (t.haengt)
    Audio: class {
      constructor(src) { this.src = src; t.audios.push(this); }
      play() { t.gespielt.push(this.src); if (this.onplay) this.onplay(); if (!t.haengt) setImmediate(() => this.onended()); return Promise.resolve(); }
      pause() { if (this.onpause) this.onpause(); }
    },
    fetch: async (pfad, o) => {
      const daten = JSON.parse(o.body);
      t.anfragen.push([pfad, daten]);
      if (pfad === "/api/stimme") return { ok: true, status: 200, blob: async () => ({ text: daten.text }), headers: { get: () => "1" } };
      t.fragen.push(daten);
      const antwort = t.antwort || [{ t: "gespraech", id: "g1" }, { t: "delta", text: "Gern. " }, { t: "fertig", text: "Gern. ", index: 1 }];
      const zeilen = antwort.map((z) => JSON.stringify(z) + "\n");
      return { ok: true, status: 200, body: { getReader: () => ({ read: async () => (zeilen.length ? { value: Buffer.from(zeilen.shift()), done: false } : { done: true }) }) } };
    },
  };
  w.window = w;
  w.Jarvis = {
    el: (tag, attrs, text) => { const e = new Element(tag); e.className = (attrs || {}).class || ""; if (text !== undefined) e.textContent = text; return e; },
    icon: () => new Element("span"), toast: () => {},
    zustand: (zustand, text) => { t.zustaende.push(zustand); t.texte.push(text || ""); w.dispatchEvent(new w.CustomEvent("jarvis-zustand", { detail: { zustand } })); },
    api: async (pfad, daten) => {
      t.anfragen.push([pfad, daten]);
      if (pfad === "/api/einstellungen") return { ok: true, werte };
      if (pfad === "/api/hoeren" && daten === undefined) return { ok: true, erkennung: true, stimme: true, testen: false };
      if (pfad === "/api/hoeren") return { ok: true, text: t.verstanden };
      if (pfad === "/api/fuellsaetze") return { ok: true, an: false, saetze: {} };
      if (pfad === "/api/ki/modelle") return { ok: false };
      return { ok: true };
    },
  };
  w.JarvisWeckLog = { log: (e, d) => t.logs.push([e, d || {}]) };
  vm.createContext(w);
  for (const s of ["web/kern/chat.js", "web/app/hoeren-lokal.js", "web/app/stimme.js"]) {
    vm.runInContext(fs.readFileSync(path.join(WURZEL, s), "utf8"), w, { filename: s });
  }
  for (const fn of geladen) await fn();
  await warten();

  Object.assign(t, {
    w, finde, verstanden: "Wie spät ist es?",
    async zeit(ms) {
      const bis = t.jetzt + ms;
      for (;;) {
        await warten();
        const u = uhren.filter((x) => x.zeit <= bis).sort((a, b) => a.zeit - b.zeit || a.id - b.id)[0];
        if (!u) break;
        uhren = uhren.filter((x) => x !== u); t.jetzt = Math.max(t.jetzt, u.zeit); u.fn();
      }
      t.jetzt = bis; await warten();
    },
    ton(v, bloecke) { for (let i = 0; i < bloecke; i++) t.knoten.port.onmessage({ data: laut(v) }); },
    // one utterance: speech, then enough silence to end it (60 blocks of 32 ms: more than the pause of 1.5 s)
    async sprich(text) {
      if (text !== undefined) t.verstanden = text;
      assert.ok(t.offen(), "the microphone is open");
      t.ton(0.2, 20); t.ton(0, 60);
      await warten();
    },
    offen: () => t.mikros.some((m) => !m.spur.zu),
    hoert: () => w.Jarvis.klassisch.hoert(),
    zustand: () => t.zustaende[t.zustaende.length - 1],
    ereignisse: (name) => t.logs.filter(([e]) => e === "folge." + name).map(([, d]) => JSON.parse(JSON.stringify(d))),
    hinweise: () => finde("nachrichten").kinder.filter((k) => (k.className || "").startsWith("hinweis")).map((k) => k.textContent),
    // "Hey Jarvis" in classic mode, as plugins/geminilive/web/weckwort.js does it
    async weckruf() {
      const C = w.JarvisChat;
      if (C.laeuft()) C.abbrechen();
      C.unterbrechen();
      w.Jarvis.zustand("hoeren", "Ja? Ich höre …");
      w.Jarvis.klassisch.zuhoeren();
      await warten();
    },
    // wake word, one question, its answer spoken, and the follow-up microphone open
    async bisFolge(text) {
      await t.weckruf();
      await t.sprich(text);
      await t.zeit(800);
    },
  });
  return t;
}

const FAELLE = {
  async "after the spoken answer the microphone opens again, without the wake word, in the same conversation"() {
    const t = await browser();
    t.haengt = true;
    await t.weckruf();
    await t.sprich("Wie spät ist es?");
    assert.strictEqual(t.fragen.length, 1);
    assert.strictEqual(t.zustand(), "sprechen");
    assert.ok(!t.offen(), "closed while Jarvis speaks");
    assert.strictEqual(t.hoert(), false, "so that the wake word can interrupt");
    await t.zeit(20000);
    assert.ok(!t.offen(), "stays closed as long as he speaks");
    t.audios[t.audios.length - 1].onended();
    await t.zeit(0);
    assert.strictEqual(t.hoert(), true, "the wake word listener stays away from now on");
    await t.zeit(300);
    assert.ok(!t.offen(), "the echo dies away first");
    await t.zeit(300);
    assert.ok(t.offen());
    assert.deepStrictEqual(t.toene, [880]);
    assert.strictEqual(t.zustand(), "hoeren");
    assert.strictEqual(t.texte[t.texte.length - 1], "Ich höre noch 8 s zu …", "plain to see that, and how long");
    assert.deepStrictEqual(t.ereignisse("offen"), [{ runde: 0, sekunden: 8 }]);
    t.haengt = false;
    await t.sprich("Und morgen?");                       // no wake word
    assert.strictEqual(t.fragen.length, 2);
    assert.strictEqual(t.fragen[1].text, "Und morgen?");
    assert.strictEqual(t.fragen[1].gespraech, "g1", "the history is kept");
    assert.strictEqual(t.fragen[1].gesprochen, true);
    assert.strictEqual(t.ereignisse("frage").length, 1);
    assert.strictEqual(t.ereignisse("frage")[0].runde, 1);
    assert.strictEqual(t.ereignisse("frage")[0].zeichen, 11, "only the length, never the words");
    await t.zeit(800);
    assert.ok(t.offen(), "and again after the next answer");
    assert.strictEqual(t.ereignisse("ende").length, 0);
  },
  async "silence ends the conversation after the set time, quietly back to the wake word"() {
    const t = await browser();
    await t.bisFolge();
    await t.zeit(7000);
    assert.ok(t.offen() && t.hoert() && t.zustand() === "hoeren", "the camera and the header see a running talk");
    await t.zeit(1500);
    assert.ok(!t.offen());
    assert.strictEqual(t.hoert(), false);
    assert.strictEqual(t.zustand(), "bereit");
    assert.deepStrictEqual(t.ereignisse("ende"), [{ grund: "stille", runde: 0 }]);
    assert.deepStrictEqual(t.toene, [880, 660, 440]);
    assert.strictEqual(t.fragen.length, 1);
    const mikros = t.mikros.length;
    await t.zeit(60000);
    assert.strictEqual(t.mikros.length, mikros, "nothing opens by itself any more");
    await t.bisFolge("Noch was");
    await t.zeit(9000);
    assert.strictEqual(t.ereignisse("ende").length, 2);
    assert.strictEqual(t.hinweise().filter((h) => h.startsWith("Gespräch beendet")).length, 1, "the hint only the first time");
  },
  async "the time is a setting, and a sentence begun in time is heard to its end"() {
    const t = await browser({ werte: { gespraech_folge_sekunden: 4 } });
    await t.bisFolge();
    await t.zeit(3000);
    t.ton(0.2, 20);                                      // starts speaking shortly before the end
    await t.zeit(3000);
    assert.ok(t.offen(), "not cut off");
    t.verstanden = "Und übermorgen?";
    t.ton(0, 60);
    await warten();
    assert.strictEqual(t.fragen.length, 2);
    assert.strictEqual(t.ereignisse("ende").length, 0);
  },
  async "noise and empty recognitions neither send anything nor end the wait early; after the time they do"() {
    const t = await browser();
    await t.bisFolge();
    t.ton(0.3, 4); t.ton(0, 60);                         // a click: discarded
    await warten();
    assert.ok(t.offen() && t.zustand() === "hoeren");
    await t.sprich("");                                  // Whisper hears no words
    assert.ok(t.offen() && t.zustand() === "hoeren");
    assert.strictEqual(t.fragen.length, 1);
    t.ton(0.2, 20);
    await t.zeit(9000);                                  // the time is up while something is being recorded
    assert.ok(t.offen());
    t.verstanden = "";
    t.ton(0, 60);
    await warten();
    assert.ok(!t.offen());
    assert.deepStrictEqual(t.ereignisse("ende"), [{ grund: "stille", runde: 0 }]);
  },
  async "a goodbye ends at once and is not sent to the AI"() {
    const t = await browser();
    await t.bisFolge();
    await t.sprich("Okay, danke, das war's.");
    assert.strictEqual(t.fragen.length, 1);
    assert.ok(!t.offen());
    assert.strictEqual(t.zustand(), "bereit");
    assert.deepStrictEqual(t.ereignisse("ende"), [{ grund: "abschied", runde: 0 }]);
    await t.zeit(20000);
    assert.ok(!t.offen());
    await t.weckruf();
    await t.sprich("Tschüss Jarvis!");                   // as the very first words
    assert.strictEqual(t.fragen.length, 1);
    assert.ok(!t.offen());
    assert.strictEqual(t.ereignisse("ende").length, 2);
    assert.strictEqual(t.hinweise().filter((h) => h.startsWith("Gespräch beendet")).length, 0);
  },
  async "a breath in a long answer does not end it; a question round allows a longer one"() {
    // Ralph, 01.12. 22:45: "Er lässt nur kurze Antworten zu" - 0.8 s of pause ended every answer
    const t = await browser();
    await t.bisFolge();
    t.verstanden = "Claude Code in unserem Projekt Lumora und dazu MPS";
    t.ton(0.2, 20); t.ton(0, 38); t.ton(0.2, 20);           // 1.2 s breath in the middle
    await warten();
    assert.strictEqual(t.fragen.length, 1, "not sent yet");
    t.antwort = [{ t: "gespraech", id: "g1" }, { t: "delta", text: "Frage zwei?" },        // the round goes on
      { t: "fertig", text: "Frage zwei?", index: 3, fragerunde: true }];
    t.ton(0, 60);
    await warten();
    assert.strictEqual(t.fragen.length, 2);
    assert.strictEqual(t.fragen[1].text, "Claude Code in unserem Projekt Lumora und dazu MPS");
    await t.zeit(800);
    t.verstanden = "Ich bin DJ";
    t.ton(0.2, 20); t.ton(0, 60);
    await warten();
    assert.strictEqual(t.fragen.length, 2, "1.9 s is no end while a question round waits for the answer");
    t.ton(0, 20);
    await warten();
    assert.strictEqual(t.fragen.length, 3);
    const s = await browser({ werte: { sprechpause_ms: 3000 } });
    await s.weckruf();
    s.ton(0.2, 20); s.ton(0, 80);
    await warten();
    assert.strictEqual(s.fragen.length, 0, "the pause is a setting");
    s.ton(0, 20);
    await warten();
    assert.strictEqual(s.fragen.length, 1);
  },
  async "the header counts down the follow-up time"() {
    const t = await browser();
    await t.bisFolge();
    assert.strictEqual(t.texte[t.texte.length - 1], "Ich höre noch 8 s zu …");
    await t.zeit(3000);
    assert.strictEqual(t.texte[t.texte.length - 1], "Ich höre noch 5 s zu …");
    t.ton(0.2, 20);                                           // he speaks: no countdown while he does
    await t.zeit(1000);
    assert.strictEqual(t.texte[t.texte.length - 1], "Ich höre noch 5 s zu …", "not updated while he speaks");
    t.verstanden = "";
    t.ton(0, 60);
    await warten();
    await t.zeit(6000);
    assert.strictEqual(t.zustand(), "bereit", "then plainly no longer listening");
    const n = t.texte.length;
    await t.zeit(5000);
    assert.strictEqual(t.texte.length, n, "the countdown stopped with the conversation");
  },
  async "what counts as a goodbye"() {
    const t = await browser();
    const f = t.w.Jarvis.istSchluss;
    for (const ja of ["Das war's.", "das wars", "Das war es, danke.", "Danke, tschüss!", "Tschüß", "Nein danke.",
      "Okay, Jarvis, das war's.", "Das war's für heute, danke dir.", "Alles klar, bis später.", "Ciao ciao",
      "Gute Nacht Jarvis", "Stopp.", "Ja super, das reicht mir, vielen Dank.", "Schönen Feierabend!"]) {
      assert.strictEqual(f(ja), true, ja);
    }
    for (const nein of ["Danke.", "Danke, und morgen?", "Wie sagt man tschüss auf Italienisch?", "Bis wann hat der Baumarkt offen?",
      "Wann ist bis morgen die Frist?", "Das war's noch nicht.", "Stopp den Timer.", "Ja", "Okay", "", "Was war es denn?"]) {
      assert.strictEqual(f(nein), false, nein);
    }
    assert.strictEqual(f("Abflug", "abflug; Feierabend Jarvis"), true, "own phrases from the settings count too");
    assert.strictEqual(f("Feierabend, Jarvis.", "abflug; Feierabend Jarvis"), true);
  },
  async "only the wake word said into the open window is not a question"() {
    const t = await browser();
    await t.bisFolge();
    await t.sprich("Hey Jarvis.");
    await t.sprich("Jarvis");
    assert.ok(t.offen());
    assert.strictEqual(t.fragen.length, 1);
    await t.sprich("Jarvis, wie wird das Wetter?");
    assert.strictEqual(t.fragen.length, 2);
  },
  async "events while the microphone is still opening do not open a second one"() {
    const t = await browser();
    t.finde("mikro").klick();
    t.w.dispatchEvent(new t.w.CustomEvent("jarvis-mikro"));
    t.w.dispatchEvent(new t.w.CustomEvent("jarvis-mikro"));
    await warten();
    assert.strictEqual(t.mikros.length, 1);
    await t.sprich();
    await t.zeit(800);
    assert.strictEqual(t.mikros.filter((m) => !m.spur.zu).length, 1);
    await t.zeit(9000);
    assert.ok(!t.offen());
  },
  async "the orb button: ends the waiting conversation; during an answer it interrupts and listens as before"() {
    const t = await browser();
    await t.bisFolge();
    t.finde("mikro").klick();
    await warten();
    assert.ok(!t.offen());
    assert.deepStrictEqual(t.ereignisse("ende"), [{ grund: "knopf", runde: 0 }]);
    assert.deepStrictEqual(t.toene, [880], "no tone for a click");
    t.haengt = true;
    t.finde("mikro").klick();
    await warten();
    await t.sprich("Erzähl was Langes");
    assert.strictEqual(t.zustand(), "sprechen");
    t.finde("mikro").klick();
    await t.zeit(100);
    assert.ok(t.offen(), "interrupted, listening");
    assert.strictEqual(t.ereignisse("ende").length, 1);
  },
  async "the wake word interrupts a spoken answer; the conversation goes on"() {
    const t = await browser();
    await t.bisFolge();
    t.haengt = true;
    await t.sprich("Erzähl was Langes");
    assert.strictEqual(t.zustand(), "sprechen");
    await t.weckruf();
    await t.zeit(100);
    assert.ok(t.offen());
    t.haengt = false;
    await t.sprich("Lieber was Kurzes");
    assert.strictEqual(t.fragen.length, 3);
    await t.zeit(800);
    assert.ok(t.offen(), "follow-up after the new answer");
    assert.strictEqual(t.ereignisse("ende").length, 0);
  },
  async "something else spoken during the wait closes the microphone and the wait starts again"() {
    const t = await browser();
    await t.bisFolge();
    await t.zeit(6000);
    t.haengt = true;
    t.w.JarvisStimme.sagen("Dein Wecker.");
    await warten();
    assert.strictEqual(t.zustand(), "sprechen");
    assert.ok(!t.offen());
    await t.zeit(5000);
    t.audios[t.audios.length - 1].onended();
    await t.zeit(800);
    assert.ok(t.offen());
    await t.zeit(6000);
    assert.ok(t.offen(), "the full time again");
    await t.zeit(2500);
    assert.deepStrictEqual(t.ereignisse("ende"), [{ grund: "stille", runde: 0 }]);
  },
  async "a failed answer and a switched-off voice open the microphone again, too"() {
    const t = await browser();
    t.antwort = [{ t: "fehler", text: "Die KI antwortet nicht." }];
    await t.bisFolge();
    assert.ok(t.offen());
    const stumm = await browser({ werte: { stimme: "aus" } });
    await stumm.bisFolge();
    assert.ok(stumm.offen());
    assert.strictEqual(stumm.audios.length, 0);
  },
  async "off: no time set, an older server without the setting, or another microphone mode"() {
    for (const werte of [{ gespraech_folge_sekunden: 0 }, { gespraech_folge_sekunden: undefined }]) {
      const t = await browser({ werte });
      await t.bisFolge();
      await t.zeit(2000);
      assert.ok(!t.offen(), JSON.stringify(werte));
      assert.strictEqual(t.hoert(), false);
      assert.strictEqual(t.logs.filter(([e]) => e.startsWith("folge.")).length, 0);
      assert.strictEqual(t.toene.length, 0);
    }
    const dauernd = await browser({ werte: { mikro: "immer", weckwort_an: false } });
    await dauernd.bisFolge();
    assert.strictEqual(dauernd.logs.filter(([e]) => e.startsWith("folge.")).length, 0);
  },
  async "without the tone nothing sounds"() {
    const t = await browser({ werte: { gespraech_ton: false } });
    await t.bisFolge();
    assert.ok(t.offen());
    await t.zeit(9000);
    assert.deepStrictEqual(t.toene, []);
  },
  async "nothing said after the wake word: no follow-up and no leftover conversation"() {
    const t = await browser();
    await t.weckruf();
    await t.sprich("");
    assert.ok(!t.offen());
    await t.zeit(20000);
    assert.ok(!t.offen());
    assert.strictEqual(t.logs.filter(([e]) => e.startsWith("folge.")).length, 0);
    await t.w.JarvisChat.senden("getippt");
    await t.zeit(2000);
    assert.ok(!t.offen(), "a typed question never opens the microphone");
  },
  async "at most twenty follow-ups in a row, so that a television cannot keep it open"() {
    const t = await browser();
    await t.bisFolge();
    for (let i = 0; i < 20; i++) { await t.sprich("Weiter " + i); await t.zeit(800); }
    assert.strictEqual(t.fragen.length, 21);
    assert.ok(!t.offen());
    assert.deepStrictEqual(t.ereignisse("ende"), [{ grund: "grenze", runde: 20 }]);
  },
  async "a blocked microphone or Gemini Live taking over ends the conversation"() {
    const t = await browser();
    await t.weckruf();
    t.haengt = true;
    await t.sprich("Hallo");
    t.mikroFehler = true;
    t.audios[t.audios.length - 1].onended();
    await t.zeit(2000);
    assert.deepStrictEqual(t.ereignisse("ende"), [{ grund: "mikro", runde: 0 }]);
    assert.strictEqual(t.hoert(), false);
    const l = await browser();
    await l.bisFolge();
    l.w.Jarvis.mikroErsatz = { an: () => true, laeuft: () => true, titel: () => "Live", klick: () => {} };
    l.w.dispatchEvent(new l.w.CustomEvent("jarvis-mikro"));
    await warten();
    assert.ok(!l.offen());
    assert.deepStrictEqual(l.ereignisse("ende"), [{ grund: "live", runde: 0 }]);
  },
};

(async () => {
  let fehler = 0;
  for (const [name, fn] of Object.entries(FAELLE)) {
    try { await fn(); console.log("ok: " + name); } catch (e) { fehler++; console.log("FEHLER: " + name + "\n" + (e.stack || e)); }
  }
  process.exit(fehler ? 1 : 0);
})();
