/* Leitstand plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The Leitstand in the Zentrale: a dock entry with a counter opens the window „Leitstand“ (app/widgets.js). On top
   the strip „Hier wirst du gebraucht“ (waiting sessions, open decisions), below one card per project with its
   sessions as rows: title, state in colour, since when, last active, task or next step. Sessions resting for more
   than 24 h fold under „ältere“, projects with nothing new under „Ruhende Projekte“. The order is the server's.
   Optionally every working tool circles the orb as a small bot (app/bots-umlauf.js) with a dot while it waits.
   Everything shown was written by the tools or is a session title: foreign text, always per textContent. Nothing is
   sent to the tools; the only click that changes something marks a decision as dealt with in this display. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J || !J.widgetAnmelden || !J.botAnmelden) return;       // only the Zentrale has widgets and bots
  const ID = "leitstand", STATUS = "/api/plugin/leitstand/status", ERLEDIGT = "/api/plugin/leitstand/erledigt";
  const WARTET = "#ffc65d";                                      // --warn
  const FARBEN = { "claude-code": "#d97757", "claude-desktop": "#e8a27c", codex: "#5dffa8", opencode: "#4f8cff",
    antigravity: "#a66bff", "gemini-cli": "#36d6ff" };
  const ERGEBNIS = { bestanden: ["check", "bestanden"], fehlgeschlagen: ["x", "fehlgeschlagen"], hinweise: ["warnung", "Hinweise"], unklar: ["info", "unklar"] };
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

  // ------------------------------------------------------------------ window
  function widget(box, f) {
    let suche = "", gezeigt = "";
    const offen = new Set();                            // folded parts the user opened: stay open on redraw
    const zaehler = J.el("div", { class: "ls-zaehler" });
    const feld = J.el("input", { type: "search", placeholder: "Projekt oder Session suchen", "aria-label": "Projekt oder Session suchen", maxlength: 60 });
    const leiste = J.el("div", { class: "ls-leiste" });
    const gebraucht = J.el("section", { class: "ls-gebraucht", "aria-label": "Hier wirst du gebraucht" });
    const liste = J.el("div", { class: "ls-projekte" }), ruhend = J.el("div", { class: "ls-ruhend-ort" });
    const leer = J.el("p", { class: "ls-leer leise" });
    feld.addEventListener("input", () => { suche = feld.value.trim().toLowerCase(); gezeigt = ""; if (latest) view(latest); });
    leiste.append(feld);
    box.append(zaehler, leiste, gebraucht, leer, liste, ruhend);

    function chip(n, wort, klasse) {
      const s = J.el("span", { class: "ls-chip" + (klasse && n ? " " + klasse : "") });
      s.append(J.el("b", {}, String(n)), J.el("small", {}, wort));
      return s;
    }
    function klappe(schluessel, titel, klasse) {
      const d = J.el("details", { class: klasse });
      if (offen.has(schluessel)) d.setAttribute("open", "");
      d.addEventListener("toggle", () => { if (d.open) offen.add(schluessel); else offen.delete(schluessel); });
      d.appendChild(J.el("summary", {}, titel));
      return d;
    }
    function abschnitt(titel) {
      const s = J.el("section", { class: "ls-teil" });
      s.appendChild(J.el("h4", {}, titel));
      return s;
    }

    // the strip on top: who waits for the user, which decisions are open
    function bedarf(g) {
      const c = J.el("div", { class: "ls-bedarf ls-" + g.art });
      const kopf = J.el("div", { class: "ls-kopfzeile" });
      kopf.append(J.mitIcon("strong", {}, "warnung", g.projekt + (g.titel ? " · " + g.titel : "")),
        J.el("small", {}, (g.art === "wartet" ? "wartet seit " : "fragt seit ") + g.zeit));
      c.append(kopf, J.el("p", {}, g.art === "wartet" ? g.grund : g.frage));
      if (g.art === "entscheidung") {
        if (g.optionen.length) {
          const o = J.el("ul", { class: "ls-optionen" });
          for (const x of g.optionen) o.appendChild(J.el("li", {}, x));
          c.appendChild(o);
        }
        const fertig = J.el("button", { type: "button", class: "knopf klein leer" }, "Erledigt");
        fertig.title = "Nur hier abhaken. Antworten musst du im Werkzeug selbst.";
        fertig.addEventListener("click", async () => {
          fertig.disabled = true;
          const r = await J.api(ERLEDIGT, { id: g.id });
          if (!r.ok) J.toast(r.fehler || "Das hat nicht geklappt.", true);
          gezeigt = ""; load();
        });
        const fuss = J.el("div", { class: "ls-fuss" });
        fuss.append(J.el("small", { class: "leise" }, g.werkzeug + " · Antworten im Werkzeug selbst."), fertig);
        c.appendChild(fuss);
      } else {
        c.appendChild(J.el("small", { class: "leise ls-fuss" }, g.werkzeug + " · Antworten im Werkzeug selbst."));
      }
      return c;
    }

    // one session as a row
    function sitzung(s) {
      const z = J.el("li", { class: "ls-sitzung z-" + s.zustand });
      const kopf = J.el("div", { class: "ls-kopfzeile" });
      const titel = J.el("strong", { class: "ls-titel" + (s.eigener_titel ? "" : " leise") }, s.titel);
      kopf.append(J.el("span", { class: "ls-zustand" }, s.zustand_text), titel,
        J.el("small", { class: "ls-zeit" }, "seit " + s.seit + " · " + s.zuletzt));
      z.appendChild(kopf);
      const was = s.zustand === "wartet" && s.grund ? s.grund : s.aufgabe || (s.zustand === "arbeitet" ? s.text : "")
        || (s.zustand === "fertig" || s.zustand === "fehler" ? s.zusammenfassung : "");
      if (was) z.appendChild(J.el("p", { class: s.zustand === "wartet" ? "ls-grund" : "ls-was" }, was));
      if (s.naechste.length && s.zustand !== "beendet") z.appendChild(J.el("p", { class: "ls-naechster" }, "Nächster Schritt: " + s.naechste[s.naechste.length - 1]));
      const b = s.bezeichnung || "";
      if (s.werkzeug !== "claude-code" || b) {
        const wer = J.el("small", { class: "ls-wer" }), punkt = J.el("i", { class: "ls-punkt", "aria-hidden": "true" });
        punkt.style.background = FARBEN[s.werkzeug] || "var(--akzent)";
        wer.append(punkt, document.createTextNode(!b ? s.name : b.toLowerCase().includes(s.name.toLowerCase()) ? b : s.name + " · " + b));
        z.appendChild(wer);
      }
      return z;
    }
    function zeilen(liste) {
      const ul = J.el("ul", { class: "ls-sitzungen" });
      for (const s of liste) ul.appendChild(sitzung(s));
      return ul;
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
      const n = p.sitzungen.length;
      kopf.append(J.el("h3", {}, p.name), J.el("small", {}, p.braucht_dich ? "braucht dich"
        : (n ? n + (n === 1 ? " Session" : " Sessions") + " · " : "") + p.zeit));
      c.appendChild(kopf);
      if (n) c.appendChild(zeilen(p.sitzungen));
      if (p.aeltere.length) {
        const d = klappe("alt:" + p.name, "ältere (" + p.aeltere.length + ")", "ls-aeltere");
        d.appendChild(zeilen(p.aeltere));
        c.appendChild(d);
      }
      if (p.pruefungen.length) {
        const s = abschnitt("Prüfungen");
        for (const a of p.pruefungen) s.appendChild(pruefung(a));
        c.appendChild(s);
      }
      if (p.verlauf.length || p.frueher) {
        const d = klappe("verlauf:" + p.name, "Verlauf", "ls-verlauf");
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
      const passt = (p) => !suche || p.name.toLowerCase().includes(suche)
        || p.sitzungen.concat(p.aeltere).some((s) => s.titel.toLowerCase().includes(suche));
      const auswahl = r.projekte.filter(passt);
      const jetzt = JSON.stringify([r.stand, suche, Math.floor(Date.now() / 60000), r.an]);
      if (jetzt === gezeigt) return;                     // unchanged: the focus stays where it is
      gezeigt = jetzt;
      const wach = r.projekte.filter((p) => !p.ruhig).length;
      zaehler.replaceChildren(chip(r.wartend, "wartet", "warn"),
        chip(r.offen, r.offen === 1 ? "Entscheidung" : "Entscheidungen", "warn"),
        chip(r.arbeitend, "aktiv"), chip(wach, wach === 1 ? "Projekt" : "Projekte"));

      gebraucht.replaceChildren();
      gebraucht.hidden = !r.gebraucht.length;
      if (r.gebraucht.length) {
        gebraucht.appendChild(J.el("h4", {}, "Hier wirst du gebraucht"));
        for (const g of r.gebraucht) gebraucht.appendChild(bedarf(g));
      }

      liste.replaceChildren(...auswahl.filter((p) => !p.ruhig).map(karte));
      const still = auswahl.filter((p) => p.ruhig);
      ruhend.replaceChildren();
      if (still.length) {
        const d = klappe("ruhend", "Ruhende Projekte (" + still.length + ") – über 24 h nichts", "ls-ruhend");
        const innen = J.el("div", { class: "ls-projekte" });
        innen.append(...still.map(karte));
        d.appendChild(innen);
        ruhend.appendChild(d);
      }
      leer.hidden = !!auswahl.length;
      leer.textContent = !r.an ? "Ausgeschaltet (Einstellungen → Leitstand)."
        : !r.projekte.length ? "Nichts zu sehen. " + (r.hinweis || "")
          : "Kein Projekt und keine Session passt zur Suche.";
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
