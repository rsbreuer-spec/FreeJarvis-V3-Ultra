/* Leitstand plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The Leitstand in the Zentrale: a dock entry with a counter opens the short window „Leitstand“ (app/widgets.js):
   counters and the strip „Hier wirst du gebraucht“ (waiting sessions, open decisions), and the way to the page
   index.html with all projects as folding cards. The parts are drawn by ansicht.js.
   Optionally every working tool circles the orb as a small bot (app/bots-umlauf.js) with a dot while it waits.
   Everything shown was written by the tools or is a session title: foreign text, always per textContent. Nothing is
   sent to the tools; the only click that changes something marks a decision as dealt with in this display. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J || !J.widgetAnmelden || !J.botAnmelden || !J.leitstand) return;   // only the Zentrale (and ansicht.js first)
  const L = J.leitstand, ID = "leitstand", STATUS = "/api/plugin/leitstand/status";
  const WARTET = "#ffc65d";                                      // --warn
  const FARBEN = L.FARBEN;
  const LAEUFT = new Set(["arbeitet", "aktiv", "wartet"]);
  const views = new Set(), bots = new Map();
  let latest = null, loading = false, timer = 0, knopf = null;

  // ------------------------------------------------------------------ dock entry with counter
  const istOffen = () => !!document.querySelector("#w-" + ID + ":not(.zu)");
  function dockEintrag() {
    const dock = document.querySelector(".dock");
    if (!dock || knopf) return;
    knopf = J.el("button", { type: "button", class: "dock-leitstand", "aria-pressed": "false" });
    const i = J.el("i");
    i.appendChild(J.icon("agenten"));
    knopf.append(i, J.el("span", {}, "Leitstand"), J.el("b", { class: "ls-zahl", "aria-hidden": "true" }));
    knopf.querySelector(".ls-zahl").hidden = true;
    knopf.addEventListener("click", () => {
      // without a place the window would open folded among the others: beside the dock entry, high up on the stage
      const r = knopf.getBoundingClientRect();
      J.widgetZeigen(ID, { x: r.left + r.width / 2, y: Math.max(90, innerHeight * 0.12) + 60, r: r.width / 2 });
      load();
    });
    const vor = dock.querySelector('a[href="/einstellungen.html"]');
    dock.insertBefore(knopf, vor || null);
  }
  function dockZeigen(r) {
    if (!knopf) return;
    const offen = istOffen(), n = r && r.ok ? r.offen + r.wartend : 0, zahl = knopf.querySelector(".ls-zahl");
    knopf.classList.toggle("offen", offen);
    knopf.setAttribute("aria-pressed", String(offen));
    zahl.hidden = !n;
    zahl.textContent = n > 99 ? "99+" : String(n);
    knopf.setAttribute("aria-label", "Leitstand" + (r && r.ok && r.offen ? ", " + r.offen + " offene Entscheidungen" : "")
      + (r && r.ok && r.wartend ? ", " + r.wartend + " warten auf dich" : ""));
    const title = document.querySelector("#w-" + ID + " .fenster-kopf h3");
    if (title) title.textContent = "Leitstand" + (n ? " (" + n + ")" : "");
  }

  // ------------------------------------------------------------------ the tools as bots (optional)
  function botsZeigen(r) {
    const aktiv = new Map();
    if (r.ok && r.an && r.bots) {
      for (const p of r.projekte) for (const s of p.sitzungen) {
        if (LAEUFT.has(s.zustand) && aktiv.size < 6) aktiv.set(s.id, [p, s]);
      }
    }
    for (const [id, b] of bots) if (!aktiv.has(id)) { if (b.entfernen) b.entfernen(); bots.delete(id); }
    for (const [id, [p, s]] of aktiv) {
      let b = bots.get(id);
      if (!b) {
        b = J.botAnmelden({ id: "plugin:leitstand:" + id, name: s.name, abzeichen: "Werkzeug", form: "auge",
          farbe: FARBEN[s.werkzeug] || "#e8f1f8", rolle: "Projekt " + p.name + ": " + s.titel,
          klick: () => { J.widgetZeigen(ID); load(); } });
        if (!b.entfernen) return;                       // an older Zentrale cannot remove bots again: none then
        bots.set(id, b);
      }
      b.setzen({ punkt: s.zustand === "wartet" ? WARTET : "", zeile: s.zustand === "wartet" ? "Wartet: " + (s.grund || "auf dich") : (s.aufgabe || s.text || s.zustand_text) });
    }
  }

  async function load() {
    if (loading) return;
    loading = true;
    const r = await J.api(STATUS);
    loading = false;
    latest = r;
    if (r._status === 403 || r._status === 404) { clearInterval(timer); return; }
    dockZeigen(r);
    botsZeigen(r);
    for (const view of views) view(r);
  }

  // ------------------------------------------------------------------ window: the short view
  // Counters, today's tokens in one line and „Hier wirst du gebraucht“; all projects with their sessions are on the
  // page index.html.
  function widget(box, f) {
    let gezeigt = "";
    box.classList.toggle("ls-ansicht", true);
    const zaehler = J.el("div", { class: "ls-zaehler" });
    const kurz = J.el("div", { class: "ls-kurz" });
    const gebraucht = J.el("section", { class: "ls-gebraucht", "aria-label": "Hier wirst du gebraucht" });
    const ruhe = J.el("p", { class: "ls-ruhe leise" });
    const leer = J.el("p", { class: "ls-leer leise" });
    const seite = J.el("a", { class: "knopf ls-zur-seite", href: L.SEITE }, "Alle Projekte und Sessions");
    box.append(zaehler, kurz, gebraucht, ruhe, leer, seite);

    function view(r) {
      if (!r.ok) {
        leer.hidden = false;
        leer.textContent = r._status === 403 ? "Nur auf Geräten mit passendem Recht." : "Der Leitstand antwortet gerade nicht.";
        return;
      }
      const jetzt = JSON.stringify([r.stand, Math.floor(Date.now() / 60000), r.an]);
      if (jetzt === gezeigt) return;                     // unchanged: the focus stays where it is
      gezeigt = jetzt;
      zaehler.replaceChildren(...L.zaehler(r));
      kurz.replaceChildren(...L.kurz(r).children);
      L.streifen(gebraucht, r, () => { gezeigt = ""; load(); });
      const aktiv = r.projekte.filter((p) => p.aktiv).map((p) => p.name);
      ruhe.hidden = !r.projekte.length || !!r.gebraucht.length;
      ruhe.textContent = "Gerade braucht dich niemand." + (aktiv.length ? " Aktiv: " + aktiv.join(", ") + "." : "");
      leer.hidden = !!r.projekte.length && r.an;
      leer.textContent = L.leerText(r);
      dockZeigen(r);
    }

    views.add(view);
    f.signal.addEventListener("abort", () => { views.delete(view); dockZeigen(latest); });
    if (latest) view(latest);
    load();
  }

  document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/leitstand/web/leitstand.css" }));
  J.widgetAnmelden(ID, "Leitstand", widget, { aufKlick: true });
  dockEintrag();
  timer = setInterval(() => { if (!document.hidden) load(); }, 5000);
  load();
})();
