/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* The chain ("Kette (günstig)", setting sprachmodus = kette): a conversation built from parts instead of Gemini Live.
   Whisper on this PC hears (app/hoeren-lokal.js through app/stimme.js), a cloud text model thinks (module kette on the
   server, setting kette_modell), Gemini Flash speaks (kern/stimme-gemini.js through kern/chat.js). This file adds what
   makes it a conversation and measurable:
   - a conversation id from the wake word or the orb to the end (silence, goodbye, a click). Questions and the pieces
     read out carry it, so the server books text tokens and voice to it (daten/ketten_gespraeche.json).
   - a stopwatch per round from the end of speech: text (Whisper), token (first word of the answer), audio (first
     sound), antwort (the answer text is complete), fertig (read out). Sent to POST /api/kette, shown in the cost widget.
   - interrupting by speaking (setting kette_unterbrechen): while Jarvis speaks, a second microphone stream with the
     browser's echo cancellation listens. It learns how strongly Jarvis' own voice still comes through (compared with
     what Gemini Flash plays right now, J.geminiTon.pegel(); for other voices with the level of the first moments).
     Only speech clearly above that echo and above a floor, for long enough, counts. Then the voice stops, the answer
     is cancelled and the classic recognition gets the recorded sound, so the first words are not lost.
   The detector (J.kette.waechter) is pure and tested without a browser in tests/kette.js. */
"use strict";
(function () {
  const J = window.Jarvis;
  const RATE = 16000;
  const VORLAUF_MS = 700;             // sound handed to the recognition after an interruption (the words that did it)
  // Interrupting. EINLAUF ms of Jarvis' speech teach the echo; afterwards a block counts as the user when it is louder
  // than FAKTOR x the expected echo and than the floor of the sensitivity. DAUER ms of such blocks within FENSTER ms
  // interrupt. The expected echo follows the loudest output of the last HALTEN ms (the echo comes a little later).
  const EINLAUF = 400, DAUER = 280, FENSTER = 450, FAKTOR = 2, HALTEN = 300, STILL = 0.004;
  // sensitivity 1..9 (setting kette_empfindlichkeit) -> floor of the microphone level (RMS)
  const BODEN = { 1: 0.08, 2: 0.065, 3: 0.05, 4: 0.04, 5: 0.03, 6: 0.024, 7: 0.019, 8: 0.015, 9: 0.012 };
  const STUFEN = ["text", "token", "audio", "antwort", "fertig"];
  const log = (e, d) => { if (window.JarvisWeckLog) window.JarvisWeckLog.log("kette." + e, d); };

  const k = { werte: {}, id: null, start: 0, runde: null, mikro: null, zuletzt: null };

  // chosen, and a server that knows the chain (module kette)
  const an = () => k.werte.sprachmodus === "kette" && "kette_modell" in k.werte;

  function neueId() {
    const z = new Uint8Array(16);
    if (window.crypto && window.crypto.getRandomValues) window.crypto.getRandomValues(z);
    else for (let i = 0; i < z.length; i++) z[i] = Math.floor(Math.random() * 256);
    return Array.from(z, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  function melden(daten) {
    if (!k.id) return;
    const d = Object.assign({ kette: k.id, dauer: Math.round((Date.now() - k.start) / 1000) }, daten);
    Promise.resolve(J.api("/api/kette", d)).catch(() => { /* measuring must never disturb the conversation */ });
  }

  // ------------------------------------------------------------------ conversation and rounds
  function oeffnen() {
    if (!an() || k.id) return;
    k.id = neueId(); k.start = Date.now(); k.runde = null;
    log("start");
  }
  function schliessen(grund) {
    if (!k.id) return;
    rundeAbschliessen();
    wachEnde(true);
    melden({ ende: true });
    log("ende", { grund, sekunden: Math.round((Date.now() - k.start) / 1000) });
    k.id = null;
  }

  // The user stopped speaking `ruhe` ms ago: a new round is measured from there
  function sprechende(ruhe) {
    if (!k.id) return;
    rundeAbschliessen();
    k.runde = { null: Date.now() - (Number(ruhe) || 0), ms: {} };
  }
  function marke(stufe) {
    const r = k.runde;
    if (!r || r.ms[stufe] !== undefined) return;
    r.ms[stufe] = Date.now() - r.null;
    if (stufe === "fertig") rundeAbschliessen();
  }
  function rundeAbschliessen(extra) {
    const r = k.runde;
    if (!r) return;
    k.runde = null;
    if (!Object.keys(r.ms).length) return;
    const runde = Object.assign({}, r.ms, extra);
    k.zuletzt = runde;
    log("runde", runde);
    melden({ runde });
  }

  // ------------------------------------------------------------------ interrupting
  const p90 = (l) => { const s = l.slice().sort((a, b) => a - b); return s[Math.floor(s.length * 0.9)] || 0; };
  // Pure. block(microphone level, ms, output level or null) -> true once the user speaks over Jarvis.
  function waechter(boden) {
    let zeit = 0;
    const echo = [], kopplung = [], aus = [], laut = [];
    let statisch = boden, faktor = null;
    return {
      block(pegel, ms, ausgabe) {
        zeit += ms;
        const mitAusgabe = typeof ausgabe === "number";
        if (mitAusgabe) aus.push({ t: zeit, v: ausgabe });
        while (aus.length && aus[0].t <= zeit - HALTEN) aus.shift();
        const lautester = aus.reduce((m, x) => Math.max(m, x.v), 0);
        if (zeit <= EINLAUF) {                   // Jarvis' own voice as the microphone hears it
          echo.push(pegel);
          statisch = Math.max(boden, p90(echo) * FAKTOR);
          if (lautester > STILL) kopplung.push(pegel / lautester);
          faktor = kopplung.length >= 3 ? p90(kopplung) : null;
          return false;
        }
        const grenze = mitAusgabe && faktor !== null ? Math.max(boden, FAKTOR * faktor * lautester) : statisch;
        laut.push({ t: zeit, ja: pegel > grenze, ms });
        while (laut.length && laut[0].t <= zeit - FENSTER) laut.shift();
        return laut.reduce((s, x) => s + (x.ja ? x.ms : 0), 0) >= DAUER;
      },
      schwelle: () => statisch,
      kopplung: () => faktor,
    };
  }
  const pegelVon = (f) => { let s = 0; for (const v of f) s += v * v; return Math.sqrt(s / (f.length || 1)); };

  async function wachStart() {
    if (k.mikro || !k.id || k.werte.kette_unterbrechen === false || !J.lokalHoeren || !J.lokalHoeren.geht()) return;
    const m = k.mikro = { aus: false, ring: [], ms: 0 };
    try {
      // autoGainControl off: it would lift Jarvis' quiet echo up to the level of a voice
      m.strom = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true,
        noiseSuppression: true, autoGainControl: false } });
      if (m.aus) return zu(m);
      m.ctx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: RATE });
      await m.ctx.audioWorklet.addModule("/app/hoeren-mikro.js");
      if (m.aus) return zu(m);
      const knoten = new AudioWorkletNode(m.ctx, "jarvis-hoeren", { numberOfOutputs: 0 });
      const w = waechter(BODEN[Math.min(9, Math.max(1, Number(k.werte.kette_empfindlichkeit) || 5))]);
      const ausgabe = () => (J.geminiTon && J.geminiTon.pegel ? J.geminiTon.pegel() : null);
      knoten.port.onmessage = (e) => {
        if (m.aus) return;
        m.ring.push(e.data);
        if (m.halten) return;                    // interrupted: everything until the recognition takes over
        const ms = e.data.length * 1000 / m.ctx.sampleRate;
        m.ms += ms;
        while (m.ms > VORLAUF_MS && m.ring.length > 1) m.ms -= m.ring.shift().length * 1000 / m.ctx.sampleRate;
        if (w.block(pegelVon(e.data), ms, ausgabe())) reingeredet(m, w);
      };
      m.ctx.createMediaStreamSource(m.strom).connect(knoten);
      if (m.ctx.state === "suspended") m.ctx.resume();
      log("waechter.an");
    } catch (e) {
      log("waechter.fehler", { art: e.name, text: e.message });
      zu(m);
      if (k.mikro === m) k.mikro = null;
    }
  }
  function zu(m) {
    m.aus = true;
    if (m.strom) m.strom.getTracks().forEach((t) => t.stop());
    if (m.ctx) { try { m.ctx.close(); } catch (e) { /* closed */ } }
  }
  function wachEnde(auchGehalten) {
    if (k.mikro && (auchGehalten || !k.mikro.halten)) { zu(k.mikro); k.mikro = null; }
  }
  // The user speaks over Jarvis: quiet at once, the running answer is cancelled, the recognition hears the rest. This
  // microphone keeps recording until the recognition's own is open and takes what it holds (vorlauf).
  const UEBERGABE = 4000;             // ms at most until the recognition takes the sound
  function reingeredet(m, w) {
    m.halten = true;
    const vorlauf = () => { const b = m.ring.splice(0); if (k.mikro === m) wachEnde(true); else zu(m); return b; };
    setTimeout(() => { if (k.mikro === m) wachEnde(true); }, UEBERGABE);
    log("unterbrochen", { schwelle: Math.round(w.schwelle() * 1000) / 1000, kopplung: w.kopplung() });
    rundeAbschliessen({ unterbrochen: true });
    const C = window.JarvisChat;
    if (C && C.abbrechen) C.abbrechen();
    if (C && C.unterbrechen) C.unterbrechen();
    J.zustand("hoeren", "Ich höre …");
    if (J.klassisch) J.klassisch.zuhoeren({ vorlauf });
  }

  window.addEventListener("jarvis-zustand", (e) => {
    const z = (e.detail || {}).zustand;
    if (z === "sprechen") { marke("audio"); wachStart(); } else wachEnde();
  });
  window.addEventListener("jarvis-vorlesen-ende", () => marke("fertig"));

  J.kette = {
    an, oeffnen, schliessen, sprechende, marke, waechter,
    id: () => (an() ? k.id : null),
    zuletzt: () => k.zuletzt,
    stufen: STUFEN,
  };

  document.addEventListener("DOMContentLoaded", async () => {
    const ws = await J.api("/api/einstellungen");
    if (ws && ws.ok) k.werte = ws.werte || {};
  });
})();
