/* Run by test_stimmprofil.py with node: the voice step of the setup assistant (app/einrichtung-stimme.js) in a
   stand-in browser with a made-up worker: the guided recording, "Nochmal", saving, giving up. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const SKRIPT = path.join(path.dirname(__dirname), "web", "app", "einrichtung-stimme.js");
const warten = async () => { for (let i = 0; i < 2000; i++) await new Promise((r) => setImmediate(r)); };

/* opt.antwort(command, t) -> result of a take; default: everything works */
function seite(opt = {}) {
  const t = { befehle: [], gesendet: [], api: [], gestoppt: 0, worker: 0, beendet: 0, neu: 0 };
  const element = (tag, attrs, text) => {
    const e = { tag, attrs: attrs || {}, kinder: [], textContent: text === undefined ? "" : String(text), className: (attrs || {}).class || "",
      hidden: !!(attrs || {}).hidden, value: 0, addEventListener(n, f) { this.klick = f; },
      appendChild(x) { this.kinder.push(x); return x; }, append(...x) { x.forEach((k) => this.appendChild(k)); },
      replaceChildren(...x) { this.kinder = x; } };
    return e;
  };
  const w = {
    console, setTimeout: (f, ms) => (ms > 20000 ? 0 : setImmediate(f)), clearTimeout() {}, setInterval: () => 1, clearInterval: () => (t.takt = false),
    BroadcastChannel: class { postMessage(m) { t.gesendet.push(m.lernen); } close() {} },
    MessageChannel: class { constructor() { this.port1 = {}; this.port2 = {}; } },
    AudioWorkletNode: class { constructor() { this.port = { postMessage() {} }; } },
    AudioContext: class { constructor() { this.state = "running"; this.audioWorklet = { addModule: async () => {} }; }
      createMediaStreamSource() { return { connect() {} }; } close() {} },
    navigator: { mediaDevices: { getUserMedia: async (o) => {
      if (opt.mikroFehler) throw Object.assign(new Error("nein"), { name: opt.mikroFehler });
      t.mikro = o.audio;
      return { getTracks: () => [{ stop: () => t.gestoppt++ }] };
    } } },
    Worker: class {
      constructor() { t.worker++; this.takes = 0; }
      postMessage(m) {
        t.befehle.push(m.typ === "aufnahme" ? m.art : m.typ);
        const melden = (data) => setImmediate(() => this.onmessage({ data }));
        if (m.typ === "laden") melden({ typ: "bereit" });
        else if (m.typ === "lernen") melden({ typ: "gelernt", modell: { schwelle: 0.8, vorlagen: "xy" } });
        else if (m.typ === "aufnahme") {
          const e = (opt.antwort && opt.antwort(m, t)) || { ok: true, stimme: 0.91 };
          if (e.haengt) return;
          if (m.art === "reden") melden({ typ: "aufnahme", art: m.art, rest: 12 });
          melden(Object.assign({ typ: "aufnahme", art: m.art, fertig: true }, e));
        }
      }
      terminate() { t.beendet++; }
    },
    Jarvis: { el: element, icon: (n) => element("svg", { name: n }), toast() {},
      api: async (pfad, daten) => {
        t.api.push({ pfad, daten });
        if (pfad === "/api/plugin/geminilive/status") return { ok: true, weckwort: { schwelle: 0.3 } };
        return { ok: true, _status: 200 };
      } },
  };
  w.window = w;
  vm.createContext(w);
  vm.runInContext(fs.readFileSync(SKRIPT, "utf8"), w, { filename: "einrichtung-stimme.js" });
  const z = element("div");
  t.seite = { ende: [], offen: false };
  const anhaengen = (ziel, x) => ziel.appendChild(x);
  w.JarvisStimmeLernen.bauen(z, { geladen: true, profil: opt.profil || { vorhanden: false } }, {
    p: (ziel, text) => anhaengen(ziel, element("p", {}, text)), h3: (ziel, text) => anhaengen(ziel, element("h3", {}, text)),
    box: (ziel, text) => anhaengen(ziel, element("div", {}, text)), zeile: (ziel) => anhaengen(ziel, element("div")),
    knopf: (ziel, text, klick) => { const b = anhaengen(ziel, element("button", {}, text)); b.addEventListener("click", klick); return b; },
    seite: t.seite, schalter: () => (t.schalter = true), neu: async () => t.neu++,
  });
  const alle = (e = z) => [e].concat(...e.kinder.map(alle));
  Object.assign(t, {
    texte: () => alle().map((e) => e.textContent).join("\n"),
    sichtbar: () => alle().filter((e) => e.tag === "button" && !e.hidden).map((e) => e.textContent),
    klick: async (text) => {
      const k = alle().find((e) => e.tag === "button" && !e.hidden && e.textContent === text);
      assert.ok(k, "Knopf " + text + " | " + t.sichtbar().join(", "));
      k.klick();
      await warten();
    },
  });
  return t;
}

const FAELLE = {
  async "the whole way: 15 times, other sound, learn, try, save"() {
    const t = seite();
    assert.ok(t.texte().includes("Noch kein Stimmprofil"), "the hint without a profile");
    assert.ok(!t.schalter);
    await t.klick("Einsprechen starten");
    assert.deepStrictEqual(t.befehle, ["laden", "lernton"].concat(Array(15).fill("weck")));
    assert.deepStrictEqual([t.mikro.echoCancellation, t.mikro.noiseSuppression, t.mikro.autoGainControl], [true, true, true]);
    assert.ok(t.texte().includes("20 Sekunden normal reden"));
    assert.strictEqual(t.seite.offen, true, "the page is not redrawn while recording");
    assert.strictEqual(t.api.filter((a) => a.pfad === "/api/stimmprofil").length, 0);
    await t.klick("Los");
    assert.deepStrictEqual(t.befehle.slice(17), ["reden", "lernen", "probe"]);
    const gespeichert = t.api.filter((a) => a.pfad === "/api/stimmprofil");
    assert.deepStrictEqual(gespeichert.map((a) => a.daten), [{ schwelle: 0.8, vorlagen: "xy" }]);
    assert.ok(t.texte().includes("„Hey Jarvis“ erkannt"));
    assert.deepStrictEqual([t.neu, t.gestoppt, t.beendet, t.seite.offen], [1, 1, 1, false]);
    assert.deepStrictEqual([t.gesendet[0], t.gesendet[t.gesendet.length - 1]], [true, false], "the Zentrale pauses");
  },
  async "not recognised: again; a failed trial saves nothing; from the start"() {
    let n = 0;
    const t = seite({ antwort: (m) => (m.art === "weck" && ++n === 3 ? { ok: false, grund: "wort" }
      : m.art === "probe" ? { ok: false, grund: "stimme", stimme: 0.61 } : null) });
    await t.klick("Einsprechen starten");
    assert.ok(t.texte().includes("Ich habe kein „Hey Jarvis“ erkannt"));
    assert.deepStrictEqual(t.sichtbar(), ["Nochmal", "Von vorn", "Abbrechen"]);
    await t.klick("Nochmal");
    assert.strictEqual(t.befehle.filter((x) => x === "weck").length, 16);
    await t.klick("Los");
    assert.ok(t.texte().includes("die Stimme passt nicht genug (0,61, nötig 0,80)"));
    assert.strictEqual(t.api.filter((a) => a.pfad === "/api/stimmprofil").length, 0);
    await t.klick("Von vorn");
    assert.deepStrictEqual([t.worker, t.beendet, t.gestoppt], [2, 1, 1], "a fresh worker forgets everything");
    assert.ok(t.sichtbar().includes("Los"));
  },
  async "giving up or leaving the step closes the microphone"() {
    const t = seite({ antwort: () => ({ haengt: true }) });
    await t.klick("Einsprechen starten");
    await t.klick("Abbrechen");
    assert.deepStrictEqual([t.gestoppt, t.beendet, t.gesendet.pop(), t.seite.offen], [1, 1, false, false]);
    assert.ok(t.texte().includes("Nichts wurde gespeichert"));
    await t.klick("Einsprechen starten");
    t.seite.ende.forEach((f) => f());
    assert.deepStrictEqual([t.gestoppt, t.beendet, t.gesendet.pop()], [2, 2, false]);
  },
  async "a blocked microphone is explained"() {
    const t = seite({ mikroFehler: "NotAllowedError" });
    await t.klick("Einsprechen starten");
    assert.ok(t.texte().includes("Mikrofon blockiert"));
    assert.deepStrictEqual([t.sichtbar(), t.beendet, t.gesendet.pop()], [["Einsprechen starten"], 1, false]);
  },
  async "an existing profile can be switched off and deleted"() {
    const t = seite({ profil: { vorhanden: true, erstellt: "2026-12-01 10:00", aufnahmen: 15 } });
    assert.ok(t.texte().includes("Stimmprofil vom 01.12.2026 10:00 (15× „Hey Jarvis“)."));
    assert.ok(t.schalter);
    await t.klick("Stimmprofil löschen");
    assert.strictEqual(t.api.length, 0, "asked twice");
    await t.klick("Wirklich löschen?");
    assert.deepStrictEqual([t.api[0].pfad, t.neu, t.gesendet.pop()], ["/api/stimmprofil/loeschen", 1, false]);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    try { await fall(); console.log("ok: " + name); }
    catch (e) { console.error("FAILED: " + name + "\n" + e.stack); process.exit(1); }
  }
})();
