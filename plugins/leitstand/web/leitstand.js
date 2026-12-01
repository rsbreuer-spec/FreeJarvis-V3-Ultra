/* Leitstand plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The Leitstand in the Zentrale: a dock entry with a counter opens the window „Leitstand“ (app/widgets.js). One card
   per project: the tools and what they do, open decisions (highlighted), checks and whether they agree, next steps,
   history. Projects that need the user come first; filter and search above. Optionally every working tool circles the
   orb as a small bot (app/bots-umlauf.js) with a dot while it waits.
   Everything shown was written by the tools: foreign text, always per textContent. Nothing is sent to the tools; the
   only click that changes something marks a decision as dealt with in this display. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J || !J.widgetAnmelden || !J.botAnmelden) return;       // only the Zentrale has widgets and bots
  const ID = "leitstand", STATUS = "/api/plugin/leitstand/status", ERLEDIGT = "/api/plugin/leitstand/erledigt";
  const FILTER = "leitstand-filter", WARTET = "#ffc65d";        // --warn
  const FARBEN = { "claude-code": "#d97757", "claude-desktop": "#e8a27c", codex: "#5dffa8", opencode: "#4f8cff",
    antigravity: "#a66bff", "gemini-cli": "#36d6ff" };
  const ERGEBNIS = { bestanden: ["check", "bestanden"], fehlgeschlagen: ["x", "fehlgeschlagen"], hinweise: ["warnung", "Hinweise"], unklar: ["info", "unklar"] };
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
      for (const p of r.projekte) for (const w of p.werkzeuge) {
        if ((w.zustand === "arbeitet" || w.zustand === "wartet") && aktiv.size < 6) aktiv.set(w.id, [p, w]);
      }
    }
    for (const [id, b] of bots) if (!aktiv.has(id)) { if (b.entfernen) b.entfernen(); bots.delete(id); }
    for (const [id, [p, w]] of aktiv) {
      let b = bots.get(id);
      if (!b) {
        b = J.botAnmelden({ id: "plugin:leitstand:" + id, name: w.name, abzeichen: "Werkzeug", form: "auge",
          farbe: FARBEN[w.werkzeug] || "#e8f1f8", rolle: "Projekt " + p.name + (w.aufgabe ? ": " + w.aufgabe : ""),
          klick: () => { J.widgetZeigen(ID); load(); } });
        if (!b.entfernen) return;                       // an older Zentrale cannot remove bots again: none then
        bots.set(id, b);
      }
      b.setzen({ punkt: w.zustand === "wartet" ? WARTET : "", zeile: w.zustand === "wartet" ? "Wartet: " + (w.grund || "auf dich") : (w.text || w.zustand_text) });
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

  // ------------------------------------------------------------------ window
  function widget(box, f) {
    let filter = "alle", suche = "", gezeigt = "";
    try { filter = localStorage.getItem(FILTER) || "alle"; } catch (e) { /* private window */ }
    const zaehler = J.el("div", { class: "ls-zaehler" });
    const leiste = J.el("div", { class: "ls-leiste" }), wahl = J.el("div", { class: "ls-filter", role: "group", "aria-label": "Filter" });
    const feld = J.el("input", { type: "search", placeholder: "Projekt suchen", "aria-label": "Projekt suchen", maxlength: 60 });
    const liste = J.el("div", { class: "ls-projekte" }), leer = J.el("p", { class: "ls-leer leise" });
    for (const [k, t] of [["dich", "Braucht dich"], ["aktiv", "Aktiv"], ["alle", "Alle"]]) {
      const b = J.el("button", { type: "button", class: "knopf klein leer", "data-filter": k, "aria-pressed": String(k === filter) }, t);
      b.addEventListener("click", () => {
        filter = k;
        try { localStorage.setItem(FILTER, k); } catch (e) { /* egal */ }
        wahl.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.filter === k)));
        gezeigt = ""; if (latest) view(latest);
      });
      wahl.appendChild(b);
    }
    feld.addEventListener("input", () => { suche = feld.value.trim().toLowerCase(); gezeigt = ""; if (latest) view(latest); });
    leiste.append(wahl, feld);
    box.append(zaehler, leiste, leer, liste);

    function chip(n, wort, klasse) {
      const s = J.el("span", { class: "ls-chip" + (klasse && n ? " " + klasse : "") });
      s.append(J.el("b", {}, String(n)), J.el("small", {}, wort));
      return s;
    }
    function abschnitt(titel) {
      const s = J.el("section", { class: "ls-teil" });
      s.appendChild(J.el("h4", {}, titel));
      return s;
    }
    function entscheidung(e) {
      const c = J.el("div", { class: "ls-entscheidung" });
      const kopf = J.el("div", { class: "ls-kopfzeile" });
      kopf.append(J.mitIcon("strong", {}, "warnung", e.werkzeug + " fragt"), J.el("small", {}, e.zeit));
      c.append(kopf, J.el("p", {}, e.frage));
      if (e.optionen.length) {
        const o = J.el("ul", { class: "ls-optionen" });
        for (const x of e.optionen) o.appendChild(J.el("li", {}, x));
        c.appendChild(o);
      }
      const fertig = J.el("button", { type: "button", class: "knopf klein leer" }, "Erledigt");
      fertig.title = "Nur hier abhaken. Antworten musst du im Werkzeug selbst.";
      fertig.addEventListener("click", async () => {
        fertig.disabled = true;
        const r = await J.api(ERLEDIGT, { id: e.id });
        if (!r.ok) J.toast(r.fehler || "Das hat nicht geklappt.", true);
        gezeigt = ""; load();
      });
      c.append(J.el("small", { class: "leise" }, "Antworten im Werkzeug selbst."), fertig);
      return c;
    }
    function werkzeug(w) {
      const z = J.el("div", { class: "ls-werkzeug z-" + w.zustand });
      const kopf = J.el("div", { class: "ls-kopfzeile" }), name = J.el("strong");
      const punkt = J.el("i", { class: "ls-punkt", "aria-hidden": "true" });
      punkt.style.background = FARBEN[w.werkzeug] || "var(--akzent)";
      const b = w.bezeichnung || "";              // e.g. "Codex (GPT-5)": then without the plain name in front
      name.append(punkt, document.createTextNode(!b ? w.name : b.toLowerCase().includes(w.name.toLowerCase()) ? b : w.name + " · " + b));
      kopf.append(name, J.el("span", { class: "ls-zustand" }, w.zustand_text));
      z.appendChild(kopf);
      if (w.aufgabe) z.appendChild(J.el("p", { class: "ls-aufgabe" }, w.aufgabe));
      if (w.zustand === "wartet" && w.grund) z.appendChild(J.el("p", { class: "ls-grund" }, w.grund));
      else if (w.text && w.zustand !== "fertig" && w.zustand !== "beendet") z.appendChild(J.el("p", {}, w.text));
      if (w.zusammenfassung) z.appendChild(J.el("p", { class: "ls-ergebnis" }, w.zusammenfassung));
      z.appendChild(J.el("small", { class: "leise" }, "seit " + w.seit + " · zuletzt " + w.zuletzt));
      return z;
    }
    function pruefung(a) {
      const r = J.el("div", { class: "ls-pruefung" });
      const kopf = J.el("div", { class: "ls-kopfzeile" });
      kopf.append(J.el("strong", {}, a.art), a.einig === null ? J.el("small", {}, a.zeit)
        : J.el("span", { class: "ls-einig " + (a.einig ? "ja" : "nein") }, a.einig ? "übereinstimmend" : "uneinig"));
      r.appendChild(kopf);
      const ul = J.el("ul");
      for (const x of a.eintraege) {
        const [ic, wort] = ERGEBNIS[x.ergebnis] || ERGEBNIS.unklar;
        const li = J.el("li", { class: "e-" + x.ergebnis });
        li.append(J.mitIcon("span", {}, ic, x.werkzeug + ": " + wort), J.el("small", {}, x.details ? x.details + " · " + x.zeit : x.zeit));
        ul.appendChild(li);
      }
      r.appendChild(ul);
      return r;
    }
    function karte(p) {
      const c = J.el("article", { class: "ls-projekt" + (p.braucht_dich ? " dich" : "") });
      const kopf = J.el("header", { class: "ls-kopfzeile" });
      kopf.append(J.el("h3", {}, p.name), J.el("small", {}, p.braucht_dich ? "braucht dich" : p.zeit));
      c.appendChild(kopf);
      for (const e of p.entscheidungen) c.appendChild(entscheidung(e));
      if (p.werkzeuge.length) {
        const s = abschnitt("Werkzeuge");
        for (const w of p.werkzeuge.slice(0, 6)) s.appendChild(werkzeug(w));
        c.appendChild(s);
      }
      if (p.pruefungen.length) {
        const s = abschnitt("Prüfungen");
        for (const a of p.pruefungen) s.appendChild(pruefung(a));
        c.appendChild(s);
      }
      const naechste = p.werkzeuge.filter((w) => w.zustand !== "beendet").flatMap((w) => w.naechste.map((t) => [w.name, t]));
      if (naechste.length) {
        const s = abschnitt("Nächste Schritte"), ul = J.el("ul", { class: "ls-naechste" });
        for (const [n, t] of naechste.slice(0, 6)) { const li = J.el("li"); li.append(J.el("span", {}, t), J.el("small", {}, n)); ul.appendChild(li); }
        s.appendChild(ul);
        c.appendChild(s);
      }
      if (p.verlauf.length || p.frueher) {
        const d = J.el("details", { class: "ls-verlauf" });
        d.appendChild(J.el("summary", {}, "Verlauf"));
        const ul = J.el("ul");
        for (const v of p.verlauf) {
          const li = J.el("li");
          li.append(J.el("small", {}, v.zeit + (v.nachgereicht ? " (nachgereicht)" : "")), J.el("span", {}, v.werkzeug + ": " + v.text));
          ul.appendChild(li);
        }
        d.appendChild(ul);
        if (p.frueher) {
          const f = p.frueher, teile = [];
          if (f.laeufe) teile.push(f.laeufe + " frühere Läufe");
          if (f.pruefungen) teile.push(f.pruefungen + " Prüfungen (" + (f.pruefungen_bestanden || 0) + " bestanden, " + (f.pruefungen_fehlgeschlagen || 0) + " fehlgeschlagen)");
          if (f.meldungen) teile.push(f.meldungen + " ältere Meldungen");
          if (teile.length) d.appendChild(J.el("small", { class: "leise" }, "Zusammengefasst: " + teile.join(", ") + "."));
        }
        c.appendChild(d);
      }
      return c;
    }

    function view(r) {
      if (!r.ok) {
        leer.hidden = false;
        leer.textContent = r._status === 403 ? "Nur auf Geräten mit passendem Recht." : "Der Leitstand antwortet gerade nicht.";
        return;
      }
      const passt = (p) => (filter === "dich" ? p.braucht_dich : filter === "aktiv" ? p.aktiv || p.braucht_dich : true)
        && (!suche || p.name.toLowerCase().includes(suche));
      const auswahl = r.projekte.filter(passt);
      const jetzt = JSON.stringify([r.stand, filter, suche, Math.floor(Date.now() / 60000), r.an]);
      if (jetzt === gezeigt) return;                     // unchanged: the focus stays where it is
      gezeigt = jetzt;
      zaehler.replaceChildren(chip(r.offen, r.offen === 1 ? "Entscheidung" : "Entscheidungen", "warn"),
        chip(r.wartend, "wartet", "warn"), chip(r.arbeitend, r.arbeitend === 1 ? "arbeitet" : "arbeiten"),
        chip(r.projekte.length, r.projekte.length === 1 ? "Projekt" : "Projekte"));
      liste.replaceChildren(...auswahl.map(karte));
      leer.hidden = !!auswahl.length;
      leer.textContent = !r.an ? "Ausgeschaltet (Einstellungen → Leitstand)."
        : !r.projekte.length ? (r.verbunden ? "Noch keine Meldungen. Sobald ein Werkzeug etwas meldet, steht es hier."
          : "Noch kein Werkzeug verbunden: Einstellungen → Leitstand → Schlüssel erzeugen. Anleitung: werkzeuge/leitstand-mcp/README.md")
          : filter === "dich" ? "Gerade braucht dich kein Projekt." : "Kein Projekt passt zum Filter.";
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
