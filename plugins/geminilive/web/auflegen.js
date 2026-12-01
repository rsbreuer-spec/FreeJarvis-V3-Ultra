/* Gemini Live plugin: hangs up a Live call in the Zentrale by itself, after a goodbye phrase or after a while of
   silence on both sides (settings "geminilive_stille_sekunden" and "geminilive_abschied"). Before it hangs up for
   silence Jarvis says so. After "Hey Jarvis" with no question at all, a short while is enough.
   Silence is measured on what Gemini understood (captions), what Jarvis says and running tools, not on the microphone
   level: music or noise in the room must not keep a call open.
   After an answer of Jarvis the call only stays open for the follow-up time ("nachhoeren": setting
   "geminilive_nachhoeren" when Gemini thinks itself, else "gespraech_folge_sekunden"), shown as a countdown, then it hangs up without a word: from then on only the wake word
   counts. A sentence the microphone hears beginning in that time may finish (the captions come late). */
"use strict";
(function () {
  const NACHSATZ = new Set(["jarvis", "boss", "dann", "erstmal", "für", "heute", "danke", "dir"]);   // may follow a goodbye phrase
  // Always a goodbye at the end of a sentence, whatever the setting lists (it only adds phrases). Measured: "Okay,
  // Jarvis, das war's." kept the call open, the setting only had "das war's danke".
  const IMMER = ["das war's", "das wars", "tschüss", "ciao", "bis später", "bis bald", "bis dann", "leg auf",
    "gute nacht", "schluss für heute", "ende der durchsage"];
  const NEUER_SATZ = 4000;              // ms without captions: the next words start a new sentence
  const NACH_ANTWORT = 1200;            // hang up this long after Jarvis answered the goodbye
  const OHNE_ANTWORT = 5000, SPAETESTENS = 15000;
  const NACH_RUF = 10;                  // s of silence after a wake word call in which the user said nothing yet
  const NACH_ANSAGE = 800;              // hang up this long after Jarvis finished the goodbye line
  const OHNE_ANSAGE = 5000, ANSAGE_MAX = 12000;
  const LAUT = 0.05;                    // microphone level of speech (live-kern.js counts the same as loud)
  const LAUT_NOCH = 1500;               // ms after the last loud moment the follow-up time waits for the captions
  const LAUT_MAX = 10000;               // a noise keeps the follow-up time open at most this much longer
  const ANSAGE = "Es ist eine Weile still und du legst gleich auf. Sag jetzt wörtlich nur diesen Satz und sonst nichts: "
    + "„Ich bin da, wenn du mich brauchst.“";

  // Compare spoken text: no case, no punctuation, "war's" = "wars" = "war es"
  function normal(text) {
    return String(text || "").toLowerCase().replace(/ß/g, "ss").replace(/['’‘`´]/g, "")
      .replace(/[^\p{L}\p{N}]+/gu, " ").replace(/\bwar es\b/g, "wars").trim();
  }

  // Does the sentence END with one of the phrases? In the middle it is only talked about.
  function istAbschied(text, saetze) {
    const formen = (saetze || []).concat(IMMER).map(normal).filter(Boolean).map((s) => " " + s);
    const worte = normal(text).split(" ");
    while (worte.length) {
      const satz = " " + worte.join(" ");
      if (formen.some((f) => satz.endsWith(f))) return true;
      if (!NACHSATZ.has(worte[worte.length - 1])) return false;
      worte.pop();
    }
    return false;
  }

  /* State of one call; every method takes the time in ms. tick() returns "ansage" (once: say that you hang up now),
     then "stille", or "abschied", or "". */
  function waechter(einstellungen) {
    let z;
    function start(jetzt) {
      z = { zustand: "verbinden", letzte: jetzt, text: "", gehoert: 0, abschied: null, werkzeuge: new Set(), stumm: false,
        ruf: false, ansage: null, geantwortet: false, laut: -1e9 };
    }
    start(0);
    // seconds of silence that end the call right now, 0 = never
    function frist() {
      const grenze = Number(einstellungen().stille) || 0;
      return z.ruf && grenze > 0 ? Math.min(grenze, NACH_RUF) : grenze;
    }
    // Jarvis answered and nobody has said anything since: seconds of the follow-up time, else null
    function nachhoeren() {
      const n = Number(einstellungen().nachhoeren);
      return z.geantwortet && Number.isFinite(n) && n >= 0 ? n : null;
    }
    const wartet = () => z.zustand === "sprechen" || z.zustand === "verbinden" || z.werkzeuge.size || z.stumm;
    // seconds left of the follow-up time (for the countdown), null outside of it
    function rest(jetzt) {
      const n = nachhoeren();
      if (n === null || wartet() || z.ansage || z.abschied) return null;
      return Math.max(0, Math.ceil((z.letzte + n * 1000 - jetzt) / 1000));
    }
    return {
      start, frist, nachhoeren, rest,
      geweckt() { z.ruf = true; },
      sagtAn: () => !!z.ansage,
      zustandJetzt: () => z.zustand,
      zustand(x, jetzt) {
        if (z.zustand === "sprechen" && x !== "sprechen") z.geantwortet = true;      // an answer is over
        z.zustand = x; z.letzte = jetzt;
      },
      laut(jetzt) { z.laut = jetzt; },
      nutzer(teil, jetzt) {
        z.ruf = false; z.ansage = null; z.geantwortet = false;     // the user talks: stay
        if (jetzt - z.gehoert > NEUER_SATZ) z.text = "";
        z.gehoert = z.letzte = jetzt;
        z.text = (z.text + teil).slice(-200);
        if (!istAbschied(z.text, einstellungen().saetze)) z.abschied = null;        // he went on talking
        else if (z.abschied) z.abschied.seit = jetzt;
        else z.abschied = { seit: jetzt, antwort: 0 };
      },
      jarvis(jetzt) { z.letzte = jetzt; },
      werkzeug(id, laeuft, jetzt) { if (laeuft) z.werkzeuge.add(id); else z.werkzeuge.delete(id); z.letzte = jetzt; z.ansage = null; },
      stumm(an, jetzt) { z.stumm = !!an; z.letzte = jetzt; z.ansage = null; },
      tick(jetzt) {
        const a = z.abschied;
        if (a && z.zustand === "sprechen") a.antwort = jetzt;
        if (a && !z.werkzeuge.size) {
          const alter = jetzt - a.seit;
          if (alter >= SPAETESTENS) return "abschied";
          if (z.zustand !== "sprechen" && (a.antwort ? jetzt - a.antwort >= NACH_ANTWORT : alter >= OHNE_ANTWORT)) return "abschied";
        }
        const an = z.ansage;
        if (an) {                                    // the goodbye line is on its way: hang up once it was said
          if (z.zustand === "sprechen") an.sprach = jetzt;
          const gesagt = an.sprach ? z.zustand !== "sprechen" && jetzt - an.sprach >= NACH_ANSAGE : jetzt - an.seit >= OHNE_ANSAGE;
          return gesagt || jetzt - an.seit >= ANSAGE_MAX ? "stille" : "";
        }
        // Jarvis talking, connecting, a tool or an approval card, or a deliberately muted microphone is not silence
        if (wartet()) z.letzte = jetzt;
        const nach = nachhoeren();
        if (nach !== null && !wartet()) {            // after an answer: only the short follow-up time, no goodbye line
          const still = jetzt - z.letzte;
          if (still < nach * 1000) return "";
          if (jetzt - z.laut < LAUT_NOCH && still < nach * 1000 + LAUT_MAX) return "";    // a sentence has begun
          return "nachhoeren";
        }
        const grenze = frist();
        if (!(grenze > 0 && jetzt - z.letzte >= grenze * 1000)) return "";
        z.ansage = { seit: jetzt, sprach: 0 };
        return "ansage";
      },
    };
  }

  window.JarvisAuflegen = { normal, istAbschied, waechter };

  const L = window.JarvisLive;
  if (!L) return;
  let werte = { stille: 30, saetze: [], nachhoeren: 8 }, takt = null, gezeigt = null;
  const w = waechter(() => werte);

  async function lesen() {                                   // read at every call, so settings work at once
    const s = await window.Jarvis.api("/api/plugin/geminilive/status");
    if (s.ok && s.auflegen) werte = s.auflegen;
  }
  const log = (e, d) => { if (window.JarvisWeckLog) window.JarvisWeckLog.log("stille." + e, d); };
  // The head shows whether Jarvis still listens and for how long (zentrale.js shows the other states)
  function anzeigen(jetzt) {
    const r = L.aktiv() ? w.rest(jetzt) : null;
    if (r === gezeigt) return;
    gezeigt = r;
    if (r !== null) window.Jarvis.zustand("hoeren", "Live · ich höre noch " + r + " s …");
    else if (L.aktiv() && w.zustandJetzt && w.zustandJetzt() === "hoeren") window.Jarvis.zustand("hoeren", "Live · ich höre …");
  }
  function pruefen() {
    const jetzt = Date.now();
    const grund = w.tick(jetzt);
    if (!grund) return anzeigen(jetzt);
    if (grund === "nachhoeren") {
      log("nachhoeren-vorbei", { frist_s: w.nachhoeren() });
      return L.stop("Aufgelegt: Ich höre nur noch auf „Hey Jarvis“.");
    }
    if (grund === "ansage") {
      const gesendet = L.sagen(ANSAGE);
      log("frist-um", { frist_s: w.frist(), ansage_gesendet: gesendet });
      if (gesendet) return;                                  // not connected: nothing to say, hang up now
    }
    if (grund === "abschied") return L.stop("Aufgelegt: verabschiedet.");
    log("auflegen", { frist_s: w.frist() });
    L.stop("Aufgelegt: " + w.frist() + " Sekunden Stille.");
  }
  L.on("zustand", (x) => {
    if (x === "aus") { clearInterval(takt); takt = null; gezeigt = null; return; }
    if (!takt) { w.start(Date.now()); takt = setInterval(pruefen, 250); lesen(); }
    w.zustand(x, Date.now());
  });
  L.on("weckruf", () => { w.geweckt(); log("kurze-frist", { frist_s: w.frist() }); });
  L.on("transkript", (t) => {
    if (t.wer !== "nutzer") return w.jarvis(Date.now());
    if (w.sagtAn()) log("ansage-abgebrochen", { grund: "der Nutzer spricht" });
    w.nutzer(t.teil, Date.now());
  });
  L.on("werkzeug", (x) => w.werkzeug(x.id, true, Date.now()));
  L.on("werkzeug-ende", (x) => w.werkzeug(x.id, false, Date.now()));
  L.on("stumm", (an) => w.stumm(an, Date.now()));
  L.on("pegel", (p) => { if (p && p.ein >= LAUT) w.laut(Date.now()); });
  // the chosen model wakes up (app/wach.js): like a running tool, the call stays open
  window.addEventListener("jarvis-gehirn-wach", (e) => w.werkzeug("gehirn-wach", (e.detail || {}).zustand === "laedt", Date.now()));
})();
