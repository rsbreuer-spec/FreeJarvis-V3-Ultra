/* Gemini Live plugin for Project FreeJarvis: speech to speech over one WebSocket.
   Mic → 16 kHz PCM16 → Gemini; Gemini's voice (24 kHz PCM16) → speakers. Gemini's own voice activity detection decides
   when you have finished and when you cut in. The API key stays on the server: we only get a short-lived token. */
"use strict";
(function () {
  const WS = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained";
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = String(text); return e; };

  const z = {
    ws: null, an: false, sitzung: null, handle: null, versuche: 0, cfg: null, stumm: false,
    mikroCtx: null, mikroStrom: null, ausCtx: null, naechste: 0, quellen: [],
    bildStrom: null, bildTimer: null, bildArt: null, bildNr: 0, pegelEin: 0, pegelAus: 0, zustand: "aus",
    sek: { ein: 0, aus: 0, bild: 0 }, kostenTimer: null, laufend: new Map(),
    zeileNutzer: null, zeileJarvis: null,
  };

  // ------------------------------------------------------------------ helpers
  function b64(buf) {
    const u = new Uint8Array(buf); let s = "";
    for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
    return btoa(s);
  }
  function ausB64(t) { const s = atob(t), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return u.buffer; }
  function status(text, art) { const s = $("status"); s.textContent = text; s.className = "status" + (art ? " " + art : ""); }
  function zustand(x) { z.zustand = x; status({ verbinden: "verbindet …", hoeren: "hört zu", denken: "denkt …", sprechen: "spricht", aus: "aus" }[x] || x, x === "aus" ? "" : "an"); }
  function senden(obj) { if (z.ws && z.ws.readyState === 1) z.ws.send(JSON.stringify(obj)); }
  function zeile(cls, text) { const e = el("div", "zeile " + cls, text); $("verlauf").appendChild(e); e.scrollIntoView({ block: "end" }); return e; }

  // ------------------------------------------------------------------ playback
  function abspielen(pcmB64, rate) {
    if (!z.ausCtx) z.ausCtx = new AudioContext({ sampleRate: 24000 });
    const i16 = new Int16Array(ausB64(pcmB64)), f = new Float32Array(i16.length);
    let pegel = 0;
    for (let i = 0; i < i16.length; i++) { f[i] = i16[i] / 0x8000; pegel = Math.max(pegel, Math.abs(f[i])); }
    const buf = z.ausCtx.createBuffer(1, f.length, rate || 24000);
    buf.copyToChannel(f, 0);
    const q = z.ausCtx.createBufferSource();
    q.buffer = buf; q.connect(z.ausCtx.destination);
    const jetzt = z.ausCtx.currentTime;
    z.naechste = Math.max(z.naechste, jetzt + 0.03);
    q.start(z.naechste);
    z.naechste += buf.duration;
    z.sek.aus += buf.duration;
    z.pegelAus = Math.max(z.pegelAus, pegel);
    z.quellen.push(q);
    q.onended = () => { z.quellen = z.quellen.filter((x) => x !== q); if (!z.quellen.length && z.zustand === "sprechen") zustand("hoeren"); };
  }
  function stille() { for (const q of z.quellen) { try { q.stop(); } catch (e) {} } z.quellen = []; z.naechste = 0; }

  // ------------------------------------------------------------------ microphone
  async function mikroAn() {
    if (z.mikroCtx) return;
    z.mikroStrom = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    z.mikroCtx = new AudioContext();
    await z.mikroCtx.audioWorklet.addModule("/plugins/geminilive/web/mikro.js");
    const node = new AudioWorkletNode(z.mikroCtx, "mikro");
    z.mikroCtx.createMediaStreamSource(z.mikroStrom).connect(node);
    node.port.onmessage = (e) => {
      z.pegelEin = Math.max(z.pegelEin, e.data.pegel);
      if (z.stumm || !z.ws || z.ws.readyState !== 1 || !z.bereit) return;
      senden({ realtimeInput: { audio: { data: b64(e.data.pcm), mimeType: "audio/pcm;rate=16000" } } });
      z.sek.ein += 0.04;
    };
  }
  function mikroAus() {
    if (z.mikroStrom) z.mikroStrom.getTracks().forEach((t) => t.stop());
    if (z.mikroCtx) z.mikroCtx.close();
    z.mikroStrom = z.mikroCtx = null;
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
  const BILDQUELLEN = {       // keys are the button ids
    bildschirm: { aus: "Bildschirm teilen", an: "Teilen beenden", breite: 1024,
      holen: () => navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 2 }, audio: false }) },
    kamera: { aus: "Kamera", an: "Kamera aus", breite: 640, holen: kameraHolen },
  };

  async function bildUmschalten(art) {
    const nr = ++z.bildNr;                   // a newer click or hanging up makes a pending request obsolete
    if (z.bildArt === art) return bildAus();
    const quelle = BILDQUELLEN[art];
    let strom;
    try { strom = await quelle.holen(); }
    catch (e) { if (art === "kamera") zeile("werkzeug", "Kamera: " + (e.message || e.name)); return; }
    if (nr !== z.bildNr || !z.an) { strom.getTracks().forEach((t) => t.stop()); return; }
    bildAus();                               // stops the other source first
    z.bildStrom = strom; z.bildArt = art;
    strom.getVideoTracks()[0].onended = () => { if (z.bildStrom === strom) bildAus(); };
    const v = $("bild"); v.srcObject = strom;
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
    $(art).classList.add("aktiv"); $(art).textContent = quelle.an;
    v.play().catch(() => {});                // rejects only if the source is switched off right away
  }
  function bildAus() {
    clearInterval(z.bildTimer); z.bildTimer = null;
    if (z.bildStrom) z.bildStrom.getTracks().forEach((t) => t.stop());
    z.bildStrom = z.bildArt = null;
    $("bild").srcObject = null;
    for (const [art, q] of Object.entries(BILDQUELLEN)) { $(art).classList.remove("aktiv"); $(art).textContent = q.aus; }
  }

  // ------------------------------------------------------------------ tools
  function freigabeKarte(ev) {
    const k = el("div", "freigabe");
    k.appendChild(el("strong", "", "Freigabe nötig: " + (ev.text || "")));
    if (ev.grund) k.appendChild(el("div", "leise", ev.grund));
    if (ev.vorschau) k.appendChild(el("pre", "", ev.vorschau));
    const ja = el("button", "knopf gross", "Erlauben"), nein = el("button", "knopf", "Ablehnen");
    const antwort = async (ok) => { k.remove(); await window.Jarvis.api("/api/freigabe", { id: ev.id, ok }); };
    ja.onclick = () => antwort(true); nein.onclick = () => antwort(false);
    k.append(el("div"), ja, nein);
    $("freigaben").appendChild(k);
    return k;
  }

  async function serverWerkzeug(call, abbruch) {
    const r = await fetch("/api/plugin/geminilive/werkzeug", {
      method: "POST", credentials: "same-origin", cache: "no-store", signal: abbruch.signal,
      headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
      body: JSON.stringify({ sitzung: z.sitzung, name: call.name, args: call.args || {} }),
    });
    if (!r.ok || !r.body) { let j = {}; try { j = await r.json(); } catch (e) {} return "FEHLER: " + (j.fehler || "HTTP " + r.status); }
    const leser = r.body.getReader(), dec = new TextDecoder(); let rest = "", ergebnis = "FEHLER: keine Antwort", karten = [];
    for (;;) {
      const { value, done } = await leser.read();
      if (done) break;
      rest += dec.decode(value, { stream: true });
      let i;
      while ((i = rest.indexOf("\n")) >= 0) {
        const z1 = rest.slice(0, i); rest = rest.slice(i + 1);
        if (!z1.trim()) continue;
        let ev; try { ev = JSON.parse(z1); } catch (e) { continue; }
        if (ev.t === "aktion" && ev.typ === "freigabe") karten.push(freigabeKarte(ev));
        else if (ev.t === "ergebnis") ergebnis = ev.text;
      }
    }
    karten.forEach((k) => k.remove());
    return ergebnis;
  }

  async function werkzeuge(calls) {
    zustand("denken");
    for (const call of calls) {
      const abbruch = new AbortController();
      z.laufend.set(call.id, abbruch);
      zeile("werkzeug", "Werkzeug: " + call.name);
      let ergebnis;
      try {
        if (call.name === "leinwand_zeigen") ergebnis = window.Leinwand.zeigen(call.args || {});
        else if (call.name === "leinwand_leeren") ergebnis = window.Leinwand.leeren();
        else ergebnis = await serverWerkzeug(call, abbruch);
      } catch (e) {
        if (abbruch.signal.aborted) continue;
        ergebnis = "FEHLER: " + (e.message || e);
      } finally { z.laufend.delete(call.id); }
      if (abbruch.signal.aborted) continue;
      senden({ toolResponse: { functionResponses: [{ id: call.id, name: call.name, response: { result: String(ergebnis).slice(0, 8000) } }] } });
    }
  }

  // ------------------------------------------------------------------ Gemini messages
  function nachricht(m) {
    if (m.setupComplete) { z.bereit = true; z.versuche = 0; zustand("hoeren"); return; }
    if (m.sessionResumptionUpdate && m.sessionResumptionUpdate.resumable && m.sessionResumptionUpdate.newHandle) z.handle = m.sessionResumptionUpdate.newHandle;
    if (m.goAway) { neuVerbinden(); return; }
    if (m.toolCall) werkzeuge(m.toolCall.functionCalls || []);
    if (m.toolCallCancellation) for (const id of m.toolCallCancellation.ids || []) { const a = z.laufend.get(id); if (a) a.abort(); }
    const c = m.serverContent;
    if (!c) return;
    if (c.interrupted) { stille(); z.zeileJarvis = null; zustand("hoeren"); }
    if (c.inputTranscription && c.inputTranscription.text) {
      if (!z.zeileNutzer) z.zeileNutzer = zeile("nutzer", "");
      z.zeileNutzer.textContent += c.inputTranscription.text;
    }
    for (const p of (c.modelTurn && c.modelTurn.parts) || []) {
      const d = p.inlineData;
      if (d && d.data && /^audio\//.test(d.mimeType || "")) {
        const rate = Number(((d.mimeType || "").match(/rate=(\d+)/) || [])[1]) || 24000;
        abspielen(d.data, rate); zustand("sprechen");
      }
    }
    if (c.outputTranscription && c.outputTranscription.text) {
      z.zeileNutzer = null;
      if (!z.zeileJarvis) z.zeileJarvis = zeile("jarvis", "");
      z.zeileJarvis.textContent += c.outputTranscription.text;
    }
    if (c.turnComplete) { z.zeileNutzer = z.zeileJarvis = null; }
  }

  // ------------------------------------------------------------------ connection
  async function verbinden() {
    zustand("verbinden");
    const r = await window.Jarvis.api("/api/plugin/geminilive/start", { sitzung: z.sitzung });
    if (!r.ok) throw new Error(r.fehler || "Start fehlgeschlagen");
    z.sitzung = r.sitzung; z.cfg = r; z.bereit = false;
    const ws = new WebSocket(WS + "?access_token=" + encodeURIComponent(r.token));
    z.ws = ws;
    ws.onopen = () => {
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
    };
    ws.onmessage = async (e) => {
      let t = e.data;
      if (t instanceof Blob) t = await t.text();
      let m; try { m = JSON.parse(t); } catch (x) { return; }
      nachricht(m);
    };
    ws.onclose = (e) => {
      if (z.ws !== ws) return;
      z.bereit = false;
      if (!z.an) return;
      if (/api key|permission|unauthori|quota|exhausted/i.test(e.reason || "")) return ende("Gemini: " + e.reason, true);
      neuVerbinden(e.reason);
    };
  }

  async function neuVerbinden(grund) {
    if (!z.an) return;
    if (++z.versuche > 3) return ende("Verbindung verloren" + (grund ? ": " + grund : ""), true);
    const alt = z.ws; z.ws = null;
    try { if (alt) alt.close(); } catch (e) {}
    try { await verbinden(); } catch (e) { ende(e.message, true); }
  }

  async function kostenMelden() {
    const s = z.sek; z.sek = { ein: 0, aus: 0, bild: 0 };
    if (!s.ein && !s.aus && !s.bild) return;
    const r = await window.Jarvis.api("/api/plugin/geminilive/kosten", s);
    if (r.ok) { z.usd = (z.usd || 0) + (r.usd || 0); $("kosten").textContent = r.usd || z.usd ? "≈ " + (z.usd * 0.86).toFixed(3) + " € in diesem Gespräch" : "kostenloser Tarif"; }
  }

  async function start() {
    z.an = true; z.versuche = 0; z.handle = null; z.usd = 0;
    $("anruf").textContent = "Auflegen"; $("bildschirm").disabled = $("kamera").disabled = $("stumm").disabled = false;
    try {
      await mikroAn();
      if (!z.ausCtx) z.ausCtx = new AudioContext({ sampleRate: 24000 });
      await z.ausCtx.resume();
      await verbinden();
      z.kostenTimer = setInterval(kostenMelden, 60000);
    } catch (e) { ende(e.message || String(e), true); }
  }

  function ende(text, fehler) {
    z.an = false; z.bereit = false;
    const ws = z.ws; z.ws = null;
    try { if (ws) ws.close(); } catch (e) {}
    stille(); mikroAus(); z.bildNr++; bildAus();
    for (const a of z.laufend.values()) a.abort();
    clearInterval(z.kostenTimer); kostenMelden();
    $("anruf").textContent = "Gespräch starten"; $("bildschirm").disabled = $("kamera").disabled = $("stumm").disabled = true;
    zustand("aus");
    if (text) { status(fehler ? "Fehler" : "aus", fehler ? "fehler" : ""); zeile("werkzeug", text); }
  }

  // ------------------------------------------------------------------ orb
  function orb() {
    const c = $("orb"), g = c.getContext("2d"), dpr = window.devicePixelRatio || 1;
    c.width = 280 * dpr; c.height = 280 * dpr; g.scale(dpr, dpr);
    let ein = 0, aus = 0, t = 0;
    const farbe = getComputedStyle(document.documentElement).getPropertyValue("--akzent").trim() || "#36d6ff";
    (function bild() {
      t += 0.016;
      ein += (z.pegelEin - ein) * 0.25; aus += (z.pegelAus - aus) * 0.25;
      z.pegelEin *= 0.85; z.pegelAus *= 0.85;
      g.clearRect(0, 0, 280, 280);
      const an = z.zustand !== "aus", basis = an ? 62 : 52, puls = Math.sin(t * (z.zustand === "denken" ? 6 : 1.6)) * 3;
      const r = basis + puls + aus * 55 + ein * 20;
      const v = g.createRadialGradient(140, 140, 4, 140, 140, r * 1.9);
      v.addColorStop(0, "rgba(255,255,255,.95)"); v.addColorStop(0.18, farbe); v.addColorStop(1, "rgba(0,0,0,0)");
      g.globalAlpha = an ? 1 : 0.35; g.fillStyle = v; g.beginPath(); g.arc(140, 140, r * 1.9, 0, Math.PI * 2); g.fill();
      g.strokeStyle = farbe; g.lineWidth = 1.5;
      for (let k = 0; k < 3; k++) {
        g.globalAlpha = (an ? 0.5 : 0.2) - k * 0.12; g.beginPath();
        for (let w = 0; w <= 64; w++) {
          const a = (w / 64) * Math.PI * 2, wel = Math.sin(a * (3 + k) + t * (1.5 + k)) * (4 + aus * 30 + ein * 14);
          const rr = r + 18 + k * 14 + wel, x = 140 + Math.cos(a) * rr, y = 140 + Math.sin(a) * rr;
          w ? g.lineTo(x, y) : g.moveTo(x, y);
        }
        g.closePath(); g.stroke();
      }
      g.globalAlpha = 1;
      requestAnimationFrame(bild);
    })();
  }

  window.JarvisLive = { aktiv: () => z.an };          // lets the room watcher stay quiet during a Live call

  document.addEventListener("DOMContentLoaded", () => {
    orb();
    $("anruf").onclick = () => (z.an ? ende("Aufgelegt.") : start());
    $("bildschirm").onclick = () => bildUmschalten("bildschirm");
    $("kamera").onclick = () => bildUmschalten("kamera");
    $("stumm").onclick = () => {
      z.stumm = !z.stumm;
      $("stumm").classList.toggle("aktiv", z.stumm); $("stumm").textContent = z.stumm ? "Mikro an" : "Mikro stumm";
      if (z.stumm) senden({ realtimeInput: { audioStreamEnd: true } });
    };
    window.addEventListener("beforeunload", () => { if (z.an) ende(); });
  });
})();
