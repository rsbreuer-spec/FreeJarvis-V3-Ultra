/* Run by test_anwesenheit.py with node: what the room watcher (waechter.js) writes into the diagnostic log, from the
   start of the camera to Jarvis' answer after a face, what it shows when the camera has no picture, and how it searches
   for a face after it noticed a person, how "Privat" turns a camera that can tilt away, and how a conversation borrows
   it. The last line of the output are all entries as JSON, so that the Python test can send them through the server's
   log_zeile. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const SKRIPT = path.join(path.dirname(__dirname), "plugins", "anwesenheit", "web", "waechter.js");
const warten = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const alle = [];
const gesichtMit = (score, width = 180) => ({ detection: { score, box: { width } }, descriptor: new Float32Array(128).fill(0.123456) });
const FRAGE = "Hallo! Ich bin Jarvis. Kennen wir uns schon?";
// A face nobody was taught, and what the server answers to it
const fremder = (fremd = true) => ({ "/api/gesicht/erkennen": { ok: true, _status: 200, name: null, abstand: fremd ? 0.72 : 0.55, winkel: "links", fremd },
  "/api/plugin/anwesenheit/gesehen": { ok: true, _status: 200, ankunft: false, sagen: "" } });
const gesehen = (t) => t.aufrufe.filter((a) => a.pfad.endsWith("/gesehen")).map((a) => JSON.parse(JSON.stringify(a.daten)));
const wieOft = (t, name) => t.namen().filter((n) => n === name).length;
// A person walks in: the picture changes strongly twice, then stands still (with the noise of a real camera)
async function hereinkommen(t) { t.rauschen = true; await t.runde(100); await t.runde(200); await t.runde(100); }

// A Zentrale with a fake camera: every drawn frame has the brightness t.bild, with t.rauschen one pixel flickers a bit
async function seite(opt = {}) {
  const t = { eintraege: [], aufrufe: [], takte: [], elemente: [], bild: 100, rauschen: false, bilder: 0, uhr: 1000000, jetzt: 0,
    gemerkt: Object.assign({}, opt.gemerkt), gesagt: [], kamera: [], fahrten: [], ablauf: [], spaet: [], ptzSpuren: [],
    stimme: [], browserStimme: [], lokal: [], gespielt: [] };
  const element = (tag, attrs, text) => {
    const hoerer = {}, klassen = new Set(), kinder = [];
    const e = { tag, attrs: attrs || {}, hoerer, klassen, kinder, textContent: text || "", title: "", paused: false,
      classList: { toggle: (k, an) => (an ? klassen.add(k) : klassen.delete(k)), contains: () => true },
      readyState: 4, videoWidth: 640, videoHeight: 480, append() {}, appendChild: (x) => kinder.push(x),
      insertBefore() {}, replaceChildren: (...x) => kinder.splice(0, kinder.length, ...x), querySelector: () => null,
      play: async () => {}, addEventListener: (n, f) => (hoerer[n] = f) };
    t.elemente.push(e);
    return e;
  };
  const dok = {}, fenster = {};
  const spurHoerer = {};
  t.spur = { label: "EMEET STUDIO Virtual Camera", readyState: "live", muted: false, stop() { t.ablauf.push("frei"); },
    getSettings: () => ({ width: 640, height: 480, frameRate: 30, deviceId: "geheim" }),
    addEventListener: (n, f) => (spurHoerer[n] = f) };
  t.spurEreignis = (n) => spurHoerer[n]();
  // the state of the camera on the server; opt.modus: what is stored there when the page starts
  t.server = { modus: opt.modus || "waechter", nr: 1000, grund: "knopf" };
  t.gesendet = [];
  const antworten = Object.assign({
    "/api/plugin/anwesenheit/status": Object.assign({ ok: true, an: true, gesicht_an: true, sekunden: 1 }, t.server),
    "/api/status": { ok: true, geraet: false },
    "/api/plugin/anwesenheit/bewegung": { ok: true, _status: 200 },
    "/api/gesicht/erkennen": { ok: true, _status: 200, name: "Ralph", abstand: 0.412 },
    "/api/plugin/anwesenheit/gesehen": { ok: true, _status: 200, ankunft: true, sagen: "Guten Abend, Ralph." },
  }, opt.antworten);
  t.antworten = antworten;
  t.gesicht = opt.gesicht === undefined ? gesichtMit(0.873) : opt.gesicht;
  t.detektor = [];
  const netz = { loadFromUri: async () => { if (opt.netzFehler) throw new Error("Modell nicht ladbar"); } };
  const faceapi = { nets: { tinyFaceDetector: netz, faceLandmark68Net: netz, faceRecognitionNet: netz },
    TinyFaceDetectorOptions: class { constructor(o) { t.detektor.push(o); } },
    detectSingleFace: () => ({ withFaceLandmarks: () => ({ withFaceDescriptor: async () => t.gesicht }) }) };
  // opt.ptz: a browser and camera that can pan and tilt. recht: state of the permission; antwort: what the user does with
  // the question ("zulassen", "blockieren", "schliessen"); keinGeraet: no camera can move, so nothing is asked
  const ptz = opt.ptz;
  t.rechte = { bewegen: ptz ? ptz.recht || "granted" : "", kamera: "granted" };
  t.lage = Object.assign({ pan: 7200, tilt: 3600 }, ptz && ptz.lage);
  const abgelehnt = () => Object.assign(new Error("Permission denied"), { name: "NotAllowedError" });
  const bewegliche = async () => {
    if (ptz.warten) await ptz.warten;
    if (t.rechte.bewegen === "prompt" && !ptz.keinGeraet) {
      if (ptz.antwort === "blockieren") t.rechte = { bewegen: "denied", kamera: "denied" };    // Chromium blocks both
      if (ptz.antwort !== "zulassen") throw abgelehnt();
      t.rechte.bewegen = "granted";
    }
    const spur = { gestoppt: false, stop() { this.gestoppt = true; },
      getCapabilities: () => ptz.caps || { pan: { min: -540000, max: 540000, step: 3600 }, tilt: { min: -324000, max: 324000, step: 3600 } },
      getSettings: () => Object.assign({}, t.lage),
      applyConstraints: async (c) => {
        const ziel = JSON.parse(JSON.stringify(c.advanced[0]));
        t.fahrten.push(ziel); t.ablauf.push("fahrt");
        if (ptz.haengt) await new Promise(() => {});
        if (ptz.fehler) throw Object.assign(new Error("the page is hidden"), { name: "SecurityError" });
        if (!ptz.klemmt) Object.assign(t.lage, ziel);
      } };
    t.ptzSpuren.push(spur);
    return { getVideoTracks: () => [spur], getTracks: () => [spur] };
  };
  const w = {
    console, Float32Array, Uint8Array, faceapi,
    setTimeout: (f, ms) => (ms < 5000 ? setImmediate(f) : t.spaet.push(f)),
    Date: { now: () => t.uhr }, performance: { now: () => (t.jetzt += 3) },
    setInterval: (f, ms) => t.takte.push({ f, ms }), clearInterval: () => {},
    localStorage: { getItem: (k) => t.gemerkt[k] || "", setItem: (k, v) => (t.gemerkt[k] = v),
      removeItem: (k) => delete t.gemerkt[k] },
    Jarvis: { api: async (pfad, daten) => {
      t.aufrufe.push({ pfad, daten });
      if (pfad !== "/api/plugin/anwesenheit/modus") return antworten[pfad];
      if (t.serverWeg) return { ok: false, _status: 0, fehler: "Server nicht erreichbar" };
      if (daten) { t.gesendet.push(daten.modus); Object.assign(t.server, { modus: daten.modus, nr: t.server.nr + 1, grund: "knopf" }); }
      return Object.assign({ ok: true }, t.server);
    }, el: element },
    addEventListener: (n, f) => (fenster[n] = f),
    document: { readyState: "complete", hidden: false, head: element(), body: element(), getElementById: () => null,
      querySelector: () => element(), addEventListener: (n, f) => (dok[n] = f),
      createElement: () => ({ toDataURL: () => "data:image/jpeg;base64,FOTO", getContext: () => ({ drawImage: () => t.bilder++,
        getImageData: () => {
          const data = new Uint8ClampedArray(64 * 48 * 4).fill(t.bild);
          if (t.rauschen && t.bilder % 2) data.fill(t.bild + 3, 0, 4);
          return { data };
        } }) }) },
    navigator: { permissions: ptz && { query: async (d) => ({ state: d.panTiltZoom ? t.rechte.bewegen : t.rechte.kamera }) },
    mediaDevices: {
      getSupportedConstraints: ptz && (() => ({ pan: true, tilt: true, zoom: true })),
      getUserMedia: async (c) => {
        t.kamera.push(JSON.parse(JSON.stringify(c.video)));
        if (c.video.tilt) return bewegliche();
        if (t.warteAufKamera) await t.warteAufKamera;
        if (opt.kameraFehler) throw Object.assign(new Error("Could not start video source"), { name: "NotReadableError" });
        return { getVideoTracks: () => [t.spur], getTracks: () => [t.spur] };
      },
      enumerateDevices: async () => [{ kind: "audioinput", label: "Mikrofon", deviceId: "m" }].concat(
        (opt.kameras || ["EMEET PIXY (328f:00c0)", t.spur.label]).map((label, i) => ({ kind: "videoinput", label, deviceId: "k" + i }))),
    } },
  };
  w.window = w;
  w.JarvisChat = { hinweis: (text) => t.gesagt.push(text), laeuft: () => !!t.chatLaeuft };
  // the classic microphone of the Zentrale (app/stimme.js)
  if (opt.klassisch) w.Jarvis.klassisch = { zuhoeren: () => (t.hoertZu = true), hoert: () => !!t.hoertZu };
  // the Zentrale speaks through kern/chat.js; opt.liveSeite: the Live page has none. opt.lokal: status of /api/stimme
  if (!opt.liveSeite) w.JarvisStimme = { sagen: async (text, o) => t.stimme.push([text, JSON.parse(JSON.stringify(o || {}))]) };
  Object.assign(w, {
    speechSynthesis: { getVoices: () => [], speak: (u) => t.browserStimme.push(u.text) },
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    URL: { createObjectURL: (blob) => blob },
    Audio: class { constructor(src) { this.src = src; } async play() { t.gespielt.push(this.src); } },
    fetch: async (pfad, o) => {
      t.lokal.push([pfad, JSON.parse(o.body)]);
      const status = opt.lokal || 200;
      return { ok: status === 200, status, blob: async () => "wav" };
    },
  });
  const schreiber = { log: (e, d) => { const x = JSON.parse(JSON.stringify({ t: 1, u: 1700000000000, e, d })); t.eintraege.push(x); alle.push(x); } };
  if (!opt.ohneLog) w.JarvisWeckLog = schreiber;
  vm.createContext(w);
  vm.runInContext(fs.readFileSync(SKRIPT, "utf8"), w, { filename: "waechter.js" });
  await warten();
  Object.assign(t, {
    w, schreiber,
    namen: () => t.eintraege.map((x) => x.e),
    eintrag: (name) => (t.eintraege.filter((x) => x.e === name).pop() || {}).d,
    // one round per second, as in the browser
    runde: async (bild, mal = 1) => {
      for (let i = 0; i < mal; i++) { t.bild = bild; t.uhr += 1000; t.takte.find((x) => x.ms === 1000).f(); await warten(); }
    },
    anzeige: () => {
      const box = t.elemente.find((e) => e.attrs.class === "waechter"), text = t.elemente.find((e) => e.tag === "span" && e !== box);
      return [text.textContent, box.klassen.has("warnung")];
    },
    sichtbar: (ja) => { w.document.hidden = !ja; dok.visibilitychange(); },
    knopf: async () => { await t.elemente.find((e) => e.tag === "button").hoerer.click(); await warten(); },
    titel: () => { const k = t.elemente.find((e) => e.tag === "button"); return k.title || k.attrs.title; },
    puls: async () => { t.takte.find((x) => x.ms === 10000).f(); await warten(); return t.eintrag("waechter.puls"); },
    beschriftung: () => t.elemente.find((e) => e.tag === "button").textContent,
    takt: async (ms, mal = 1) => { for (let i = 0; i < mal; i++) { t.uhr += ms; t.takte.find((x) => x.ms === ms).f(); await warten(); } },
    zustand: (zustand) => fenster["jarvis-zustand"]({ detail: { zustand } }),
    // the user said or typed a command; the page finds out with its next look at the server
    befehl: async (modus) => { Object.assign(t.server, { modus, nr: t.server.nr + 1, grund: "sprache" }); await t.takt(1500); },
    // a Gemini Live call
    anruf: async () => {
      const hoerer = {};
      if (!w.JarvisLive) w.JarvisLive = { aktiv: () => !!t.live, on: (n, f) => (hoerer[n] = f),
        bildUmschalten: (art) => { t.bildGeschaltet = (t.bildGeschaltet || []).concat(art); hoerer.bild(null); }, hoerer };
      t.live = true; await t.takt(400);
    },
    auflegen: async (text = "Aufgelegt.") => {
      t.live = false; w.JarvisLive.hoerer.ende({ text }); await t.takt(400, 7);
    },
    wechsel: () => t.eintraege.filter((x) => x.e === "waechter.zustand").map((x) => [x.d.nach, x.d.grund]),
  });
  return t;
}

const faelle = {
  async "camera start"() {
    const t = await seite();
    assert.deepStrictEqual(t.namen(), ["waechter.start", "waechter.zustand", "waechter.kamera.anfragen", "waechter.kamera.start", "waechter.ptz",
      "waechter.kamera.liste"]);
    const k = t.eintrag("waechter.kamera.start");
    assert.strictEqual(k.geraet, "EMEET STUDIO Virtual Camera");
    assert.deepStrictEqual([k.breite, k.hoehe, k.video_breite, k.pausiert, k.stumm], [640, 480, 640, false, false]);
    assert.deepStrictEqual(t.eintrag("waechter.kamera.liste"),
      { anzahl: 2, geraete: "EMEET PIXY (328f:00c0) | EMEET STUDIO Virtual Camera" });
    t.spurEreignis("ended");
    assert.strictEqual(t.namen().pop(), "waechter.kamera.spur-ende");
  },
  async "a still room is not a missing picture"() {
    const t = await seite();
    t.rauschen = true;                                                  // a real camera is never perfectly still
    await t.runde(100, 30);
    assert.deepStrictEqual(t.anzeige(), ["👁 Wächter", false]);
    const p = await t.puls();
    assert.deepStrictEqual(p, { geraet: "EMEET STUDIO Virtual Camera", bild: "ok", spur: "live", runden: 30, verglichen: 29,
      max_prozent: 0, bewegungen: 0, helligkeit: 100, pausiert: false, bereit: 4, breite: 640, versteckt: false });
    assert.ok(Object.keys(p).length <= 12, "the server keeps 12 facts of an entry");
    assert.ok(!t.aufrufe.some((a) => a.pfad.endsWith("/bewegung")));
    assert.ok(!t.namen().includes("waechter.kamera.kein-bild"));
    const leer = await t.puls();                                        // counted anew after each pulse
    assert.deepStrictEqual([leer.runden, leer.verglichen], [0, 0]);
  },
  async "a frozen picture: hint after 10 seconds, gone when the picture returns"() {
    const t = await seite();
    await t.runde(100, 11);                                             // frozen since the second frame: 9 s
    assert.deepStrictEqual(t.anzeige(), ["👁 Wächter", false]);
    await t.runde(100, 4);
    const hinweis = ["👁 Wächter · Kamera liefert kein Bild – andere Kamera wählen", true];
    assert.deepStrictEqual(t.anzeige(), hinweis);
    assert.strictEqual(t.namen().filter((n) => n === "waechter.kamera.kein-bild").length, 1);
    assert.deepStrictEqual(t.eintrag("waechter.kamera.kein-bild"),
      { geraet: "EMEET STUDIO Virtual Camera", bild: "starr", helligkeit: 100 });
    const p = await t.puls();
    assert.deepStrictEqual([p.bild, p.max_prozent, p.helligkeit], ["starr seit 13 s", 0, 100]);
    t.sichtbar(false);
    t.sichtbar(true);
    assert.deepStrictEqual(t.anzeige(), hinweis, "coming back to the page keeps the hint");
    await t.runde(200);
    assert.deepStrictEqual([t.anzeige()[1], t.namen().includes("waechter.kamera.bild-wieder")], [false, true]);
    assert.strictEqual((await t.puls()).bild, "ok");
  },
  async "a black picture, or none at all"() {
    const t = await seite();
    t.rauschen = true;                                                  // black with a bit of noise is still black
    await t.runde(2, 10);
    assert.strictEqual(t.anzeige()[1], false);
    await t.runde(2, 2);
    assert.strictEqual(t.anzeige()[1], true);
    assert.strictEqual(t.eintrag("waechter.kamera.kein-bild").bild, "schwarz");
    const u = await seite();
    u.elemente.find((e) => e.tag === "video").videoWidth = 0;
    await u.runde(100, 12);
    assert.strictEqual(u.anzeige()[1], true);
    assert.strictEqual((await u.puls()).bild, "kein Bild seit 11 s");
  },
  async "pause clears the hint"() {
    const t = await seite();
    await t.runde(0, 12);
    assert.strictEqual(t.anzeige()[1], true);
    await t.knopf();
    assert.deepStrictEqual(t.anzeige(), ["🔒 Privat", false]);
    const p = await t.puls();
    assert.deepStrictEqual([p.spur, p.bild, p.geraet], ["privat", "unbekannt", undefined]);
  },
  async "virtual cameras last in the choice"() {
    const t = await seite({ kameras: ["EMEET STUDIO Virtual Camera", "EMEET PIXY", "OBS virtual camera", "USB Camera"] });
    const wahl = t.elemente.find((e) => e.tag === "select");
    assert.deepStrictEqual(wahl.kinder.map((o) => o.textContent),
      ["Standard-Kamera", "EMEET PIXY", "USB Camera", "EMEET STUDIO Virtual Camera", "OBS virtual camera"]);
  },
  async "motion, face and greeting"() {
    const t = await seite();
    await t.runde(100);
    await t.runde(200);
    const namen = t.namen().slice(6);
    assert.deepStrictEqual(namen.sort(), ["waechter.bewegung.gemeldet", "waechter.face.geladen", "waechter.face.laden",
      "waechter.gesehen", "waechter.gesicht.erkennen", "waechter.gesicht.suche"]);
    assert.strictEqual(t.eintrag("waechter.gesicht.suche").gefunden, true);
    assert.strictEqual(t.eintrag("waechter.gesicht.suche").sicherheit, 0.87);
    assert.deepStrictEqual(t.eintrag("waechter.gesicht.erkennen"), { ok: true, status: 200, name: "Ralph", abstand: 0.412 });
    assert.deepStrictEqual(t.eintrag("waechter.gesicht.suche"), { gefunden: true, ms: 3, sicherheit: 0.87, breite_px: 180, in_suche: false });
    assert.deepStrictEqual(JSON.parse(JSON.stringify(t.detektor[0])), { inputSize: 512, scoreThreshold: 0.35 });
    assert.deepStrictEqual(t.eintrag("waechter.gesehen"), { ok: true, status: 200, ankunft: true, begruesst: true });
    const p = await t.puls();
    assert.deepStrictEqual([p.bewegungen, p.max_prozent], [1, 100]);
    // no face descriptor, no picture, no camera id and no greeting text in the log
    const text = JSON.stringify(t.eintraege);
    for (const nie of ["0.12345", "deskriptor", "descriptor", "geheim", "Guten Abend"]) assert.ok(!text.includes(nie), nie);
  },
  async "the greeting is spoken by the chosen voice"() {
    const t = await seite();
    await t.runde(100);
    await t.runde(200);
    assert.deepStrictEqual(t.gesagt, ["Begrüßung: Guten Abend, Ralph."]);
    assert.deepStrictEqual(t.stimme, [["Guten Abend, Ralph.", { gewaehlt: true }]]);
    assert.deepStrictEqual([t.browserStimme, t.lokal], [[], []]);
  },
  async "no greeting out loud while Gemini Live is talking"() {
    const t = await seite();
    t.w.JarvisLive = { aktiv: () => true };
    await t.runde(100);
    await t.runde(200);
    assert.deepStrictEqual(t.gesagt, ["Begrüßung: Guten Abend, Ralph."]);
    assert.deepStrictEqual([t.stimme, t.browserStimme, t.lokal], [[], [], []]);
  },
  async "Live page: Gemini's voice, else the local one, the browser voice only as the last resort"() {
    const faelle = [{ gemini: true }, { gemini: false }, { gemini: false, lokal: 409 }];
    for (const fall of faelle) {
      const t = await seite({ liveSeite: true, lokal: fall.lokal });
      const ansagen = [];
      t.w.JarvisLive = { aktiv: () => false, ansage: async (text) => (ansagen.push(text), fall.gemini) };
      await t.runde(100);
      await t.runde(200);
      assert.deepStrictEqual(ansagen, ["Guten Abend, Ralph."]);
      assert.strictEqual(t.lokal.length, fall.gemini ? 0 : 1);
      assert.deepStrictEqual(t.gespielt, fall.gemini || fall.lokal ? [] : ["wav"]);
      assert.deepStrictEqual(t.browserStimme, fall.lokal ? ["Guten Abend, Ralph."] : []);
      assert.deepStrictEqual(t.eintrag("stimme.notnagel"), fall.lokal ? { grund: "lokale Stimme: HTTP 409" } : undefined);
    }
  },
  async "motion without a face"() {
    const t = await seite({ gesicht: null });
    await t.runde(100);
    await t.runde(200);
    assert.deepStrictEqual(t.eintrag("waechter.gesicht.suche").gefunden, false);
    assert.ok(!t.namen().includes("waechter.gesicht.erkennen"));
  },
  async "face-api cannot load"() {
    const t = await seite({ netzFehler: true });
    await t.runde(100);
    await t.runde(200);
    assert.strictEqual(t.eintrag("waechter.face.fehler").text, "Modell nicht ladbar");
    assert.strictEqual(t.eintrag("waechter.fehler").text, "Modell nicht ladbar");
  },
  async "refused by the server"() {
    const t = await seite({ antworten: { "/api/plugin/anwesenheit/bewegung": { ok: false, _status: 403, fehler: "nein" },
      "/api/gesicht/erkennen": { ok: false, _status: 409, fehler: "aus" } } });
    await t.runde(100);
    await t.runde(200);
    assert.deepStrictEqual(t.eintrag("waechter.bewegung.gemeldet"), { ok: false, status: 403, fehler: "nein" });
    assert.deepStrictEqual(t.eintrag("waechter.gesicht.erkennen"), { ok: false, status: 409, name: "", fehler: "aus" });
  },
  async "camera cannot start"() {
    const t = await seite({ kameraFehler: true });
    const f = t.eintrag("waechter.kamera.fehler");
    assert.deepStrictEqual([f.name, f.text, f.wahl], ["NotReadableError", "Could not start video source", "Standard"]);
    assert.ok(t.namen().includes("waechter.kamera.liste"));
    const p = await t.puls();                                           // the pulse tells that there is no camera
    assert.deepStrictEqual([p.spur, p.runden], ["keine", 0]);
  },
  async "the running camera is remembered for the setup assistant"() {
    const t = await seite();
    assert.strictEqual(t.gemerkt["anwesenheit-kamera-laeuft"], "geheim");
  },
  async "a single big change is no person"() {
    const t = await seite({ gesicht: null });
    t.rauschen = true;
    await t.runde(100, 2);
    await t.runde(200, 10);                                             // the light is switched on once
    assert.strictEqual(wieOft(t, "waechter.person.bemerkt"), 0);
    assert.strictEqual(wieOft(t, "waechter.gesicht.suche"), 1);
  },
  async "a person is noticed and greeted by name"() {
    const t = await seite({ gesicht: null });
    await hereinkommen(t);
    assert.deepStrictEqual(t.eintrag("waechter.person.bemerkt"), { anteil_prozent: 100 });
    assert.deepStrictEqual(t.anzeige(), ["👁 Wächter · Person bemerkt – suche Gesicht", false]);
    assert.deepStrictEqual(gesehen(t), [], "no face yet, nothing said");
    await t.runde(100, 5);                                              // searches go on although nothing moves
    assert.ok(wieOft(t, "waechter.gesicht.suche") >= 6);
    t.gesicht = gesichtMit(0.55);
    await t.runde(100);
    assert.deepStrictEqual(gesehen(t), [{ name: "Ralph" }]);
    assert.deepStrictEqual(t.gesagt, ["Begrüßung: Guten Abend, Ralph."]);
    const ende = t.eintrag("waechter.person.suche-ende");
    assert.deepStrictEqual([ende.ergebnis, ende.name, ende.gesichter, ende.dauer_s], ["erkannt", "Ralph", 1, 6]);
    assert.deepStrictEqual(t.anzeige(), ["👁 Wächter · sieht Ralph", false]);
    const vorher = wieOft(t, "waechter.gesicht.suche");
    await t.runde(100, 10);
    assert.strictEqual(wieOft(t, "waechter.gesicht.suche"), vorher, "the search is over");
  },
  async "no face within 20 seconds: nothing is said"() {
    const t = await seite({ gesicht: null });
    await hereinkommen(t);
    await t.runde(100, 19);
    assert.strictEqual(wieOft(t, "waechter.person.suche-ende"), 0);
    await t.runde(100, 3);
    const ende = t.eintrag("waechter.person.suche-ende");
    assert.deepStrictEqual(ende, { ergebnis: "kein Gesicht", versuche: 20, gesichter: 0, fremd: 0, unsicher: 0, dauer_s: 20 });
    assert.deepStrictEqual([gesehen(t), t.gesagt, t.anzeige()[0]], [[], [], "👁 Wächter"]);
    assert.strictEqual(wieOft(t, "waechter.gesicht.suche"), 21);        // 20 searches and one before the person counted
  },
  async "a stranger is asked once, when the search ends"() {
    const t = await seite({ antworten: fremder() });
    await hereinkommen(t);
    await t.runde(100, 18);
    assert.ok(gesehen(t).length > 5 && gesehen(t).every((d) => !d.unbekannt), "presence only, no question yet");
    t.antworten["/api/plugin/anwesenheit/gesehen"] = { ok: true, _status: 200, ankunft: false, sagen: FRAGE };
    t.gesicht = null;
    await t.runde(100, 4);
    assert.deepStrictEqual(gesehen(t).filter((d) => d.unbekannt), [{ name: "", unbekannt: true }]);
    assert.deepStrictEqual(t.gesagt, ["Begrüßung: " + FRAGE]);
    assert.strictEqual(t.eintrag("waechter.person.suche-ende").ergebnis, "unbekannt");
    assert.strictEqual(t.eintrag("waechter.gesehen").frage, true);
    assert.deepStrictEqual([t.eintrag("waechter.gesicht.erkennen").winkel, t.eintrag("waechter.gesicht.erkennen").fremd], ["links", true]);
    assert.ok(!t.aufrufe.some((a) => a.pfad.includes("anlernen")), "nothing is ever taught");
  },
  async "not sure, weak or tiny faces are not asked"() {
    for (const [antworten, gesicht] of [[fremder(false), gesichtMit(0.9)], [fremder(), gesichtMit(0.45)], [fremder(), gesichtMit(0.9, 40)]]) {
      const t = await seite({ antworten, gesicht });
      await hereinkommen(t);
      await t.runde(100, 22);
      assert.strictEqual(t.eintrag("waechter.person.suche-ende").ergebnis, "unsicher");
      assert.ok(!gesehen(t).some((d) => d.unbekannt));
    }
  },
  async "one search per arrival while someone keeps moving"() {
    const t = await seite({ gesicht: null });
    t.rauschen = true;
    for (let i = 0; i < 25; i++) await t.runde(i % 2 ? 200 : 100);       // moving all the time
    assert.strictEqual(wieOft(t, "waechter.person.bemerkt"), 1);
    for (let i = 0; i < 70; i++) await t.runde(i % 2 ? 200 : 100);
    assert.strictEqual(wieOft(t, "waechter.person.bemerkt"), 2, "again after a minute");
    await t.runde(100, 50);                                             // quiet room, then someone comes
    await t.runde(200);
    await t.runde(100);
    assert.strictEqual(wieOft(t, "waechter.person.bemerkt"), 3);
    assert.ok(t.eintrag("waechter.person.bemerkt").ruhe_s >= 30);
  },
  async "pause ends the search"() {
    const t = await seite({ gesicht: null });
    await hereinkommen(t);
    await t.knopf();
    await t.knopf();
    const vorher = wieOft(t, "waechter.gesicht.suche");
    await t.runde(100, 5);
    assert.strictEqual(wieOft(t, "waechter.gesicht.suche"), vorher);
  },
  async "one still for the chat, only from a running picture"() {
    let geoeffnet = 0;
    const t = await seite();
    t.rauschen = true;
    const kamera = t.w.navigator.mediaDevices.getUserMedia;
    t.w.navigator.mediaDevices.getUserMedia = async (x) => { geoeffnet++; return kamera(x); };
    await t.runde(100, 3);
    assert.strictEqual(t.w.JarvisWaechter.foto().bild, "data:image/jpeg;base64,FOTO");
    assert.deepStrictEqual(t.eintrag("waechter.foto"), { ok: true });
    assert.strictEqual(geoeffnet, 0, "the running camera is used");
    await t.runde(0, 12);
    assert.strictEqual(t.w.JarvisWaechter.foto().grund, "Die Kamera liefert gerade kein Bild");
    await t.knopf();
    assert.deepStrictEqual(Object.keys(t.w.JarvisWaechter.foto()), ["grund"]);
    assert.ok(t.eintrag("waechter.foto").grund.includes("Privatmodus"));
    assert.ok(!JSON.stringify(t.eintraege).includes("FOTO"), "never a picture in the log");
  },
  async "privacy: pause turns the camera away, resume turns it back"() {
    const t = await seite({ ptz: {} });
    const groesse = { width: { ideal: 1280 }, height: { ideal: 720 } };
    assert.deepStrictEqual(t.kamera, [groesse,
      Object.assign({ deviceId: { exact: "geheim" } }, groesse, { pan: true, tilt: true, zoom: true })],
      "the watcher's own request stays as it was");
    assert.deepStrictEqual(t.eintrag("waechter.ptz"), { kann: true, tilt: 3600, tilt_min: -324000, tilt_max: 324000,
      pan: 7200, pan_min: -540000, pan_max: 540000 });
    assert.strictEqual(t.titel(), "Privat: Kamera dreht sich weg");
    assert.deepStrictEqual([t.fahrten, t.gesagt], [[], []], "nothing moves and nothing is asked at the start");
    await t.knopf();
    assert.deepStrictEqual(t.fahrten, [{ tilt: -324000, pan: 0 }]);
    assert.deepStrictEqual(t.ablauf, ["fahrt", "frei"], "first turned away, then released");
    assert.strictEqual(t.ptzSpuren[0].gestoppt, true);
    assert.deepStrictEqual(t.anzeige(), ["🔒 Privat", false]);
    assert.strictEqual(t.titel(), "Wächter an: Kamera dreht sich zurück");
    assert.deepStrictEqual(t.eintrag("waechter.ptz.weg"),
      { ok: true, tilt_ziel: -324000, tilt: -324000, pan: 0, versuche: 1, ms: 3 });
    await t.knopf();
    assert.deepStrictEqual(t.fahrten[1], { tilt: 3600, pan: 7200 });
    assert.deepStrictEqual(t.eintrag("waechter.ptz.zurueck"), { ok: true, tilt: 3600, pan: 7200 });
    assert.deepStrictEqual([t.gemerkt["anwesenheit-ptz-heim"], t.titel(), t.anzeige()[0]],
      [undefined, "Privat: Kamera dreht sich weg", "👁 Wächter"]);
    assert.ok(!JSON.stringify(t.eintraege).includes("geheim"), "no camera id in the log");
  },
  async "privacy: a parked camera turns back after a reload"() {
    const heim = JSON.stringify({ id: "geheim", tilt: -7200, pan: 3600 });
    const t = await seite({ ptz: { lage: { tilt: -324000, pan: 0 } }, gemerkt: { "anwesenheit-ptz-heim": heim } });
    assert.deepStrictEqual([t.fahrten, t.gemerkt["anwesenheit-ptz-heim"]], [[{ tilt: -7200, pan: 3600 }], undefined]);
    const anders = JSON.stringify({ id: "andere", tilt: 0, pan: 0 });
    const u = await seite({ ptz: {}, gemerkt: { "anwesenheit-ptz-heim": anders } });
    assert.deepStrictEqual([u.fahrten, u.gemerkt["anwesenheit-ptz-heim"]], [[], anders], "belongs to another camera");
    // turning back fails: the place is kept for the next start
    const v = await seite({ ptz: { fehler: true }, gemerkt: { "anwesenheit-ptz-heim": heim } });
    assert.strictEqual(v.gemerkt["anwesenheit-ptz-heim"], heim);
    assert.strictEqual(v.eintrag("waechter.ptz.fehler").schritt, "zurueck");
    // not allowed any more: say that the camera still looks away
    const x = await seite({ ptz: { recht: "denied" }, gemerkt: { "anwesenheit-ptz-heim": heim } });
    assert.ok(x.gesagt.length === 1 && x.gesagt[0].includes("zeigt noch weg"));
  },
  async "privacy: a camera that already looks down comes back to the middle"() {
    const t = await seite({ ptz: { lage: { tilt: -324000, pan: 3600 } } });
    assert.deepStrictEqual(t.fahrten, [{ tilt: 0, pan: 3600 }], "watching: turned up, although nothing was saved");
  },
  async "privacy: a camera that cannot tilt is paused as before"() {
    const t = await seite({ ptz: { caps: { zoom: { min: 100, max: 150, step: 1 } } } });
    assert.deepStrictEqual(t.eintrag("waechter.ptz"), { kann: false, grund: "kamera" });
    assert.strictEqual(t.titel(), "Privat: Kamera aus – Wegdrehen kann diese Kamera nicht, Privatmodus an der Kamera selbst");
    assert.strictEqual(t.ptzSpuren[0].gestoppt, true);
    await t.knopf();
    assert.deepStrictEqual([t.fahrten, t.anzeige()], [[], ["🔒 Privat", false]]);
    const u = await seite();                                            // a browser without pan and tilt
    assert.deepStrictEqual([u.eintrag("waechter.ptz"), u.kamera.length], [{ kann: false, grund: "browser" }, 1]);
  },
  async "privacy: the permission is asked once, a closed question means a plain pause"() {
    const frage = (s) => s.kamera.filter((c) => c.tilt).length;
    const t = await seite({ ptz: { recht: "prompt", antwort: "schliessen" } });
    assert.strictEqual(t.gesagt.length, 1);
    assert.ok(t.gesagt[0].includes("Blockieren"), "says beforehand what blocking does");
    assert.ok(t.namen().includes("waechter.ptz.fragen"));
    assert.deepStrictEqual(t.eintrag("waechter.ptz"), { kann: false, grund: "verboten" });
    assert.ok(t.titel().includes("Berechtigung"));
    await t.knopf();
    assert.deepStrictEqual([t.fahrten, t.anzeige()], [[], ["🔒 Privat", false]]);
    await t.knopf();
    assert.deepStrictEqual([t.gesagt.length, frage(t)], [1, 1], "not asked again");
    const u = await seite({ ptz: { recht: "prompt", antwort: "schliessen" }, gemerkt: t.gemerkt });
    assert.deepStrictEqual([u.gesagt, frage(u)], [[], 0], "also not after a reload");
  },
  async "privacy: allowed at the question"() {
    const t = await seite({ ptz: { recht: "prompt", antwort: "zulassen" } });
    assert.strictEqual(t.eintrag("waechter.ptz").kann, true);
    await t.knopf();
    assert.deepStrictEqual([t.anzeige()[0], t.fahrten.length], ["🔒 Privat", 1]);
  },
  async "privacy: blocked or refused before"() {
    const t = await seite({ ptz: { recht: "prompt", antwort: "blockieren" } });
    assert.deepStrictEqual(t.anzeige(), ["👁 Wächter · Kamera gesperrt – in den Website-Einstellungen „Kamera“ wieder erlauben", true]);
    assert.strictEqual(t.eintrag("waechter.ptz").grund, "verboten");
    const u = await seite({ ptz: { recht: "denied" } });
    assert.deepStrictEqual([u.eintrag("waechter.ptz").grund, u.kamera.length, u.gesagt], ["verboten", 1, []]);
    await u.knopf();
    assert.deepStrictEqual(u.anzeige(), ["🔒 Privat", false]);
  },
  async "privacy: no camera can move, so nothing is asked a second time"() {
    const t = await seite({ ptz: { recht: "prompt", keinGeraet: true, caps: {} } });
    assert.strictEqual(t.eintrag("waechter.ptz").grund, "kamera");
    await t.knopf();
    await t.knopf();
    assert.deepStrictEqual([t.eintrag("waechter.ptz").grund, t.gesagt.length], ["kamera", 1]);
  },
  async "privacy: a camera that does not move is released and reported"() {
    const t = await seite({ ptz: { klemmt: true } });
    await t.knopf();
    assert.deepStrictEqual(t.ablauf, ["fahrt", "fahrt", "frei"], "one second try");
    assert.deepStrictEqual(t.anzeige(), ["🔒 Privat · Kamera nicht weggedreht", true]);
    assert.deepStrictEqual([t.eintrag("waechter.ptz.weg").ok, t.eintrag("waechter.ptz.weg").versuche], [false, 2]);
    const u = await seite({ ptz: { fehler: true } });
    await u.knopf();
    assert.deepStrictEqual([u.ablauf, u.anzeige()[1]], [["fahrt", "frei"], true]);
    assert.strictEqual(u.eintrag("waechter.ptz.fehler").schritt, "weg");
  },
  async "privacy: a movement that never ends does not keep the camera"() {
    const t = await seite({ ptz: { haengt: true } });
    const knopf = t.elemente.find((e) => e.tag === "button");
    knopf.hoerer.click();                                               // the click only ends with the time limit
    await warten();
    assert.deepStrictEqual([t.ablauf, t.anzeige()[0]], [["fahrt"], "🔒 Privat · Kamera dreht sich weg …"]);
    assert.strictEqual(knopf.disabled, true);
    t.spaet.forEach((f) => f());
    await warten();
    assert.deepStrictEqual([t.ablauf, t.anzeige()[1], knopf.disabled], [["fahrt", "frei"], true, false]);
  },
  async "privacy: paused while the question is still open"() {
    let antworten;
    const t = await seite({ ptz: { recht: "prompt", antwort: "zulassen", warten: new Promise((r) => (antworten = r)) } });
    await t.knopf();
    assert.deepStrictEqual(t.anzeige(), ["🔒 Privat", false]);
    antworten();
    await warten();
    assert.deepStrictEqual([t.ptzSpuren[0].gestoppt, t.fahrten, t.namen().includes("waechter.ptz")], [true, [], false]);
  },
  async "privacy: paused while the camera is still opening"() {
    const t = await seite({ ptz: {} });
    await t.knopf();
    let offen;
    t.warteAufKamera = new Promise((r) => (offen = r));
    t.elemente.find((e) => e.tag === "button").hoerer.click();         // resume, the camera takes its time
    await warten();
    t.elemente.find((e) => e.tag === "button").hoerer.click();         // and "Privat" again
    await warten();
    t.ablauf.length = 0;
    offen();
    await warten();
    assert.deepStrictEqual([t.ablauf.pop(), t.anzeige()[0], t.lage.tilt], ["frei", "🔒 Privat", -324000], "released and turned away");
    assert.ok(t.gemerkt["anwesenheit-ptz-heim"] && t.gemerkt["anwesenheit-ptz-zu"], "turned back at the next use");
  },
  async "log loaded after the watcher, or not at all"() {
    const t = await seite({ ohneLog: true });                           // works without the Gemini Live plugin
    await t.runde(100);
    assert.strictEqual(t.eintraege.length, 0);
    t.w.JarvisWeckLog = t.schreiber;
    await t.puls();
    assert.deepStrictEqual(t.namen(), ["waechter.start", "waechter.zustand", "waechter.kamera.anfragen", "waechter.kamera.start",
      "waechter.ptz", "waechter.kamera.liste", "waechter.puls"]);
  },

  // ------------------------------------------------------------ the two states and the loan to a conversation
  async "states: private after a start opens nothing that watches"() {
    const t = await seite({ modus: "privat" });                           // a camera that cannot be moved
    assert.deepStrictEqual([t.kamera, t.anzeige(), t.beschriftung()], [[], ["🔒 Privat", false], "Wächter an"]);
    assert.ok(!t.takte.some((x) => x.ms === 1000), "no rounds of the watcher");
    assert.deepStrictEqual(t.wechsel(), [["privat", "start"]]);
    assert.strictEqual((await t.puls()).spur, "privat");
  },
  async "states: a camera not confirmed turned away is turned away at the start, only once"() {
    const t = await seite({ modus: "privat", ptz: {}, gemerkt: { "anwesenheit-kamera-laeuft": "geheim" } });
    assert.deepStrictEqual([t.kamera.length, t.kamera[0].tilt, t.fahrten], [1, true, [{ tilt: -324000, pan: 0 }]]);
    assert.deepStrictEqual([t.ptzSpuren[0].gestoppt, t.anzeige()], [true, ["🔒 Privat", false]]);
    const u = await seite({ modus: "privat", ptz: {}, gemerkt: t.gemerkt });
    assert.deepStrictEqual([u.kamera, u.fahrten], [[], []], "already turned away: the camera stays closed");
    const v = await seite({ modus: "privat", ptz: { recht: "prompt" }, gemerkt: { "anwesenheit-kamera-laeuft": "geheim" } });
    assert.deepStrictEqual([v.kamera, v.gesagt], [[], []], "private never asks for the permission");
  },
  async "states: a camera that cannot tilt is looked at once and then left closed"() {
    const opt = { modus: "privat", ptz: { caps: { zoom: { min: 100, max: 150, step: 1 } } },
      gemerkt: { "anwesenheit-kamera-laeuft": "geheim" } };
    const t = await seite(opt);
    assert.deepStrictEqual([t.kamera.length, t.ptzSpuren[0].gestoppt, t.anzeige()], [1, true, ["🔒 Privat", false]]);
    const u = await seite(Object.assign({}, opt, { gemerkt: t.gemerkt }));
    assert.deepStrictEqual([u.kamera, u.anzeige()], [[], ["🔒 Privat", false]]);
  },
  async "loan: a call turns the private camera up, afterwards it turns away again"() {
    const heim = JSON.stringify({ id: "geheim", tilt: -7200, pan: 3600 });
    const t = await seite({ modus: "privat", ptz: { lage: { tilt: -324000, pan: 0 } },
      gemerkt: { "anwesenheit-kamera-laeuft": "geheim", "anwesenheit-ptz-zu": JSON.stringify({ id: "geheim" }),
        "anwesenheit-ptz-heim": heim } });
    assert.deepStrictEqual(t.kamera, []);
    await t.anruf();
    assert.deepStrictEqual(t.fahrten, [{ tilt: -7200, pan: 3600 }]);
    assert.deepStrictEqual([t.anzeige(), t.beschriftung(), t.gemerkt["anwesenheit-ptz-zu"]],
      [["Kamera fürs Gespräch", false], "Privat", undefined]);
    t.rauschen = true;
    await t.runde(100, 2);
    await t.runde(200);
    assert.ok(!t.aufrufe.some((a) => /bewegung|gesicht|gesehen/.test(a.pfad)), "lent: nothing is watched or reported");
    assert.ok(t.w.JarvisWaechter.foto().bild, "but the chat may look");
    await t.takt(400, 20);
    assert.strictEqual(t.fahrten.length, 1, "stays up as long as the call runs");
    await t.auflegen("Danke, das war's.");
    assert.deepStrictEqual([t.fahrten[1], t.lage.tilt], [{ tilt: -324000, pan: 0 }, -324000]);
    assert.deepStrictEqual([t.anzeige(), t.beschriftung()], [["🔒 Privat", false], "Wächter an"]);
    assert.ok(t.ptzSpuren.every((s) => s.gestoppt) && t.gemerkt["anwesenheit-ptz-zu"]);
    assert.deepStrictEqual(t.wechsel(), [["privat", "start"], ["gespraech", "gespraech-beginn"], ["privat", "gespraech-ende"]]);
    assert.strictEqual(t.eintrag("waechter.zustand").ende, "Danke, das war's.");
    assert.deepStrictEqual(t.gesendet, [], "a conversation never changes what the user set");
    assert.deepStrictEqual(t.eintrag("waechter.privat"), { weggedreht: true, kann: true });
  },
  async "extern: a WhatsApp call gets the private camera turned up and released, afterwards it turns away again"() {
    const heim = JSON.stringify({ id: "geheim", tilt: -7200, pan: 3600 });
    const t = await seite({ modus: "privat", ptz: { lage: { tilt: -324000, pan: 0 } },
      gemerkt: { "anwesenheit-kamera-laeuft": "geheim", "anwesenheit-ptz-zu": JSON.stringify({ id: "geheim" }),
        "anwesenheit-ptz-heim": heim } });
    assert.strictEqual((await t.w.JarvisWaechter.extern(true)).frei, true);
    assert.deepStrictEqual(t.fahrten, [{ tilt: -7200, pan: 3600 }], "first up into the room");
    assert.ok(t.ptzSpuren.every((s) => s.gestoppt) && t.ablauf.includes("frei"), "then nothing of this page holds it");
    assert.strictEqual(t.anzeige()[0], "📞 Kamera beim Anruf");
    const geoeffnet = t.kamera.length;                                  // picture and pan/tilt, opened once
    await t.takt(400, 10);
    assert.strictEqual(t.kamera.length, geoeffnet, "not opened again while the call runs");
    await t.w.JarvisWaechter.extern(false);
    assert.deepStrictEqual([t.lage.tilt, t.anzeige()[0]], [-324000, "🔒 Privat"]);
    assert.deepStrictEqual(t.wechsel(), [["privat", "start"], ["extern", "extern-beginn"], ["privat", "extern-ende"]]);
    assert.deepStrictEqual(t.gesendet, [], "never changes what the user set");
  },
  async "extern: a watching camera is released and opens again after the call"() {
    const t = await seite({ ptz: {} });
    const vorher = t.kamera.length;
    assert.strictEqual((await t.w.JarvisWaechter.extern(true)).frei, true);
    assert.deepStrictEqual([t.ablauf.pop(), t.fahrten], ["frei", []]);
    t.rauschen = true;
    await t.runde(100, 2);
    assert.ok(!t.aufrufe.some((a) => /bewegung|gesicht|gesehen/.test(a.pfad)), "nothing is watched");
    await t.w.JarvisWaechter.extern(false);
    assert.deepStrictEqual([t.kamera.length - vorher, t.anzeige()[0]], [2, "👁 Wächter"]);
  },
  async "loan: a watching camera just goes on watching"() {
    const t = await seite({ ptz: {} });
    await t.anruf();
    assert.strictEqual(t.anzeige()[0], "👁 Wächter");
    await t.auflegen();
    assert.deepStrictEqual([t.fahrten, t.kamera.length, t.anzeige()[0]], [[], 2, "👁 Wächter"]);
    assert.deepStrictEqual(t.wechsel(), [["waechter", "start"]]);
  },
  async "loan: a short gap does not end the conversation"() {
    const t = await seite({ modus: "privat" });
    await t.anruf();
    t.live = false;
    await t.takt(400, 3);                                               // a local voice is about to take over
    t.live = true;
    await t.takt(400);
    assert.deepStrictEqual([t.kamera.length, t.anzeige()[0]], [1, "Kamera fürs Gespräch"]);
  },
  async "loan: the classic voice borrows it while it listens, thinks and speaks"() {
    const t = await seite({ modus: "privat", klassisch: true });
    await t.takt(400);                                                  // the watcher hooks into the microphone
    assert.strictEqual(t.kamera.length, 0);
    t.zustand("denken");
    await t.takt(400, 3);
    assert.strictEqual(t.kamera.length, 0, "typing in the chat borrows nothing");
    t.zustand("bereit");
    t.w.Jarvis.klassisch.zuhoeren();                                    // wake word or microphone button
    await warten();
    assert.deepStrictEqual([t.kamera.length, t.anzeige()[0], t.hoertZu], [1, "Kamera fürs Gespräch", true]);
    t.zustand("hoeren"); await t.takt(400, 40);
    t.hoertZu = false; t.zustand("denken"); await t.takt(400, 40);
    t.zustand("bereit"); t.chatLaeuft = true; await t.takt(400, 10);
    t.chatLaeuft = false; t.zustand("sprechen"); await t.takt(400, 10);
    assert.strictEqual(t.anzeige()[0], "Kamera fürs Gespräch");
    t.zustand("bereit"); await t.takt(400, 7);
    assert.strictEqual(t.anzeige()[0], "🔒 Privat");
    assert.deepStrictEqual(t.wechsel().pop(), ["privat", "gespraech-ende"]);
    // a microphone that waits for nothing does not keep the camera
    t.w.Jarvis.klassisch.zuhoeren();
    await t.takt(400, 20);
    assert.strictEqual(t.anzeige()[0], "Kamera fürs Gespräch");
    await t.takt(400, 15);
    assert.strictEqual(t.anzeige()[0], "🔒 Privat");
  },
  async "voice: the commands switch the camera"() {
    const t = await seite({ modus: "privat" });
    await t.takt(1500);
    assert.strictEqual(t.kamera.length, 0, "nothing new on the server");
    await t.befehl("waechter");
    assert.deepStrictEqual([t.kamera.length, t.anzeige()[0], t.beschriftung()], [1, "👁 Wächter", "Privat"]);
    await t.befehl("privat");
    assert.deepStrictEqual([t.anzeige()[0], t.ablauf], ["🔒 Privat", ["frei"]]);
    assert.deepStrictEqual(t.wechsel(), [["privat", "start"], ["waechter", "sprache"], ["privat", "sprache"]]);
  },
  async "voice: Privatmodus during a call takes the camera back at once"() {
    const t = await seite({ modus: "privat", ptz: {} });
    await t.anruf();
    t.w.JarvisLive.hoerer.bild("kamera");                              // the camera button of the call is on
    await t.befehl("privat");
    assert.deepStrictEqual([t.anzeige()[0], t.lage.tilt, t.bildGeschaltet], ["🔒 Privat", -324000, ["kamera"]]);
    await t.takt(400, 10);
    assert.strictEqual(t.anzeige()[0], "🔒 Privat", "not borrowed again in this call");
    await t.auflegen();
    await t.anruf();
    assert.strictEqual(t.anzeige()[0], "Kamera fürs Gespräch", "the next call borrows it again");
  },
  async "voice: Wächter an during a call stays after it"() {
    const t = await seite({ modus: "privat", ptz: {} });
    await t.anruf();
    await t.befehl("waechter");
    await t.auflegen();
    assert.deepStrictEqual([t.anzeige()[0], t.lage.tilt !== -324000], ["👁 Wächter", true]);
    t.rauschen = true;
    await t.runde(100);
    await t.runde(200);
    assert.ok(t.aufrufe.some((a) => a.pfad.endsWith("/bewegung")));
  },
  async "the button stores the state; without the server it only ever looks away"() {
    const t = await seite({ modus: "privat" });
    await t.knopf();
    await t.knopf();
    assert.deepStrictEqual(t.gesendet, ["waechter", "privat"]);
    t.serverWeg = true;
    await t.knopf();
    assert.deepStrictEqual([t.anzeige()[0], t.kamera.length], ["🔒 Privat", 1], "never watching without being stored");
    t.serverWeg = false;
    await t.knopf();
    t.serverWeg = true;
    await t.knopf();
    assert.strictEqual(t.anzeige()[0], "🔒 Privat");
    assert.ok(t.gesagt.pop().includes("trotzdem privat"));
  },
  async "the still waits until the camera is up"() {
    let offen;
    const t = await seite({ modus: "privat" });
    t.warteAufKamera = new Promise((r) => (offen = r));
    await t.anruf();
    const bild = t.w.JarvisWaechter.foto();
    assert.strictEqual(typeof bild.then, "function");
    offen();
    assert.strictEqual((await bild).bild, "data:image/jpeg;base64,FOTO");
  },
  async "a call that ends while the camera opens leaves it turned away"() {
    let offen;
    const t = await seite({ modus: "privat", ptz: {} });
    t.warteAufKamera = new Promise((r) => (offen = r));
    await t.anruf();
    await t.auflegen();
    offen();
    await warten();
    assert.deepStrictEqual([t.anzeige()[0], t.lage.tilt, t.ablauf.pop()], ["🔒 Privat", -324000, "frei"]);
    assert.ok(t.ptzSpuren.every((s) => s.gestoppt));
  },
  async "turning away that failed is tried again when the page is visible"() {
    const ptz = {};
    const t = await seite({ ptz, gemerkt: { "anwesenheit-kamera-laeuft": "geheim" } });
    ptz.fehler = true;
    await t.knopf();
    assert.deepStrictEqual(t.anzeige(), ["🔒 Privat · Kamera nicht weggedreht", true]);
    ptz.fehler = false;
    t.sichtbar(false);
    t.sichtbar(true);
    await warten();
    assert.deepStrictEqual([t.lage.tilt, t.anzeige()], [-324000, ["🔒 Privat", false]]);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(faelle)) {
    try { await fall(); console.log("ok " + name); }
    catch (e) { console.error("FEHLER " + name + ": " + e.stack); process.exitCode = 1; }
  }
  console.log(JSON.stringify(alle));
})();
