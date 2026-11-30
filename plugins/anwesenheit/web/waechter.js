/* Anwesenheit plugin: room watcher for the Zentrale (only at the PC) and the Gemini Live page.
   1. Every N seconds a tiny 64x48 grey frame is compared with the previous one (motion).
   2. Only on motion: face-api finds a face and computes 128 numbers; /api/gesicht/erkennen compares them locally.
   3. The name (or nothing) goes to /api/plugin/anwesenheit/gesehen, which decides whether to greet.
   No image ever leaves the browser. Text only via textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  const API = "/api/plugin/anwesenheit/";
  const w = { an: false, pause: false, strom: null, timer: null, alt: null, gesichtZuletzt: 0, bewegungGemeldet: 0, faceBereit: false, sekunden: 1 };
  let ui = null;

  function zeile(text) {
    if (window.JarvisChat) return window.JarvisChat.hinweis(text);          // Zentrale
    const v = document.getElementById("verlauf");                           // Live page
    if (!v) return;
    const e = J.el("div", { class: "zeile werkzeug" }, text);
    v.appendChild(e); e.scrollIntoView({ block: "end" });
  }
  function status(text, aktiv) { if (ui) { ui.text.textContent = ui.text.title = text; ui.box.classList.toggle("aktiv", !!aktiv); } }

  async function faceLaden() {
    if (w.faceBereit) return;
    if (!window.faceapi) await new Promise((ok, nein) => { const s = document.createElement("script"); s.src = "/vendor/faceapi/face-api.js"; s.onload = ok; s.onerror = () => nein(new Error("face-api fehlt")); document.head.appendChild(s); });
    await faceapi.nets.tinyFaceDetector.loadFromUri("/vendor/faceapi");
    await faceapi.nets.faceLandmark68Net.loadFromUri("/vendor/faceapi");
    await faceapi.nets.faceRecognitionNet.loadFromUri("/vendor/faceapi");
    w.faceBereit = true;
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
    for (let i = 0; i < grau.length; i++) grau[i] = (d[i * 4] * 3 + d[i * 4 + 1] * 6 + d[i * 4 + 2]) / 10;
    const alt = w.alt; w.alt = grau;
    if (!alt) return false;
    let geaendert = 0;
    for (let i = 0; i < grau.length; i++) if (Math.abs(grau[i] - alt[i]) > 18) geaendert++;
    return geaendert > grau.length * 0.02;
  }

  async function runde(video) {
    if (!w.an || w.pause || !video.videoWidth) return;
    const jetzt = Date.now();
    if (!bewegt(video)) return;
    if (jetzt - w.bewegungGemeldet > 10000) { w.bewegungGemeldet = jetzt; J.api(API + "bewegung", {}); }
    if (jetzt - w.gesichtZuletzt < 3000) return;
    w.gesichtZuletzt = jetzt;
    try {
      await faceLaden();
      const f = await faceapi.detectSingleFace(video, new faceapi.TinyFaceDetectorOptions({ inputSize: 320 })).withFaceLandmarks().withFaceDescriptor();
      if (!f) return;
      const e = await J.api("/api/gesicht/erkennen", { deskriptor: Array.from(f.descriptor) });
      if (!e.ok) { status("Gesichtserkennung aus", false); return; }
      const r = await J.api(API + "gesehen", { name: e.name || "" });
      if (r.ok) sprechen(r.sagen);
      status(e.name ? "sieht " + e.name : "sieht jemanden", true);
    } catch (err) { status("Fehler: " + (err.message || err.name), false); }
  }

  async function kameraAn() {
    const id = localStorage.getItem("anwesenheit-kamera") || "";
    w.strom = await navigator.mediaDevices.getUserMedia({ video: id ? { deviceId: { exact: id }, width: { ideal: 640 } } : { width: { ideal: 640 } }, audio: false });
    const v = ui.video; v.srcObject = w.strom; await v.play();
    clearInterval(w.timer);
    w.timer = setInterval(() => runde(v), Math.max(500, w.sekunden * 1000));
    status("wacht", true);
    kamerasFuellen();
  }
  function kameraAus() {
    clearInterval(w.timer); w.timer = null; w.alt = null;
    if (w.strom) w.strom.getTracks().forEach((t) => t.stop());
    w.strom = null;
  }

  async function kamerasFuellen() {
    const geraete = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
    const gewaehlt = localStorage.getItem("anwesenheit-kamera") || "";
    ui.wahl.replaceChildren(J.el("option", { value: "" }, "Standard-Kamera"));
    geraete.forEach((d, i) => { const o = J.el("option", { value: d.deviceId }, d.label || "Kamera " + (i + 1)); if (d.deviceId === gewaehlt) o.selected = true; ui.wahl.appendChild(o); });
  }

  function aufbauen() {
    const zentrale = document.querySelector(".zentrale > .oben");
    const kopf = zentrale || document.querySelector(".live > .kopf");
    if (!kopf) return null;
    document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/anwesenheit/web/waechter.css" }));
    const box = J.el("span", { class: "waechter" });
    const text = J.el("span", {}, "Raumwächter");
    const knopf = J.el("button", { class: "knopf klein" }, "Pause");
    const wahl = J.el("select", { class: "klein", title: "Kamera" });
    const video = J.el("video", { muted: true, playsinline: true, hidden: true });
    box.append(text, wahl, knopf, video);
    kopf.insertBefore(box, zentrale ? kopf.querySelector(".werkzeuge") : document.getElementById("kosten"));
    knopf.addEventListener("click", async () => {
      w.pause = !w.pause;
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
    if (!s.gesicht_an) { status("Gesichtserkennung unter Einstellungen → Sehen einschalten", false); return; }
    try { await kameraAn(); } catch (e) { status("Kamera: " + (e.message || e.name), false); }
    document.addEventListener("visibilitychange", () => { if (document.hidden) status("Seite verdeckt: Browser drosselt die Prüfung", false); else if (!w.pause) status("wacht", true); });
  }

  // The Zentrale adds this script after the page has loaded, the Live page loads it with the page.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", los);
  else los();
})();
