/* Gemini Live plugin for Project FreeJarvis: speech to speech over one WebSocket (the core, without any page layout).
   Mic → 16 kHz PCM16 → Gemini; Gemini's voice (24 kHz PCM16) → speakers. Gemini's own voice activity detection decides
   when you have finished and when you cut in. The API key stays on the server: we only get a short-lived token.

   Used by the Live page (live.js) and the Zentrale (zentrale.js) through window.JarvisLive:
     start(opt), stop(text), aktiv(), stumm(), stummSchalten(bool), bildUmschalten("kamera"|"bildschirm"),
     sagen(auftrag), ansage(text), ansageStopp(), on(name, fn), mund()
   gehirn: optional function (text, signal, id) -> Promise of the answer text, set by the Zentrale (zentrale.js asks
   the chat panel). Without it the call asks POST /api/chat itself.
   Voice only (start answer "mund", the default): Gemini hears and speaks, but every utterance goes to the model chosen in
   the header through the tool antwort_holen, and Gemini reads the result out. Gemini has no verbatim mode and no forced
   tool call, so audio it makes up on its own (no antwort_holen and no app hint in that turn) is never played: the
   chosen model is asked with what Gemini heard, and its answer is handed over to be read out.
   start() without arguments is a call by click. start({frage}) (voice by call: "Charon, ...") starts with a question
   that was already heard: the chosen model answers it and Gemini reads that out. A wake word call (weckwort.js) passes {weckruf: true, mikro}: mikro is
   the listener's open microphone {vorlauf, anschliessen(fn), schliessen()}, which delivers the same chunks as mikro.js,
   first the "vorlauf" ones from just before the hit. All of it is kept until Gemini listens and then sent; if nothing
   was said after the wake word, Jarvis speaks first.
   Events:
     weckruf     a call by wake word has started (right after "zustand" verbinden)
     zustand     "aus" | "verbinden" | "hoeren" | "denken" | "sprechen"
     ende        {text, fehler, grund}               the call is over; grund "kontingent" (quota, rate limit),
                                                     "schluessel" (key) or "" (anything else)
     stumm       bool
     bild        "kamera" | "bildschirm" | null      which video source is being sent
     transkript  {wer: "nutzer"|"jarvis", teil, neu} captions; neu starts a new line
     werkzeug    {id, name}                          a tool call starts
     ereignis    {id, ereignis}                      progress of a server tool, e.g. an approval request
     werkzeug-ende {id}                              answered or cancelled: open approval cards are obsolete
     leinwand    {name, args}                        sent right before window.Leinwand shows or closes something
     pegel       {ein, aus}                          microphone and speaker level 0..1, once per frame
     hinweis     string
     kosten      string */
"use strict";
(function () {
  if (window.JarvisLive) return;
  const WS = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained";

  const z = {
    ws: null, an: false, anruf: 0, bereit: false, sitzung: null, handle: null, versuche: 0, stumm: false,
    mikroCtx: null, mikroStrom: null, ausCtx: null, analyse: null, naechste: 0, quellen: [],
    bildStrom: null, bildTimer: null, bildArt: null, bildNr: 0, pegelEin: 0, bildRahmen: 0, zustand: "aus",
    sek: { ein: 0, aus: 0, bild: 0 }, usd: 0, kostenTimer: null, laufend: new Map(),
    halten: new Set(),                     // ids in laufend that ask the chosen model: hanging up does not cancel them
    offen: { nutzer: false, jarvis: false },
    t0: 0, mess: {},                       // diagnostic log: start of the call and what happened already
    uebernahme: null, puffer: null,        // wake word call: its microphone, and the sound Gemini has not got yet
    vorab: 0, grenze: 0.05, lautZuletzt: 0, nachfrage: 0,
    mund: false, gespraech: null,          // voice only; conversation of the chat path when no gehirn hook is set
    aussprache: [], stimme: "", nachreich: null,   // spoken forms ("Ralph = Ralf"), the voice, an answer after a filler
    darf: false, eigen: 0, gehoert: "", gehoertUm: 0, runde: null,   // the audio gate, what the user said in this turn
    kennung: "", liste: 0,                 // id of this call in the cost book; US dollars at list price (free tier)
    gespraechId: null, mitschrift: { nutzer: "", jarvis: "" },   // Gemini thinks: the chat conversation it continues
  };

  const PUFFER_MAX = 500;              // chunks of 40 ms (20 s) kept while connecting, then the oldest go
  const NACHKLANG = 10;                // chunks after the hit (0.4 s): the end of "Jarvis" and the tone of weckwort.js
  const SPRACHE = 5;                   // loud chunks (0.2 s) after that: something was said
  const NACHFASSEN = 2500;             // ms of quiet without any reaction to what was sent: greet after all
  const NACHFASSEN_SPAET = 6000;       // ms: ... at the latest (loud room), well before auflegen.js gives up
  const GRUESSE = ["Ja?", "Was gibt's?", "Hör zu.", "Bin da.", "Schieß los.", "Ich höre."];
  let letzterGruss = "";

  // Diagnostic log (weckwort-log.js, only in the Zentrale). Never audio, spoken words, the token or the socket address.
  function log(e, d) {
    if (window.JarvisWeckLog) window.JarvisWeckLog.log("live." + e, Object.assign({ nach_ms: Date.now() - z.t0 }, d));
  }
  // only the first time per call (the sound marks: per connection)
  function einmal(e, d) { if (!z.mess[e]) { z.mess[e] = true; log(e, d); } }

  // ------------------------------------------------------------------ events
  const hoerer = {};
  function on(name, fn) { (hoerer[name] = hoerer[name] || []).push(fn); }
  function melden(name, daten) { (hoerer[name] || []).forEach((fn) => { try { fn(daten); } catch (e) { console.error(e); } }); }

  // ------------------------------------------------------------------ helpers
  function b64(buf) {
    const u = new Uint8Array(buf); let s = "";
    for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
    return btoa(s);
  }
  function ausB64(t) { const s = atob(t), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return u.buffer; }
  function zustand(x) { if (x !== z.zustand) log("zustand", { zustand: x }); z.zustand = x; melden("zustand", x); }
  function senden(obj) { if (z.ws && z.ws.readyState === 1) z.ws.send(JSON.stringify(obj)); }

  // ------------------------------------------------------------------ playback
  function ausgabe() {
    if (!z.ausCtx) {
      z.ausCtx = new AudioContext({ sampleRate: 24000 });
      z.analyse = z.ausCtx.createAnalyser();            // measures what is audible right now, for the orb
      z.analyse.fftSize = 512;
      z.analyse.connect(z.ausCtx.destination);
    }
    return z.ausCtx;
  }
  function abspielen(pcmB64, rate) {
    const ctx = ausgabe();
    const i16 = new Int16Array(ausB64(pcmB64)), f = new Float32Array(i16.length);
    for (let i = 0; i < i16.length; i++) f[i] = i16[i] / 0x8000;
    const buf = ctx.createBuffer(1, f.length, rate || 24000);
    buf.copyToChannel(f, 0);
    const q = ctx.createBufferSource();
    q.buffer = buf; q.connect(z.analyse);
    z.naechste = Math.max(z.naechste, ctx.currentTime + 0.03);
    q.start(z.naechste);
    z.naechste += buf.duration;
    z.sek.aus += buf.duration;
    z.quellen.push(q);
    q.onended = () => { z.quellen = z.quellen.filter((x) => x !== q); if (!z.quellen.length && z.zustand === "sprechen") zustand("hoeren"); };
  }
  function stille() { for (const q of z.quellen) { try { q.stop(); } catch (e) {} } z.quellen = []; z.naechste = 0; }

  const wellen = new Uint8Array(512);
  function pegelRunde() {
    let aus = 0;
    if (z.analyse && z.quellen.length) {
      z.analyse.getByteTimeDomainData(wellen);
      for (const v of wellen) aus = Math.max(aus, Math.abs(v - 128) / 128);
    }
    melden("pegel", { ein: z.stumm ? 0 : z.pegelEin, aus });
    z.pegelEin *= 0.85;
    z.bildRahmen = requestAnimationFrame(pegelRunde);
  }

  // ------------------------------------------------------------------ microphone
  // one chunk of the microphone: {pcm: 40 ms of 16 kHz PCM16, pegel: 0..1}
  function paket(d) {
    z.pegelEin = Math.max(z.pegelEin, d.pegel);
    einmal("mikro.erstes-paket");
    if (d.pegel >= z.grenze) z.lautZuletzt = Date.now();
    if (z.puffer) {                          // wake word call, Gemini is not listening yet: keep it for later
      if (z.stumm) return;
      z.puffer.push(d);
      if (z.puffer.length > PUFFER_MAX) { z.puffer.shift(); z.vorab = Math.max(0, z.vorab - 1); z.mess.weg = (z.mess.weg || 0) + 1; }
      return;
    }
    if (z.stumm || !z.ws || z.ws.readyState !== 1 || !z.bereit) {
      if (!z.stumm) {                        // Gemini is not listening: this piece (40 ms) is lost
        z.mess.weg = (z.mess.weg || 0) + 1;
        if (d.pegel >= 0.05) z.mess.laut = (z.mess.laut || 0) + 1;
      }
      return;
    }
    tonSenden(d.pcm);
  }
  function tonSenden(pcm) {
    senden({ realtimeInput: { audio: { data: b64(pcm), mimeType: "audio/pcm;rate=16000" } } });
    einmal("audio.erstes-gesendet");
    z.sek.ein += pcm.byteLength / 32000;
  }

  // The wake word listener keeps its microphone open and hands it over: no gap between the hit and the call
  function uebernehmen(nr, u) {
    z.vorab = u.vorlauf;
    z.puffer = [];
    u.anschliessen((d) => { if (nr === z.anruf) paket(d); });          // the chunks from before the hit come at once
    // they hold the wake word: its loudness tells what counts as speech with this microphone
    const wort = Math.max(0, ...z.puffer.slice(0, z.vorab).map((d) => d.pegel));
    z.grenze = Math.min(0.2, Math.max(0.05, wort * 0.35));
    log("mikro.uebernommen", { vorlauf_ms: z.vorab * 40 });
  }

  async function mikroAn(nr) {
    if (z.uebernahme) return uebernehmen(nr, z.uebernahme);
    const frage = Date.now();
    log("mikro.anfragen");
    const strom = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    if (nr !== z.anruf) { strom.getTracks().forEach((t) => t.stop()); return; }     // hung up while the browser asked
    const spur = strom.getTracks()[0] || {};
    log("mikro.offen", { ms: Date.now() - frage, geraet: spur.label, stumm: spur.muted });
    const ctx = new AudioContext();
    z.mikroStrom = strom; z.mikroCtx = ctx;
    log("audio.kontext", { wer: "mikro", zustand: ctx.state, rate: ctx.sampleRate });
    ctx.onstatechange = () => log("audio.zustand", { wer: "mikro", zustand: ctx.state });
    await ctx.audioWorklet.addModule("/plugins/geminilive/web/mikro.js");
    if (nr !== z.anruf) return;
    const node = new AudioWorkletNode(ctx, "mikro");
    ctx.createMediaStreamSource(strom).connect(node);
    node.port.onmessage = (e) => { if (nr === z.anruf) paket(e.data); };
  }
  function mikroAus() {
    if (z.uebernahme) z.uebernahme.schliessen();
    z.uebernahme = z.puffer = null;
    if (z.mikroStrom) z.mikroStrom.getTracks().forEach((t) => t.stop());
    if (z.mikroCtx) z.mikroCtx.close();
    z.mikroStrom = z.mikroCtx = null;
    z.pegelEin = 0;
  }
  function stummSchalten(an) {
    if (!z.an || z.stumm === !!an) return;
    z.stumm = !!an;
    if (z.stumm) senden({ realtimeInput: { audioStreamEnd: true } });
    melden("stumm", z.stumm);
  }

  // ------------------------------------------------------------------ camera and screen (only one video source at a time)
  async function kameraHolen() {
    const id = localStorage.getItem("anwesenheit-kamera") || "";       // same camera as the room watcher
    const video = { width: { ideal: 640 } };
    if (id) {
      try { return await navigator.mediaDevices.getUserMedia({ video: { ...video, deviceId: { exact: id } }, audio: false }); }
      catch (e) { if (e.name !== "OverconstrainedError" && e.name !== "NotFoundError") throw e; }    // unplugged: use the default
    }
    return navigator.mediaDevices.getUserMedia({ video, audio: false });
  }
  const BILDQUELLEN = {
    bildschirm: { breite: 1024, holen: () => navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 2 }, audio: false }) },
    kamera: { breite: 640, holen: kameraHolen },
  };

  async function bildUmschalten(art) {
    const quelle = BILDQUELLEN[art];
    if (!z.an || !quelle) return;
    const nr = ++z.bildNr;                   // a newer click or hanging up makes a pending request obsolete
    if (z.bildArt === art) return bildAus();
    let strom;
    try { strom = await quelle.holen(); }
    catch (e) { if (art === "kamera") melden("hinweis", "Kamera: " + (e.message || e.name)); return; }
    if (nr !== z.bildNr || !z.an) { strom.getTracks().forEach((t) => t.stop()); return; }
    bildAus();                               // stops the other source first
    z.bildStrom = strom; z.bildArt = art;
    strom.getVideoTracks()[0].onended = () => { if (z.bildStrom === strom) bildAus(); };
    const v = document.createElement("video");
    v.muted = true; v.playsInline = true; v.srcObject = strom;
    const c = document.createElement("canvas"), g = c.getContext("2d");
    z.bildTimer = setInterval(() => {        // at most 1 frame per second
      if (!z.bereit || !v.videoWidth) return;
      const f = Math.min(1, quelle.breite / v.videoWidth);
      c.width = Math.round(v.videoWidth * f); c.height = Math.round(v.videoHeight * f);
      g.drawImage(v, 0, 0, c.width, c.height);
      c.toBlob(async (b) => {
        if (!b) return;
        const data = b64(await b.arrayBuffer());
        if (z.bildStrom !== strom || !z.bereit) return;       // switched off while encoding
        senden({ realtimeInput: { video: { data, mimeType: "image/jpeg" } } });
        z.sek.bild += 1;
      }, "image/jpeg", 0.6);
    }, 1000);
    melden("bild", art);
    v.play().catch(() => {});                // rejects only if the source is switched off right away
  }
  function bildAus() {
    clearInterval(z.bildTimer); z.bildTimer = null;
    if (z.bildStrom) z.bildStrom.getTracks().forEach((t) => t.stop());
    z.bildStrom = z.bildArt = null;
    melden("bild", null);
  }

  // ------------------------------------------------------------------ tools
  async function serverWerkzeug(call, abbruch) {
    const r = await fetch("/api/plugin/geminilive/werkzeug", {
      method: "POST", credentials: "same-origin", cache: "no-store", signal: abbruch.signal,
      headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
      body: JSON.stringify({ sitzung: z.sitzung, name: call.name, args: call.args || {} }),
    });
    if (!r.ok || !r.body) { let j = {}; try { j = await r.json(); } catch (e) {} return "FEHLER: " + (j.fehler || "HTTP " + r.status); }
    const leser = r.body.getReader(), dec = new TextDecoder(); let rest = "", ergebnis = "FEHLER: keine Antwort";
    for (;;) {
      const { value, done } = await leser.read();
      if (done) break;
      rest += dec.decode(value, { stream: true });
      let i;
      while ((i = rest.indexOf("\n")) >= 0) {
        const z1 = rest.slice(0, i); rest = rest.slice(i + 1);
        if (!z1.trim()) continue;
        let ev; try { ev = JSON.parse(z1); } catch (e) { continue; }
        if (ev.t === "ergebnis") ergebnis = ev.text;
        else melden("ereignis", { id: call.id, ereignis: ev });
      }
    }
    return ergebnis;
  }

  // ------------------------------------------------------------------ voice only: the chosen model thinks
  // The chat path without the chat panel (Live page): the same stream kern/chat.js reads, approvals as "ereignis".
  async function chatFragen(text, signal, id, zwischen) {
    const r = await fetch("/api/chat", {
      method: "POST", credentials: "same-origin", cache: "no-store", signal,
      headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
      body: JSON.stringify(Object.assign({ text, gesprochen: true, mund: "Gemini Live, Stimme " + z.stimme },
        z.gespraech ? { gespraech: z.gespraech } : {})),
    });
    if (!r.ok || !r.body) { let j = {}; try { j = await r.json(); } catch (e) {} throw new Error(j.fehler || "HTTP " + r.status); }
    const leser = r.body.getReader(), dec = new TextDecoder(); let rest = "", antwort = null, fehler = "";
    for (;;) {
      const { value, done } = await leser.read();
      if (done) break;
      rest += dec.decode(value, { stream: true });
      let i;
      while ((i = rest.indexOf("\n")) >= 0) {
        const z1 = rest.slice(0, i); rest = rest.slice(i + 1);
        let ev; try { ev = JSON.parse(z1); } catch (e) { continue; }
        if (ev.t === "gespraech") z.gespraech = ev.id;
        else if (ev.t === "zwischen" && zwischen) zwischen(ev.text || "");
        else if (ev.t === "fertig") antwort = ev.text || "";
        else if (ev.t === "fehler") fehler = ev.text || "Fehler";
        else if (ev.t === "aktion" || ev.t === "mission") melden("ereignis", { id, ereignis: ev });
      }
    }
    if (antwort === null) throw new Error(fehler || "keine Antwort");
    return antwort;
  }
  function gehirnFragen(text, signal, id, zwischen) {
    const fn = window.JarvisLive.gehirn;
    return fn ? fn(text, signal, id, zwischen) : chatFragen(text, signal, id, zwischen);
  }
  const aussprache = (r) => (Array.isArray(r.aussprache) ? r.aussprache : []).filter((p) => Array.isArray(p) && p.length === 2).slice(0, 100);
  // The spoken form of a text (setting "aussprache" of the core, e.g. Ralph = Ralf; also "Ralphs"). The chat keeps
  // the written form. Gemini reads verbatim, so without this it says names the English way.
  function sprechbar(text) {
    let t = String(text);
    for (const [a, b] of z.aussprache) {
      const muster = a.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      t = t.replace(new RegExp("(?<![\\p{L}\\p{N}_])" + muster + "(?=(?:s|es)?(?![\\p{L}\\p{N}_]))", "giu"), () => b);
    }
    return t;
  }
  // Rough share of the answer's words that Gemini said, for the log: does it read out verbatim?
  function treue(soll, ist) {
    const woerter = (t) => (String(t).toLowerCase().match(/[\p{L}\p{N}]+/gu) || []);
    const a = woerter(soll), b = new Map();
    for (const w of woerter(ist)) b.set(w, (b.get(w) || 0) + 1);
    if (!a.length) return 100;
    let treffer = 0;
    for (const w of a) if (b.get(w)) { treffer++; b.set(w, b.get(w) - 1); }
    return Math.round((treffer / a.length) * 100);
  }
  // One answer of the chosen model, measured from the user's last transcribed words to Gemini's first sound
  function runde(art) { z.runde = { art, start: Date.now(), sprache: z.gehoertUm, antwort: "", gesagt: "", ton: false }; }
  // Measured with the real model: Gemini sometimes calls antwort_holen a second time for the same words, mostly right
  // after getting the answer and before reading it. The second call gets the same answer (after the first one, never
  // before it), without asking the chosen model again; only an answer that was already heard is not repeated.
  const DOPPELT_MS = 15000;
  const gleich = (t) => String(t).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  async function antwortHolen(call, abbruch) {
    const text = String((call.args && call.args.text) || "").trim() || z.gehoert.trim();
    const neuGehoert = z.gehoert.trim();
    z.gehoert = "";
    const gleicheWorte = z.letzte && gleich(z.letzte.text) === gleich(text);
    if (gleicheWorte && (!z.letzte.fertig || (Date.now() - z.letzte.um < DOPPELT_MS && !neuGehoert))) {
      const erste = z.letzte;
      const antwort = await erste.antwort;
      log("mund.doppelt", { nach_ms: Date.now() - erste.um, schon_gehoert: erste.gehoert, gleiche_antwort: !erste.gehoert });
      return erste.gehoert ? "" : antwort;
    }
    let fertig = null;
    const letzte = z.letzte = { text, um: Date.now(), gehoert: false, antwort: new Promise((ok) => { fertig = ok; }) };
    try { return await antwortNeu(call, abbruch, text); }
    catch (e) { fertig(""); throw e; }
    finally { letzte.fertig = true; fertig(letzte.ergebnis || ""); }
  }
  async function antwortNeu(call, abbruch, text) {
    const letzte = z.letzte;
    const ergebnis = (t) => { letzte.ergebnis = t; return t; };
    runde("werkzeug");
    log("mund.frage", { nach_sprache_ms: z.runde.sprache ? z.runde.start - z.runde.sprache : undefined, zeichen: text.length });
    if (!text) return "";
    // A tool of the chosen model takes a moment (project state): the chat path says so first ("zwischen"). Gemini
    // reads that sentence right away as the tool result, the real answer follows once that sentence is out.
    let melden = null;
    const zwischen = new Promise((ok) => { melden = ok; });
    const nr = z.anruf;
    try {
      const anfrage = Promise.resolve(gehirnFragen(text, abbruch.signal, call.id, (satz) => melden(String(satz || ""))));
      const erst = await Promise.race([anfrage.then((a) => ({ antwort: String(a) })), zwischen.then((satz) => ({ satz }))]);
      if (erst.satz) {
        log("mund.zwischen", { gehirn_ms: Date.now() - z.runde.start });
        const n = z.nachreich = { text: null, frei: false };
        melden("werkzeug", { id: "nachreich", name: "antwort_holen" });      // auflegen.js: an answer is on its way
        anfrage.then((a) => String(a), (e) => (abbruch.signal.aborted ? null : "FEHLER: " + (e.message || e))).then((a) => {
          melden("werkzeug-ende", { id: "nachreich" });
          if (a === null || n !== z.nachreich) return;
          if (nr !== z.anruf) { z.nachreich = null; return spaet(a); }
          n.text = a;
          if (n.frei) nachreichen();
        });
        return ergebnis(sprechbar(erst.satz));
      }
      const antwort = sprechbar(erst.antwort);
      z.runde.antwort = antwort; z.runde.fertig = Date.now();
      log("mund.antwort", { gehirn_ms: z.runde.fertig - z.runde.start, zeichen: antwort.length });
      return ergebnis(antwort);
    } catch (e) {
      if (abbruch.signal.aborted) throw e;
      log("mund.fehler", { gehirn_ms: Date.now() - z.runde.start, text: e.message || String(e) });
      return ergebnis("FEHLER: " + (e.message || e));
    }
  }
  // Gemini answered on its own: its sound was dropped, the chosen model answers instead and Gemini reads that out
  function selbstFragen() {
    const text = z.gehoert.trim();
    z.gehoert = "";
    log("mund.eigenantwort-verworfen", { ms: Math.round(z.eigen * 1000), gehoert: !!text });
    z.eigen = 0;
    return nachholen(text);
  }
  async function nachholen(text) {
    const nr = z.anruf;
    if (!text) return;
    runde("nachgeholt");
    zustand("denken");
    const abbruch = new AbortController(), id = "nachgeholt-" + Date.now();
    z.laufend.set(id, abbruch); z.halten.add(id);
    melden("werkzeug", { id, name: "antwort_holen" });
    let antwort;
    try { antwort = String(await gehirnFragen(text, abbruch.signal, id)); }
    catch (e) { antwort = abbruch.signal.aborted ? null : "FEHLER: " + (e.message || e); }
    finally { z.laufend.delete(id); z.halten.delete(id); melden("werkzeug-ende", { id }); }
    if (antwort !== null && nr !== z.anruf) return spaet(antwort);
    if (antwort === null || nr !== z.anruf || !z.runde) return;
    z.runde.antwort = sprechbar(antwort); z.runde.fertig = Date.now();
    log("mund.antwort", { gehirn_ms: z.runde.fertig - z.runde.start, zeichen: antwort.length, nachgeholt: true });
    if (!antwort) return zustand("hoeren");
    z.runde.gesendet = Date.now();
    vorlesen(/^FEHLER/.test(antwort) ? "Moment, da hakt was." : antwort);
  }
  // the answer that came after a filler sentence: read out once Gemini has said the sentence (its turn is over)
  function nachreichen() {
    const n = z.nachreich;
    z.nachreich = null;
    if (!n || n.text === null) return;
    z.runde = z.runde || { art: "werkzeug", start: Date.now(), sprache: 0, gesagt: "", ton: false };
    z.runde.art = "nach-zwischensatz"; z.runde.antwort = sprechbar(n.text); z.runde.fertig = Date.now(); z.runde.ton = false; z.runde.gesagt = "";
    log("mund.antwort", { gehirn_ms: z.runde.fertig - z.runde.start, zeichen: n.text.length, nach_zwischensatz: true });
    if (!n.text) return zustand("hoeren");
    z.runde.gesendet = Date.now();
    vorlesen(/^FEHLER/.test(n.text) ? "Moment, da hakt was." : n.text);
  }
  const WOERTLICH = "Lies jetzt genau diesen Text wörtlich vor, Wort für Wort, ohne etwas hinzuzufügen, und rufe kein Werkzeug auf:\n";
  function vorlesen(text) { return sagen(WOERTLICH + sprechbar(text)); }
  // The chosen model answered after the call ended (hung up while it was still thinking, e.g. waking up): the page
  // says it in the chosen voice (event "spaet", zentrale.js). An error is not said.
  function spaet(text) {
    text = String(text || "");
    if (!text || /^FEHLER/.test(text)) return log("mund.spaet-verworfen", { grund: text ? "Fehler" : "leer" });
    log("mund.spaet", { zeichen: text.length });
    melden("spaet", { text });
  }
  // Something the page has to say during a call (wach.js): only while Gemini waits for nothing else
  function vorlesenWennFrei(text) {
    if (!z.an || !z.bereit || z.laufend.size || z.nachreich || z.zustand === "sprechen" || z.zustand === "denken") return false;
    return vorlesen(text);
  }

  const LEINWAND = { leinwand_zeigen: "zeigen", leinwand_schliessen: "schliessen" };    // drawn here, not by the server
  function leinwand(call) {
    melden("leinwand", { name: call.name, args: call.args || {} });
    return window.Leinwand[LEINWAND[call.name]](call.args || {});
  }

  // ------------------------------------------------------------------ the audio gate (voice only)
  // Open after antwort_holen or an app hint. It closes when Gemini has spoken in that turn, or when the user starts a
  // new turn. Measured order at Google: the toolCall and the turnComplete of its turn arrive together, BEFORE our
  // answer. A turnComplete while an answer is still waiting for its sound therefore must not close it (that made Live
  // stay silent: a fast or a duplicate answer was sent before that turnComplete was handled).
  function torAuf(warum) {
    if (!z.darf) log("mund.tor-auf", { warum });
    z.darf = true; z.tonImTor = false;
  }
  function torZu(warum) {
    if (z.darf) log("mund.tor-zu", { warum, ton: z.tonImTor, wartete: z.wartet });
    z.darf = false; z.wartet = false;
  }

  async function werkzeuge(calls) {
    zustand("denken");
    const nr = z.anruf;
    for (const call of calls) {
      // answers of antwort_holen go out in the order of the calls, also when a later one (a duplicate) is ready first
      const kette = z.mund && call.name === "antwort_holen" ? { vorher: z.kette, los: null } : null;
      if (kette) z.kette = new Promise((ok) => { kette.los = ok; });
      try {
      const abbruch = new AbortController();
      const gehirn = z.mund && call.name === "antwort_holen";
      z.laufend.set(call.id, abbruch);
      if (gehirn) z.halten.add(call.id);
      melden("werkzeug", { id: call.id, name: call.name });
      let ergebnis;
      try {
        if (z.mund && call.name === "antwort_holen") { torAuf("antwort_holen"); ergebnis = await antwortHolen(call, abbruch); }
        else if (Object.prototype.hasOwnProperty.call(LEINWAND, call.name)) ergebnis = leinwand(call);
        else ergebnis = await serverWerkzeug(call, abbruch);
      } catch (e) {
        if (abbruch.signal.aborted) continue;
        ergebnis = "FEHLER: " + (e.message || e);
      } finally { z.laufend.delete(call.id); z.halten.delete(call.id); melden("werkzeug-ende", { id: call.id }); }
      if (kette) await kette.vorher;
      if (abbruch.signal.aborted) continue;
      if (nr !== z.anruf) {                     // hung up meanwhile: the answer is said by the page
        if (gehirn && !z.nachreich) spaet(ergebnis);
        continue;
      }
      if (z.runde && call.name === "antwort_holen") z.runde.gesendet = Date.now();
      if (z.mund && call.name === "antwort_holen" && String(ergebnis)) z.wartet = true;      // its sound is still to come
      senden({ toolResponse: { functionResponses: [{ id: call.id, name: call.name, response: { result: String(ergebnis).slice(0, 8000) } }] } });
      log("werkzeug.antwort", { id: String(call.id).slice(0, 40), name: call.name, zeichen: String(ergebnis).length });
      } finally { if (kette) kette.los(); }
    }
  }

  // ------------------------------------------------------------------ waking up: Jarvis never leaves a call unanswered
  // A text turn of the app. Gemini only transcribes audio, so it never shows up as something the user said.
  function sagen(auftrag) {
    if (!z.an || !z.bereit) return false;
    const text = "[Hinweis der App, nicht vom Nutzer gesprochen] " + auftrag;
    torAuf("hinweis der app"); z.wartet = true;      // what the app asks for may be heard (voice only)
    senden({ clientContent: { turns: [{ role: "user", parts: [{ text }] }], turnComplete: true } });
    return true;
  }
  function gruessen(warum) {
    const W = window.JarvisWach;
    if (z.mund && W && W.laedt()) {                          // the chosen model sleeps: say that instead of a greeting
      if (vorlesen(W.MOMENT)) { W.gesagt(); log("bestaetigung.wach-gesendet", { warum }); }
      return;
    }
    const wahl = GRUESSE.filter((g) => g !== letzterGruss);
    letzterGruss = wahl[Math.floor(Math.random() * wahl.length)];
    const gesendet = sagen("Der Nutzer hat dich gerade mit dem Weckwort „Hey Jarvis“ gerufen und noch nichts weiter gesagt. "
      + "Antworte jetzt sofort hörbar mit einem einzigen ganz kurzen, lockeren Satz in deiner Art, höchstens fünf Wörter, "
      + "diesmal in Richtung „" + letzterGruss + "“. Erwähne diesen Hinweis nicht und warte dann, was er sagt.");
    if (gesendet) log("bestaetigung.gruss-gesendet", { warum });
  }
  // Gemini is listening now: send what was kept, then either let it answer or greet
  function nachsenden() {
    const alles = z.puffer; z.puffer = null;
    const nach = alles.slice(z.vorab + NACHKLANG);
    const laut = (d) => d.pegel >= z.grenze;
    const lauteTeile = nach.filter(laut).length;
    // too little to judge counts as "said something": rather send it than lose it
    const gesprochen = nach.length < SPRACHE || lauteTeile >= SPRACHE || nach.slice(-SPRACHE).some(laut);
    // nothing said: leave out the wake word itself, or Gemini would answer it on top of the greeting
    const raus = gesprochen ? alles : nach;
    raus.forEach((d) => tonSenden(d.pcm));
    log("puffer.nachgesendet", { ms: raus.length * 40, bytes: raus.reduce((n, d) => n + d.pcm.byteLength, 0),
      weggelassen_ms: (alles.length - raus.length) * 40, laut_ms: lauteTeile * 40, gesprochen });
    if (gesprochen) nachfassen(Date.now());
    else gruessen("nach dem Weckwort still");
  }
  // What sounded like speech may have been noise: without any reaction of Gemini, greet once it is quiet
  function nachfassen(seit) {
    z.nachfrage = setTimeout(() => {
      const jetzt = Date.now();
      if (jetzt - Math.max(z.lautZuletzt, seit) < NACHFASSEN && jetzt - seit < NACHFASSEN_SPAET) return nachfassen(seit);
      z.nachfrage = 0;
      gruessen("keine Reaktion auf den nachgesendeten Ton");
    }, 250);
  }
  function reagiert() { if (z.nachfrage) { clearTimeout(z.nachfrage); z.nachfrage = 0; } }

  // ------------------------------------------------------------------ an announcement without a call
  // The page has something to say while no call runs (room watcher): a short connection of its own in the chosen voice,
  // without microphone and tools, that reads this one text and closes. Resolves true if Gemini spoke it (also if a call
  // or ansageStopp() cut it off), false if nothing was heard: then the caller says it another way.
  const ANSAGE_WARTEN = 8000;          // ms until the first sound
  const ANSAGE_GRENZE = 30000;         // ms altogether
  const VORLESER = "Du bist nur die Stimme einer App. Lies jeden Text, den sie dir schickt, wörtlich auf Deutsch vor "
    + "und sage sonst nichts.";
  let ansageEnde = null;               // ends the announcement that is running
  function ansageStopp() { if (ansageEnde) ansageEnde("abgebrochen"); }
  function ansage(text) {
    text = String(text || "").trim();
    if (z.an || !text) return Promise.resolve(false);
    ansageStopp();
    z.t0 = Date.now();
    return new Promise((fertig) => {
      let ws = null, ton = false, gelesen = false, vorbei = false, rest = 0;
      const verbrauch = zaehler();
      const uhr = setTimeout(() => { if (!ton) schluss("kein Ton"); }, ANSAGE_WARTEN);
      const grenze = setTimeout(() => schluss("zu lange"), ANSAGE_GRENZE);
      // grund "": read to the end. Anything else stops the sound at once.
      function schluss(grund) {
        if (vorbei) return;
        vorbei = true; ansageEnde = null;
        clearTimeout(uhr); clearTimeout(grenze); clearTimeout(rest);
        if (ws) { try { ws.close(); } catch (e) {} }
        if (grund) stille();
        verbrauchSenden(verbrauch, true);                     // counted like a call
        log("ansage.ende", { grund, ton, zeichen: text.length });
        fertig(ton || grund === "abgebrochen");
      }
      ansageEnde = schluss;
      (async () => {
        const r = await window.Jarvis.api("/api/plugin/geminilive/start", {});
        if (vorbei) return;
        if (!r.ok) return schluss(r.fehler || "Start abgelehnt");
        z.aussprache = aussprache(r);
        const ctx = ausgabe();
        await ctx.resume();                                   // stays pending while the browser blocks sound
        if (vorbei) return;
        ws = new WebSocket(WS + "?access_token=" + encodeURIComponent(r.token));
        const hin = (obj) => ws.send(JSON.stringify(obj));
        ws.onopen = () => hin({ setup: { model: "models/" + r.modell,
          generationConfig: { responseModalities: ["AUDIO"], speechConfig: { voiceConfig: { prebuiltVoiceConfig: { voiceName: r.stimme } } } },
          systemInstruction: { parts: [{ text: VORLESER }] } } });
        ws.onmessage = async (e) => {
          let t = e.data;
          if (t instanceof Blob) t = await t.text();
          let m; try { m = JSON.parse(t); } catch (x) { return; }
          if (vorbei) return;
          verbrauch.nachricht(m);
          if (gelesen) return;
          if (m.setupComplete) hin({ clientContent: { turns: [{ role: "user", parts: [{ text: WOERTLICH + sprechbar(text) }] }], turnComplete: true } });
          const c = m.serverContent;
          if (!c) return;
          for (const p of (c.modelTurn && c.modelTurn.parts) || []) {
            const d = p.inlineData;
            if (!d || !d.data || !/^audio\//.test(d.mimeType || "")) continue;
            ton = true;
            abspielen(d.data, Number(((d.mimeType || "").match(/rate=(\d+)/) || [])[1]) || 24000);
          }
          if (c.turnComplete) {                               // all sound is here: close, then let it play out
            gelesen = true;
            try { ws.close(); } catch (x) {}
            rest = setTimeout(() => schluss(ton ? "" : "kein Ton"), Math.max(0, (z.naechste - ctx.currentTime) * 1000));
          }
        };
        ws.onclose = (e) => { if (!gelesen) schluss("Verbindung beendet" + (e && e.reason ? ": " + e.reason : "")); };
      })().catch((e) => schluss(e.message || String(e)));
    });
  }

  // ------------------------------------------------------------------ Gemini messages
  function transkript(wer, teil) {
    melden("transkript", { wer, teil, neu: !z.offen[wer] });
    z.offen[wer] = true;
    if (!z.mund) z.mitschrift[wer] += teil;
  }
  // Gemini thinks itself: what was said goes into the chat conversation (the voice only path saves it through the
  // chat). Sent once a turn is over or interrupted and when the call ends; the server answers with the conversation.
  function mitschreiben() {
    const m = z.mitschrift, zeilen = [];
    for (const wer of ["nutzer", "jarvis"]) { const text = m[wer].trim(); if (text) zeilen.push({ wer, text }); }
    z.mitschrift = { nutzer: "", jarvis: "" };
    if (z.mund || !zeilen.length || !z.sitzung) return;
    window.Jarvis.api("/api/plugin/geminilive/verlauf", { sitzung: z.sitzung, zeilen }).then((r) => {
      if (!r || !r.ok || !r.gespraech) return;
      z.gespraechId = r.gespraech;
      const chat = window.JarvisChat;                 // typing goes on in the same conversation
      if (chat && chat.weiter) chat.weiter(r.gespraech);
    });
  }
  function nachricht(m) {
    z.verbrauch.nachricht(m);
    if (m.setupComplete) {
      // verloren_ms: microphone sound that came before Gemini was listening, davon_laut_ms: the part that was not quiet
      log("ws.setup-complete", { verloren_ms: (z.mess.weg || 0) * 40, davon_laut_ms: (z.mess.laut || 0) * 40 });
      z.mess.weg = z.mess.laut = 0;
      z.bereit = true; z.versuche = 0; zustand("hoeren");
      if (z.puffer) nachsenden();
      if (z.ersteFrage) {                    // voice by call: the question was heard before the call
        const frage = z.ersteFrage; z.ersteFrage = "";
        log("zuruf.frage", { zeichen: frage.length });
        if (z.mund) nachholen(frage);
        else sagen("Der Nutzer hat gerade gefragt: " + frage + "\nAntworte ihm jetzt darauf.");
      }
      return;
    }
    if (m.sessionResumptionUpdate && m.sessionResumptionUpdate.resumable && m.sessionResumptionUpdate.newHandle) z.handle = m.sessionResumptionUpdate.newHandle;
    if (m.goAway) { log("ws.goaway"); neuVerbinden(); return; }
    if (m.toolCall) { reagiert(); werkzeuge(m.toolCall.functionCalls || []); }
    if (m.toolCallCancellation) for (const id of m.toolCallCancellation.ids || []) { const a = z.laufend.get(id); if (a) a.abort(); }
    const c = m.serverContent;
    if (!c) return;
    if (c.interrupted) {
      if (z.quellen.length) log("mund.ton-abgebrochen", { grund: "Gemini meldet Unterbrechung", teile: z.quellen.length });
      stille(); z.offen.jarvis = false; if (z.mund) torZu("unterbrochen"); z.eigen = 0; z.nachreich = null; zustand("hoeren");
      mitschreiben();
    }
    if (c.inputTranscription && c.inputTranscription.text) {
      einmal("transkript.erstes-gehoert");                     // only that it happened, never the words
      reagiert();
      if (!z.offen.nutzer) {
        z.gehoert = "";
        // a new turn of the user: what was still waiting for sound will not come any more
        if (z.mund && z.darf && z.laufend.size === 0) torZu("neuer Turn des Nutzers");
      }
      z.gehoert += c.inputTranscription.text; z.gehoertUm = Date.now();
      transkript("nutzer", c.inputTranscription.text);
    }
    for (const p of (c.modelTurn && c.modelTurn.parts) || []) {
      const d = p.inlineData;
      if (d && d.data && /^audio\//.test(d.mimeType || "")) {
        const rate = Number(((d.mimeType || "").match(/rate=(\d+)/) || [])[1]) || 24000;
        if (z.mund && !z.darf) {                                       // Gemini's own answer
          if (!z.eigen) log("mund.ton-verworfen", { grund: "Tor zu: weder antwort_holen noch ein Hinweis der App in diesem Turn" });
          z.eigen += (d.data.length * 3 / 4) / 2 / rate; continue;
        }
        z.tonImTor = true; z.wartet = false;
        if (z.letzte && z.letzte.ergebnis) z.letzte.gehoert = true;
        if (z.runde && z.runde.fertig && !z.runde.ton) {
          const r = z.runde, jetzt = Date.now();
          r.ton = true;
          log("mund.erster-ton", { art: r.art, gesamt_ms: r.sprache ? jetzt - r.sprache : undefined, gehirn_ms: r.fertig - r.start,
            nach_antwort_ms: jetzt - (r.gesendet || r.fertig) });
        }
        einmal("audio.erstes-empfangen", { wiedergabe: z.ausCtx ? z.ausCtx.state : "neu" });
        reagiert();
        abspielen(d.data, rate); zustand("sprechen");
      }
    }
    if (c.outputTranscription && c.outputTranscription.text && !(z.mund && !z.darf)) {
      if (z.runde) z.runde.gesagt += c.outputTranscription.text;
      z.offen.nutzer = false;
      reagiert();
      transkript("jarvis", c.outputTranscription.text);
    }
    if (c.turnComplete) {
      z.offen.nutzer = z.offen.jarvis = false;
      mitschreiben();
      if (z.runde && z.runde.ton) {
        log("mund.treue", { prozent: treue(z.runde.antwort, z.runde.gesagt), zeichen: z.runde.antwort.length });
        z.runde = null;
      }
      if (z.mund && z.laufend.size === 0) {
        const eigen = z.eigen > 0 && !z.darf;
        if (z.darf && z.wartet && !z.tonImTor) {
          log("mund.tor-bleibt", { grund: "Turn ohne Ton, die Antwort wartet noch auf ihren Ton" });
        } else {
          const gesprochen = z.tonImTor;
          if (z.darf) torZu(gesprochen ? "Gemini hat gesprochen" : "Turn zu Ende");
          if (z.nachreich && gesprochen) { z.nachreich.frei = true; if (z.nachreich.text !== null) nachreichen(); }
          else if (eigen) selbstFragen();
        }
      }
    }
  }

  // ------------------------------------------------------------------ connection
  // Why Google closed the connection (same words as fehler_art in modul.py)
  function grundVon(text) {
    if (/quota|exhausted|rate.?limit|too many requests/i.test(text)) return "kontingent";
    if (/api.?key|permission|unauthori|unauthenticated/i.test(text)) return "schluessel";
    return "";
  }

  async function verbinden() {
    const nr = z.anruf;
    zustand("verbinden");
    const frage = Date.now();
    log("token.start", { versuch: z.versuche });
    const r = await window.Jarvis.api("/api/plugin/geminilive/start", Object.assign({ sitzung: z.sitzung },
      z.gespraechId ? { gespraech: z.gespraechId } : {}));
    log("token.antwort", { ms: Date.now() - frage, ok: !!r.ok, status: r._status, fehler: r.ok ? undefined : r.fehler,
      art: r.art, schon_aufgelegt: nr !== z.anruf || undefined });
    if (nr !== z.anruf) return;
    if (!r.ok) throw Object.assign(new Error(r.fehler || "Start fehlgeschlagen"), { grund: r.art || "" });
    z.sitzung = r.sitzung; z.bereit = false; z.mund = !!r.mund; z.stimme = r.stimme || "";
    z.aussprache = aussprache(r);
    z.mess["audio.erstes-gesendet"] = z.mess["audio.erstes-empfangen"] = false;
    const aufbau = Date.now();
    log("ws.aufbau");
    const ws = new WebSocket(WS + "?access_token=" + encodeURIComponent(r.token));
    z.ws = ws;
    ws.onopen = () => {
      log("ws.offen", { ms: Date.now() - aufbau });
      const setup = {
        model: "models/" + r.modell,
        generationConfig: { responseModalities: ["AUDIO"], speechConfig: { voiceConfig: { prebuiltVoiceConfig: { voiceName: r.stimme } } } },
        systemInstruction: { parts: [{ text: r.anweisung }] },
        tools: [{ functionDeclarations: r.werkzeuge }],
        inputAudioTranscription: {}, outputAudioTranscription: {},
        // Gemini's own voice detection ends the turn only after a real pause (setting "sprechpause_ms"), so a long
        // answer with a breath in it is not cut off. Field names: Live API, BidiGenerateContentSetup.
        realtimeInputConfig: { automaticActivityDetection: { disabled: false, endOfSpeechSensitivity: "END_SENSITIVITY_LOW",
          silenceDurationMs: r.pause_ms || 1500 } },
        contextWindowCompression: { slidingWindow: {} },
        sessionResumption: z.handle ? { handle: z.handle } : {},
      };
      ws.send(JSON.stringify({ setup }));
      log("ws.setup-gesendet");
    };
    ws.onerror = () => { if (z.ws === ws) log("ws.fehler", { ms: Date.now() - aufbau }); };
    ws.onmessage = async (e) => {
      let t = e.data;
      if (t instanceof Blob) t = await t.text();
      let m; try { m = JSON.parse(t); } catch (x) { return; }
      if (z.ws !== ws) return;                       // a late message of a call that is already over
      nachricht(m);
    };
    ws.onclose = (e) => {
      if (z.ws !== ws) return;
      log("ws.zu", { code: e.code, grund: e.reason, ms: Date.now() - aufbau, war_bereit: z.bereit });
      z.bereit = false;
      if (!z.an) return;
      const grund = grundVon(e.reason || "");
      if (grund) return ende("Gemini: " + e.reason, true, grund);          // trying again would not help
      neuVerbinden(e.reason);
    };
  }

  async function neuVerbinden(grund) {
    if (!z.an) return;
    log("neuverbinden", { versuch: z.versuche + 1, grund });
    if (++z.versuche > 3) return ende("Verbindung verloren" + (grund ? ": " + grund : ""), true);
    const alt = z.ws; z.ws = null;
    try { if (alt) alt.close(); } catch (e) {}
    const nr = z.anruf;
    try { await verbinden(); } catch (e) { if (nr === z.anruf) ende(e.message, true, e.grund); }
  }

  // What Google counts (usageMetadata of the Live messages), by price class. It reports per turn; of several reports
  // within one turn only the last one counts.
  function zaehler() {
    let offen = null, wartet = false, summe = null, gesehen = false;
    const dazu = (art, n) => { if (n > 0) { summe = summe || {}; summe[art] = (summe[art] || 0) + n; } };
    function buchen(u) {
      // sorted by modality; what Google does not break down counts as `sonst`
      const teil = (liste, gesamt, sonst, ende) => {
        let drin = 0;
        for (const d of liste || []) {
          const art = d.modality === "AUDIO" ? "audio" : d.modality === "TEXT" ? "text" : ende === "_ein" ? "bild" : "text";
          dazu(art + ende, d.tokenCount || 0); drin += d.tokenCount || 0;
        }
        dazu(sonst + ende, (gesamt || 0) - drin);
      };
      teil(u.promptTokensDetails, u.promptTokenCount, "audio", "_ein");
      teil(u.toolUsePromptTokensDetails, u.toolUsePromptTokenCount, "text", "_ein");
      teil(u.responseTokensDetails, u.responseTokenCount, "audio", "_aus");
      dazu("text_aus", u.thoughtsTokenCount || 0);                     // thinking is billed as text output
    }
    return {
      nachricht(m) {
        const c = m.serverContent || {};
        if (c.modelTurn || c.inputTranscription) wartet = false;
        if (m.usageMetadata) {
          gesehen = true;
          if (wartet) { buchen(m.usageMetadata); wartet = false; } else offen = m.usageMetadata;
        }
        if (c.turnComplete) { if (offen) buchen(offen); else wartet = true; offen = null; }
      },
      // what has not been handed out yet; ende: also the report of a turn that never completed
      holen(ende) {
        if (ende && offen) { buchen(offen); offen = null; }
        const s = summe; summe = null;
        return s;
      },
      gesehen: () => gesehen,
    };
  }
  // Sends the use since the last time to the server: tokens as soon as Google reports them, else seconds.
  // anruf: {anruf, dauer, ende} of a call (the cost book counts calls and minutes), sent at the end also without use
  function verbrauchSenden(zaehl, ende, anruf) {
    const s = z.sek; z.sek = { ein: 0, aus: 0, bild: 0 };
    const token = zaehl.holen(ende);
    const leer = zaehl.gesehen() ? !token : !s.ein && !s.aus && !s.bild;
    if (leer && !(anruf && ende)) return null;
    return window.Jarvis.api("/api/plugin/geminilive/kosten", Object.assign(zaehl.gesehen() ? { token: token || {} } : s, anruf || {}));
  }
  async function kostenMelden(ende) {
    ende = ende === true;
    const r = await verbrauchSenden(z.verbrauch, ende, { anruf: z.kennung, dauer: Math.round((Date.now() - z.t0) / 1000), ende });
    if (!r || !r.ok) return;
    z.usd += r.usd || 0; z.liste += r.liste_usd || 0;
    melden("kosten", z.usd ? "≈ " + (z.usd * 0.86).toFixed(3) + " € in diesem Gespräch"
      : "kostenloser Tarif" + (z.liste ? " · wäre ≈ " + (z.liste * 0.86).toFixed(3) + " €" : ""));
  }
  // 32 hex characters, the form the server accepts as the id of a call
  function kennung() {
    const u = new Uint8Array(16);
    if (window.crypto && window.crypto.getRandomValues) window.crypto.getRandomValues(u);
    else for (let i = 0; i < u.length; i++) u[i] = Math.floor(Math.random() * 256);
    return Array.from(u, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  async function start(opt) {
    const mikro = (opt && opt.mikro) || null;
    if (z.an) {
      if (mikro) mikro.schliessen();
      return log("start-ignoriert", { grund: "läuft schon", zustand: z.zustand });
    }
    ansageStopp();                           // a call is more important than an announcement
    z.t0 = Date.now(); z.mess = {};
    z.uebernahme = mikro; z.puffer = null; z.vorab = 0; z.grenze = 0.05; z.lautZuletzt = 0;
    z.gespraech = null; z.darf = false; z.wartet = false; z.tonImTor = false; z.eigen = 0; z.gehoert = ""; z.gehoertUm = 0; z.runde = null; z.nachreich = null;
    z.ersteFrage = String((opt && opt.frage) || "").trim(); z.letzte = null; z.verbrauch = zaehler();
    z.kennung = kennung(); z.liste = 0; z.mitschrift = { nutzer: "", jarvis: "" };
    z.sitzung = null;                        // a tool runner of its own on the server for each call (modul.py Sitzungen)
    // the conversation open in the chat panel, so that the call knows what was just said (gespraech: kern/chat.js)
    const chat = window.JarvisChat;
    z.gespraechId = (chat && typeof chat.gespraech === "function" && chat.gespraech()) || null;
    log("start", { weckruf: !!(opt && opt.weckruf) });
    const nr = ++z.anruf;
    z.an = true; z.versuche = 0; z.handle = null; z.usd = 0; z.offen.nutzer = z.offen.jarvis = false;
    zustand("verbinden");
    if (opt && opt.weckruf) melden("weckruf");
    try {
      await mikroAn(nr);
      if (nr !== z.anruf) return;
      const wieder = ausgabe();
      log("wiedergabe.warten", { zustand: wieder.state });    // no "bereit" after this: the browser still blocks sound
      await wieder.resume();
      log("wiedergabe.bereit", { zustand: wieder.state });
      if (nr !== z.anruf) return;
      pegelRunde();
      await verbinden();
      if (nr !== z.anruf) return;
      z.kostenTimer = setInterval(kostenMelden, 60000);
    } catch (e) { if (nr === z.anruf) ende(e.message || String(e), true, e.grund); }
  }

  function ende(text, fehler, grund) {
    if (!z.an) return;
    log("ende", { text, fehler: !!fehler, grund, war_bereit: z.bereit, verloren_ms: (z.mess.weg || 0) * 40 });
    z.an = false; z.bereit = false; z.anruf++;
    const ws = z.ws; z.ws = null;
    try { if (ws) ws.close(); } catch (e) {}
    reagiert(); stille(); mikroAus(); z.bildNr++; bildAus();
    for (const [id, a] of z.laufend) if (!z.halten.has(id)) a.abort();     // the chosen model may still answer: spaet()
    if (z.halten.size || z.nachreich) log("ende.antwort-offen", { fragen: z.halten.size, nachreich: !!z.nachreich });
    cancelAnimationFrame(z.bildRahmen);
    melden("pegel", { ein: 0, aus: 0 });
    clearInterval(z.kostenTimer); kostenMelden(true);
    mitschreiben();
    if (z.stumm) { z.stumm = false; melden("stumm", false); }
    zustand("aus");
    melden("ende", { text: text || "", fehler: !!fehler, grund: grund || "" });
  }

  window.addEventListener("beforeunload", () => ende());

  window.JarvisLive = {                       // aktiv() also lets the room watcher stay quiet during a Live call
    on, start, stop: (text) => ende(text), stummSchalten, bildUmschalten, sagen, ansage, ansageStopp, vorlesen: vorlesenWennFrei,
    aktiv: () => z.an, stumm: () => z.stumm, mund: () => z.mund, stimme: () => z.stimme, gehirn: null,
  };
})();
