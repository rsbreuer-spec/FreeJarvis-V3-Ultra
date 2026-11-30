/* Gemini Live plugin: hangs up a Live call in the Zentrale by itself, after a goodbye phrase or after a while of
   silence on both sides (settings "geminilive_stille_sekunden" and "geminilive_abschied").
   Silence is measured on what Gemini understood (captions), what Jarvis says and running tools, not on the microphone
   level: music or noise in the room must not keep a call open. */
"use strict";
(function () {
  const NACHSATZ = new Set(["jarvis", "boss", "dann", "erstmal", "für", "heute"]);   // may follow a goodbye phrase
  const NEUER_SATZ = 4000;              // ms without captions: the next words start a new sentence
  const NACH_ANTWORT = 1200;            // hang up this long after Jarvis answered the goodbye
  const OHNE_ANTWORT = 5000, SPAETESTENS = 15000;

  // Compare spoken text: no case, no punctuation, "war's" = "wars" = "war es"
  function normal(text) {
    return String(text || "").toLowerCase().replace(/ß/g, "ss").replace(/['’‘`´]/g, "")
      .replace(/[^\p{L}\p{N}]+/gu, " ").replace(/\bwar es\b/g, "wars").trim();
  }

  // Does the sentence END with one of the phrases? In the middle it is only talked about.
  function istAbschied(text, saetze) {
    const formen = (saetze || []).map(normal).filter(Boolean).map((s) => " " + s);
    const worte = normal(text).split(" ");
    while (worte.length) {
      const satz = " " + worte.join(" ");
      if (formen.some((f) => satz.endsWith(f))) return true;
      if (!NACHSATZ.has(worte[worte.length - 1])) return false;
      worte.pop();
    }
    return false;
  }

  /* State of one call; every method takes the time in ms. tick() returns "stille", "abschied" or "". */
  function waechter(einstellungen) {
    let z;
    function start(jetzt) {
      z = { zustand: "verbinden", letzte: jetzt, text: "", gehoert: 0, abschied: null, werkzeuge: new Set(), stumm: false };
    }
    start(0);
    return {
      start,
      zustand(x, jetzt) { z.zustand = x; z.letzte = jetzt; },
      nutzer(teil, jetzt) {
        if (jetzt - z.gehoert > NEUER_SATZ) z.text = "";
        z.gehoert = z.letzte = jetzt;
        z.text = (z.text + teil).slice(-200);
        if (!istAbschied(z.text, einstellungen().saetze)) z.abschied = null;        // he went on talking
        else if (z.abschied) z.abschied.seit = jetzt;
        else z.abschied = { seit: jetzt, antwort: 0 };
      },
      jarvis(jetzt) { z.letzte = jetzt; },
      werkzeug(id, laeuft, jetzt) { if (laeuft) z.werkzeuge.add(id); else z.werkzeuge.delete(id); z.letzte = jetzt; },
      stumm(an, jetzt) { z.stumm = !!an; z.letzte = jetzt; },
      tick(jetzt) {
        const a = z.abschied;
        if (a && z.zustand === "sprechen") a.antwort = jetzt;
        if (a && !z.werkzeuge.size) {
          const alter = jetzt - a.seit;
          if (alter >= SPAETESTENS) return "abschied";
          if (z.zustand !== "sprechen" && (a.antwort ? jetzt - a.antwort >= NACH_ANTWORT : alter >= OHNE_ANTWORT)) return "abschied";
        }
        // Jarvis talking, connecting, a tool or an approval card, or a deliberately muted microphone is not silence
        if (z.zustand === "sprechen" || z.zustand === "verbinden" || z.werkzeuge.size || z.stumm) z.letzte = jetzt;
        const grenze = Number(einstellungen().stille) || 0;
        return grenze > 0 && jetzt - z.letzte >= grenze * 1000 ? "stille" : "";
      },
    };
  }

  window.JarvisAuflegen = { normal, istAbschied, waechter };

  const L = window.JarvisLive;
  if (!L) return;
  let werte = { stille: 30, saetze: [] }, takt = null;
  const w = waechter(() => werte);

  async function lesen() {                                   // read at every call, so settings work at once
    const s = await window.Jarvis.api("/api/plugin/geminilive/status");
    if (s.ok && s.auflegen) werte = s.auflegen;
  }
  function pruefen() {
    const grund = w.tick(Date.now());
    if (grund) L.stop(grund === "abschied" ? "Aufgelegt: verabschiedet." : "Aufgelegt: " + werte.stille + " Sekunden Stille.");
  }
  L.on("zustand", (x) => {
    if (x === "aus") { clearInterval(takt); takt = null; return; }
    if (!takt) { w.start(Date.now()); takt = setInterval(pruefen, 250); lesen(); }
    w.zustand(x, Date.now());
  });
  L.on("transkript", (t) => (t.wer === "nutzer" ? w.nutzer(t.teil, Date.now()) : w.jarvis(Date.now())));
  L.on("werkzeug", (x) => w.werkzeug(x.id, true, Date.now()));
  L.on("werkzeug-ende", (x) => w.werkzeug(x.id, false, Date.now()));
  L.on("stumm", (an) => w.stumm(an, Date.now()));
})();
