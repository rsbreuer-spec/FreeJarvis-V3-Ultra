/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Offline fallback voice, listening side: records the microphone, cuts out one utterance at a time with a simple
   level-based voice detection and sends it to the own server, where Whisper turns it into text (module hoeren).
   Whisper starts early: after a short pause (J.lokalHoeren.frueh) the recording so far is sent already. If nothing
   more is said, that text counts as soon as the pause is long enough; if speech goes on, it is thrown away.
   No browser speech recognition, nothing leaves the PC. app/stimme.js uses it in place of SpeechRecognition. */
"use strict";
(function () {
  const J = window.Jarvis;
  const OHNE_SPRACHE = 8000;                  // a single recording gives up after this silence (ms)
  const FRUEH = 300;                          // ms of pause after which Whisper starts already (0 = only at the end)
  const NACHFRIST = 1200;                     // ms more pause when the early text sounds unfinished ("... und")
  // Words a German sentence rarely ends with: after them the speaker is usually still thinking. No separable verb
  // prefixes ("Mach das Licht an", "Trag das ein") and no pronouns ("Ich mag es"): those end sentences all the time.
  const OFFEN = new Set(("und oder aber weil dass daß denn wenn ob sondern sowie bzw beziehungsweise sprich "
    + "ähm äh öhm hm mhm für von zum zur in im am bei des gegen ohne der die den dem eine einen einem einer "
    + "mein meine meinen dein deine seine ihre unser welche welcher welches").split(" "));
  // Does the text of a pause sound unfinished? Whisper puts a full stop after nearly everything, so the last word
  // counts, not the punctuation; a comma, a dash or dots at the end count too.
  function unfertig(text) {
    const t = String(text || "").trim();
    if (!t || /[?!]$/.test(t)) return false;
    if (/(,|-|–|\.\.\.|…)$/.test(t)) return true;
    const w = t.toLowerCase().match(/[\p{L}]+(?=[^\p{L}]*$)/u);
    return !!w && OFFEN.has(w[0]);
  }

  function lautstaerke(samples) {
    let s = 0;
    for (const v of samples) s += v * v;
    return Math.sqrt(s / (samples.length || 1));
  }

  // block(samples, ms) -> {art: "still" | "anfang" | "sprache" | "satz" | "verworfen", pegel, satz?}; "sprache" also
  // carries ruhe (ms of pause just now), genug (long enough to count) and bisher, the recording so far; "satz" carries
  // ruhe too (how long ago the speech ended)
  // Speech starts when the level stays clearly above the noise floor and ends after a pause.
  // noch(): ms the pause may last longer right now (an unfinished sentence), 0 = as set
  function erkenner(opt) {
    const c = Object.assign({ vorlauf: 320, anlauf: 90, stille: 800, mindestens: 250, hoechstens: 55000,
      startMin: 0.012, stopMin: 0.008, noch: () => 0 }, opt);
    let boden = 0.004, aktiv = false, vor = [], satz = [], laut = 0, ruhe = 0, stimmhaft = 0, dauer = 0;
    function zuruecksetzen() { aktiv = false; vor = []; satz = []; laut = ruhe = stimmhaft = dauer = 0; }
    function block(samples, ms) {
      const pegel = lautstaerke(samples);
      if (!aktiv) {
        vor.push({ samples, ms });
        while (vor.reduce((s, x) => s + x.ms, 0) > c.vorlauf + c.anlauf) vor.shift();     // keep the first syllable
        if (pegel > Math.max(c.startMin, boden * 3)) laut += ms;
        else { laut = 0; boden = Math.min(0.05, boden + (pegel - boden) * (pegel < boden ? 0.3 : 0.05)); }
        if (laut < c.anlauf) return { art: "still", pegel };
        aktiv = true; satz = vor.map((x) => x.samples); dauer = vor.reduce((s, x) => s + x.ms, 0);
        stimmhaft = laut; ruhe = 0; vor = [];
        return { art: "anfang", pegel };
      }
      satz.push(samples); dauer += ms;
      if (pegel > Math.max(c.stopMin, boden * 2)) { ruhe = 0; stimmhaft += ms; } else ruhe += ms;
      boden = Math.min(0.05, boden + (pegel - boden) * 0.002);      // a constant noise stops counting as speech
      if ((ruhe < c.stille || (ruhe < c.stille + c.noch() && stimmhaft >= c.mindestens)) && dauer < c.hoechstens) {
        return { art: "sprache", pegel, ruhe, genug: stimmhaft >= c.mindestens, bisher: satz };
      }
      const fertig = satz, genug = stimmhaft >= c.mindestens, still = ruhe;
      zuruecksetzen();
      return genug ? { art: "satz", pegel, satz: fertig, ruhe: still } : { art: "verworfen", pegel };
    }
    return { block, zuruecksetzen, aktiv: () => aktiv };
  }

  // Float blocks -> WAV (mono, 16 bit) as base64
  function wav(bloecke, rate) {
    const n = bloecke.reduce((s, b) => s + b.length, 0), d = new DataView(new ArrayBuffer(44 + n * 2));
    const text = (pos, t) => { for (let i = 0; i < t.length; i++) d.setUint8(pos + i, t.charCodeAt(i)); };
    text(0, "RIFF"); d.setUint32(4, 36 + n * 2, true); text(8, "WAVEfmt "); d.setUint32(16, 16, true);
    d.setUint16(20, 1, true); d.setUint16(22, 1, true); d.setUint32(24, rate, true); d.setUint32(28, rate * 2, true);
    d.setUint16(32, 2, true); d.setUint16(34, 16, true); text(36, "data"); d.setUint32(40, n * 2, true);
    let pos = 44;
    for (const b of bloecke) {
      for (const x of b) { const v = Math.max(-1, Math.min(1, x)); d.setInt16(pos, v < 0 ? v * 0x8000 : v * 0x7fff, true); pos += 2; }
    }
    const u = new Uint8Array(d.buffer);
    let s = "";
    for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
    return btoa(s);
  }

  function abstand(a, b) {
    let zeile = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const neu = [i];
      for (let j = 1; j <= b.length; j++) neu[j] = Math.min(zeile[j] + 1, neu[j - 1] + 1, zeile[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      zeile = neu;
    }
    return zeile[b.length];
  }

  // Wake word. Whisper often writes a name slightly wrong ("Javis", "Ja, vis"), so near hits among the first words
  // count too. Returns the text without the wake word, or null if it was not said.
  function ohneWeckwort(text, wort) {
    const w = wort.toLowerCase(), i = text.toLowerCase().indexOf(w);
    const putzen = (t) => t.replace(/^[\s,.!?]+|[\s,]+$/g, "");
    if (i >= 0) return putzen(text.slice(0, i) + text.slice(i + w.length));
    const teile = text.split(/\s+/);
    for (let a = 0; a < Math.min(3, teile.length); a++) {
      for (let n = 1; n <= 2 && a + n <= teile.length; n++) {
        const k = teile.slice(a, a + n).join("").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
        const darf = w.length < 4 ? 0 : w.length < 5 ? 1 : k[0] === w[0] ? 2 : 1;
        if (darf && k.length >= w.length - 1 && abstand(k, w) <= darf) {
          return putzen(teile.slice(0, a).concat(teile.slice(a + n)).join(" "));
        }
      }
    }
    return null;
  }

  const geht = () => !!(navigator.mediaDevices && window.AudioWorkletNode && (window.AudioContext || window.webkitAudioContext));

  // Same shape as SpeechRecognition: start(), abort(). Callbacks: onstart, onpegel(0..1), onsprache(bool),
  // onverstehen(ms since the speech ended), ontext(text), onfehler(text), onende (always last, exactly once).
  // fortlaufend: keep listening after an utterance; otherwise one utterance, then the end.
  // vorlauf: blocks recorded before (16 kHz), heard first: the words that interrupted Jarvis (app/kette.js). A function
  // is asked once this microphone is open, so that nothing said in between is missing.
  // pause: ms of silence that end an utterance (setting "sprechpause_ms"), so that a breath does not cut it off.
  function erkennung(o) {
    let vorab = null, unterwegs = false;           // the early request that still fits the recording; one at a time
    let vorabText = null;                          // its text once it is there, while it still fits
    // an unfinished early text ("Ich wollte fragen, ob") gives the speaker a little longer
    const v = erkenner(Object.assign(o.pause > 0 ? { stille: o.pause } : {}, { noch: () => (unfertig(vorabText) ? NACHFRIST : 0) }));
    let strom = null, ac = null, aus = false, wartet = false, zeit = 0;

    function frueh(x, rate) {
      const ab = J.lokalHoeren.frueh;
      if (!x.ruhe) { vorab = vorabText = null; return; }       // speech goes on: that text is outdated
      if (!ab || vorab || unterwegs || x.ruhe < ab || !x.genug) return;
      unterwegs = true;
      const diese = vorab = J.api("/api/hoeren", { audio: wav(x.bisher, rate) });
      const frei = () => { unterwegs = false; };
      vorab.then(frei, frei);
      diese.then((r) => { if (vorab === diese && r && r.ok) vorabText = r.text || ""; }, () => {});
    }

    function mikroZu() {
      if (strom) strom.getTracks().forEach((t) => t.stop());
      if (ac) { try { ac.close(); } catch (e) { /* already closed */ } }
      strom = ac = null;
      o.onpegel(0);
    }
    function ende() {
      if (aus) return;
      aus = true; mikroZu();
      setTimeout(o.onende, 0);
    }
    function fehler(text) { if (!aus) { o.onfehler(text); ende(); } }

    async function block(samples, rate) {
      if (aus || wartet) return;                   // while an utterance is being recognised, nothing new is recorded
      const ms = samples.length * 1000 / rate;
      zeit += ms;
      const x = v.block(samples, ms);
      o.onpegel(Math.min(1, x.pegel * 5));
      if (x.art === "anfang") o.onsprache(true);
      else if (x.art === "verworfen") o.onsprache(false);
      if (x.art === "sprache") frueh(x, rate);
      if (x.art !== "satz") {
        if (x.art === "verworfen") vorab = vorabText = null;
        if (!o.fortlaufend && zeit > OHNE_SPRACHE && !v.aktiv()) ende();
        return;
      }
      wartet = true;
      const schon = vorab; vorab = vorabText = null;
      const audio = wav(x.satz, rate);
      if (!o.fortlaufend) mikroZu();
      o.onverstehen(x.ruhe);
      let r = schon && await schon;
      if (aus) return;
      if (!r || !r.ok) r = await J.api("/api/hoeren", { audio });
      if (aus) return;                             // stopped in the meantime: the result is dropped
      if (!r.ok) return fehler(r.fehler || "Die Spracherkennung antwortet nicht.");
      if (r.text) o.ontext(r.text); else o.onsprache(false);
      if (!o.fortlaufend) return ende();
      wartet = false;
    }

    async function start() {
      try {
        strom = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
        if (aus) return strom.getTracks().forEach((t) => t.stop());
        const kontext = ac = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
        await kontext.audioWorklet.addModule("/app/hoeren-mikro.js");
        if (aus) return;
        const knoten = new AudioWorkletNode(kontext, "jarvis-hoeren", { numberOfOutputs: 0 });
        knoten.port.onmessage = (e) => block(e.data, kontext.sampleRate);
        kontext.createMediaStreamSource(strom).connect(knoten);
        if (kontext.state === "suspended") {       // autoplay rules: audio may only start after the first click
          kontext.resume();
          window.addEventListener("pointerdown", () => { if (!aus) kontext.resume(); }, { once: true });
        }
        o.onstart();
        for (const b of (typeof o.vorlauf === "function" ? o.vorlauf() : o.vorlauf) || []) block(b, 16000);
        const r = await J.api("/api/hoeren/start", {});       // Whisper loads while you are still speaking
        if (!r.ok) fehler(r.fehler || "Die Spracherkennung startet nicht.");
      } catch (e) {
        fehler(e.name === "NotAllowedError" ? "Mikrofon blockiert: links in der Adresszeile erlauben."
          : e.name === "NotFoundError" ? "Kein Mikrofon gefunden." : "Mikrofon: " + (e.message || e.name));
      }
    }

    return { start, abort: ende };
  }

  J.lokalHoeren = { geht, erkennung, erkenner, wav, ohneWeckwort, unfertig, frueh: FRUEH };
})();
