/* Leitstand plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The page of the Leitstand (index.html): key figures over everything (who needs the user, what runs, tokens today
   and over seven days, projects, models), „Hier wirst du gebraucht“, the lane of running sessions, then filter and
   search and every project as a folding card. A click on a session opens its detail (a dialog) that stays current
   while the page polls. Kept in this browser over a visit elsewhere: the filter, which cards and parts are open
   (ansicht.js) and the open detail. The order is the server's (projects that need the user first, then by last activity).
   Drawn by ansicht.js. */
"use strict";
(function () {
  const J = window.Jarvis, L = J && J.leitstand;
  if (!L) return;
  const STATUS = "/api/plugin/leitstand/status", FILTER = "leitstand-seite-filter", DETAIL = "leitstand-seite-detail";
  const $ = (id) => document.getElementById(id);
  let latest = null, gezeigt = "", suche = "", filter = "alle", loading = false, offen = null, wieder = null;
  try { filter = localStorage.getItem(FILTER) || "alle"; wieder = localStorage.getItem(DETAIL); } catch (e) { /* private window */ }
  const detailMerken = (id) => { try { if (id) localStorage.setItem(DETAIL, id); else localStorage.removeItem(DETAIL); } catch (e) { /* egal */ } };

  const titelPasst = (s) => !suche || s.titel.toLowerCase().includes(suche);
  const passt = (p) => (filter === "dich" ? p.braucht_dich : filter === "aktiv" ? p.aktiv || p.braucht_dich
    : filter === "ruhend" ? p.ruhig : true)
    && (!suche || p.name.toLowerCase().includes(suche) || p.sitzungen.concat(p.aeltere).some(titelPasst));

  // ------------------------------------------------------------------ detail of one session
  function finden(r, id) {
    for (const p of r.projekte) for (const s of p.sitzungen.concat(p.aeltere)) if (s.id === id) return [s, p];
    return null;
  }
  function detailZeigen(s, p) {
    offen = s.id;
    detailMerken(s.id);                                // open again when the user comes back
    $("detail-inhalt").replaceChildren(L.detail(s, p));
    const d = $("detail");
    if (!d.open) { if (d.showModal) d.showModal(); else d.setAttribute("open", ""); }
  }
  function oeffnen(s, p) {
    if (!p && latest) { const f = finden(latest, s.id); if (f) p = f[1]; }
    detailZeigen(s, p);
  }
  $("detail-zu").addEventListener("click", () => $("detail").close());
  $("detail").addEventListener("close", () => { offen = null; detailMerken(null); });
  $("detail").addEventListener("click", (e) => { if (e.target === $("detail")) $("detail").close(); });   // the backdrop

  function zeigen(r, immer) {
    if (!r.ok) {
      $("leer").hidden = false;
      $("leer").textContent = r._status === 403 ? "Nur auf Geräten mit passendem Recht." : "Der Leitstand antwortet gerade nicht.";
      return;
    }
    $("puls").textContent = "Live · " + new Date().toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    const jetzt = JSON.stringify([r.stand, suche, filter, Math.floor(Date.now() / 60000), r.an]);
    if (jetzt === gezeigt && !immer) return;             // unchanged: the focus stays where it is
    gezeigt = jetzt;
    for (const b of $("filter").querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.filter === filter));
    $("kennzahlen").replaceChildren(...L.kennzahlen(r));
    L.streifen($("gebraucht"), r, laden);
    const lauf = L.laufend(r, oeffnen, (p, s) => !suche || p.name.toLowerCase().includes(suche) || titelPasst(s));
    $("laufend").replaceChildren(...lauf);
    $("laufend-teil").hidden = !lauf.length;
    const woche = {};
    for (const x of (r.verbrauch && r.verbrauch.projekte) || []) woche[x.name] = x;
    const auswahl = r.projekte.filter(passt);
    $("projekte").replaceChildren(...auswahl.map((p) => L.karte(p, laden, oeffnen, woche[p.name])));
    $("leer").hidden = !!auswahl.length;
    $("leer").textContent = !r.projekte.length || !r.an ? L.leerText(r)
      : filter === "dich" ? "Gerade braucht dich kein Projekt." : "Kein Projekt passt zu Filter und Suche.";
    if (wieder && !offen) {                            // the detail that was open when the user left the page
      offen = wieder;
      wieder = null;
    }
    if (offen) {                                       // the open detail stays current
      const f = finden(r, offen);
      if (f) detailZeigen(f[0], f[1]);
      else if (!$("detail").open) { offen = null; detailMerken(null); }   // that session is gone
    }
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
  for (const [id, auf] of [["alle-auf", true], ["alle-zu", false]]) {
    $(id).addEventListener("click", () => {
      if (!latest || !latest.ok) return;
      L.alleKlappen(latest.projekte.filter(passt).map((p) => p.name), auf);
      zeigen(latest, true);
    });
  }
  setInterval(() => { if (!document.hidden) laden(); }, 5000);
  laden();
})();
