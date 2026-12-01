/* Anwesenheit plugin: room watcher for the Zentrale (only at the PC) and the Gemini Live page.
   1. Every N seconds a tiny 64x48 grey frame is compared with the previous one (motion).
   2. Only on motion: face-api finds a face and computes 128 numbers; /api/gesicht/erkennen compares them locally.
   3. The name (or nothing) goes to /api/plugin/anwesenheit/gesehen, which decides whether to greet.
   4. Motion as large as a person, twice within three rounds, opens a search of 20 s: a face is then looked for far more
      often, also while nothing moves. It ends with the first known face. If it ends with nothing but clearly unknown
      faces, the server is told so, once, and may ask who that is. Nothing is ever taught here.
   If the camera only delivers a black or frozen picture for 10 s (e.g. a virtual camera), the status line says so.
   The watcher itself sends no image. Only when you ask the chat what the camera sees, sinne.js takes ONE still here
   (JarvisWaechter.foto) for the local vision AI. Text only via textContent.
   The camera has two states only the user sets (header button, or "Wächter an" / "Privatmodus" in the chat; the server
   keeps it over restarts): "privat" (turned away, nothing is watched) and "waechter" (looks into the room). A
   conversation (Gemini Live or the classic voice) borrows a private camera: it turns up, nothing is watched or
   reported, only the still for "can you see me?" works, and when the conversation is over it turns away again.
   Turning: if the camera can tilt (PTZ) and the browser may move it, the lens goes all the way down before the camera
   is released, and back afterwards.
   A WhatsApp call (plugin videoanruf) lends the camera to another program: JarvisWaechter.extern(true) turns it into
   the room, then releases it completely (state "extern"); extern(false) returns to what was before. */
"use strict";
(function () {
  const J = window.Jarvis;
  const API = "/api/plugin/anwesenheit/";
  const PULS = 10000;                    // ms between two "waechter.puls" entries of the diagnostic log
  const OHNE_BILD = 10000;               // ms of black or frozen picture until the status line says so
  const DUNKEL = 8;                      // mean grey value (0..255) below which a picture counts as black
  const KEIN_BILD = "Kamera liefert kein Bild – andere Kamera wählen";
  // Face detector: the larger input and the lower threshold find faces that are further away or half turned
  const DETEKTOR = { inputSize: 512, scoreThreshold: 0.35 };
  const BEWEGUNG = 0.02;                 // changed share of the picture that counts as motion
  const PERSON = 0.05;                   // … and as large as a person
  const SUCHE = 20000;                   // ms a face is searched for after a person was noticed
  const IN_SUCHE = 800;                  // ms between two face searches then …
  const SONST = 3000;                    // … and otherwise (only on motion)
  const RUHE = 30000;                    // ms without large motion: the next one is a new arrival
  const SUCHE_PAUSE = 60000;             // while large motion goes on: at most one search per this time
  // When an unmatched face may count as a stranger: surely a face, large enough to compare, and seen more than once
  const FREMD_SICHERHEIT = 0.6, FREMD_BREITE = 60, FREMD_MIN = 2;
  // Pan and tilt: ms the motors get before the camera is released, ms after a second try, ms at most altogether
  const PTZ_FAHRT = 1500, PTZ_NOCHMAL = 800, PTZ_GRENZE = 5000;
  const PTZ_HEIM = "anwesenheit-ptz-heim";           // where the camera looked before the pause, kept over a reload
  const PTZ_GEFRAGT = "anwesenheit-ptz-gefragt";     // camera the permission was asked for without getting an answer
  const PTZ_ZU = "anwesenheit-ptz-zu";               // camera confirmed turned away; removed whenever it is opened
  const PTZ_TIPP = { geht: "Privat: Kamera dreht sich weg",
    kann_nicht: "Privat: Kamera aus – Wegdrehen kann diese Kamera nicht, Privatmodus an der Kamera selbst",
    verboten: "Privat: Kamera aus – zum Wegdrehen fehlt die Berechtigung „Kamera schwenken und zoomen“",
    offen: "Privat: Kamera aus" };
  const PTZ_FRAGE = "Der Browser fragt gleich, ob Jarvis die Kamera bewegen darf. „Zulassen“: „Privat“ dreht die Kamera "
    + "weg. Nicht „Blockieren“ wählen – das sperrt die Kamera ganz.";
  const ZEICHEN = { privat: "🔒 Privat", waechter: "👁 Wächter", gespraech: "Kamera fürs Gespräch", extern: "📞 Kamera beim Anruf" };
  const MODUS_TAKT = 1500;               // ms between two looks at the state on the server (voice command)
  const GESPRAECH_TAKT = 400;            // ms between two looks whether a conversation runs
  const NACHLAUF = 2000;                 // ms without anything going on until a conversation counts as over
  const KLASSISCH_HOEREN = 10000;        // ms the classic microphone may wait for the first word
  const w = { an: false, strom: null, timer: null, alt: null, gesichtZuletzt: 0, bewegungGemeldet: 0, faceBereit: false, sekunden: 1,
    bild: "", totSeit: 0, ohneBild: false,     // picture of the last round, black or frozen since, warning shown
    gross: [], personZuletzt: 0, suche: null, sucheEnde: 0, sucht: false,
    ptz: null, lauf: 0,                        // track that may move the camera; counts the releases of the camera
    modus: "privat", nr: 0,                    // what the user set, and the number of that change on the server
    gespraech: null, entzogen: false,          // running conversation {seit, ruhig}; "privat" said during it
    extern: false,                             // lent to another program (WhatsApp call): turned up, then released
    ist: null, gemeldet: "", arbeit: null,     // state the camera is in, the last one logged, running change
    ptzFertig: null, fragt: false, gefahren: false, wecken: null,
    offen: false, zurueckOffen: false,         // turning away / back failed: tried again when the page is visible
    detail: "", abo: false, endeText: "", liveBild: null, zustand: "bereit" };
  let ui = null;

  // Diagnostic log: the one of the Gemini Live plugin (weckwort-log.js, daten/logs/weckwort.log), events "waechter.…".
  // That script may load after this one, so early entries wait. Never an image or a face descriptor.
  const spaeter = [];
  function log(e, d) {
    spaeter.push(["waechter." + e, d || {}]);
    if (spaeter.length > 50) spaeter.shift();
    if (window.JarvisWeckLog) spaeter.splice(0).forEach((x) => window.JarvisWeckLog.log(x[0], x[1]));
  }
  const leer = () => ({ runden: 0, verglichen: 0, bewegungen: 0, max: 0 });
  let z = leer(), helligkeit = 0;        // counted since the last pulse
  const seit = (t) => Math.round(performance.now() - t);
  const prozent = (anteil) => Math.round(anteil * 1000) / 10;
  const fehlerWerte = (e) => ({ name: e.name || "", text: e.message || String(e) });

  const spurJetzt = () => w.strom && w.strom.getVideoTracks()[0];
  // what the camera has to do now
  const soll = () => (w.extern ? "extern" : w.modus === "waechter" ? "waechter" : w.gespraech && !w.entzogen ? "gespraech" : "privat");
  const waechtGerade = () => w.ist === "waechter" && soll() === "waechter";

  // At most 12 facts: the server drops the rest
  function puls() {
    const v = ui.video, spur = spurJetzt();
    const bild = w.totSeit ? w.bild + " seit " + Math.round((Date.now() - w.totSeit) / 1000) + " s" : w.bild || "unbekannt";
    log("puls", { geraet: spur ? spur.label : undefined, bild,
      spur: spur ? spur.readyState + (spur.muted ? ", stumm" : "") : soll() === "privat" ? "privat" : "keine",
      runden: z.runden, verglichen: z.verglichen, max_prozent: prozent(z.max), bewegungen: z.bewegungen,
      helligkeit: w.bild ? helligkeit : undefined, pausiert: v.paused, bereit: v.readyState, breite: v.videoWidth,
      versteckt: document.hidden });
    z = leer();
  }

  // art: "ok", "schwarz", "starr" (pixel by pixel the same as before) or "kein Bild" (the video has no size)
  function bildMerken(art, jetzt) {
    w.bild = art;
    if (art === "ok") {
      w.totSeit = 0;
      if (!w.ohneBild) return;
      w.ohneBild = false;
      log("kamera.bild-wieder", { geraet: (spurJetzt() || {}).label });
      status("", true);
      return;
    }
    if (!w.totSeit) w.totSeit = jetzt;
    if (w.ohneBild || jetzt - w.totSeit < OHNE_BILD) return;
    w.ohneBild = true;
    log("kamera.kein-bild", { geraet: (spurJetzt() || {}).label, bild: art, helligkeit: art === "kein Bild" ? undefined : helligkeit });
    status(KEIN_BILD, false, true);
  }

  function zeile(text) {
    if (window.JarvisChat) return window.JarvisChat.hinweis(text);          // Zentrale
    const v = document.getElementById("verlauf");                           // Live page
    if (!v) return;
    const e = J.el("div", { class: "zeile werkzeug" }, text);
    v.appendChild(e); e.scrollIntoView({ block: "end" });
  }
  // The header always says which of the three states holds; text is what there is to add
  function status(text, aktiv, warnung) {
    if (!ui) return;
    w.detail = text;
    ui.text.textContent = ui.text.title = ZEICHEN[soll()] + (text ? " · " + text : "");
    ui.box.classList.toggle("aktiv", !!aktiv);
    ui.box.classList.toggle("warnung", !!warnung);
  }

  async function faceLaden() {
    if (w.faceBereit) return;
    const t = performance.now();
    log("face.laden");
    try {
      if (!window.faceapi) await new Promise((ok, nein) => { const s = document.createElement("script"); s.src = "/vendor/faceapi/face-api.js"; s.onload = ok; s.onerror = () => nein(new Error("face-api fehlt")); document.head.appendChild(s); });
      await faceapi.nets.tinyFaceDetector.loadFromUri("/vendor/faceapi");
      await faceapi.nets.faceLandmark68Net.loadFromUri("/vendor/faceapi");
      await faceapi.nets.faceRecognitionNet.loadFromUri("/vendor/faceapi");
    } catch (e) { log("face.fehler", Object.assign({ ms: seit(t) }, fehlerWerte(e))); throw e; }
    w.faceBereit = true;
    log("face.geladen", { ms: seit(t) });
  }

  // In the voice chosen in the header (Zentrale: kern/chat.js; Live page: Gemini's, else the local one of this PC). The
  // browser voice only as the last resort, with the reason in daten/logs/weckwort.log.
  async function sprechen(text) {
    if (!text) return;
    zeile("Begrüßung: " + text);
    const L = window.JarvisLive;
    if (L && L.aktiv()) return;      // Gemini Live is talking: do not talk over it
    try {
      if (window.JarvisStimme) return await window.JarvisStimme.sagen(text, { gewaehlt: true });
      if (L && L.ansage && await L.ansage(text)) return;             // Live page: no chat panel
      const r = await fetch("/api/stimme", { method: "POST", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Jarvis": "1" }, body: JSON.stringify({ text, ersatz: true }) });
      if (!r.ok) throw new Error("lokale Stimme: HTTP " + r.status);
      const audio = new Audio(URL.createObjectURL(await r.blob()));
      if (!(L && L.aktiv())) await audio.play();                     // a call may have started meanwhile
    } catch (e) { notnagel(text, e.message || String(e)); }
  }
  function notnagel(text, grund) {
    console.warn("Browser-Stimme als Notnagel: " + grund);
    if (window.JarvisWeckLog) window.JarvisWeckLog.log("stimme.notnagel", { grund });
    if (!("speechSynthesis" in window) || (window.JarvisLive && window.JarvisLive.aktiv())) return;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "de-DE";
    const stimme = speechSynthesis.getVoices().find((v) => /^de/i.test(v.lang));
    if (stimme) u.voice = stimme;
    speechSynthesis.speak(u);
  }

  const klein = document.createElement("canvas"); klein.width = 64; klein.height = 48;
  const kg = klein.getContext("2d", { willReadFrequently: true });

  function bewegt(video) {
    kg.drawImage(video, 0, 0, 64, 48);
    const d = kg.getImageData(0, 0, 64, 48).data, grau = new Uint8Array(64 * 48);
    let summe = 0;
    for (let i = 0; i < grau.length; i++) { grau[i] = (d[i * 4] * 3 + d[i * 4 + 1] * 6 + d[i * 4 + 2]) / 10; summe += grau[i]; }
    helligkeit = Math.round(summe / grau.length);
    const alt = w.alt; w.alt = grau;
    let geaendert = 0, gleich = !!alt;
    for (let i = 0; alt && i < grau.length; i++) {
      const x = Math.abs(grau[i] - alt[i]);
      if (x) gleich = false;
      if (x > 18) geaendert++;
    }
    // A real camera in a still room has no motion either, but its noise never leaves every pixel as it was
    bildMerken(helligkeit < DUNKEL ? "schwarz" : gleich ? "starr" : "ok", Date.now());
    if (!alt) return 0;
    z.verglichen++; z.max = Math.max(z.max, geaendert / grau.length);
    return geaendert / grau.length;          // changed share of the picture
  }

  // A single large change can be the light being switched on; a person keeps changing the picture
  function personPruefen(anteil, jetzt) {
    w.gross = w.gross.concat(anteil >= PERSON).slice(-3);
    if (anteil < PERSON || w.gross.filter(Boolean).length < 2) return;
    const ruhe = jetzt - w.personZuletzt, vorher = w.personZuletzt;
    w.personZuletzt = jetzt;
    if (w.suche || (ruhe <= RUHE && jetzt - w.sucheEnde < SUCHE_PAUSE)) return;
    w.suche = { start: jetzt, versuche: 0, gesichter: 0, fremd: 0, unsicher: 0 };
    w.gesichtZuletzt = 0;                    // look at once
    log("person.bemerkt", { anteil_prozent: prozent(anteil), ruhe_s: vorher ? Math.round(ruhe / 1000) : undefined });
    if (!w.ohneBild) status("Person bemerkt – suche Gesicht", true);
  }

  async function melden(name, unbekannt) {
    const r = await J.api(API + "gesehen", unbekannt ? { name: "", unbekannt: true } : { name });
    log("gesehen", { ok: !!r.ok, status: r._status, ankunft: r.ankunft, begruesst: !!r.sagen, frage: unbekannt || undefined, fehler: r.fehler });
    if (r.ok) sprechen(r.sagen);
  }

  async function sucheBeenden(name) {
    const s = w.suche;
    if (!s) return;
    w.suche = null; w.sucheEnde = Date.now();
    // Without a known face no name is ever said; the question only if the faces were clearly nobody known
    const fremd = !name && s.fremd >= FREMD_MIN && s.fremd > s.unsicher;
    log("person.suche-ende", { ergebnis: name ? "erkannt" : fremd ? "unbekannt" : s.gesichter ? "unsicher" : "kein Gesicht",
      name: name || undefined, versuche: s.versuche, gesichter: s.gesichter, fremd: s.fremd, unsicher: s.unsicher,
      dauer_s: Math.round((w.sucheEnde - s.start) / 1000) });
    if (name) return;
    if (!w.ohneBild) status("", true);
    if (fremd) await melden("", true);
  }

  async function gesichtSuchen(video) {
    await faceLaden();
    const s = w.suche, t = performance.now();
    const f = await faceapi.detectSingleFace(video, new faceapi.TinyFaceDetectorOptions(DETEKTOR)).withFaceLandmarks().withFaceDescriptor();
    const sicherheit = f && f.detection ? f.detection.score : 0;
    const breite = f && f.detection && f.detection.box ? Math.round(f.detection.box.width) : 0;
    log("gesicht.suche", { gefunden: !!f, ms: seit(t), sicherheit: f ? Math.round(sicherheit * 100) / 100 : undefined,
      breite_px: breite || undefined, in_suche: !!s });
    if (s) s.versuche++;
    if (!f || !waechtGerade()) return;
    if (s) s.gesichter++;
    const e = await J.api("/api/gesicht/erkennen", { deskriptor: Array.from(f.descriptor) });
    log("gesicht.erkennen", { ok: !!e.ok, status: e._status, name: e.name || "", abstand: e.abstand,
      winkel: e.winkel || undefined, fremd: e.fremd, fehler: e.fehler });
    if (!e.ok) { status("Gesichtserkennung aus", false); return; }
    if (s && !e.name) {
      if (e.fremd && sicherheit >= FREMD_SICHERHEIT && breite >= FREMD_BREITE) s.fremd++;
      else if (!e.fremd) s.unsicher++;
    }
    await melden(e.name || "");
    status(e.name ? "sieht " + e.name : "sieht jemanden", true);
    if (e.name) await sucheBeenden(e.name);
  }

  async function runde(video) {
    z.runden++;
    if (!w.an || !waechtGerade()) return;
    if (!video.videoWidth) return bildMerken("kein Bild", Date.now());
    const jetzt = Date.now();
    const anteil = bewegt(video);
    if (anteil > BEWEGUNG) {
      z.bewegungen++;
      if (jetzt - w.bewegungGemeldet > 10000) {
        w.bewegungGemeldet = jetzt;
        J.api(API + "bewegung", {}).then((r) => log("bewegung.gemeldet", { ok: !!r.ok, status: r._status, fehler: r.fehler }));
      }
    }
    personPruefen(anteil, jetzt);
    if (w.sucht) return;                     // one face search at a time
    try {
      if (w.suche && jetzt - w.suche.start >= SUCHE) await sucheBeenden();
      if (!w.suche && anteil <= BEWEGUNG) return;
      if (jetzt - w.gesichtZuletzt < (w.suche ? IN_SUCHE : SONST)) return;
      w.gesichtZuletzt = jetzt;
      w.sucht = true;
      try { await gesichtSuchen(video); } finally { w.sucht = false; }
    } catch (err) { log("fehler", fehlerWerte(err)); status("Fehler: " + (err.message || err.name), false); }
  }

  async function kameraAn() {
    const id = localStorage.getItem("anwesenheit-kamera") || "";
    const t = performance.now(), wahl = id ? "gespeichert" : "Standard";
    log("kamera.anfragen", { wahl, versteckt: document.hidden });
    const v = ui.video;
    try {
      w.strom = await navigator.mediaDevices.getUserMedia({ video: id ? { deviceId: { exact: id }, width: { ideal: 1280 }, height: { ideal: 720 } } : { width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false });
      v.srcObject = w.strom; await v.play();
    } catch (e) {
      log("kamera.fehler", Object.assign({ wahl, ms: seit(t) }, fehlerWerte(e)));
      kamerasMelden().catch(() => {});
      throw e;
    }
    const spur = w.strom.getVideoTracks()[0], s = spur.getSettings ? spur.getSettings() : {};
    log("kamera.start", { geraet: spur.label, breite: s.width, hoehe: s.height, bilder_s: s.frameRate, video_breite: v.videoWidth,
      video_hoehe: v.videoHeight, pausiert: v.paused, bereit: v.readyState, stumm: spur.muted, wahl, ms: seit(t) });
    try { if (s.deviceId) localStorage.setItem("anwesenheit-kamera-laeuft", s.deviceId); } catch (e) { /* only a convenience */ }
    // the camera can disappear or deliver nothing any more, e.g. when another program takes it over
    for (const [art, name] of [["ended", "kamera.spur-ende"], ["mute", "kamera.stumm"], ["unmute", "kamera.wieder-da"]])
      spur.addEventListener(art, () => log(name, { geraet: spur.label }));
    clearInterval(w.timer);
    w.timer = setInterval(() => runde(v), Math.max(500, w.sekunden * 1000));
    kamerasFuellen();
    w.gefahren = false; w.zurueckOffen = false;
    // beside the watcher, not before it
    w.ptzFertig = ptzStart(s.deviceId, w.lauf, true).catch((e) => log("ptz.fehler", fehlerWerte(e)));
  }
  function kameraAus() {
    clearInterval(w.timer); w.timer = null; w.alt = null;
    w.bild = ""; w.totSeit = 0; w.ohneBild = false;
    w.gross = []; w.personZuletzt = 0; w.suche = null; w.sucheEnde = 0;
    w.lauf++;
    w.ptzFertig = null; w.fragt = false;
    if (w.ptz) w.ptz.strom.getTracks().forEach((t) => t.stop());
    w.ptz = null;
    if (w.strom) w.strom.getTracks().forEach((t) => t.stop());
    w.strom = null;
  }

  const warte = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const merken = (k, v) => { try { if (v) localStorage.setItem(k, JSON.stringify(v)); else localStorage.removeItem(k); } catch (e) { /* only a convenience */ } };
  const gemerkt = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } };
  const kannKippen = (c) => !!(c.tilt && c.tilt.max > c.tilt.min);
  const imBereich = (bereich, wert) => Math.min(bereich.max, Math.max(bereich.min, wert || 0));

  // "granted", "prompt", "denied" or "" (the browser does not know the permission)
  async function recht(mitBewegen) {
    try { return (await navigator.permissions.query(mitBewegen ? { name: "camera", panTiltZoom: true } : { name: "camera" })).state; }
    catch (e) { return ""; }
  }

  // grund: why the camera cannot be turned away, "" if it can. Returns it.
  function ptzMelden(grund, werte) {
    ui.knopf.title = PTZ_TIPP[!grund ? "geht" : grund === "verboten" ? "verboten" : grund === "fehler" ? "offen" : "kann_nicht"];
    log("ptz", Object.assign({ kann: !grund, grund: grund || undefined }, werte));
    const heim = gemerkt(PTZ_HEIM);
    if (grund && heim && spurJetzt() && heim.id === spurJetzt().getSettings().deviceId)
      zeile("Raumwächter: Die Kamera zeigt noch weg und lässt sich nicht zurückdrehen – bitte an der Kamera zurückstellen.");
    return grund;
  }

  // Can the camera be tilted? Asks once for the permission and, with zurueck, turns a parked camera back.
  // It opens a second track of the same camera for that, so the watcher's own stream stays as it is.
  async function ptzStart(id, lauf, zurueck) {
    ui.knopf.title = PTZ_TIPP.offen;
    const md = navigator.mediaDevices;
    if (!id || !md.getSupportedConstraints || !md.getSupportedConstraints().tilt) return ptzMelden("browser");
    const vorher = await recht(true);
    if (lauf !== w.lauf) return;
    if (vorher !== "granted" && vorher !== "prompt") return ptzMelden(vorher ? "verboten" : "browser");
    if (vorher === "prompt") {
      const g = gemerkt(PTZ_GEFRAGT);
      if (g && g.id === id) return ptzMelden(g.grund);
      log("ptz.fragen");
      zeile(PTZ_FRAGE);
      w.fragt = true;                                     // "Privat" must not wait for the answer
    }
    let strom;
    try {
      strom = await md.getUserMedia({ video: { deviceId: { exact: id }, width: { ideal: 1280 }, height: { ideal: 720 }, pan: true, tilt: true, zoom: true }, audio: false });
    } catch (e) {
      log("ptz.fehler", Object.assign({ schritt: "oeffnen" }, fehlerWerte(e)));
      const grund = e.name === "NotAllowedError" ? "verboten" : "fehler";
      if (grund === "verboten" && await recht(true) === "prompt") merken(PTZ_GEFRAGT, { id, grund });     // closed unanswered
      if (await recht(false) === "denied") status("Kamera gesperrt – in den Website-Einstellungen „Kamera“ wieder erlauben", false, true);
      if (lauf === w.lauf) ptzMelden(grund);
      return grund;
    }
    let behalten = false;
    try {
      const spur = strom.getVideoTracks()[0];
      let c = {};
      for (let i = 0; i < 10 && lauf === w.lauf; i++) {                   // the ranges can arrive a moment later
        c = spur.getCapabilities ? spur.getCapabilities() : {};
        if (kannKippen(c)) break;
        await warte(100);
      }
      if (lauf !== w.lauf) return;                                        // released or another camera meanwhile
      w.fragt = false;
      if (!kannKippen(c)) {
        // no question appears if no camera at all can move, so it is not asked again for this one
        if (await recht(true) === "prompt") merken(PTZ_GEFRAGT, { id, grund: "kamera" });
        return ptzMelden("kamera");
      }
      let heim = gemerkt(PTZ_HEIM);
      // turned away without a saved place (or by the camera itself): back to the middle
      if (zurueck && !(heim && heim.id === id) && spur.getSettings().tilt <= c.tilt.min)
        heim = { id, tilt: 0, pan: spur.getSettings().pan };
      if (zurueck && heim && heim.id === id) {
        const ziel = { tilt: imBereich(c.tilt, heim.tilt) };
        if (c.pan) ziel.pan = imBereich(c.pan, heim.pan);
        try {
          await spur.applyConstraints({ advanced: [ziel] });
          merken(PTZ_HEIM);
          w.gefahren = true;
          log("ptz.zurueck", { ok: true, tilt: ziel.tilt, pan: ziel.pan });
        } catch (e) { w.zurueckOffen = true; log("ptz.fehler", Object.assign({ schritt: "zurueck" }, fehlerWerte(e))); }
        if (lauf !== w.lauf) return;
      }
      w.ptz = { id, strom, spur };
      behalten = true;
      const s = spur.getSettings();
      ptzMelden("", { tilt: s.tilt, tilt_min: c.tilt.min, tilt_max: c.tilt.max, pan: s.pan,
        pan_min: c.pan && c.pan.min, pan_max: c.pan && c.pan.max });
    } finally { if (!behalten) strom.getTracks().forEach((t) => t.stop()); }
  }

  // Privacy: lens all the way down, pan to the middle. True if the camera reports that it arrived.
  async function wegdrehen(p) {
    const t = performance.now();
    let ziel;
    try {
      const c = p.spur.getCapabilities(), s = p.spur.getSettings();
      ziel = { tilt: c.tilt.min };
      if (c.pan) ziel.pan = imBereich(c.pan, 0);
      // Saved before the first command. A camera that already looks down keeps the place saved before, else the middle.
      const alt = gemerkt(PTZ_HEIM);
      if (s.tilt > c.tilt.min || !(alt && alt.id === p.id))
        merken(PTZ_HEIM, { id: p.id, tilt: imBereich(c.tilt, s.tilt > c.tilt.min ? s.tilt : 0), pan: c.pan ? imBereich(c.pan, s.pan) : 0 });
      let ist, da = false, versuche = 0;
      while (!da && versuche < 2) {
        await p.spur.applyConstraints({ advanced: [ziel] });
        await warte(versuche++ ? PTZ_NOCHMAL : PTZ_FAHRT);
        ist = p.spur.getSettings().tilt;
        da = ist === undefined || Math.abs(ist - ziel.tilt) <= (c.tilt.step || 0);
      }
      log("ptz.weg", { ok: da, tilt_ziel: ziel.tilt, tilt: ist, pan: ziel.pan, versuche, ms: seit(t) });
      return da;
    } catch (e) {
      log("ptz.fehler", Object.assign({ schritt: "weg" }, fehlerWerte(e)));
      // a hidden page may not move the camera; one that already looks down is private all the same
      try { return !!ziel && p.spur.getSettings().tilt === ziel.tilt; } catch (x) { return false; }
    }
  }

  const kameraId = () => localStorage.getItem("anwesenheit-kamera") || localStorage.getItem("anwesenheit-kamera-laeuft") || "";

  // Into the private state: the camera is released in every case, also if turning it away fails or never ends
  async function parken() {
    clearInterval(w.timer); w.timer = null;
    let zuDrehen = false;
    if (!w.strom) {
      // Nothing is open. Only a camera that may still look into the room is opened, to turn it away: after a start of
      // the page in the middle of a conversation, or when turning it away failed. Never asks for the permission.
      const id = kameraId(), zu = gemerkt(PTZ_ZU);
      if (!id || (zu && zu.id === id) || await recht(true) !== "granted" || soll() !== "privat") return status("", false);
      status("Kamera dreht sich weg …", false);
      const grund = await Promise.race([ptzStart(id, w.lauf, false), warte(PTZ_GRENZE).then(() => "zeit")]);
      zuDrehen = grund === "fehler" || grund === "zeit";    // worth another try
      if (grund === "kamera") merken(PTZ_ZU, { id });       // cannot tilt: not opened at every start
    } else if (w.ptzFertig && !w.fragt) {
      await Promise.race([w.ptzFertig, warte(PTZ_GRENZE)]);       // the check of a camera just opened
    }
    const p = w.ptz;
    let weg = false;
    if (p) {
      status("Kamera dreht sich weg …", false);
      ui.knopf.disabled = true;
      weg = await Promise.race([wegdrehen(p), warte(PTZ_GRENZE).then(() => false)]);
      ui.knopf.disabled = false;
      if (weg) merken(PTZ_ZU, { id: p.id });
    }
    kameraAus();
    if (p) ui.knopf.title = weg ? "Wächter an: Kamera dreht sich zurück" : "";
    w.offen = (!!p || zuDrehen) && !weg;
    log("privat", { weggedreht: weg, kann: !!p });
    if (w.offen) status("Kamera nicht weggedreht", false, true);
    else status("", false);
  }

  // Into "waechter" or "gespraech": the camera opens (if it is not open yet) and turns back into the room
  async function schauen(ziel) {
    w.offen = false;
    merken(PTZ_ZU);
    if (!w.strom) {
      status("Kamera startet …", false);
      const privat = new Promise((ok) => (w.wecken = ok));
      try { await kameraAn(); } catch (e) { status("Kamera: " + (e.message || e.name), false, true); return; }
      w.ist = ziel;                                        // watching starts with the picture
      status("", true);
      // not longer than until "Privat" is wanted again; the permission question may stay open for ever
      await Promise.race([w.ptzFertig, privat, warte(PTZ_GRENZE)]);
      if (w.gefahren && soll() !== "privat") await Promise.race([warte(PTZ_FAHRT), privat]);
      w.wecken = null;
    } else status("", true);
  }

  // Into "extern": the lens turns into the room first (a private camera looks down), then the camera is released, so
  // that another program can open it. Nothing is watched in between.
  async function freigeben() {
    if (!w.strom) await schauen("extern");
    kameraAus();
    log("extern", { frei: true });
    status("", false);
  }

  // One change of the camera at a time, until it is in the wanted state
  async function arbeiten() {
    while (w.ist !== soll()) {
      const ziel = soll();
      try {
        if (ziel === "privat") await parken();
        else if (ziel === "extern") await freigeben();
        else await schauen(ziel);
      } finally { w.ist = ziel; }
    }
  }
  // grund: why the wanted state may have changed; for the diagnostic log
  function abgleichen(grund, mehr) {
    const nach = soll();
    ui.knopf.textContent = nach === "privat" ? "Wächter an" : "Privat";
    if (nach !== w.gemeldet) {
      log("zustand", Object.assign({ von: w.gemeldet || undefined, nach, grund, modus: w.modus }, mehr));
      w.gemeldet = nach;
      status(w.detail && w.ist === nach ? w.detail : "", nach !== "privat");
    }
    if (nach === "privat" && w.wecken) w.wecken();
    if (!w.arbeit && w.ist !== nach)
      w.arbeit = arbeiten().catch((e) => log("fehler", fehlerWerte(e))).finally(() => {
        w.arbeit = null;
        if (w.ist !== soll()) return abgleichen();         // switched while the last step was ending
      });
    return w.arbeit || Promise.resolve();
  }

  // The user switched: by the header button, or by voice or chat (the server tells)
  function setzen(modus, grund) {
    w.modus = modus === "waechter" ? "waechter" : "privat";
    w.entzogen = w.modus === "privat";                     // also ends the loan of a running conversation
    const L = window.JarvisLive;
    if (w.entzogen && w.liveBild === "kamera" && L && L.aktiv()) L.bildUmschalten("kamera");   // nothing to Google
    return abgleichen(grund);
  }

  async function modusLesen() {
    const r = await J.api(API + "modus");
    if (!r.ok || !(r.nr > w.nr)) return;
    w.nr = r.nr;
    await setzen(r.modus, r.grund || "server");
  }

  // ------------------------------------------------------------------ conversations borrow the camera
  function gespraechBeginnt(art) {
    if (w.gespraech) { w.gespraech.ruhig = 0; return; }
    w.gespraech = { seit: Date.now(), ruhig: 0 };
    w.entzogen = false; w.endeText = "";
    abgleichen("gespraech-beginn", { art });
  }
  // A conversation starts with a Live call or when the classic microphone is asked to listen (wake word, button). It
  // lasts while anything of it goes on, and a moment longer (a local voice may take over from Live).
  function gespraechPruefen() {
    const L = window.JarvisLive, K = J.klassisch, C = window.JarvisChat;
    if (L && L.on && !w.abo) {
      w.abo = true;
      L.on("ende", (e) => (w.endeText = String((e && e.text) || "").slice(0, 80)));
      L.on("bild", (art) => (w.liveBild = art));
    }
    if (K && K.zuhoeren && !K.waechter) {
      const hoeren = K.zuhoeren;
      K.waechter = true;
      K.zuhoeren = function () { gespraechBeginnt("klassisch"); return hoeren.apply(this, arguments); };
    }
    if (L && L.aktiv()) return gespraechBeginnt("live");
    const g = w.gespraech;
    if (!g) return;
    const jetzt = Date.now();
    const hoert = !!(K && K.hoert && K.hoert());
    // "hoeren" without an open microphone is a state nobody ended
    const taetig = !!(C && C.laeuft && C.laeuft()) || ["denken", "sprechen"].includes(w.zustand)
      || (w.zustand === "hoeren" && hoert);
    if (taetig) g.seit = jetzt;
    if (taetig || (hoert && jetzt - g.seit < KLASSISCH_HOEREN)) { g.ruhig = 0; return; }
    if (!g.ruhig) g.ruhig = jetzt;
    if (jetzt - g.ruhig < NACHLAUF) return;
    w.gespraech = null; w.entzogen = false;
    abgleichen("gespraech-ende", { ende: w.endeText || undefined });
  }

  // One still of the running picture, for the question "can you see me?" in the chat. It opens no camera and keeps
  // nothing. Returns { bild } (JPEG data URL, at most 1280 wide) or { grund } (why there is no picture).
  // While the camera is still turning up (a conversation just started) the answer is a promise.
  function foto() {
    if (w.an && w.arbeit && soll() !== "privat") return w.arbeit.then(foto);
    const v = ui && ui.video, spur = spurJetzt();
    const grund = !w.an ? "Der Raumwächter läuft auf dieser Seite nicht"
      : soll() === "privat" ? "Der Raumwächter ist im Privatmodus, die Kamera schaut nicht"
      : !spur || spur.readyState !== "live" ? "Die Kamera läuft nicht"
      : w.ohneBild || spur.muted || v.paused || !v.videoWidth ? "Die Kamera liefert gerade kein Bild" : "";
    log("foto", { ok: !grund, grund: grund || undefined });
    if (grund) return { grund };
    const f = Math.min(1, 1280 / v.videoWidth), c = document.createElement("canvas");
    c.width = Math.round(v.videoWidth * f); c.height = Math.round(v.videoHeight * f);
    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
    return { bild: c.toDataURL("image/jpeg", 0.85) };
  }
  // Lends the camera to another program (an: true) or takes it back (false). Resolves once the camera is in that state:
  // {frei: true} means no stream of this page holds it any more. Without a running watcher there is nothing to release.
  async function extern(an) {
    if (!w.an) return { frei: true };
    w.extern = !!an;
    await abgleichen(an ? "extern-beginn" : "extern-ende");
    while (w.arbeit) await w.arbeit;
    return { frei: !w.strom };
  }
  window.JarvisWaechter = { foto, extern };

  // Lists the cameras of the browser in the diagnostic log and returns them
  async function kamerasMelden() {
    const geraete = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
    log("kamera.liste", { anzahl: geraete.length, geraete: geraete.map((d) => d.label || "(ohne Namen)").join(" | ") });
    return geraete;
  }

  async function kamerasFuellen() {
    const geraete = await kamerasMelden();
    const gewaehlt = localStorage.getItem("anwesenheit-kamera") || "";
    ui.wahl.replaceChildren(J.el("option", { value: "" }, "Standard-Kamera"));
    const virtuell = (d) => Number(/virtual/i.test(d.label));        // virtual cameras last: often without a picture
    [...geraete].sort((a, b) => virtuell(a) - virtuell(b))
      .forEach((d, i) => { const o = J.el("option", { value: d.deviceId }, d.label || "Kamera " + (i + 1)); if (d.deviceId === gewaehlt) o.selected = true; ui.wahl.appendChild(o); });
  }

  function aufbauen() {
    const platz = document.querySelector(".zentrale > .oben > .waechter-platz");     // the Zentrale keeps a place free
    const kopf = platz || document.querySelector(".live > .kopf");
    if (!kopf) return null;
    document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/anwesenheit/web/waechter.css" }));
    const box = J.el("span", { class: "waechter" });
    const text = J.el("span", {}, "Raumwächter");
    const knopf = J.el("button", { class: "knopf klein", title: PTZ_TIPP.offen }, "Wächter an");
    const wahl = J.el("select", { class: "klein", title: "Kamera" });
    const video = J.el("video", { muted: true, playsinline: true, hidden: true });
    video.addEventListener("pause", () => log("video.angehalten", { versteckt: document.hidden }));
    box.append(text, wahl, knopf, video);
    if (platz) platz.appendChild(box); else kopf.insertBefore(box, document.getElementById("kosten"));
    knopf.addEventListener("click", async () => {
      const ziel = soll() === "privat" ? "waechter" : "privat";
      log("knopf", { ziel });
      // looking away happens at once; looking into the room only once the server has stored it
      const fertig = ziel === "privat" ? setzen(ziel, "knopf") : null;
      const r = await J.api(API + "modus", { modus: ziel });
      if (r.ok) w.nr = r.nr;
      else {
        log("modus.fehler", { status: r._status, fehler: r.fehler });
        zeile("Raumwächter: " + (r.fehler || "Jarvis ist nicht erreichbar") + (ziel === "privat"
          ? " – die Kamera ist trotzdem privat, nach einem Neuladen aber wieder wie vorher." : ""));
      }
      await (fertig || (r.ok ? setzen(ziel, "knopf") : null));
    });
    wahl.addEventListener("change", async () => {
      localStorage.setItem("anwesenheit-kamera", wahl.value);
      if (soll() === "privat") return;
      await w.arbeit;
      kameraAus(); w.ist = null;
      await abgleichen("kamerawahl");
    });
    return { box, text, knopf, wahl, video };
  }

  async function los() {
    const s = await J.api(API + "status");
    if (!s.ok || !s.an) return;                        // plugin off or watcher disabled: stay invisible
    // The Zentrale is also the phone app: there the watcher must not switch on the phone's camera unasked.
    if (document.body.classList.contains("zentrale") && (await J.api("/api/status")).geraet) return;
    ui = aufbauen();
    if (!ui) return;
    w.an = true; w.sekunden = s.sekunden || 1;
    w.modus = s.modus === "waechter" ? "waechter" : "privat"; w.nr = s.nr || 0;
    log("start", { gesicht_an: !!s.gesicht_an, sekunden: w.sekunden, versteckt: document.hidden, modus: w.modus });
    if (!s.gesicht_an) {
      ui.knopf.disabled = true;
      w.modus = "privat";
      status("Gesichtserkennung unter Einstellungen → Sehen einschalten", false);
      return;
    }
    setInterval(puls, PULS);
    window.addEventListener("jarvis-zustand", (e) => (w.zustand = (e.detail || {}).zustand || "bereit"));
    setInterval(modusLesen, MODUS_TAKT);
    setInterval(gespraechPruefen, GESPRAECH_TAKT);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) { if (waechtGerade()) status("Seite verdeckt: Browser drosselt die Prüfung", false); return; }
      if ((w.offen && soll() === "privat") || (w.zurueckOffen && soll() !== "privat")) {    // moving it failed: again
        if (w.arbeit) return;
        if (w.strom) kameraAus();
        w.ist = null;
        abgleichen("seite-sichtbar");
      } else if (w.ohneBild) status(KEIN_BILD, false, true);
      else if (waechtGerade()) status("", true);
    });
    await abgleichen("start");
  }

  // The Zentrale adds this script after the page has loaded, the Live page loads it with the page.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", los);
  else los();
})();
