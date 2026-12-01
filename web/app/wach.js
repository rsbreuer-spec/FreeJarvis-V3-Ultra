/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Waking the brain. The local model (plugin lokalki, e.g. Bonsai) frees the graphics card after 5 minutes without a
   question (--sleep-idle-seconds) and then needs about 12 s to load and to read Jarvis' instructions again.
   Right after the wake word (and when a Live call starts) this asks whether it is ready and wakes it if not. While it
   wakes, the header says "Bonsai lädt …" (event "jarvis-gehirn-wach"), a question waits here (kern/chat.js) instead of
   being cancelled or failing, and Jarvis says once "Moment, ich werd grad wach …". Once it is ready and nobody has
   asked anything yet, a Live call hears "So, bin da – schieß los." Every voice works the same way: Gemini Live reads
   the sentences, Phonon and Gemini Flash say them through window.JarvisStimme (kern/chat.js). */
"use strict";
(function () {
  const MOMENT = "Moment, ich werd grad wach …", NOCH = "Einen Moment noch, gleich.", DA = "So, bin da – schieß los.";
  const TAKT = 1000;                   // ms between two looks at the status
  const GRENZE = 180000;               // ms: then the question goes out anyway (it reports an error if the model is gone)
  const ZEIGEN = 4000;                 // ms the header shows "bereit"
  const z = { laedt: false, warten: Promise.resolve(), name: "", fragen: 0, gesagt: false, seit: 0 };

  const log = (e, d) => { if (window.JarvisWeckLog) window.JarvisWeckLog.log("wach." + e, d); };
  const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));
  function zeigen(zustand) {
    window.dispatchEvent(new CustomEvent("jarvis-gehirn-wach", { detail: { zustand, name: z.name } }));
  }
  // Ready to think: no local model in use, or it runs, answers and neither sleeps nor still reads the warm-up.
  // A server that does not run at all is not woken here (the question reports that as before).
  function wach(s) {
    if (!s || !s.ok) return false;
    return !s.aktiv || !s.laeuft || (!!s.bereit && !s.weckt && !(s.kontext && s.kontext.schlaeft));
  }
  // In the voice of the moment: Gemini reads it in a running call (only while it waits for nothing else), otherwise
  // the chosen voice of this page. Returns whether it went out.
  function sagen(text) {
    const L = window.JarvisLive;
    if (L && L.aktiv()) return !!(L.vorlesen && L.vorlesen(text));
    if (!window.JarvisStimme) return false;
    window.JarvisStimme.sagen(text, { gewaehlt: true });
    return true;
  }

  // Is the brain ready? If not, wake it. Resolves once it is ready (at once if it was).
  async function pruefen(anlass) {
    if (z.laedt) return z.warten;
    const r = await window.Jarvis.api("/api/plugin/lokalki/wecken", {});
    if (!r.ok || (!r.schlief && !r.weckt) || z.laedt) return z.warten;      // no plugin, a cloud model, or awake
    z.laedt = true; z.name = r.name || "Die lokale KI"; z.fragen = 0; z.gesagt = false; z.seit = Date.now();
    log("start", { anlass, bereit: !!r.bereit, schlaeft: !!(r.kontext && r.kontext.schlaeft) });
    zeigen("laedt");
    z.warten = (async () => {
      let s = r;
      while (!wach(s) && Date.now() - z.seit < GRENZE) {
        await pause(TAKT);
        s = await window.Jarvis.api("/api/plugin/lokalki/status");
      }
      const ok = wach(s);
      z.laedt = false;
      log("ende", { ok, ms: Date.now() - z.seit, fragen: z.fragen });
      zeigen(ok ? "bereit" : "");
      setTimeout(() => { if (!z.laedt) zeigen(""); }, ZEIGEN);
      if (ok && !z.fragen && window.JarvisLive && window.JarvisLive.aktiv() && sagen(DA)) log("bereit-gesagt");
    })();
    return z.warten;
  }

  // A question is about to go to the brain (kern/chat.js). While the brain wakes up it waits here; Jarvis says so once.
  // zwischen: Gemini Live is the mouth: the sentence goes back as the answer of its tool call at once (so Gemini
  // neither stays silent nor asks again), the real answer follows when it is there. Never rejects.
  async function warten(signal, zwischen) {
    if (!z.laedt) return;
    z.fragen++;
    log("frage-wartet", { nr: z.fragen, live: !!zwischen, ms: Date.now() - z.seit });
    if (zwischen) zwischen(z.gesagt ? NOCH : MOMENT);
    else if (!z.gesagt) sagen(MOMENT);
    z.gesagt = true;
    await new Promise((ok) => {
      z.warten.then(ok, ok);
      if (signal) { if (signal.aborted) ok(); else signal.addEventListener("abort", ok); }
    });
  }

  window.JarvisWach = {
    pruefen, warten, laedt: () => z.laedt, MOMENT, DA,
    gesagt() { z.gesagt = true; },              // a Live call greeted with MOMENT already
  };
})();
