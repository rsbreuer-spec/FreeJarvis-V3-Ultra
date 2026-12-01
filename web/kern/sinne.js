/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Sinne in der Chat-Seite: Kamera, Bildschirm, Objekte, Gesicht, Gesten, Twitch, Fakten, Diagramme.
   Regeln: Ein Foto nur auf Klick (keine Dauerüberwachung), Kamera danach sofort aus. Einzige Ausnahme: Fragst du die
   lokale Chat-KI, was die Kamera sieht, holt sie EIN Bild vom laufenden Raumwächter. Alles Text per textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const C = () => window.JarvisChat;
  let werte = {};

  function anhaengen(el) { const n = $("nachrichten"); n.appendChild(el); n.scrollTop = n.scrollHeight; }

  // ---------- Ein Foto aufnehmen (Kamera oder Bildschirm), danach Strom sofort beenden
  async function foto(quelle) {
    const strom = quelle === "bildschirm"
      ? await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false })
      : await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 } }, audio: false });
    try {
      const v = document.createElement("video");
      v.muted = true; v.playsInline = true; v.srcObject = strom;
      await v.play();
      await new Promise((r) => setTimeout(r, quelle === "kamera" ? 600 : 200));   // Kamera braucht kurz für die Belichtung
      const f = Math.min(1, 1280 / (v.videoWidth || 1280));
      const c = document.createElement("canvas");
      c.width = Math.round((v.videoWidth || 1280) * f); c.height = Math.round((v.videoHeight || 720) * f);
      c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
      return c.toDataURL("image/jpeg", 0.85);
    } finally {
      strom.getTracks().forEach((t) => t.stop());
    }
  }

  async function ansehen(quelle) {
    const frage = $("text").value.trim();
    const objekte = $("k-objekte").checked;
    let bild;
    try { bild = await foto(quelle); } catch (e) { return C().hinweis("Kein Foto: " + (e.message || e.name), true); }
    $("text").value = "";
    const fig = J.el("figure", { class: "foto" });
    const img = J.el("img", { src: bild, alt: quelle });
    fig.appendChild(img);
    anhaengen(fig);
    C().hinweis(frage || (objekte ? "Objekte markieren" : "Was siehst du?"), false, quelle === "kamera" ? "kamera" : "bildschirm");
    const r = await J.api("/api/sehen", { bild, quelle, frage, objekte, gespraech: C().gespraech() || undefined });
    if (!r.ok) return C().hinweis(r.fehler || "Fehler", true);
    for (const o of r.objekte || []) {
      const k = J.el("div", { class: "kasten" });
      k.style.left = (o.x * 100) + "%"; k.style.top = (o.y * 100) + "%"; k.style.width = (o.b * 100) + "%"; k.style.height = (o.h * 100) + "%";
      k.appendChild(J.el("span", {}, o.name));
      fig.appendChild(k);
    }
    C().blase("assistant", r.antwort, [r.modell, r.cloud ? "Cloud" : "lokal"].join(" · "));
    C().vorlesen(r.antwort);
  }

  // Während eines Live-Gesprächs schalten die Knöpfe die laufende Bildübertragung, sonst machen sie ein Foto.
  function bildKnopf(quelle) {
    if (window.JarvisLive && window.JarvisLive.aktiv()) window.JarvisLive.bildUmschalten(quelle);
    else ansehen(quelle);
  }

  // ---------- Gesicht: im Browser erkennen, nur 128 Merkmalswerte gehen an den eigenen Server
  let faceBereit = false;
  async function faceLaden() {
    if (faceBereit) return;
    if (!window.faceapi) await new Promise((ok, nein) => { const s = document.createElement("script"); s.src = "/vendor/faceapi/face-api.js"; s.onload = ok; s.onerror = () => nein(new Error("face-api fehlt")); document.head.appendChild(s); });
    await faceapi.nets.tinyFaceDetector.loadFromUri("/vendor/faceapi");
    await faceapi.nets.faceLandmark68Net.loadFromUri("/vendor/faceapi");
    await faceapi.nets.faceRecognitionNet.loadFromUri("/vendor/faceapi");
    faceBereit = true;
  }
  async function deskriptor() {
    await faceLaden();
    const strom = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 } }, audio: false });
    try {
      const v = document.createElement("video"); v.muted = true; v.playsInline = true; v.srcObject = strom; await v.play();
      await new Promise((r) => setTimeout(r, 700));
      const d = await faceapi.detectSingleFace(v, new faceapi.TinyFaceDetectorOptions()).withFaceLandmarks().withFaceDescriptor();
      return d ? Array.from(d.descriptor) : null;
    } finally { strom.getTracks().forEach((t) => t.stop()); }
  }
  async function gesicht() {
    try {
      C().hinweis("Schaue kurz in die Kamera …", false, "gesicht");
      const d = await deskriptor();
      if (!d) return C().hinweis("Kein Gesicht erkannt.", true);
      const r = await J.api("/api/gesicht/erkennen", { deskriptor: d });
      if (r.ok && r.name) { C().hinweis("Hallo " + r.name + "!"); return C().vorlesen("Hallo " + r.name + "!"); }
      if (!r.ok) return C().hinweis(r.fehler || "Fehler", true);
      // faces are only taught in the setup assistant, where the consent box is
      C().hinweis("Dich kenne ich noch nicht. Anlernen geht in der Einrichtung, Schritt „Kamera“ (/einrichtung.html#kamera).");
    } catch (e) { C().hinweis("Gesicht: " + (e.message || e.name), true); }
  }

  // ---------- Gesten: Faust = Stopp, Wischen = Blättern, Tippen = Klick
  async function gestenUmschalten() {
    const k = $("k-gesten");
    if (J.gesten.an()) { J.gesten.stoppen(); k.classList.remove("aktiv"); return; }
    try { await J.gesten.starten(); k.classList.add("aktiv"); C().hinweis("Gesten an: Faust = Stopp, Wischen = Blättern, Zeigefinger antippen = Klick", false, "hand"); }
    catch (e) { C().hinweis("Gesten: " + (e.message || e.name), true); }
  }
  window.addEventListener("jarvis-geste", (ev) => {
    const g = ev.detail, n = $("nachrichten");
    if (g.art === "faust") {
      document.querySelectorAll("[data-stopp]").forEach((b) => b.click());
      C().unterbrechen();
    } else if (g.art === "wischen" && (g.richtung === "oben" || g.richtung === "unten")) {
      n.scrollBy({ top: g.richtung === "oben" ? 300 : -300, behavior: "smooth" });
    } else if (g.art === "tippen") {
      J.gesten.klickAn(g.x, g.y);
    }
  });

  // ---------- Fakten und Diagramme (nur Text und Zahlen, gezeichnet hier)
  // In the Zentrale they open as a window (app/fenster.js) with a line in the chat to bring it back
  function zeigen(art, titel, bauen) {
    const F = J.jarvisFenster;
    if (!F) return anhaengen(bauen());
    const auf = () => F.zeigen({ titel, art, fuellen: (box) => box.appendChild(bauen()) });
    auf();
    const zeile = C().hinweis("Fenster: " + titel);
    const knopf = J.el("button", { type: "button", class: "knopf klein leer" }, "Wieder zeigen");
    knopf.addEventListener("click", auf);
    zeile.append(" ", knopf);
  }
  const fakten = (e) => zeigen("fakten", e.titel, () => faktenBauen(e));
  const diagramm = (e) => zeigen("diagramm", e.titel + (e.einheit ? " (" + e.einheit + ")" : ""), () => diagrammBauen(e));
  const NS = "http://www.w3.org/2000/svg";
  function faktenBauen(e) {
    const box = J.el("div", { class: "fakten" });
    box.appendChild(J.el("strong", {}, e.titel));
    const ul = J.el("ul");
    for (const p of e.punkte || []) ul.appendChild(J.el("li", {}, p));
    box.appendChild(ul);
    if (e.quelle) box.appendChild(J.el("small", {}, "Quelle: " + e.quelle));
    return box;
  }
  function diagrammBauen(e) {
    const box = J.el("div", { class: "diagramm" });
    box.appendChild(J.el("strong", {}, e.titel + (e.einheit ? " (" + e.einheit + ")" : "")));
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "bild-diagramm");
    const malen = () => diagrammZeichnen(svg, e, svg.clientWidth || 600, svg.clientHeight || 220);
    malen();
    // a window (or the chat panel) can be resized: draw again for the new size instead of scaling the picture
    if (window.ResizeObserver) new ResizeObserver(malen).observe(svg);
    box.append(svg, J.el("small", {}, "Quelle: " + e.quelle));
    return box;
  }
  function diagrammZeichnen(svg, e, w, h) {
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.replaceChildren();
    const rand = 30, werte = (e.werte || []).map(Number), max = Math.max(1e-9, ...werte.map(Math.abs)), n = werte.length;
    const schritt = (w - rand * 2) / n, farbe = getComputedStyle(document.documentElement).getPropertyValue("--akzent") || "#36d6ff";
    const jede = Math.max(1, Math.ceil(44 / schritt));        // narrow: label only every second, third …
    const y = (v) => h - rand - (Math.max(0, v) / max) * (h - rand * 2);
    const text = (x, hoch, inhalt) => {
      const t = document.createElementNS(NS, "text");
      t.setAttribute("x", x); t.setAttribute("y", hoch); t.setAttribute("text-anchor", "middle"); t.textContent = inhalt; svg.appendChild(t);
    };
    const punkte = [];
    werte.forEach((v, i) => {
      const x = rand + i * schritt;
      if (e.art === "linie") punkte.push((x + schritt / 2) + "," + y(v));
      else { const r = document.createElementNS(NS, "rect"); r.setAttribute("x", x + schritt * 0.15); r.setAttribute("width", schritt * 0.7); r.setAttribute("y", y(v)); r.setAttribute("height", Math.max(0, h - rand - y(v))); r.setAttribute("fill", farbe); r.setAttribute("rx", "3"); svg.appendChild(r); }
      if (i % jede) return;
      text(x + schritt / 2, h - 10, String((e.beschriftungen || [])[i] || "").slice(0, Math.max(3, Math.floor(schritt * jede / 8))));
      text(x + schritt / 2, y(v) - 5, String(v));
    });
    if (e.art === "linie") { const l = document.createElementNS(NS, "polyline"); l.setAttribute("points", punkte.join(" ")); l.setAttribute("fill", "none"); l.setAttribute("stroke", farbe); l.setAttribute("stroke-width", "3"); svg.appendChild(l); }
  }

  // ---------- Twitch: neue Antworten abholen und vorlesen
  let twitchSeit = 0;
  async function twitchAbholen() {
    const r = await J.api("/api/twitch/neu?seit=" + twitchSeit);
    const box = $("twitch");
    if (r.ok) {
      box.hidden = false;
      for (const a of r.antworten || []) {
        twitchSeit = Math.max(twitchSeit, a.nr);
        const z = J.el("div");
        z.append(J.el("strong", {}, a.zuschauer + ": "), document.createTextNode(a.frage + " → "), J.el("em", {}, a.antwort));
        box.appendChild(z); box.scrollTop = box.scrollHeight;
        C().vorlesen(a.antwort);
      }
      box.title = "Twitch: " + r.status;
    }
    setTimeout(twitchAbholen, 4000);
  }

  // ---------- "Siehst du mich?": the local chat AI asked for one picture. It comes from the running room watcher (no
  // second camera access) and goes to the local vision AI only; the server checks that again ("nachfrage").
  async function selbstSchauen(e) {
    const f = window.JarvisWaechter ? await window.JarvisWaechter.foto() : { grund: "Der Raumwächter läuft auf dieser Seite nicht" };
    const daten = { quelle: "kamera", frage: e.frage || "", nachfrage: true, gespraech: e.gespraech };
    if (f.bild) {
      daten.bild = f.bild;
      C().hinweis("Ich schaue kurz durch die Kamera …", false, "kamera");
      const fig = J.el("figure", { class: "foto" }); fig.appendChild(J.el("img", { src: f.bild, alt: "kamera" })); anhaengen(fig);
    } else daten.grund = f.grund;
    const r = await J.api("/api/sehen", daten);
    if (!r.ok) return C().hinweis(r.fehler || "Fehler", true);
    C().blase("assistant", r.antwort, r.modell ? r.modell + " · lokal" : "");
    // the chosen voice (also the local one); older chat pages only know vorlesen
    if (window.JarvisStimme) window.JarvisStimme.sagen(r.antwort); else C().vorlesen(r.antwort);
  }

  // ---------- Seh-Bot: der Bot möchte ein Foto sehen. Es wird erst nach deinem Klick aufgenommen.
  function botSehen(e) {
    if (e.selbst === true) return selbstSchauen(e);          // not a bot: the chat AI itself, you just asked it
    const quelle = e.quelle === "bildschirm" ? "bildschirm" : "kamera";
    const karte = J.el("div", { class: "hinweis seh-bot" });
    karte.append(J.icon(quelle === "kamera" ? "kamera" : "bildschirm"),
      e.name + " möchte " + (quelle === "kamera" ? "durch die Kamera" : "auf deinen Bildschirm") + " sehen. Das Foto wird erst nach deinem Klick gemacht. ");
    const los = J.mitIcon("button", { type: "button", class: "knopf klein" }, "foto", "Foto freigeben");
    const nein = J.el("button", { type: "button", class: "knopf klein leer" }, "Nein");
    nein.addEventListener("click", () => karte.remove());
    los.addEventListener("click", async () => {
      los.disabled = true; nein.remove();
      let bild;
      try { bild = await foto(quelle); } catch (x) { los.disabled = false; return C().hinweis("Kein Foto: " + (x.message || x.name), true); }
      const fig = J.el("figure", { class: "foto" }); fig.appendChild(J.el("img", { src: bild, alt: quelle })); anhaengen(fig);
      const r = await J.api("/api/sehen", { bild, quelle, frage: e.frage || "", bot: e.id, gespraech: C().gespraech() || undefined });
      karte.remove();
      if (!r.ok) return C().hinweis(r.fehler || "Fehler", true);
      C().blase("assistant", r.antwort, [r.bot, r.modell, r.cloud ? "Cloud" : "lokal"].filter(Boolean).join(" · "));
      C().vorlesen(r.antwort);
    });
    karte.append(los, " ", nein);
    anhaengen(karte);
  }

  window.JarvisSinne = { fakten, diagramm, botSehen };

  document.addEventListener("DOMContentLoaded", async () => {
    const ws = await J.api("/api/einstellungen");
    werte = ws.werte || {};
    if (werte.sehen_an) { $("k-kamera").hidden = $("k-bildschirm").hidden = $("k-objekte-l").hidden = false; }
    if (werte.gesicht_an) $("k-gesicht").hidden = false;
    if (werte.gesten_an) $("k-gesten").hidden = false;
    $("k-kamera").addEventListener("click", () => bildKnopf("kamera"));
    $("k-bildschirm").addEventListener("click", () => bildKnopf("bildschirm"));
    $("k-gesicht").addEventListener("click", gesicht);
    $("k-gesten").addEventListener("click", gestenUmschalten);
    if (werte.twitch_an) twitchAbholen();
  });
})();
