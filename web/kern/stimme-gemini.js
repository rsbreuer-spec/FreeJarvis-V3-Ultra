/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Gemini Flash voice: one piece of text = one request to the own server (POST /api/stimme/gemini), the audio is played
   while it arrives (Web Audio, 24 kHz). Used by kern/chat.js through J.geminiTon:
     teil(text, gerufen)  asks at once and returns {spielen(lautstaerke, beginn), rest(), geladen()}
       spielen()          -> {ok: true} or {ok: false, fehler, gehoert}; gehoert: some of it was already heard
       rest()             seconds of sound still to come, as far as it has arrived
     stop()               quiet at once, open requests are dropped
     pegel()              how loud it plays right now (RMS 0..1), null while nothing plays (app/kette.js compares it
                          with the microphone to tell Jarvis' echo from the user)
   A chain conversation (app/kette.js) sends its id with each piece, so the server books the voice to it. */
"use strict";
(function () {
  const J = window.Jarvis;
  const RATE = 24000;
  const ERSTER_TON = 6000;            // ms: without a sound by then, the local voice takes over
  const TON_START = 500;              // ms: how long the browser gets to allow sound
  const offen = new Set();
  let ctx = null, messer = null, messDaten = null;

  function proben(b64) {
    const roh = atob(b64), f = new Float32Array(roh.length >> 1);
    for (let i = 0; i < f.length; i++) {
      const v = roh.charCodeAt(2 * i) | (roh.charCodeAt(2 * i + 1) << 8);
      f[i] = (v < 0x8000 ? v : v - 0x10000) / 0x8000;
    }
    return f;
  }

  // Everything played goes through one analyser on its way to the speakers
  function ausgang() {
    if (!messer) {
      messer = ctx.createAnalyser(); messer.fftSize = 1024; messDaten = new Float32Array(messer.fftSize);
      messer.connect(ctx.destination);
    }
    return messer;
  }
  function pegel() {
    if (!messer || !offen.size) return null;
    messer.getFloatTimeDomainData(messDaten);
    let s = 0;
    for (const v of messDaten) s += v * v;
    return Math.sqrt(s / messDaten.length);
  }

  async function tonFrei() {
    if (!ctx) ctx = new AudioContext({ sampleRate: RATE });
    if (ctx.state !== "running") await Promise.race([ctx.resume(), new Promise((r) => setTimeout(r, TON_START))]);
    return ctx.state === "running";
  }

  function teil(text, gerufen) {
    const stuecke = [], quellen = [], abbruch = new AbortController();
    let sekunden = 0, ende = 0, fertig = false, fehler = "", aus = false, weck = null;
    const wecken = () => { if (weck) { const w = weck; weck = null; w(); } };
    const uhr = setTimeout(() => { if (!stuecke.length) { fehler = "kein Ton nach " + ERSTER_TON / 1000 + " s"; abbruch.abort(); } }, ERSTER_TON);

    async function laden() {
      let ganz = false;
      try {
        const r = await fetch("/api/stimme/gemini", { method: "POST", cache: "no-store", signal: abbruch.signal,
          headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
          body: JSON.stringify({ text, zuruf: gerufen || undefined, kette: (J.kette && J.kette.id()) || undefined }) });
        if (!r.ok || !r.body) { const j = await r.json().catch(() => ({})); throw new Error(j.fehler || "Fehler " + r.status); }
        const leser = r.body.getReader(), dek = new TextDecoder();
        let rest = "";
        for (;;) {
          const { value, done } = await leser.read();
          if (done) break;
          rest += dek.decode(value, { stream: true });
          let i;
          while ((i = rest.indexOf("\n")) >= 0) {
            const zeile = rest.slice(0, i); rest = rest.slice(i + 1);
            let e; try { e = JSON.parse(zeile); } catch (x) { continue; }
            if (e.t === "ton") {
              const f = proben(e.d);
              if (f.length) { stuecke.push(f); sekunden += f.length / RATE; wecken(); }
            } else if (e.t === "ende") ganz = true;
            else if (e.t === "fehler") throw new Error(e.text || "Fehler");
          }
        }
        if (!ganz) throw new Error("Verbindung abgebrochen");
      } catch (x) {
        if (!aus) fehler = fehler || x.message || String(x);
      } finally {
        clearTimeout(uhr); fertig = true; wecken();
      }
    }

    function stoppen() {
      aus = true; clearTimeout(uhr); abbruch.abort();
      for (const q of quellen) { q.onended = null; try { q.stop(); } catch (e) { /* over */ } }
      offen.delete(selbst); wecken();
    }

    async function spielen(lautstaerke, beginn) {
      let i = 0, letzte = null;
      for (;;) {
        if (aus) return { ok: true };
        if (i >= stuecke.length) {
          if (fertig) break;
          await new Promise((r) => { weck = r; });
          continue;
        }
        if (!i && !(await tonFrei())) { stoppen(); return { ok: false, fehler: "Der Browser lässt noch keinen Ton zu", gehoert: false }; }
        if (aus) return { ok: true };
        const f = stuecke[i++], puffer = ctx.createBuffer(1, f.length, RATE);
        puffer.copyToChannel(f, 0);
        const q = ctx.createBufferSource(), laut = ctx.createGain();
        q.buffer = puffer; laut.gain.value = lautstaerke;
        q.connect(laut); laut.connect(ausgang());
        const ab = Math.max(ende, ctx.currentTime + 0.03);
        q.start(ab); ende = ab + puffer.duration;
        quellen.push(q); letzte = q;
        if (i === 1 && beginn) beginn();
      }
      if (letzte && !aus && ctx.currentTime < ende) {
        await new Promise((r) => { weck = r; letzte.onended = wecken; });
      }
      offen.delete(selbst);
      return fehler && !aus ? { ok: false, fehler, gehoert: i > 0 } : { ok: true };
    }

    const selbst = {
      text, spielen, stoppen,
      geladen: () => fertig,
      rest: () => (ende ? Math.max(0, ende - ctx.currentTime) : sekunden),
    };
    offen.add(selbst);
    laden();
    return selbst;
  }

  J.geminiTon = { teil, pegel, stop: () => { for (const t of Array.from(offen)) t.stoppen(); } };
})();
