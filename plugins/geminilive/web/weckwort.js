/* Gemini Live plugin: "Hey Jarvis" starts a Live call in the Zentrale.
   While no call runs, the microphone goes only into weckwort-worker.js on this PC. A hit does what a click on the orb
   does and stops the listener; it resumes shortly after the call. Runs only at the PC, never on paired phones,
   and only while Live is what the microphone button starts (not in classic mode or during the quota fallback).
   Hanging up by itself: auflegen.js. */
"use strict";
(function () {
  const J = window.Jarvis, L = window.JarvisLive;
  const PFAD = "/plugins/geminilive/web/";
  const TAKT = 10000;                 // ms: read settings and presence again
  const NACH_GESPRAECH = 1500;        // ms: do not listen to the end of the call that just finished
  const NEUVERSUCH = 30000;
  // diagnostic log (weckwort-log.js)
  const log = (e, d) => { if (window.JarvisWeckLog) window.JarvisWeckLog.log(e, d); };

  // Why the listener must not run right now ("" = it listens)
  function hindernis(lage) {
    if (!lage.an) return "ausgeschaltet";
    if (lage.geraet) return "nur am PC";
    if (lage.anruf) return "Gespräch läuft";
    if (!lage.live) return "der Mikrofon-Knopf arbeitet gerade klassisch";
    if (!lage.bereit) return lage.grund || "Live ist nicht bereit";
    if (lage.nurAnwesend && lage.anwesend === false) return "niemand im Raum";
    return "";
  }

  window.JarvisWeckwort = { hindernis };
  if (!J || !L) return;

  const s = {
    werte: null, bereit: false, grund: "", geraet: false, anwesend: null,
    nr: 0, ton: null, worker: null, geladen: null, fehler: "", ruheBis: 0,
    sprechend: false, geweckt: false, spitze: null, chip: null, lage: null,
  };

  const lage = () => ({
    an: !!(s.werte && s.werte.an), geraet: s.geraet, anruf: L.aktiv(),
    live: !!(J.mikroErsatz && J.mikroErsatz.an()), bereit: s.bereit, grund: s.grund,
    nurAnwesend: !!(s.werte && s.werte.nur_anwesend), anwesend: s.anwesend,
  });

  async function lesen() {
    const r = await J.api("/api/plugin/geminilive/status");
    if (r._status === 0) return;                            // Jarvis restarts: keep what we know
    if (r.ok && window.JarvisWeckLog) window.JarvisWeckLog.an(r.diagnose);
    s.werte = (r.ok && r.weckwort) || null;
    s.bereit = !!r.bereit; s.grund = r.grund || "";
    if (s.werte && s.worker) s.worker.postMessage({ typ: "schwelle", wert: s.werte.schwelle });
    s.anwesend = null;                                      // unknown: the room watcher is off
    if (s.werte && s.werte.nur_anwesend) {
      const a = await J.api("/api/plugin/anwesenheit/status");
      if (a.ok && a.an && a.gesicht_an) s.anwesend = !!a.da;
    }
  }

  // ------------------------------------------------------------------ worker and microphone
  function workerLaden() {
    if (s.geladen) return s.geladen;
    s.geladen = new Promise((ok, nein) => {
      const start = Date.now();
      log("laden.worker-start");
      const w = new Worker(PFAD + "weckwort-worker.js", { type: "module" });
      s.worker = w;
      let fertig = false;
      const kaputt = (text) => {
        if (s.worker !== w) return;
        log("laden.fehler", { text, beim_zuhoeren: fertig, ms: Date.now() - start });
        entladen();
        if (fertig) stoerung(text); else nein(new Error(text));
      };
      w.onmessage = (e) => {
        const m = e.data;
        if (m.typ === "bereit") { fertig = true; log("laden.fertig", { ms: Date.now() - start }); ok(); }
        else if (m.typ === "log") log(m.e, m.d);
        else if (m.typ === "fehler") kaputt(m.text);
        else if (m.typ === "treffer") treffer(m.wert);
        else if (m.typ === "stand") stand(m);
      };
      w.onerror = (e) => kaputt(e.message || "Weckwort-Modul startet nicht");
      w.postMessage({ typ: "laden", schwelle: s.werte.schwelle });
    });
    return s.geladen;
  }
  function entladen() {
    if (s.worker) { s.worker.terminate(); log("laden.entladen"); }
    s.worker = s.geladen = null;
  }

  async function an() {
    const nr = ++s.nr, ton = (s.ton = { strom: null, ctx: null }), start = Date.now();
    log("hoeren.start", { nr });
    anzeigen();
    try {
      await workerLaden();
      if (nr !== s.nr) return;
      const frage = Date.now();
      log("mikro.anfragen", { wer: "weckwort" });
      const strom = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (nr !== s.nr) { strom.getTracks().forEach((t) => t.stop()); log("hoeren.abgebrochen", { nr, bei: "Mikrofon" }); return; }
      const spur = strom.getTracks()[0] || {};
      log("mikro.offen", { wer: "weckwort", ms: Date.now() - frage, geraet: spur.label, stumm: spur.muted });
      spur.onmute = () => log("mikro.stumm", { wer: "weckwort", stumm: true });
      spur.onunmute = () => log("mikro.stumm", { wer: "weckwort", stumm: false });
      ton.strom = strom;
      const ctx = (ton.ctx = new AudioContext({ sampleRate: 16000 }));          // the browser resamples properly
      log("audio.kontext", { wer: "weckwort", zustand: ctx.state, rate: ctx.sampleRate });
      await ctx.audioWorklet.addModule(PFAD + "weckwort-mikro.js");
      if (nr !== s.nr) { log("hoeren.abgebrochen", { nr, bei: "Audio" }); return; }
      const knoten = new AudioWorkletNode(ctx, "weckwort-mikro"), kanal = new MessageChannel();
      s.worker.postMessage({ typ: "ton", port: kanal.port1 }, [kanal.port1]);   // audio bypasses the page
      knoten.port.postMessage({ ziel: kanal.port2 }, [kanal.port2]);
      ctx.createMediaStreamSource(strom).connect(knoten);
      for (const t of strom.getTracks()) t.onended = () => { if (nr === s.nr) stoerung("Mikrofon getrennt"); };
      ton.laeuft = true;
      ctx.onstatechange = () => { log("audio.zustand", { wer: "weckwort", zustand: ctx.state }); anzeigen(); };
      log("hoeren.verbunden", { nr, ms: Date.now() - start, zustand: ctx.state });
      if (ctx.state !== "running") wecken(ctx, "Start");                        // may wait for a click
      anzeigen();
    } catch (e) {
      if (nr !== s.nr) return;
      const gesperrt = e.name === "NotAllowedError";
      log("hoeren.fehler", { nr, art: e.name, text: e.message, ms: Date.now() - start });
      stoerung(gesperrt ? "Mikrofon blockiert" : e.message || e.name, gesperrt);
    }
  }
  function wecken(ctx, anlass) {
    const start = Date.now();
    log("audio.fortsetzen", { wer: "weckwort", anlass, zustand: ctx.state });
    ctx.resume().then(() => log("audio.fortgesetzt", { wer: "weckwort", zustand: ctx.state, ms: Date.now() - start }))
      .catch((e) => log("audio.fehler", { wer: "weckwort", text: e.message }));
  }
  // warum: only for the diagnostic log
  function aus(warum) {
    s.nr++;
    const ton = s.ton; s.ton = null;
    if (!ton) return;
    log("hoeren.stopp", { warum });
    if (ton.strom) ton.strom.getTracks().forEach((t) => t.stop());
    if (ton.ctx) ton.ctx.close();
    if (s.worker) s.worker.postMessage({ typ: "halt" });
  }
  // A blocked microphone waits for a click; everything else is tried again later.
  function stoerung(text, bleibt) {
    aus("Störung");
    s.fehler = text;
    log("weckwort.stoerung", { text, neuer_versuch_ms: bleibt ? undefined : NEUVERSUCH });
    console.warn("Weckwort: " + text);
    if (!bleibt) setTimeout(() => { if (s.fehler === text) { s.fehler = ""; abgleichen(); } }, NEUVERSUCH);
    anzeigen();
  }

  // one log entry whenever the answer to "does it listen, and if not, why" changes
  function lageMerken() {
    const warum = hindernis(lage()) || (s.fehler ? "Störung: " + s.fehler : "")
      || (Date.now() < s.ruheBis ? "kurze Pause nach dem Gespräch" : "");
    if (warum === s.lage) return;
    s.lage = warum;
    log("weckwort.lage", warum ? { bereit: false, grund: warum } : { bereit: true });
  }
  function abgleichen() {
    if (!s.chip) return;
    lageMerken();
    if (hindernis(lage())) {
      aus(hindernis(lage()));
      if (s.werte && !s.werte.an) entladen();                // switched off: free the memory
    } else if (!s.ton && !s.fehler && Date.now() >= s.ruheBis) an();
    anzeigen();
  }

  // ------------------------------------------------------------------ waking up
  function treffer(wert) {
    log("treffer", { score: Math.round(wert * 1000) / 1000, schwelle: (s.werte || {}).schwelle });
    const grund = s.ton ? hindernis(lage()) : "es wird gerade nicht zugehört";
    if (grund) return log("treffer.ignoriert", { grund });
    aus("Treffer");                                           // the worker stops after a hit
    if (s.sprechend) {                                        // Jarvis is reading out loud: that was probably him
      log("treffer.ignoriert", { grund: "Jarvis liest gerade vor" });
      return abgleichen();
    }
    console.log("Weckwort erkannt (" + wert.toFixed(2) + ")");
    s.geweckt = true;
    blitz();
    log("treffer.startet-live");
    L.start();
  }
  function blitz() {
    const d = J.el("div", { class: "weck-blitz", "aria-hidden": "true" });
    document.body.appendChild(d);
    setTimeout(() => d.remove(), 1500);
  }
  // Two soft notes once Gemini really listens: from here on nothing you say gets lost
  function klang() {
    try {
      const c = new AudioContext();
      [660, 880].forEach((hz, i) => {
        const o = c.createOscillator(), g = c.createGain(), t = c.currentTime + i * 0.09;
        o.frequency.value = hz;
        g.gain.setValueAtTime(0.0001, t);
        g.gain.exponentialRampToValueAtTime(0.07, t + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, t + 0.14);
        o.connect(g); g.connect(c.destination);
        o.start(t); o.stop(t + 0.15);
      });
      setTimeout(() => c.close(), 600);
    } catch (e) { console.warn(e); }
  }

  // ------------------------------------------------------------------ display
  // m: best score and load of the last 2 seconds. Shown as a tooltip, to find the right sensitivity.
  function stand(m) {
    if (m.spitze >= 0.1) {
      s.spitze = m.spitze;
      console.debug("Weckwort: ähnlichster Klang " + m.spitze.toFixed(2) + ", Schwelle " + (s.werte || {}).schwelle);
    }
    s.last = { ms: m.ms, anteil: m.anteil };
    anzeigen();
  }
  function anzeigen() {
    const k = s.chip;
    if (!k) return;
    const sichtbar = !!(s.werte && s.werte.an && !s.geraet);
    k.hidden = !sichtbar;
    if (J.liveWeckwort) J.liveWeckwort(sichtbar);          // the tooltip of the orb (zentrale.js)
    if (!sichtbar) return;
    const warum = hindernis(lage()), ton = s.ton;
    let art = "pause", text = "Weckwort pausiert", titel = "Weckwort pausiert: " + warum + ".";
    if (s.fehler) { art = "fehler"; text = "Weckwort-Fehler"; titel = s.fehler + " · klicken für einen neuen Versuch."; }
    else if (ton && ton.laeuft && ton.ctx.state !== "running") {
      art = "fehler"; text = "Weckwort: klicken"; titel = "Der Browser wartet auf einen Klick, bevor er zuhören darf.";
    } else if (ton && ton.laeuft) {
      art = "hoert"; text = "Hey Jarvis";
      titel = "Sag „Hey Jarvis“. Bis dahin bleibt der Ton auf diesem PC.";
      if (s.spitze !== null) titel += " Letzter ähnlicher Klang: " + s.spitze.toFixed(2) + " (Schwelle " + s.werte.schwelle + ").";
      if (s.werte.nur_anwesend && s.anwesend === null) titel += " Der Raumwächter ist aus, deshalb immer aktiv.";
    } else if (ton) { text = "Weckwort lädt …"; titel = "Die Modelle werden geladen."; }
    k.className = "knopf klein leer " + art;
    if (k.textContent !== text) k.textContent = text;
    k.title = titel;
  }

  // ------------------------------------------------------------------ start
  let gestartet = false;
  async function los() {
    const leiste = document.querySelector(".live-leiste");
    if (gestartet || !J.mikroErsatz || !leiste) return;      // zentrale.js is not ready yet
    gestartet = true;
    log("weckwort.steuerung-start");
    s.geraet = !!(await J.api("/api/status")).geraet;
    s.chip = J.el("button", { type: "button", id: "live-weck", class: "knopf klein leer", hidden: true });
    s.chip.addEventListener("click", () => {
      log("weckwort.chip-geklickt");
      s.fehler = "";
      if (s.ton && s.ton.ctx) wecken(s.ton.ctx, "Chip");
      abgleichen();
    });
    leiste.appendChild(s.chip);
    await lesen();
    abgleichen();
    setInterval(async () => { await lesen(); abgleichen(); }, TAKT);
  }

  L.on("zustand", (x) => {
    if (x === "hoeren" && s.geweckt) { s.geweckt = false; klang(); }
    if (x !== "aus") return abgleichen();
    s.geweckt = false;
    s.ruheBis = Date.now() + NACH_GESPRAECH;
    setTimeout(abgleichen, NACH_GESPRAECH + 50);
    abgleichen();
    lesen();
  });
  window.addEventListener("jarvis-mikro", () => (gestartet ? abgleichen() : los()));
  window.addEventListener("jarvis-zustand", (e) => { s.sprechend = (e.detail || {}).zustand === "sprechen"; });
  const klick = () => { if (s.ton && s.ton.ctx && s.ton.ctx.state === "suspended") wecken(s.ton.ctx, "Eingabe"); };
  window.addEventListener("pointerdown", klick);
  window.addEventListener("keydown", klick);
  window.addEventListener("beforeunload", () => aus("Seite wird verlassen"));
  los();
})();
