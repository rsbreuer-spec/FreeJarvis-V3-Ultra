/* Run by test_sehen_nachfrage.py with node: what sinne.js does when the chat AI asks for a camera picture
   (event "sehen_bot" with "selbst"), and that a seeing bot still waits for the click. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const SKRIPT = path.join(path.dirname(__dirname), "web", "kern", "sinne.js");
const warten = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };
const EREIGNIS = { t: "aktion", typ: "sehen_bot", selbst: true, quelle: "kamera", frage: "Siehst du mich?", gespraech: "g1" };

function seite(opt = {}) {
  const t = { aufrufe: [], hinweise: [], blasen: [], gesagt: [], bilder: [], kamera: 0 };
  const element = (tag, attrs) => {
    const e = { tag, attrs: attrs || {}, kinder: [], append: (...x) => e.kinder.push(...x), appendChild: (x) => e.kinder.push(x),
      addEventListener() {} };
    if (tag === "img") t.bilder.push(e.attrs.src);
    return e;
  };
  const w = {
    console, setTimeout: () => 0,
    Jarvis: { el: element, icon: () => element("svg"), mitIcon: element,
      api: async (pfad, daten) => { t.aufrufe.push({ pfad, daten: daten && JSON.parse(JSON.stringify(daten)) }); return opt.antwort; } },
    document: { getElementById: () => element("div"), addEventListener() {}, createElement: element },
    navigator: { mediaDevices: { getUserMedia: async () => { t.kamera++; throw new Error("no second camera access"); } } },
    addEventListener() {},
    JarvisChat: { hinweis: (text, fehler) => t.hinweise.push([text, !!fehler]), blase: (...x) => t.blasen.push(x),
      vorlesen: (x) => t.gesagt.push(["vorlesen", x]), gespraech: () => "g1" },
  };
  if (opt.waechter) w.JarvisWaechter = { foto: () => opt.waechter };
  if (opt.stimme) w.JarvisStimme = { sagen: (x) => t.gesagt.push(["sagen", x]) };
  w.window = w;
  vm.createContext(w);
  vm.runInContext(fs.readFileSync(SKRIPT, "utf8"), w, { filename: "sinne.js" });
  t.schauen = async (e) => { w.JarvisSinne.botSehen(e); await warten(); };
  return t;
}

const faelle = {
  async "one picture from the watcher, answer shown and read out"() {
    const t = seite({ waechter: { bild: "data:image/jpeg;base64,FOTO" }, stimme: true,
      antwort: { ok: true, antwort: "Ja, ich sehe dich.", modell: "bonsai" } });
    await t.schauen(EREIGNIS);
    assert.deepStrictEqual(t.aufrufe, [{ pfad: "/api/sehen", daten: { quelle: "kamera", frage: "Siehst du mich?",
      nachfrage: true, gespraech: "g1", bild: "data:image/jpeg;base64,FOTO" } }]);
    assert.deepStrictEqual(t.bilder, ["data:image/jpeg;base64,FOTO"], "the user sees what was sent");
    assert.deepStrictEqual(t.blasen, [["assistant", "Ja, ich sehe dich.", "bonsai · lokal"]]);
    assert.deepStrictEqual([t.gesagt, t.kamera], [[["sagen", "Ja, ich sehe dich."]], 0]);
  },
  async "watcher paused: the reason goes to the server, no picture"() {
    const t = seite({ waechter: { grund: "Der Raumwächter ist pausiert, die Kamera ist frei" },
      antwort: { ok: true, antwort: "Ich kann gerade nicht durch die Kamera sehen." } });
    await t.schauen(EREIGNIS);
    assert.strictEqual(t.aufrufe[0].daten.grund, "Der Raumwächter ist pausiert, die Kamera ist frei");
    assert.ok(!("bild" in t.aufrufe[0].daten));
    assert.deepStrictEqual([t.bilder, t.kamera, t.gesagt[0][0]], [[], 0, "vorlesen"]);
  },
  async "no watcher on the page"() {
    const t = seite({ antwort: { ok: false, fehler: "Bild-KI nicht erreichbar." } });
    await t.schauen(EREIGNIS);
    assert.strictEqual(t.aufrufe[0].daten.grund, "Der Raumwächter läuft auf dieser Seite nicht");
    assert.deepStrictEqual([t.hinweise, t.blasen, t.kamera], [[["Bild-KI nicht erreichbar.", true]], [], 0]);
  },
  async "a seeing bot still waits for the click"() {
    const t = seite({ waechter: { bild: "data:image/jpeg;base64,FOTO" } });
    await t.schauen({ t: "aktion", typ: "sehen_bot", id: "b1", name: "Auge", quelle: "kamera", frage: "x" });
    assert.deepStrictEqual([t.aufrufe, t.bilder, t.kamera], [[], [], 0]);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(faelle)) {
    try { await fall(); console.log("ok " + name); }
    catch (e) { console.error("FEHLER " + name + ": " + e.stack); process.exitCode = 1; }
  }
})();
