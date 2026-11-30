/* Gemini Live plugin: diagnostic log of the whole wake word path, from loading the page to Gemini's first answer.
   One entry = {t: ms since the page started, u: clock (ms since 1970), e: event, d: a few facts}. The newest entries
   stay in a ring buffer (JarvisWeckLog.eintraege() in the browser console), are printed with console.debug and are sent
   in batches to the plugin, which appends them to daten/logs/weckwort.log.
   Never put audio, spoken words, tokens or keys into an entry. Setting "geminilive_weckwort_log" switches it off. */
"use strict";
(function () {
  if (window.JarvisWeckLog) return;
  const ZIEL = "/api/plugin/geminilive/diagnose";
  const GRENZE = 500, PAKET = 100;
  const TAKT = 2000;                     // ms: collect entries before sending them
  const seite = Math.random().toString(36).slice(2, 6).padEnd(4, "0");     // tells tabs and reloads apart
  let ring = [], offen = [], aktiv = null /* null: setting not read yet */, timer = 0, unterwegs = false;

  function log(e, d) {
    if (aktiv === false) return;
    const x = { t: Math.round(performance.now()), u: Date.now(), e, d: d || {} };
    ring.push(x); offen.push(x);
    if (ring.length > GRENZE) ring.shift();
    if (offen.length > GRENZE) offen.shift();
    console.debug("[weckwort] +" + x.t + " ms " + e, x.d);
    planen();
  }
  function planen() { if (aktiv && !timer && offen.length) timer = setTimeout(senden, TAKT); }

  // letzte: the page is going away, so the request must survive it
  async function senden(letzte) {
    clearTimeout(timer); timer = 0;
    if (!aktiv || !offen.length || (unterwegs && letzte !== true)) return;
    const paket = offen.splice(0, PAKET);
    unterwegs = true;
    let nochmal = true;
    try {
      const r = await fetch(ZIEL, {
        method: "POST", credentials: "same-origin", cache: "no-store", keepalive: letzte === true,
        headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
        body: JSON.stringify({ seite, eintraege: paket }),
      });
      nochmal = r.status >= 500;                   // a refused batch would be refused again
    } catch (e) { /* Jarvis is not reachable: keep the entries */ }
    unterwegs = false;
    if (nochmal && aktiv) offen = paket.concat(offen).slice(-GRENZE);
    planen();
  }

  function an(wert) {
    if (aktiv === !!wert) return;
    aktiv = !!wert;
    if (aktiv) planen();
    else { ring = []; offen = []; clearTimeout(timer); timer = 0; }
  }

  window.JarvisWeckLog = { log, an, senden, eintraege: () => ring.slice() };

  // ------------------------------------------------------------------ the page itself
  const sichtbar = () => document.visibilityState;
  const aktiviert = () => (navigator.userActivation ? navigator.userActivation.hasBeenActive : undefined);
  log("seite.start", { zustand: document.readyState, sichtbar: sichtbar(), schon_geklickt: aktiviert() });
  if (document.readyState !== "complete") window.addEventListener("load", () => log("seite.geladen"));
  document.addEventListener("visibilitychange", () => log("seite.sichtbarkeit", { sichtbar: sichtbar() }));
  document.addEventListener("freeze", () => log("seite.eingefroren"));
  document.addEventListener("resume", () => log("seite.aufgetaut"));
  // Browsers may keep audio paused until the first click or key
  let geste = false;
  const ersteGeste = (e) => { if (!geste) { geste = true; log("seite.erste-eingabe", { art: e.type }); } };
  window.addEventListener("pointerdown", ersteGeste, true);
  window.addEventListener("keydown", ersteGeste, true);
  window.addEventListener("pagehide", () => { log("seite.verlassen"); senden(true); });

  if (navigator.permissions && navigator.permissions.query) {
    navigator.permissions.query({ name: "microphone" }).then((p) => {
      log("mikro.freigabe", { stand: p.state });
      p.onchange = () => log("mikro.freigabe", { stand: p.state, geaendert: true });
    }).catch(() => log("mikro.freigabe", { stand: "nicht abfragbar" }));
  }
})();
