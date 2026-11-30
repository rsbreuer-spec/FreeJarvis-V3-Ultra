/* Run by test_anwesenheit.py with node: what the room watcher (waechter.js) writes into the diagnostic log, from the
   start of the camera to Jarvis' answer after a face, what it shows when the camera has no picture, and how it searches
   for a face after it noticed a person, and how Pause turns a camera that can tilt away (privacy). The last line of the output are all entries as JSON, so that the Python test
   can send them through the server's log_zeile. */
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
    gemerkt: Object.assign({}, opt.gemerkt), gesagt: [], kamera: [], fahrten: [], ablauf: [], spaet: [], ptzSpuren: [] };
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
  const dok = {};
  const spurHoerer = {};
  t.spur = { label: "EMEET STUDIO Virtual Camera", readyState: "live", muted: false, stop() { t.ablauf.push("frei"); },
    getSettings: () => ({ width: 640, height: 480, frameRate: 30, deviceId: "geheim" }),
    addEventListener: (n, f) => (spurHoerer[n] = f) };
  t.spurEreignis = (n) => spurHoerer[n]();
  const antworten = Object.assign({
    "/api/plugin/anwesenheit/status": { ok: true, an: true, gesicht_an: true, sekunden: 1 },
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
    Jarvis: { api: async (pfad, daten) => { t.aufrufe.push({ pfad, daten }); return antworten[pfad]; }, el: element },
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
  w.JarvisChat = { hinweis: (text) => t.gesagt.push(text) };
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
  });
  return t;
}

const faelle = {
  async "camera start"() {
    const t = await seite();
    assert.deepStrictEqual(t.namen(), ["waechter.start", "waechter.kamera.anfragen", "waechter.kamera.start", "waechter.ptz",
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
    assert.deepStrictEqual(t.anzeige(), ["wacht", false]);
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
    assert.deepStrictEqual(t.anzeige(), ["wacht", false]);
    await t.runde(100, 4);
    const hinweis = ["Kamera liefert kein Bild – andere Kamera wählen", true];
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
    assert.deepStrictEqual(t.anzeige(), ["Pause (Kamera frei)", false]);
    const p = await t.puls();
    assert.deepStrictEqual([p.spur, p.bild, p.geraet], ["pause", "unbekannt", undefined]);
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
    const namen = t.namen().slice(5);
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
    assert.deepStrictEqual(t.anzeige(), ["Person bemerkt – suche Gesicht", false]);
    assert.deepStrictEqual(gesehen(t), [], "no face yet, nothing said");
    await t.runde(100, 5);                                              // searches go on although nothing moves
    assert.ok(wieOft(t, "waechter.gesicht.suche") >= 6);
    t.gesicht = gesichtMit(0.55);
    await t.runde(100);
    assert.deepStrictEqual(gesehen(t), [{ name: "Ralph" }]);
    assert.deepStrictEqual(t.gesagt, ["Begrüßung: Guten Abend, Ralph."]);
    const ende = t.eintrag("waechter.person.suche-ende");
    assert.deepStrictEqual([ende.ergebnis, ende.name, ende.gesichter, ende.dauer_s], ["erkannt", "Ralph", 1, 6]);
    assert.deepStrictEqual(t.anzeige(), ["sieht Ralph", false]);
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
    assert.deepStrictEqual([gesehen(t), t.gesagt, t.anzeige()[0]], [[], [], "wacht"]);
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
    assert.ok(t.eintrag("waechter.foto").grund.includes("pausiert"));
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
    assert.strictEqual(t.titel(), "Pause: Kamera dreht sich weg");
    assert.deepStrictEqual([t.fahrten, t.gesagt], [[], []], "nothing moves and nothing is asked at the start");
    await t.knopf();
    assert.deepStrictEqual(t.fahrten, [{ tilt: -324000, pan: 0 }]);
    assert.deepStrictEqual(t.ablauf, ["fahrt", "frei"], "first turned away, then released");
    assert.strictEqual(t.ptzSpuren[0].gestoppt, true);
    assert.deepStrictEqual(t.anzeige(), ["Pause (Kamera weggedreht)", false]);
    assert.strictEqual(t.titel(), "Fortsetzen: Kamera dreht sich zurück");
    assert.deepStrictEqual(t.eintrag("waechter.ptz.weg"),
      { ok: true, tilt_ziel: -324000, tilt: -324000, pan: 0, versuche: 1, ms: 3 });
    await t.knopf();
    assert.deepStrictEqual(t.fahrten[1], { tilt: 3600, pan: 7200 });
    assert.deepStrictEqual(t.eintrag("waechter.ptz.zurueck"), { ok: true, tilt: 3600, pan: 7200 });
    assert.deepStrictEqual([t.gemerkt["anwesenheit-ptz-heim"], t.titel(), t.anzeige()[0]],
      [undefined, "Pause: Kamera dreht sich weg", "wacht"]);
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
    await t.knopf();
    await t.knopf();
    assert.deepStrictEqual(t.fahrten[1], { tilt: 0, pan: 3600 });
  },
  async "privacy: a camera that cannot tilt is paused as before"() {
    const t = await seite({ ptz: { caps: { zoom: { min: 100, max: 150, step: 1 } } } });
    assert.deepStrictEqual(t.eintrag("waechter.ptz"), { kann: false, grund: "kamera" });
    assert.strictEqual(t.titel(), "Pause: Kamera aus – Wegdrehen kann diese Kamera nicht, Privatmodus an der Kamera selbst");
    assert.strictEqual(t.ptzSpuren[0].gestoppt, true);
    await t.knopf();
    assert.deepStrictEqual([t.fahrten, t.anzeige()], [[], ["Pause (Kamera frei)", false]]);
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
    assert.deepStrictEqual([t.fahrten, t.anzeige()], [[], ["Pause (Kamera frei)", false]]);
    await t.knopf();
    assert.deepStrictEqual([t.gesagt.length, frage(t)], [1, 1], "not asked again");
    const u = await seite({ ptz: { recht: "prompt", antwort: "schliessen" }, gemerkt: t.gemerkt });
    assert.deepStrictEqual([u.gesagt, frage(u)], [[], 0], "also not after a reload");
  },
  async "privacy: allowed at the question"() {
    const t = await seite({ ptz: { recht: "prompt", antwort: "zulassen" } });
    assert.strictEqual(t.eintrag("waechter.ptz").kann, true);
    await t.knopf();
    assert.strictEqual(t.anzeige()[0], "Pause (Kamera weggedreht)");
  },
  async "privacy: blocked or refused before"() {
    const t = await seite({ ptz: { recht: "prompt", antwort: "blockieren" } });
    assert.deepStrictEqual(t.anzeige(), ["Kamera gesperrt – in den Website-Einstellungen „Kamera“ wieder erlauben", true]);
    assert.strictEqual(t.eintrag("waechter.ptz").grund, "verboten");
    const u = await seite({ ptz: { recht: "denied" } });
    assert.deepStrictEqual([u.eintrag("waechter.ptz").grund, u.kamera.length, u.gesagt], ["verboten", 1, []]);
    await u.knopf();
    assert.deepStrictEqual(u.anzeige(), ["Pause (Kamera frei)", false]);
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
    assert.deepStrictEqual(t.anzeige(), ["Pause (Kamera frei) – Wegdrehen hat nicht geklappt", true]);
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
    assert.deepStrictEqual([t.ablauf, t.anzeige()[0]], [["fahrt"], "Pause – Kamera dreht sich weg …"]);
    assert.strictEqual(knopf.disabled, true);
    t.spaet.forEach((f) => f());
    await warten();
    assert.deepStrictEqual([t.ablauf, t.anzeige()[1], knopf.disabled], [["fahrt", "frei"], true, false]);
  },
  async "privacy: paused while the question is still open"() {
    let antworten;
    const t = await seite({ ptz: { recht: "prompt", antwort: "zulassen", warten: new Promise((r) => (antworten = r)) } });
    await t.knopf();
    assert.deepStrictEqual(t.anzeige(), ["Pause (Kamera frei)", false]);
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
    await t.knopf();                                                    // and pause again
    t.ablauf.length = 0;
    offen();
    await warten();
    assert.deepStrictEqual([t.ablauf, t.anzeige()[0]], [["frei"], "Pause (Kamera frei)"], "released, still turned away");
    assert.ok(t.gemerkt["anwesenheit-ptz-heim"], "turned back at the next resume");
  },
  async "log loaded after the watcher, or not at all"() {
    const t = await seite({ ohneLog: true });                           // works without the Gemini Live plugin
    await t.runde(100);
    assert.strictEqual(t.eintraege.length, 0);
    t.w.JarvisWeckLog = t.schreiber;
    await t.puls();
    assert.deepStrictEqual(t.namen(), ["waechter.start", "waechter.kamera.anfragen", "waechter.kamera.start",
      "waechter.ptz", "waechter.kamera.liste", "waechter.puls"]);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(faelle)) {
    try { await fall(); console.log("ok " + name); }
    catch (e) { console.error("FEHLER " + name + ": " + e.stack); process.exitCode = 1; }
  }
  console.log(JSON.stringify(alle));
})();
