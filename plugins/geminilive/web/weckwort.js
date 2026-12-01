/* Gemini Live plugin: "Hey Jarvis" starts a Live call in the Zentrale.
   While no call runs, the microphone goes only into weckwort-worker.js on this PC; the page keeps the last 0.4 s. A hit
   answers with a soft tone at once, stops the recogniser and hands the open microphone to the call (live-kern.js), so
   that nothing said from the hit on gets lost. Listening resumes shortly after the call. Runs only at the PC, never on paired phones.
   With a voice of this PC (classic mode, e.g. Phonon, or the quota fallback) a hit plays the same tone and opens the
   classic speech recognition (app/stimme.js, J.klassisch) for one question instead; while Jarvis thinks or reads out,
   the hit interrupts him first.
   With a voice profile (module stimmprofil, taught in the setup assistant) a hit only counts for the owner's voice:
   the worker checks it. While the setup assistant records, the listener pauses.
   Hanging up by itself: auflegen.js. */
"use strict";
(function () {
  const J = window.Jarvis, L = window.JarvisLive;
  const PFAD = "/plugins/geminilive/web/";
  const TAKT = 10000;                 // ms: read settings and presence again
  const NACH_GESPRAECH = 500;         // ms: let the echo of the call that just finished die away
  const VORLAUF = 10;                 // chunks of 40 ms from before the hit that go into the call
  const NEUVERSUCH = 30000;
  const LERN_PAUSE = 6000;            // ms: the setup assistant says every 2 s that it is still recording
  // diagnostic log (weckwort-log.js)
  const log = (e, d) => { if (window.JarvisWeckLog) window.JarvisWeckLog.log(e, d); };

  // Why the listener must not run right now ("" = it listens)
  function hindernis(lage) {
    if (!lage.an) return "ausgeschaltet";
    if (lage.geraet) return "nur am PC";
    if (lage.whatsapp) return "WhatsApp-Anruf läuft";
    if (lage.anruf) return "Gespräch läuft";
    if (lage.lernen) return "deine Stimme wird gerade angelernt";
    if (lage.profilFehlt) return "dein Stimmprofil lädt noch";
    if (!lage.live) {
      if (!lage.klassisch) return "der Mikrofon-Knopf arbeitet gerade klassisch";
      if (lage.klassischHoert) return "die Spracherkennung hört gerade zu";
    } else if (!lage.bereit) return lage.grund || "Live ist nicht bereit";
    if (lage.nurAnwesend && lage.anwesend === false) return "niemand im Raum";
    return "";
  }

  window.JarvisWeckwort = { hindernis };
  if (!J || !L) return;

  const s = {
    werte: null, bereit: false, grund: "", geraet: false, anwesend: null,
    nr: 0, ton: null, worker: null, geladen: null, fehler: "", ruheBis: 0,
    sprechend: false, spitze: null, chip: null, lage: null,
    profil: null, profilFehlt: false, lernenBis: 0,       // "only my voice"
  };

  const lage = () => ({
    an: !!(s.werte && s.werte.an), geraet: s.geraet, anruf: L.aktiv(),
    whatsapp: !!(window.JarvisVideoanruf && window.JarvisVideoanruf.laeuft()),    // plugin videoanruf
    // a local voice called by name ("Jette, ...") keeps the conversation on this PC until it pauses
    live: !!(J.mikroErsatz && J.mikroErsatz.an()) && !(window.JarvisChat && window.JarvisChat.zurufStimme && window.JarvisChat.zurufStimme()),
    bereit: s.bereit, grund: s.grund,
    klassisch: !!J.klassisch, klassischHoert: !!(J.klassisch && J.klassisch.hoert()),
    nurAnwesend: !!(s.werte && s.werte.nur_anwesend), anwesend: s.anwesend,
    lernen: Date.now() < s.lernenBis, profilFehlt: s.profilFehlt,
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
    await stimmeLesen();
  }

  /* The own voice: the model is fetched once and again after it was taught anew. If Jarvis does not answer properly,
     what we know stays; a profile that should count but cannot be loaded keeps the microphone closed. */
  async function stimmeLesen() {
    if (s.geraet) return;
    const r = await J.api("/api/stimmprofil");
    if (!r.ok && r._status !== 404) return;                 // 404: a Jarvis without voice profiles
    const soll = r.ok && r.an && r.vorhanden ? r.id : "";
    if (soll === (s.profil ? s.profil.id : "")) { s.profilFehlt = false; return; }
    let neu = null;
    if (soll) {
      const m = await J.api("/api/stimmprofil/modell");
      if (!m.ok) {
        s.profilFehlt = !s.profil;                          // an older profile stays until the new one is here
        return log("weckwort.verifier.profil-fehler", { status: m._status });
      }
      neu = { id: m.id, mitte: m.mitte, streuung: m.streuung, vorlagen: m.vorlagen, schwelle: m.schwelle };
    }
    s.profil = neu; s.profilFehlt = false;
    if (s.worker) s.worker.postMessage({ typ: "profil", modell: neu });
    log("weckwort.verifier.profil", neu ? { aktiv: true, schwelle: neu.schwelle } : { aktiv: false });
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
        else if (m.typ === "treffer") treffer(m.wert, m.stimme);
        else if (m.typ === "stand") stand(m);
      };
      w.onerror = (e) => kaputt(e.message || "Weckwort-Modul startet nicht");
      w.postMessage({ typ: "laden", schwelle: s.werte.schwelle });
      if (s.profil) w.postMessage({ typ: "profil", modell: s.profil });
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
      ton.ring = [];
      knoten.port.onmessage = (e) => {                       // the same sound for the page, in chunks of the Live call
        if (ton.ziel) return ton.ziel(e.data);
        ton.ring.push(e.data);
        if (ton.ring.length > VORLAUF) ton.ring.shift();
      };
      ton.knoten = knoten;
      ton.quelle = ctx.createMediaStreamSource(strom);
      ton.quelle.connect(knoten);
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
    schliessen(ton);
    if (s.worker) s.worker.postMessage({ typ: "halt" });
  }
  function schliessen(ton) {
    if (ton.strom) ton.strom.getTracks().forEach((t) => t.stop());
    if (ton.ctx) ton.ctx.close();
  }
  /* The running microphone leaves the listener and belongs to the call from now on. Chunks that arrive before the call
     takes them wait in order. */
  function uebergeben() {
    const ton = s.ton; s.nr++; s.ton = null;
    if (s.worker) s.worker.postMessage({ typ: "halt" });
    const wartend = ton.ring.splice(0), vorlauf = wartend.length;
    let ziel = null, zu = false;
    ton.ziel = (d) => (ziel ? ziel(d) : wartend.push(d));
    log("hoeren.uebergabe", { vorlauf_ms: vorlauf * 40 });
    return {
      vorlauf,
      anschliessen(fn) { wartend.splice(0).forEach(fn); ziel = fn; },
      schliessen() { if (zu) return; zu = true; ton.ziel = () => {}; schliessen(ton); log("hoeren.uebergabe-ende"); },
    };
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
  function treffer(wert, stimme) {
    log("treffer", { score: Math.round(wert * 1000) / 1000, schwelle: (s.werte || {}).schwelle, stimme });
    const grund = s.ton ? hindernis(lage()) : "es wird gerade nicht zugehört";
    if (grund) return log("treffer.ignoriert", { grund });
    if (window.JarvisWach) window.JarvisWach.pruefen("weckwort");       // asleep? wake it now (wach.js)
    if (!lage().live) return klassisch();
    if (s.sprechend) {                                        // Jarvis is reading out loud: that was probably him
      aus("Treffer");                                         // the worker stops after a hit
      log("treffer.ignoriert", { grund: "Jarvis liest gerade vor" });
      return abgleichen();
    }
    console.log("Weckwort erkannt (" + wert.toFixed(2) + ")");
    klang();                                                  // at once, without waiting for Google
    blitz();
    log("bestaetigung.ton");
    log("treffer.startet-live");
    L.start({ weckruf: true, mikro: uebergeben() });
  }
  // A voice of this PC: the same tone, then the classic recognition hears one question. Whatever Jarvis is doing
  // (thinking, reading out) stops first, that is how he can be interrupted.
  const KLASSISCH_RUHE = 1500;        // ms the listener stays closed while the recognition opens its microphone
  function klassisch() {
    klang();
    blitz();
    log("bestaetigung.ton");
    const C = window.JarvisChat, laeuft = !!(C && C.laeuft && C.laeuft());
    log("treffer.klassisch", { unterbricht: s.sprechend || laeuft });
    aus("an die Spracherkennung");
    s.ruheBis = Date.now() + KLASSISCH_RUHE;
    if (C && C.abbrechen && laeuft) C.abbrechen();
    if (C && C.unterbrechen) C.unterbrechen();
    J.zustand("hoeren", "Ja? Ich höre …");
    J.klassisch.zuhoeren();
    setTimeout(abgleichen, KLASSISCH_RUHE + 50);
  }
  function blitz() {
    const d = J.el("div", { class: "weck-blitz", "aria-hidden": "true" });
    document.body.appendChild(d);
    setTimeout(() => d.remove(), 1500);
  }
  // Two soft notes right at the hit: from here on nothing you say gets lost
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
      if (s.profil) titel += " Es zählt nur deine Stimme.";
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
    if (x !== "aus") return abgleichen();
    s.ruheBis = Date.now() + NACH_GESPRAECH;
    setTimeout(abgleichen, NACH_GESPRAECH + 50);
    abgleichen();
    lesen();
  });
  window.addEventListener("jarvis-mikro", () => (gestartet ? abgleichen() : los()));
  window.addEventListener("jarvis-videoanruf", () => { if (gestartet) abgleichen(); });
  window.addEventListener("jarvis-zustand", (e) => {
    s.sprechend = (e.detail || {}).zustand === "sprechen";
    if (gestartet && !L.aktiv()) setTimeout(abgleichen, 0);     // the classic recognition may have stopped listening
  });
  const klick = () => { if (s.ton && s.ton.ctx && s.ton.ctx.state === "suspended") wecken(s.ton.ctx, "Eingabe"); };
  window.addEventListener("pointerdown", klick);
  window.addEventListener("keydown", klick);
  window.addEventListener("beforeunload", () => aus("Seite wird verlassen"));
  // The setup assistant, also in another window: "Hey Jarvis" said for the voice profile must not start a call
  if (window.BroadcastChannel) {
    new window.BroadcastChannel("jarvis-weckwort").onmessage = async (e) => {
      const lernt = !!(e.data && e.data.lernen);
      s.lernenBis = lernt ? Date.now() + LERN_PAUSE : 0;
      if (lernt) setTimeout(abgleichen, LERN_PAUSE + 50);
      else await lesen();                                   // a new profile counts at once
      abgleichen();
    };
  }
  los();
})();
