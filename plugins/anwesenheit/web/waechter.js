/* Anwesenheit plugin: room watcher for the Zentrale (only at the PC) and the Gemini Live page.
   1. Every N seconds a tiny 64x48 grey frame is compared with the previous one (motion).
   2. Only on motion: face-api finds a face and computes 128 numbers; /api/gesicht/erkennen compares them locally.
   3. The name (or nothing) goes to /api/plugin/anwesenheit/gesehen, which decides whether to greet.
   4. Motion as large as a person, twice within three rounds, opens a search of 20 s: a face is then looked for far more
      often, also while nothing moves. It ends with the first known face. If it ends with nothing but clearly unknown
      faces, the server is told so, once, and may ask who that is. Nothing is ever taught here.
   If the camera only delivers a black or frozen picture for 10 s (e.g. a virtual camera), the status line says so.
   The watcher itself sends no image. Only when you ask the chat what the camera sees, sinne.js takes ONE still here
   (JarvisWaechter.foto) for the local vision AI. Text only via textContent. */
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
  const w = { an: false, pause: false, strom: null, timer: null, alt: null, gesichtZuletzt: 0, bewegungGemeldet: 0, faceBereit: false, sekunden: 1,
    bild: "", totSeit: 0, ohneBild: false,     // picture of the last round, black or frozen since, warning shown
    gross: [], personZuletzt: 0, suche: null, sucheEnde: 0, sucht: false };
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

  // At most 12 facts: the server drops the rest
  function puls() {
    const v = ui.video, spur = spurJetzt();
    const bild = w.totSeit ? w.bild + " seit " + Math.round((Date.now() - w.totSeit) / 1000) + " s" : w.bild || "unbekannt";
    log("puls", { geraet: spur ? spur.label : undefined, bild,
      spur: spur ? spur.readyState + (spur.muted ? ", stumm" : "") : w.pause ? "pause" : "keine",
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
      status("wacht", true);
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
  function status(text, aktiv, warnung) {
    if (!ui) return;
    ui.text.textContent = ui.text.title = text;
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

  function sprechen(text) {
    if (!text) return;
    zeile("Begrüßung: " + text);
    if (window.JarvisLive && window.JarvisLive.aktiv()) return;      // Gemini Live is talking: do not talk over it
    if (!("speechSynthesis" in window)) return;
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
    if (!w.ohneBild) status("wacht", true);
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
    if (!f || w.pause) return;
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
    if (!w.an || w.pause) return;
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
    status("wacht", true);
    kamerasFuellen();
  }
  function kameraAus() {
    clearInterval(w.timer); w.timer = null; w.alt = null;
    w.bild = ""; w.totSeit = 0; w.ohneBild = false;
    w.gross = []; w.personZuletzt = 0; w.suche = null; w.sucheEnde = 0;
    if (w.strom) w.strom.getTracks().forEach((t) => t.stop());
    w.strom = null;
  }

  // One still of the running picture, for the question "can you see me?" in the chat. It opens no camera and keeps
  // nothing. Returns { bild } (JPEG data URL, at most 1280 wide) or { grund } (why there is no picture).
  function foto() {
    const v = ui && ui.video, spur = spurJetzt();
    const grund = !w.an ? "Der Raumwächter läuft auf dieser Seite nicht"
      : w.pause ? "Der Raumwächter ist pausiert, die Kamera ist frei"
      : !spur || spur.readyState !== "live" ? "Die Kamera läuft nicht"
      : w.ohneBild || spur.muted || v.paused || !v.videoWidth ? "Die Kamera liefert gerade kein Bild" : "";
    log("foto", { ok: !grund, grund: grund || undefined });
    if (grund) return { grund };
    const f = Math.min(1, 1280 / v.videoWidth), c = document.createElement("canvas");
    c.width = Math.round(v.videoWidth * f); c.height = Math.round(v.videoHeight * f);
    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
    return { bild: c.toDataURL("image/jpeg", 0.85) };
  }
  window.JarvisWaechter = { foto };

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
    const knopf = J.el("button", { class: "knopf klein" }, "Pause");
    const wahl = J.el("select", { class: "klein", title: "Kamera" });
    const video = J.el("video", { muted: true, playsinline: true, hidden: true });
    video.addEventListener("pause", () => log("video.angehalten", { versteckt: document.hidden }));
    box.append(text, wahl, knopf, video);
    if (platz) platz.appendChild(box); else kopf.insertBefore(box, document.getElementById("kosten"));
    knopf.addEventListener("click", async () => {
      w.pause = !w.pause;
      log("pause-knopf", { pause: w.pause });
      knopf.textContent = w.pause ? "Fortsetzen" : "Pause";
      if (w.pause) { kameraAus(); status("Pause (Kamera frei)", false); }
      else { try { await kameraAn(); } catch (e) { status("Kamera: " + (e.message || e.name), false); } }
    });
    wahl.addEventListener("change", async () => { localStorage.setItem("anwesenheit-kamera", wahl.value); if (!w.pause) { kameraAus(); await kameraAn(); } });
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
    log("start", { gesicht_an: !!s.gesicht_an, sekunden: w.sekunden, versteckt: document.hidden });
    if (!s.gesicht_an) { status("Gesichtserkennung unter Einstellungen → Sehen einschalten", false); return; }
    setInterval(puls, PULS);
    try { await kameraAn(); } catch (e) { status("Kamera: " + (e.message || e.name), false); }
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) status("Seite verdeckt: Browser drosselt die Prüfung", false);
      else if (w.ohneBild) status(KEIN_BILD, false, true);
      else if (!w.pause) status("wacht", true);
    });
  }

  // The Zentrale adds this script after the page has loaded, the Live page loads it with the page.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", los);
  else los();
})();
