/* Run by test_videoanruf.py with node: the page side of plugin videoanruf (plugins/videoanruf/web/videoanruf.js) in a
   stand-in Zentrale. The card and its click, the user's own Live words (never Jarvis' words), and how a call makes
   Jarvis deaf and silent and lends the camera, and gives everything back afterwards. Nothing here reaches WhatsApp. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const SKRIPT = path.join(path.dirname(__dirname), "plugins", "videoanruf", "web", "videoanruf.js");
const warten = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };

function element(tag, attrs, text) {
  const hoerer = {}, kinder = [];
  const e = { tag, attrs: attrs || {}, kinder, hoerer, dataset: {}, textContent: text === undefined ? "" : String(text),
    disabled: false, entfernt: false,
    append: (...x) => kinder.push(...x), appendChild: (x) => kinder.push(x), replaceChildren: (...x) => kinder.splice(0, kinder.length, ...x),
    addEventListener: (n, f) => (hoerer[n] = f), remove: () => { e.entfernt = true; },
    querySelector: (sel) => alle(e).find((k) => ("." + ((k.attrs || {}).class || "")).split(" ").join(".").includes(sel)) || null };
  return e;
}
const alle = (e) => (e.kinder || []).flatMap((k) => (typeof k === "object" ? [k, ...alle(k)] : []));
const text = (e) => [e.textContent, ...alle(e).map((k) => k.textContent)].join(" ");

async function seite(opt = {}) {
  const t = { aufrufe: [], status: { ok: true, an: true, hindernis: "", anfrage: null, anruf: null, letzter: null, protokoll: [] },
    timer: [], ereignisse: [], toasts: [], live: { aktiv: !!opt.live, gestoppt: [] }, extern: [], hoert: !!opt.hoert,
    klassisch: [], gesagt: [], unterbrochen: 0, hoerer: {}, liveHoerer: {}, nr: 0 };
  const fenster = {};
  const body = element("body"), head = element("head");
  const w = {
    console, Promise, JSON, Date, Math, String, Set, Map, Object, Array, Number,
    CustomEvent: function (name, o) { this.type = name; this.detail = (o || {}).detail; },
    setTimeout: (f, ms) => { const x = { f, ms, nr: ++t.nr }; t.timer.push(x); return x.nr; },
    clearTimeout: (nr) => { t.timer = t.timer.filter((x) => x.nr !== nr); },
    addEventListener: (n, f) => (fenster[n] = f),
    dispatchEvent: (e) => { t.ereignisse.push([e.type, e.detail]); if (fenster[e.type]) fenster[e.type](e); },
    document: { head, body },
    Jarvis: {
      el: element,
      api: async (pfad, daten) => {
        t.aufrufe.push({ pfad, daten: daten && JSON.parse(JSON.stringify(daten)) });
        if (pfad.endsWith("/status")) return Object.assign({ _status: 200 }, JSON.parse(JSON.stringify(t.status)));
        return { ok: true, _status: 200 };
      },
      widgetAnmelden: (id, titel) => (t.widget = [id, titel]),
      toast: (text, fehler) => t.toasts.push([text, !!fehler]),
      klassisch: { hoert: () => t.hoert, aufhoeren: () => { t.hoert = false; t.klassisch.push("aus"); },
        zuhoeren: () => { t.hoert = true; t.klassisch.push("an"); } },
    },
    JarvisLive: { on: (n, f) => (t.liveHoerer[n] = f), aktiv: () => t.live.aktiv,
      stop: (grund) => { t.live.aktiv = false; t.live.gestoppt.push(grund); } },
    JarvisWaechter: { extern: async (an) => { t.extern.push(an); return { frei: true }; } },
    JarvisChat: { unterbrechen: () => t.unterbrochen++ },
    JarvisStimme: { sagen: async (x) => t.gesagt.push(x) },
  };
  w.window = w;
  vm.createContext(w);
  vm.runInContext(fs.readFileSync(SKRIPT, "utf8"), w, { filename: "videoanruf.js" });
  await warten();
  Object.assign(t, {
    w, body,
    laden: async () => { fenster["jarvis-werkzeug"]({ detail: { name: "videoanruf_vorbereiten" } }); await warten(); },
    karte: () => body.kinder.find((k) => k.attrs.class === "va-karte" && !k.entfernt),
    leiste: () => body.kinder.find((k) => k.attrs.class === "va-leiste" && !k.entfernt),
    gesendet: (route) => t.aufrufe.filter((a) => a.pfad.endsWith("/" + route)).map((a) => a.daten),
    sagen: (wer, teil, neu) => t.liveHoerer.transkript({ wer, teil, neu }),
    pause: async () => { const p = t.timer.filter((x) => x.ms === 600); t.timer = t.timer.filter((x) => x.ms !== 600); p.forEach((x) => x.f()); await warten(); },
  });
  return t;
}
const ANFRAGE = { id: "a1", name: "Petra Test", art: "video", nummer: "+49 … 22", rest: 28 };

const faelle = {
  async "the card shows name and shortened number, a click is the yes"() {
    const t = await seite();
    assert.deepStrictEqual(t.widget, ["videoanruf", "Anrufliste"]);
    assert.strictEqual(t.karte(), undefined);
    t.status.anfrage = ANFRAGE;
    await t.laden();
    const k = t.karte();
    assert.ok(text(k).includes("Petra Test (+49 … 22) per Video anrufen?"), text(k));
    assert.ok(text(k).includes("Gilt noch 28 s"));
    const [ja] = alle(k).filter((x) => x.tag === "button");
    await ja.hoerer.click();
    await warten();
    assert.deepStrictEqual(t.gesendet("zusage"), [{ id: "a1", klick: true }]);
    t.status.anfrage = null;
    await t.laden();
    assert.strictEqual(t.karte(), undefined, "gone once the question is gone");
  },
  async "Live: only the user's words go to the server, and only while a question waits"() {
    const t = await seite();
    t.sagen("nutzer", "Ja", true);
    await t.pause();
    assert.deepStrictEqual(t.gesendet("zusage"), [], "no question: nothing is sent");
    t.status.anfrage = ANFRAGE;
    await t.laden();
    t.sagen("jarvis", "Soll ich Petra anrufen? Ja?", true);
    await t.pause();
    assert.deepStrictEqual(t.gesendet("zusage"), [], "never Jarvis' own words");
    t.sagen("nutzer", "Ja,", true);
    t.sagen("nutzer", " mach das.", false);
    await t.pause();
    assert.deepStrictEqual(t.gesendet("zusage"), [{ id: "a1", text: "Ja, mach das." }]);
  },
  async "a video call: Jarvis deaf and silent, the camera lent, everything back afterwards"() {
    const t = await seite({ live: true, hoert: true });
    t.status.anruf = { id: "a1", name: "Petra Test", art: "video", phase: "beginn", seit: 1, hinweis: "" };
    await t.laden();
    assert.deepStrictEqual(t.live.gestoppt, ["WhatsApp-Anruf"]);
    assert.deepStrictEqual([t.klassisch, t.extern, t.unterbrochen > 0], [["aus"], [true], true]);
    assert.deepStrictEqual(t.gesendet("kamera_frei"), [{ id: "a1" }]);
    assert.deepStrictEqual(t.ereignisse.filter((e) => e[0] === "jarvis-videoanruf").map((e) => e[1].an), [true]);
    assert.strictEqual(t.w.JarvisVideoanruf.laeuft(), true, "the wake word asks this");
    await t.w.JarvisStimme.sagen("Hallo Ralph");
    assert.deepStrictEqual(t.gesagt, [], "no announcement during the call");
    assert.ok(text(t.leiste()).includes("wird gestartet"));
    t.status.anruf.phase = "laeuft";
    await t.laden();
    assert.ok(text(t.leiste()).includes("Jarvis hört nicht zu"));
    assert.strictEqual(t.gesendet("kamera_frei").length, 1, "paused once per call");
    t.status.anruf = null;
    t.status.letzter = { id: "a1", name: "Petra Test", grund: "aufgelegt", text: "" };
    await t.laden();
    assert.deepStrictEqual([t.extern, t.klassisch, t.w.JarvisVideoanruf.laeuft()], [[true, false], ["aus", "an"], false]);
    assert.strictEqual(t.leiste(), undefined);
    assert.deepStrictEqual(t.toasts.pop(), ["Anruf beendet. Ich höre wieder zu.", false]);
    await t.w.JarvisStimme.sagen("Hallo Ralph");
    assert.deepStrictEqual(t.gesagt, ["Hallo Ralph"]);
  },
  async "a voice call keeps the camera, a failed call says why"() {
    const t = await seite();
    t.status.anruf = { id: "b2", name: "Daniel Klimke", art: "sprache", phase: "beginn", seit: 1, hinweis: "" };
    await t.laden();
    assert.deepStrictEqual([t.extern, t.gesendet("kamera_frei")], [[], [{ id: "b2" }]]);
    t.status.anruf = null;
    t.status.letzter = { id: "b2", name: "Daniel Klimke", grund: "fehler", text: "Nichts gewählt." };
    await t.laden();
    assert.deepStrictEqual(t.toasts.pop(), ["Anruf nicht gestartet: Nichts gewählt.", true]);
  },
  async "the button ends the pause"() {
    const t = await seite();
    t.status.anruf = { id: "c3", name: "Petra Test", art: "video", phase: "laeuft", seit: 1, hinweis: "Ende nicht erkannt" };
    await t.laden();
    assert.ok(text(t.leiste()).includes("Ende nicht erkannt"));
    const knopf = alle(t.leiste()).find((x) => x.tag === "button");
    await knopf.hoerer.click();
    await warten();
    assert.strictEqual(t.gesendet("ende").length, 1);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(faelle)) {
    try { await fall(); console.log("ok " + name); }
    catch (e) { console.error("FEHLER " + name + ": " + e.stack); process.exitCode = 1; }
  }
})();
