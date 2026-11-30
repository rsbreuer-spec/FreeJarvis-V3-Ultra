/* Run by test_einrichtung.py with node: the camera step of the setup assistant (app/einrichtung.js) in a stand-in
   browser: which camera is chosen, the guided capture of the three angles with its spoken instructions, and what it
   says when Jarvis is gone. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const SKRIPT = path.join(path.dirname(__dirname), "web", "app", "einrichtung.js");
const warten = async () => { for (let i = 0; i < 1000; i++) await new Promise((r) => setImmediate(r)); };
const VIRTUELL = { id: "v", label: "EMEET STUDIO Virtual Camera" }, PIXY = { id: "p", label: "EMEET PIXY" }, USB = { id: "u", label: "USB Camera" };

async function assistent(opt = {}) {
  const t = { aufrufe: [], geoeffnet: [], gestoppt: [], gemerkt: Object.assign({}, opt.gemerkt), erlaubt: opt.erlaubt !== false,
    browser: [], server: [], abgespielt: 0, zahlen: [] };
  const element = (tag, attrs, text) => {
    const hoerer = {};
    const e = { tag, attrs: attrs || {}, hoerer, kinder: [], textContent: text === undefined ? "" : String(text), style: {}, dataset: {},
      className: (attrs || {}).class || "", value: (attrs || {}).value || "", checked: false, disabled: false, hidden: false,
      classList: { toggle() {} }, setAttribute() {}, focus() {}, play: async () => {}, scrollIntoView() {},
      appendChild(x) { this.kinder.push(x); x.parentNode = this; return x; },
      append(...x) { x.forEach((k) => (typeof k === "string" ? (this.textContent += k) : this.appendChild(k))); },
      replaceChildren(...x) { this.kinder = []; this.append(...x); },
      get firstChild() { return this.kinder[0]; }, get lastChild() { return this.kinder[this.kinder.length - 1]; },
      addEventListener: (n, f) => (hoerer[n] = f) };
    if (e.className === "countdown") {                                  // every number the countdown shows
      let wert = "";
      Object.defineProperty(e, "textContent", { get: () => wert, set: (x) => { wert = x; if (x) t.zahlen.push(x); } });
    }
    return e;
  };
  const ids = {}, dok = {};
  const kameras = opt.kameras || [VIRTUELL, PIXY, USB];
  const strom = (k) => {
    const spur = { label: k.label, getSettings: () => ({ deviceId: k.id }), stop: () => t.gestoppt.push(k.id) };
    return { getTracks: () => [spur], getVideoTracks: () => [spur] };
  };
  const server = Object.assign({
    "/api/einrichtung": () => ({ ok: true, am_pc: true, darf_speichern: true, schritte: [{ id: "kamera", status: "offen" }, { id: "abschluss", status: "offen" }],
      daten: { kamera: { geladen: true, personen: [] } } }),
    "/api/einstellungen/schema": () => ({ optionen: [] }),
    "/api/einstellungen": () => ({ werte: Object.assign({ gesicht_an: true, sehen_an: true, anwesenheit_an: true, nutzer: "Ralph", stimme: "browser" }, opt.werte) }),
    "/api/gesicht": () => ({ ok: true, _status: 200, winkel_moeglich: ["frontal", "links", "rechts"],
      personen: [{ name: "Ralph", aufnahmen: 12, winkel: { frontal: 3, links: 3, rechts: 3 } }] }),
    "/api/gesicht/anlernen": () => ({ ok: true, _status: 200 }),
  }, opt.server);
  const w = {
    console, Float32Array, location: { hash: "#kamera" }, history: { replaceState() {} }, scrollTo() {},
    setTimeout: (f) => setImmediate(f), clearTimeout() {},
    localStorage: { getItem: (k) => t.gemerkt[k] || null, setItem: (k, v) => (t.gemerkt[k] = v) },
    sessionStorage: { setItem() {} },
    faceapi: { nets: { tinyFaceDetector: { loadFromUri: async () => {} }, faceLandmark68Net: { loadFromUri: async () => {} }, faceRecognitionNet: { loadFromUri: async () => {} } },
      TinyFaceDetectorOptions: class {},
      detectSingleFace: () => ({ withFaceLandmarks: () => ({ withFaceDescriptor: async () => (t.ohneGesicht ? undefined : { descriptor: new Float32Array(128) }) }) }) },
    Jarvis: { el: element, icon: () => element("svg"), toast() {},
      api: async (pfad, daten) => { t.aufrufe.push({ pfad, daten }); return server[pfad](daten, t); } },
    document: { hidden: false, getElementById: (i) => ids[i] || (ids[i] = element("div")), querySelectorAll: () => [],
      addEventListener: (n, f) => (dok[n] = f) },
    navigator: { mediaDevices: {
      getUserMedia: async ({ video }) => {
        t.geoeffnet.push(JSON.parse(JSON.stringify(video)));
        t.erlaubt = true;
        const id = video.deviceId && video.deviceId.exact;
        const k = id ? kameras.find((x) => x.id === id) : kameras[0];       // the browser's default is the first one
        if (!k) throw Object.assign(new Error("weg"), { name: "OverconstrainedError" });
        return strom(k);
      },
      // before the permission the browser names no camera
      enumerateDevices: async () => kameras.map((k) => ({ kind: "videoinput", label: t.erlaubt ? k.label : "", deviceId: t.erlaubt ? k.id : "" })),
    } },
  };
  Object.assign(w, {
    speechSynthesis: { getVoices: () => [], cancel() {}, speak: (u) => { t.browser.push(u.text); u.onend(); } },
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    fetch: async (pfad, o) => { t.server.push({ pfad, daten: JSON.parse(o.body) }); return { ok: opt.serverStimme !== false, blob: async () => "wav" }; },
    URL: { createObjectURL: () => "blob:x" },
    Audio: class { play() { t.abgespielt++; setImmediate(() => this.onended()); return Promise.resolve(); } pause() {} },
  });
  w.window = w;
  vm.createContext(w);
  vm.runInContext(fs.readFileSync(SKRIPT, "utf8"), w, { filename: "einrichtung.js" });
  dok.DOMContentLoaded();
  await warten();
  const alle = (e = ids.inhalt) => [e].concat(...e.kinder.map((k) => alle(k)));
  const knopf = (text) => alle().find((e) => e.tag === "button" && e.textContent === text);
  Object.assign(t, {
    alle, knopf,
    klick: async (text) => { const k = knopf(text); assert.ok(k, "Knopf " + text); assert.ok(!k.disabled, text + " gesperrt"); await k.hoerer.click(); await warten(); },
    wahl: () => alle().find((e) => e.tag === "select"),
    texte: () => alle().map((e) => e.textContent).join("\n"),
    einwilligen: (ja = true) => { const h = alle().find((e) => e.tag === "input" && e.attrs.type === "checkbox"); h.checked = ja; h.hoerer.change(); },
    angelernt: () => t.aufrufe.filter((a) => a.pfad === "/api/gesicht/anlernen"),
    karte: () => alle().find((e) => e.className.startsWith("lernkarte")).kinder.filter((e) => e.className !== "countdown").map((e) => e.textContent),
    haken: () => alle().find((e) => e.className === "winkel").kinder
      .map((e) => (e.kinder.some((k) => k.tag === "svg") ? "[x] " : "") + e.textContent),
  });
  return t;
}

const bereit = async (opt) => { const t = await assistent(opt); await t.klick("Kamera testen"); t.einwilligen(); return t; };

const faelle = {
  async "cameras listed with the real one chosen, virtual last"() {
    const t = await assistent();
    assert.deepStrictEqual(t.wahl().kinder.map((o) => o.textContent), [PIXY.label, USB.label, VIRTUELL.label]);
    assert.strictEqual(t.wahl().value, "p");
    await t.klick("Kamera testen");
    assert.deepStrictEqual(t.geoeffnet, [{ width: { ideal: 1280 }, height: { ideal: 720 }, deviceId: { exact: "p" } }]);
    assert.strictEqual(t.wahl().value, "p");
    assert.ok(t.texte().includes("Die Kamera „EMEET PIXY“ läuft."));
    assert.ok(!t.texte().includes("Standard-Kamera"));
  },
  async "no permission yet: a virtual default is replaced by the real camera"() {
    const t = await assistent({ erlaubt: false });
    assert.deepStrictEqual(t.wahl().kinder.map((o) => o.textContent), ["Kamera noch nicht freigegeben"]);
    await t.klick("Kamera testen");
    assert.deepStrictEqual(t.geoeffnet.map((v) => v.deviceId), [undefined, { exact: "p" }]);
    assert.deepStrictEqual(t.gestoppt, ["v"]);
    assert.strictEqual(t.wahl().value, "p");
  },
  async "saved choice, the watcher's camera, and one that is gone"() {
    assert.strictEqual((await assistent({ gemerkt: { "anwesenheit-kamera": "u", "anwesenheit-kamera-laeuft": "p" } })).wahl().value, "u");
    assert.strictEqual((await assistent({ gemerkt: { "anwesenheit-kamera-laeuft": "u" } })).wahl().value, "u");
    assert.strictEqual((await assistent({ gemerkt: { "anwesenheit-kamera-laeuft": "v" } })).wahl().value, "p", "not the virtual one");
    const t = await assistent({ erlaubt: false, gemerkt: { "anwesenheit-kamera": "weg" } });
    await t.klick("Kamera testen");
    assert.strictEqual(t.wahl().value, "p", "the camera that really runs");
    assert.ok(t.texte().includes("Die gewählte Kamera ließ sich nicht öffnen."));
  },
  async "three steps run on by themselves"() {
    const gezeigt = [];
    const t = await assistent({ server: { "/api/gesicht/anlernen": (d, u) => { gezeigt.push(u.karte()); return { ok: true, _status: 200 }; } } });
    assert.ok(t.knopf("Anlernen starten").disabled, "camera and consent first");
    await t.klick("Kamera testen");
    assert.ok(t.knopf("Anlernen starten").disabled, "consent first");
    t.einwilligen();
    await t.klick("Anlernen starten");                                   // one click for all three
    assert.deepStrictEqual(t.angelernt().map((a) => a.daten.winkel), ["frontal", "frontal", "frontal", "links", "links", "links", "rechts", "rechts", "rechts"]);
    assert.deepStrictEqual([t.angelernt()[0].daten.name, t.angelernt()[0].daten.deskriptor.length], ["Ralph", 128]);
    assert.deepStrictEqual([0, 3, 6].map((i) => gezeigt[i].slice(0, 2)), [["Schritt 1 von 3", "Bitte schau jetzt direkt in die Kamera"],
      ["Schritt 2 von 3", "Bitte dreh den Kopf jetzt etwas nach links"], ["Schritt 3 von 3", "Bitte dreh den Kopf jetzt etwas nach rechts"]]);
    assert.deepStrictEqual(t.browser, ["Bitte schau jetzt direkt in die Kamera.", "Bitte dreh den Kopf jetzt etwas nach links.",
      "Bitte dreh den Kopf jetzt etwas nach rechts.", "Fertig. Du kannst wieder normal schauen."]);
    assert.strictEqual(t.server.length, 0, "the browser voice is chosen");
    assert.deepStrictEqual(t.zahlen, ["3", "2", "1", "3", "2", "1", "3", "2", "1"]);
    assert.deepStrictEqual(t.haken(), ["[x] Frontal", "[x] Halb links", "[x] Halb rechts"]);
    assert.strictEqual(t.karte()[1], "Alle drei Schritte sind angelernt");
    assert.ok(t.texte().includes("Angelernt: Ralph (12: frontal 3, halb links 3, halb rechts 3)"));
    assert.ok(t.knopf("Noch eine Runde"));
  },
  async "a failed step stays, again continues from there"() {
    let n = 0;
    const t = await bereit({ server: { "/api/gesicht/anlernen": (d, u) => { if (++n === 3) u.ohneGesicht = true; return { ok: true, _status: 200 }; } } });
    await t.klick("Anlernen starten");
    assert.deepStrictEqual(t.karte().slice(0, 2), ["Schritt 2 von 3 hat nicht geklappt", "Ich habe dein Gesicht nicht gut genug gesehen"]);
    assert.deepStrictEqual(t.haken(), ["[x] Frontal", "Halb links", "Halb rechts"]);
    assert.strictEqual(t.browser.pop(), "Das hat noch nicht geklappt. Klick auf Nochmal.");
    t.ohneGesicht = false;
    await t.klick("Nochmal");
    assert.deepStrictEqual(t.angelernt().map((a) => a.daten.winkel), ["frontal", "frontal", "frontal", "links", "links", "links", "rechts", "rechts", "rechts"]);
    assert.ok(t.knopf("Noch eine Runde"));
  },
  async "the chosen voice of the server reads, else the browser"() {
    const t = await bereit({ werte: { stimme: "phonon" } });
    await t.klick("Anlernen starten");
    assert.deepStrictEqual(t.server[0], { pfad: "/api/stimme", daten: { text: "Bitte schau jetzt direkt in die Kamera." } });
    assert.deepStrictEqual([t.server.length, t.abgespielt, t.browser.length], [4, 4, 0]);
    const u = await bereit({ werte: { stimme: "piper" }, serverStimme: false });
    await u.klick("Anlernen starten");
    assert.deepStrictEqual([u.abgespielt, u.browser.length], [0, 4]);
    for (const werte of [{ stimme: "aus" }, { strikt_lokal: true }]) {  // off, or no local browser voice
      const s = await bereit({ werte });
      await s.klick("Anlernen starten");
      assert.deepStrictEqual([s.server.length, s.browser.length, s.angelernt().length], [0, 0, 9]);
    }
  },
  async "Jarvis not reachable"() {
    const weg = () => ({ ok: false, fehler: "Jarvis ist nicht erreichbar.", _status: 0 });
    const t = await bereit({ server: { "/api/gesicht": weg } });
    await t.klick("Anlernen starten");
    assert.ok(t.karte()[1].startsWith("Jarvis ist nicht erreichbar.") && t.karte()[2] === "Nichts wurde gespeichert.", t.karte().join(" | "));
    assert.strictEqual(t.angelernt().length, 0);
    // gone after the first capture
    let n = 0;
    const u = await bereit({ server: { "/api/gesicht/anlernen": () => (n++ ? weg() : { ok: true, _status: 200 }) } });
    await u.klick("Anlernen starten");
    assert.strictEqual(u.karte()[2], "Schon gespeichert: 1 Aufnahme(n).");
    assert.strictEqual(u.angelernt().length, 2, "stops at once");
    assert.ok(u.knopf("Nochmal"));
  },
  async "an old server would drop captures: restart first"() {
    const t = await bereit({ server: { "/api/gesicht": () => ({ ok: true, _status: 200, personen: [] }) } });
    await t.klick("Anlernen starten");
    assert.ok(t.texte().includes("Jarvis muss erst neu gestartet werden"));
    assert.strictEqual(t.angelernt().length, 0);
  },
  async "consent taken back stops the capture"() {
    const t = await bereit({ server: { "/api/gesicht/anlernen": (d, u) => { u.einwilligen(false); return { ok: true, _status: 200 }; } } });
    await t.klick("Anlernen starten");
    assert.strictEqual(t.angelernt().length, 1);
    assert.ok(t.texte().includes("Abgebrochen"));
  },
};

(async () => {
  for (const [name, fall] of Object.entries(faelle)) {
    try { await fall(); console.log("ok " + name); }
    catch (e) { console.error("FEHLER " + name + ": " + e.stack); process.exitCode = 1; }
  }
})();
