/* Gemini Live plugin for Project FreeJarvis: speech to speech over one WebSocket (the core, without any page layout).
   Mic → 16 kHz PCM16 → Gemini; Gemini's voice (24 kHz PCM16) → speakers. Gemini's own voice activity detection decides
   when you have finished and when you cut in. The API key stays on the server: we only get a short-lived token.

   Used by the Live page (live.js) and the Zentrale (zentrale.js) through window.JarvisLive:
     start(), stop(text), aktiv(), stumm(), stummSchalten(bool), bildUmschalten("kamera"|"bildschirm"), on(name, fn)
   Events:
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
    offen: { nutzer: false, jarvis: false },
    t0: 0, mess: {},                       // diagnostic log: start of the call and what happened already
  };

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
  async function mikroAn(nr) {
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
    node.port.onmessage = (e) => {
      if (nr !== z.anruf) return;
      z.pegelEin = Math.max(z.pegelEin, e.data.pegel);
      einmal("mikro.erstes-paket");
      if (z.stumm || !z.ws || z.ws.readyState !== 1 || !z.bereit) {
        if (!z.stumm) {                    // Gemini is not listening yet: this piece (40 ms) is lost
          z.mess.weg = (z.mess.weg || 0) + 1;
          if (e.data.pegel >= 0.05) z.mess.laut = (z.mess.laut || 0) + 1;
        }
        return;
      }
      senden({ realtimeInput: { audio: { data: b64(e.data.pcm), mimeType: "audio/pcm;rate=16000" } } });
      einmal("audio.erstes-gesendet");
      z.sek.ein += 0.04;
    };
  }
  function mikroAus() {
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

  const LEINWAND = { leinwand_zeigen: "zeigen", leinwand_schliessen: "schliessen" };    // drawn here, not by the server
  function leinwand(call) {
    melden("leinwand", { name: call.name, args: call.args || {} });
    return window.Leinwand[LEINWAND[call.name]](call.args || {});
  }

  async function werkzeuge(calls) {
    zustand("denken");
    for (const call of calls) {
      const abbruch = new AbortController();
      z.laufend.set(call.id, abbruch);
      melden("werkzeug", { id: call.id, name: call.name });
      let ergebnis;
      try {
        if (Object.prototype.hasOwnProperty.call(LEINWAND, call.name)) ergebnis = leinwand(call);
        else ergebnis = await serverWerkzeug(call, abbruch);
      } catch (e) {
        if (abbruch.signal.aborted) continue;
        ergebnis = "FEHLER: " + (e.message || e);
      } finally { z.laufend.delete(call.id); melden("werkzeug-ende", { id: call.id }); }
      if (abbruch.signal.aborted) continue;
      senden({ toolResponse: { functionResponses: [{ id: call.id, name: call.name, response: { result: String(ergebnis).slice(0, 8000) } }] } });
    }
  }

  // ------------------------------------------------------------------ Gemini messages
  function transkript(wer, teil) {
    melden("transkript", { wer, teil, neu: !z.offen[wer] });
    z.offen[wer] = true;
  }
  function nachricht(m) {
    if (m.setupComplete) {
      // verloren_ms: microphone sound that came before Gemini was listening, davon_laut_ms: the part that was not quiet
      log("ws.setup-complete", { verloren_ms: (z.mess.weg || 0) * 40, davon_laut_ms: (z.mess.laut || 0) * 40 });
      z.mess.weg = z.mess.laut = 0;
      z.bereit = true; z.versuche = 0; zustand("hoeren"); return;
    }
    if (m.sessionResumptionUpdate && m.sessionResumptionUpdate.resumable && m.sessionResumptionUpdate.newHandle) z.handle = m.sessionResumptionUpdate.newHandle;
    if (m.goAway) { log("ws.goaway"); neuVerbinden(); return; }
    if (m.toolCall) werkzeuge(m.toolCall.functionCalls || []);
    if (m.toolCallCancellation) for (const id of m.toolCallCancellation.ids || []) { const a = z.laufend.get(id); if (a) a.abort(); }
    const c = m.serverContent;
    if (!c) return;
    if (c.interrupted) { stille(); z.offen.jarvis = false; zustand("hoeren"); }
    if (c.inputTranscription && c.inputTranscription.text) {
      einmal("transkript.erstes-gehoert");                     // only that it happened, never the words
      transkript("nutzer", c.inputTranscription.text);
    }
    for (const p of (c.modelTurn && c.modelTurn.parts) || []) {
      const d = p.inlineData;
      if (d && d.data && /^audio\//.test(d.mimeType || "")) {
        const rate = Number(((d.mimeType || "").match(/rate=(\d+)/) || [])[1]) || 24000;
        einmal("audio.erstes-empfangen", { wiedergabe: z.ausCtx ? z.ausCtx.state : "neu" });
        abspielen(d.data, rate); zustand("sprechen");
      }
    }
    if (c.outputTranscription && c.outputTranscription.text) {
      z.offen.nutzer = false;
      transkript("jarvis", c.outputTranscription.text);
    }
    if (c.turnComplete) { z.offen.nutzer = z.offen.jarvis = false; }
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
    const r = await window.Jarvis.api("/api/plugin/geminilive/start", { sitzung: z.sitzung });
    log("token.antwort", { ms: Date.now() - frage, ok: !!r.ok, status: r._status, fehler: r.ok ? undefined : r.fehler,
      art: r.art, schon_aufgelegt: nr !== z.anruf || undefined });
    if (nr !== z.anruf) return;
    if (!r.ok) throw Object.assign(new Error(r.fehler || "Start fehlgeschlagen"), { grund: r.art || "" });
    z.sitzung = r.sitzung; z.bereit = false;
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
        realtimeInputConfig: { automaticActivityDetection: { disabled: false } },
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

  async function kostenMelden() {
    const s = z.sek; z.sek = { ein: 0, aus: 0, bild: 0 };
    if (!s.ein && !s.aus && !s.bild) return;
    const r = await window.Jarvis.api("/api/plugin/geminilive/kosten", s);
    if (r.ok) { z.usd += r.usd || 0; melden("kosten", r.usd || z.usd ? "≈ " + (z.usd * 0.86).toFixed(3) + " € in diesem Gespräch" : "kostenloser Tarif"); }
  }

  async function start() {
    if (z.an) return log("start-ignoriert", { grund: "läuft schon", zustand: z.zustand });
    z.t0 = Date.now(); z.mess = {};
    log("start");
    const nr = ++z.anruf;
    z.an = true; z.versuche = 0; z.handle = null; z.usd = 0; z.offen.nutzer = z.offen.jarvis = false;
    zustand("verbinden");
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
    stille(); mikroAus(); z.bildNr++; bildAus();
    for (const a of z.laufend.values()) a.abort();
    cancelAnimationFrame(z.bildRahmen);
    melden("pegel", { ein: 0, aus: 0 });
    clearInterval(z.kostenTimer); kostenMelden();
    if (z.stumm) { z.stumm = false; melden("stumm", false); }
    zustand("aus");
    melden("ende", { text: text || "", fehler: !!fehler, grund: grund || "" });
  }

  window.addEventListener("beforeunload", () => ende());

  window.JarvisLive = {                       // aktiv() also lets the room watcher stay quiet during a Live call
    on, start, stop: (text) => ende(text), stummSchalten, bildUmschalten,
    aktiv: () => z.an, stumm: () => z.stumm,
  };
})();
