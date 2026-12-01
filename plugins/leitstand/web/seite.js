/* Leitstand plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The page of the Leitstand (index.html): counters, „Hier wirst du gebraucht“, filter and search, and every project
   as a folding card with all its sessions, decisions, checks and history, over the full width. The order is the
   server's (projects that need the user first, then by last activity). Drawn by ansicht.js. */
"use strict";
(function () {
  const J = window.Jarvis, L = J && J.leitstand;
  if (!L) return;
  const STATUS = "/api/plugin/leitstand/status", FILTER = "leitstand-seite-filter";
  const $ = (id) => document.getElementById(id);
  let latest = null, gezeigt = "", suche = "", filter = "alle", loading = false;
  try { filter = localStorage.getItem(FILTER) || "alle"; } catch (e) { /* private window */ }

  const passt = (p) => (filter === "dich" ? p.braucht_dich : filter === "aktiv" ? p.aktiv || p.braucht_dich
    : filter === "ruhend" ? p.ruhig : true)
    && (!suche || p.name.toLowerCase().includes(suche)
      || p.sitzungen.concat(p.aeltere).some((s) => s.titel.toLowerCase().includes(suche)));

  function zeigen(r, immer) {
    if (!r.ok) {
      $("leer").hidden = false;
      $("leer").textContent = r._status === 403 ? "Nur auf Geräten mit passendem Recht." : "Der Leitstand antwortet gerade nicht.";
      return;
    }
    const jetzt = JSON.stringify([r.stand, suche, filter, Math.floor(Date.now() / 60000), r.an]);
    if (jetzt === gezeigt && !immer) return;             // unchanged: the focus stays where it is
    gezeigt = jetzt;
    for (const b of $("filter").querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.filter === filter));
    $("zaehler").replaceChildren(...L.zaehler(r));
    L.streifen($("gebraucht"), r, laden);
    const auswahl = r.projekte.filter(passt);
    $("projekte").replaceChildren(...auswahl.map((p) => L.karte(p, laden)));
    $("leer").hidden = !!auswahl.length;
    $("leer").textContent = !r.projekte.length || !r.an ? L.leerText(r)
      : filter === "dich" ? "Gerade braucht dich kein Projekt." : "Kein Projekt passt zu Filter und Suche.";
  }

  async function laden() {
    if (loading) return;
    loading = true;
    const r = await J.api(STATUS);
    loading = false;
    latest = r;
    zeigen(r, false);
  }

  for (const b of $("filter").querySelectorAll("button")) {
    b.addEventListener("click", () => {
      filter = b.dataset.filter;
      try { localStorage.setItem(FILTER, filter); } catch (e) { /* egal */ }
      if (latest) zeigen(latest, true);
    });
  }
  $("suche").addEventListener("input", () => { suche = $("suche").value.trim().toLowerCase(); if (latest) zeigen(latest, true); });
  for (const [id, offen] of [["alle-auf", true], ["alle-zu", false]]) {
    $(id).addEventListener("click", () => {
      if (!latest || !latest.ok) return;
      L.alleKlappen(latest.projekte.filter(passt).map((p) => p.name), offen);
      zeigen(latest, true);
    });
  }
  setInterval(() => { if (!document.hidden) laden(); }, 5000);
  laden();
})();
