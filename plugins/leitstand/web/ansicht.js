/* Leitstand plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The parts both views draw (the short view in the Zentrale and the page index.html): counters, the strip „Hier
   wirst du gebraucht“ and project cards with their sessions as rows. Cards fold by their head; which ones the user
   folded is kept (localStorage), so a redraw keeps them as they were.
   Everything shown was written by the tools or is a session title: foreign text, always per textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J) return;
  const ERLEDIGT = "/api/plugin/leitstand/erledigt", KLAPPEN = "leitstand-klappen";
  const FARBEN = { "claude-code": "#d97757", "claude-desktop": "#e8a27c", codex: "#5dffa8", opencode: "#4f8cff",
    antigravity: "#a66bff", "gemini-cli": "#36d6ff" };
  const ERGEBNIS = { bestanden: ["check", "bestanden"], fehlgeschlagen: ["x", "fehlgeschlagen"], hinweise: ["warnung", "Hinweise"], unklar: ["info", "unklar"] };

  function gemerkt() {
    try { const v = JSON.parse(localStorage.getItem(KLAPPEN) || "{}"); return v && typeof v === "object" ? v : {}; }
    catch (e) { return {}; }
  }
  function merken(schluessel, offen) {
    const v = gemerkt();
    v[schluessel] = offen;
    try { localStorage.setItem(KLAPPEN, JSON.stringify(v)); } catch (e) { /* private window: only for now */ }
  }

  function chip(n, wort, klasse) {
    const s = J.el("span", { class: "ls-chip" + (klasse && n ? " " + klasse : "") });
    s.append(J.el("b", {}, String(n)), J.el("small", {}, wort));
    return s;
  }
  function zaehler(r) {
    const wach = r.projekte.filter((p) => !p.ruhig).length;
    return [chip(r.wartend, "wartet", "warn"), chip(r.offen, r.offen === 1 ? "Entscheidung" : "Entscheidungen", "warn"),
      chip(r.arbeitend, "aktiv"), chip(wach, wach === 1 ? "Projekt" : "Projekte")];
  }
  // a folded part whose state is kept: details for older sessions, history, resting projects
  function klappe(schluessel, titel, klasse, standard) {
    const d = J.el("details", { class: klasse });
    const v = gemerkt()[schluessel];
    if (v === undefined ? standard : v) d.setAttribute("open", "");
    d.addEventListener("toggle", () => merken(schluessel, !!d.open));
    d.appendChild(J.el("summary", {}, titel));
    return d;
  }

  function erledigtKnopf(id, danach) {
    const fertig = J.el("button", { type: "button", class: "knopf klein leer" }, "Erledigt");
    fertig.title = "Nur hier abhaken. Antworten musst du im Werkzeug selbst.";
    fertig.addEventListener("click", async () => {
      fertig.disabled = true;
      const r = await J.api(ERLEDIGT, { id });
      if (!r.ok && J.toast) J.toast(r.fehler || "Das hat nicht geklappt.", true);
      if (danach) danach();
    });
    return fertig;
  }
  function optionen(liste) {
    const o = J.el("ul", { class: "ls-optionen" });
    for (const x of liste) o.appendChild(J.el("li", {}, x));
    return o;
  }

  // the strip on top: who waits for the user, which decisions are open
  function bedarf(g, danach) {
    const c = J.el("div", { class: "ls-bedarf ls-" + g.art });
    const kopf = J.el("div", { class: "ls-kopfzeile" });
    kopf.append(J.mitIcon("strong", {}, "warnung", g.projekt + (g.titel ? " · " + g.titel : "")),
      J.el("small", {}, (g.art === "wartet" ? "wartet seit " : "fragt seit ") + g.zeit));
    c.append(kopf, J.el("p", {}, g.art === "wartet" ? g.grund : g.frage));
    const fuss = J.el("div", { class: "ls-fuss" });
    fuss.appendChild(J.el("small", { class: "leise" }, g.werkzeug + " · Antworten im Werkzeug selbst."));
    if (g.art === "entscheidung") {
      if (g.optionen.length) c.appendChild(optionen(g.optionen));
      fuss.appendChild(erledigtKnopf(g.id, danach));
    }
    c.appendChild(fuss);
    return c;
  }
  function streifen(ziel, r, danach) {
    ziel.replaceChildren();
    ziel.hidden = !r.gebraucht.length;
    if (!r.gebraucht.length) return;
    ziel.appendChild(J.el("h4", {}, "Hier wirst du gebraucht"));
    for (const g of r.gebraucht) ziel.appendChild(bedarf(g, danach));
  }

  // one session as a row
  function sitzung(s) {
    const z = J.el("li", { class: "ls-sitzung z-" + s.zustand });
    const kopf = J.el("div", { class: "ls-kopfzeile" });
    kopf.append(J.el("span", { class: "ls-zustand" }, s.zustand_text),
      J.el("strong", { class: "ls-titel" + (s.eigener_titel ? "" : " leise") }, s.titel),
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
  function abschnitt(titel) {
    const s = J.el("section", { class: "ls-teil" });
    s.appendChild(J.el("h4", {}, titel));
    return s;
  }

  // a project card; its head folds it (open by default unless the project rests). danach: redraw after „Erledigt“
  function karte(p, danach) {
    const schluessel = "projekt:" + p.name, v = gemerkt()[schluessel];
    const offen = v === undefined ? !p.ruhig : v;
    const c = J.el("article", { class: "ls-projekt" + (p.braucht_dich ? " dich" : "") + (offen ? "" : " zu") });
    const n = p.sitzungen.length, alt = p.aeltere.length;
    const kopf = J.el("button", { type: "button", class: "ls-projektkopf", "aria-expanded": String(offen) });
    kopf.append(J.el("h3", {}, p.name), J.el("small", {}, p.braucht_dich ? "braucht dich"
      : (n ? n + (n === 1 ? " Session" : " Sessions") : alt + " ältere") + (p.zeit ? " · " + p.zeit : "")));
    const inhalt = J.el("div", { class: "ls-inhalt" });
    inhalt.hidden = !offen;
    kopf.addEventListener("click", () => {
      const jetzt = inhalt.hidden;
      inhalt.hidden = !jetzt;
      kopf.setAttribute("aria-expanded", String(jetzt));
      c.classList.toggle("zu", !jetzt);
      merken(schluessel, jetzt);
    });
    c.append(kopf, inhalt);
    for (const e of p.entscheidungen) {
      const d = J.el("div", { class: "ls-bedarf ls-entscheidung" });
      d.append(J.mitIcon("strong", {}, "warnung", e.werkzeug + " fragt seit " + e.zeit), J.el("p", {}, e.frage));
      if (e.optionen.length) d.appendChild(optionen(e.optionen));
      const fuss = J.el("div", { class: "ls-fuss" });
      fuss.append(J.el("small", { class: "leise" }, "Antworten im Werkzeug selbst."), erledigtKnopf(e.id, danach));
      d.appendChild(fuss);
      inhalt.appendChild(d);
    }
    if (n) inhalt.appendChild(zeilen(p.sitzungen));
    if (alt) {
      const d = klappe("alt:" + p.name, "ältere (" + alt + ")", "ls-aeltere", false);
      d.appendChild(zeilen(p.aeltere));
      inhalt.appendChild(d);
    }
    if (p.pruefungen.length) {
      const s = abschnitt("Prüfungen");
      for (const a of p.pruefungen) s.appendChild(pruefung(a));
      inhalt.appendChild(s);
    }
    if (p.verlauf.length || p.frueher) {
      const d = klappe("verlauf:" + p.name, "Verlauf", "ls-verlauf", false);
      const ul = J.el("ul");
      for (const x of p.verlauf) {
        const li = J.el("li");
        li.append(J.el("small", {}, x.zeit + (x.nachgereicht ? " (nachgereicht)" : "")), J.el("span", {}, x.werkzeug + ": " + x.text));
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
      inhalt.appendChild(d);
    }
    return c;
  }

  function leerText(r) {
    return !r.an ? "Ausgeschaltet (Einstellungen → Leitstand)." : "Nichts zu sehen. " + (r.hinweis || "");
  }

  function alleKlappen(namen, offen) {
    for (const n of namen) merken("projekt:" + n, offen);
  }

  J.leitstand = { FARBEN, zaehler, streifen, karte, klappe, leerText, alleKlappen, SEITE: "/plugins/leitstand/web/index.html" };
})();
