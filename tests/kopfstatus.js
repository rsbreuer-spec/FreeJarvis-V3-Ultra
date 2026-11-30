/* Run by test_zentrale.py with node: the status in the header of the Zentrale (app/shell.js) - what it says, and that it
   reads Live, wake word and classic microphone without steering them. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WURZEL = path.join(__dirname, "..");

const hoerer = {}, takte = [], elemente = {};
const text = { textContent: "…" };
elemente["kopf-status"] = { dataset: { art: "ruhe" }, title: "", querySelector: () => text };
let geladen = null, erreichbar = true, mikrofon = null;
const w = {
  Jarvis: {
    api: async (pfad) => (pfad === "/api/status" ? { ok: erreichbar, _status: erreichbar ? 200 : 0 } : { ok: false }),
    akzent: () => {}, el: () => ({}),
  },
  document: { addEventListener: (n, fn) => { geladen = fn; }, getElementById: (id) => elemente[id] || null, querySelectorAll: () => [],
    querySelector: () => null, documentElement: { dataset: {} } },
  addEventListener: (n, fn) => { hoerer[n] = fn; },
  dispatchEvent: () => {},
  setInterval: (fn, ms) => takte.push({ fn, ms }),
  setTimeout: () => 0,
  CustomEvent: class {},
  navigator: { permissions: { query: async () => (mikrofon = { state: "prompt", addEventListener(n, fn) { this.melden = fn; } }) } },
  location: { protocol: "http:" },
};
w.window = w;
vm.runInNewContext(fs.readFileSync(path.join(WURZEL, "web", "app", "shell.js"), "utf8"), w);

const ruhig = { da: true, zustand: "bereit", text: "", anruf: false, stumm: false, hoert: false, wort: "", weckwort: false,
  gesperrt: false, hinweis: "" };
const zeigt = (mehr) => { const a = w.Jarvis.statusAnzeige(Object.assign({}, ruhig, mehr)); return [a.art, a.text]; };
assert.deepStrictEqual(zeigt({}), ["ruhe", "Bereit"]);
assert.deepStrictEqual(zeigt({ weckwort: true }), ["wach", "Hört auf „Hey Jarvis“"]);
assert.deepStrictEqual(zeigt({ hoert: true }), ["hoeren", "Hört zu"]);
assert.deepStrictEqual(zeigt({ hoert: true, wort: "Computer" }), ["wach", "Hört auf „Computer“"]);
assert.deepStrictEqual(zeigt({ anruf: true, zustand: "hoeren" }), ["hoeren", "Hört zu"]);
assert.deepStrictEqual(zeigt({ anruf: true, zustand: "hoeren", stumm: true }), ["ruhe", "Mikrofon stumm"]);
assert.deepStrictEqual(zeigt({ zustand: "denken", weckwort: true }), ["denken", "Denkt"]);
assert.deepStrictEqual(zeigt({ zustand: "sprechen", gesperrt: true }), ["sprechen", "Spricht"]);
assert.deepStrictEqual(zeigt({ gesperrt: true, weckwort: true }), ["fehler", "Mikrofon blockiert"]);
assert.deepStrictEqual(zeigt({ da: false, zustand: "sprechen", anruf: true }), ["fehler", "Offline"]);
assert.strictEqual(w.Jarvis.statusAnzeige(Object.assign({}, ruhig, { hinweis: "Weckwort pausiert: niemand im Raum." })).titel,
  "Weckwort pausiert: niemand im Raum.");
console.log("ok: every state has its words and colour");

(async () => {
  const warten = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };
  await geladen();
  await warten();
  const stand = () => [elemente["kopf-status"].dataset.art, text.textContent];
  const blick = takte.find((t) => t.ms === 500), da = takte.find((t) => t.ms === 5000);
  assert.deepStrictEqual(stand(), ["ruhe", "Bereit"]);

  // the wake word of the plugin: only its chip below the orb tells
  const chip = { hidden: false, title: "Sag „Hey Jarvis“.", klassen: ["hoert"], classList: { contains: (c) => chip.klassen.includes(c) } };
  elemente["live-weck"] = chip;
  blick.fn();
  assert.deepStrictEqual(stand(), ["wach", "Hört auf „Hey Jarvis“"]);
  chip.klassen = ["fehler"];
  chip.title = "Mikrofon blockiert · klicken für einen neuen Versuch.";
  blick.fn();
  assert.deepStrictEqual(stand(), ["fehler", "Mikrofon blockiert"]);
  chip.hidden = true;
  blick.fn();
  assert.deepStrictEqual(stand(), ["ruhe", "Bereit"]);
  console.log("ok: the wake word is read from its chip");

  // a Live call: the events of the Zentrale at once, mute by looking
  let stumm = false;
  w.JarvisLive = { aktiv: () => true, stumm: () => stumm };
  hoerer["jarvis-zustand"]({ detail: { zustand: "hoeren", text: "Live · ich höre …" } });
  assert.deepStrictEqual(stand(), ["hoeren", "Hört zu"]);
  hoerer["jarvis-zustand"]({ detail: { zustand: "fehler" } });                  // a flash of the orb, the state stays
  assert.deepStrictEqual(stand(), ["hoeren", "Hört zu"]);
  stumm = true;
  blick.fn();
  assert.deepStrictEqual(stand(), ["ruhe", "Mikrofon stumm"]);
  w.JarvisLive = { aktiv: () => false, stumm: () => false };
  hoerer["jarvis-zustand"]({ detail: { zustand: "bereit" } });
  w.Jarvis.klassisch = { hoert: () => true };
  blick.fn();
  assert.deepStrictEqual(stand(), ["hoeren", "Hört zu"]);
  w.Jarvis.klassisch = { hoert: () => false };
  mikrofon.state = "denied";
  mikrofon.melden();
  assert.deepStrictEqual(stand(), ["fehler", "Mikrofon blockiert"]);
  mikrofon.state = "granted";
  mikrofon.melden();
  console.log("ok: Live, classic microphone and the permission of the browser");

  erreichbar = false;
  await da.fn();
  assert.deepStrictEqual(stand(), ["fehler", "Offline"]);
  erreichbar = true;
  await da.fn();
  assert.deepStrictEqual(stand(), ["ruhe", "Bereit"]);
  console.log("ok: offline while Jarvis does not answer");
})().catch((e) => { console.error(e); process.exit(1); });
