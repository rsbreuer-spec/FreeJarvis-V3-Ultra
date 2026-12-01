/* Leitstand plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The parts both views draw (the short view in the Zentrale and the page index.html): counters, the key figures
   (tokens today and over seven days, projects, models), the strip „Hier wirst du gebraucht“, the lane of running
   sessions, project cards with their sessions as rows, and the detail of one session (used, tokens, models, times).
   Cards fold by their head; which ones the user folded is kept (localStorage), so a redraw keeps them as they were.
   Everything shown was written by the tools or is a session title: foreign text, always per textContent.
   Token numbers come from Claude Code's transcripts; costs are estimates at API list prices. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J) return;
  const ERLEDIGT = "/api/plugin/leitstand/erledigt", KLAPPEN = "leitstand-klappen";
  const FARBEN = { "claude-code": "#d97757", "claude-desktop": "#e8a27c", codex: "#5dffa8", opencode: "#4f8cff",
    antigravity: "#a66bff", "gemini-cli": "#36d6ff" };
  const MODELLFARBEN = ["#36d6ff", "#a66bff", "#5dffa8", "#ffc65d", "#ff8fa3", "#8a9bab"];
  const ARTEN = [["eingabe", "Eingabe", "#4f8cff"], ["ausgabe", "Ausgabe", "#36d6ff"],
    ["cache_lesen", "Cache gelesen", "#a66bff"], ["cache_schreiben", "Cache geschrieben", "#ffc65d"]];
  const ERGEBNIS = { bestanden: ["check", "bestanden"], fehlgeschlagen: ["x", "fehlgeschlagen"], hinweise: ["warnung", "Hinweise"], unklar: ["info", "unklar"] };
  const LAUFEND = new Set(["arbeitet", "aktiv", "wartet"]);
  const RUHIG_SICHTBAR = 6;               // resting sessions of today shown in a card; the rest fold away

  // ------------------------------------------------------------------ numbers in German
  const fmt = (n, stellen) => Number(n || 0).toLocaleString("de-DE", { maximumFractionDigits: stellen || 0 });
  function zahl(n) {
    n = n || 0;
    if (n < 1e4) return fmt(n);
    if (n < 1e6) return fmt(n / 1e3, n < 1e5 ? 1 : 0) + " Tsd.";
    if (n < 1e9) return fmt(n / 1e6, n < 1e8 ? 1 : 0) + " Mio.";
    return fmt(n / 1e9, 2) + " Mrd.";
  }
  function geld(x) {
    if (x == null) return "–";
    if (x > 0 && x < 0.01) return "< 0,01 $";
    return "≈ " + x.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " $";
  }
  function dauer(s) {
    s = Math.max(0, Math.round(s || 0));
    if (s < 60) return "< 1 min";
    const t = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
    return t ? t + " T " + h + " h" : h ? h + " h " + m + " min" : m + " min";
  }
  const zeitpunkt = (ts) => new Date(ts * 1000).toLocaleString("de-DE",
    { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  const wochentag = (tag) => new Date(tag + "T12:00:00").toLocaleDateString("de-DE", { weekday: "short" }).replace(".", "");

  // ------------------------------------------------------------------ fold state
  function gemerkt() {
    try { const v = JSON.parse(localStorage.getItem(KLAPPEN) || "{}"); return v && typeof v === "object" ? v : {}; }
    catch (e) { return {}; }
  }
  function merken(schluessel, offen) {
    const v = gemerkt();
    v[schluessel] = offen;
    try { localStorage.setItem(KLAPPEN, JSON.stringify(v)); } catch (e) { /* private window: only for now */ }
  }

  // ------------------------------------------------------------------ small charts (divs, no library)
  // bars: [{wert, titel, label}] as columns; the highest is full height
  function saeulen(werte, klasse) {
    const box = J.el("div", { class: "ls-saeulen" + (klasse ? " " + klasse : ""), "aria-hidden": "true" });
    const hoch = Math.max(1, ...werte.map((w) => w.wert));
    for (const w of werte) {
      const s = J.el("div", { class: "ls-saeule" + (w.heute ? " heute" : "") });
      s.title = w.titel || "";
      const b = J.el("i");
      b.style.height = (w.wert ? Math.max(4, Math.round(w.wert / hoch * 100)) : 0) + "%";
      s.appendChild(b);
      if (w.label) s.appendChild(J.el("small", {}, w.label));
      box.appendChild(s);
    }
    return box;
  }
  // a horizontal bar made of parts [{wert, farbe, titel}]
  function streifenBalken(teile) {
    const box = J.el("div", { class: "ls-anteile", "aria-hidden": "true" });
    const summe = teile.reduce((a, t) => a + t.wert, 0) || 1;
    for (const t of teile) {
      if (!t.wert) continue;
      const i = J.el("i");
      i.style.width = Math.max(0.6, t.wert / summe * 100) + "%";
      i.style.background = t.farbe;
      i.title = t.titel || "";
      box.appendChild(i);
    }
    return box;
  }
  function legende(teile) {
    const ul = J.el("ul", { class: "ls-legende" });
    for (const t of teile) {
      const li = J.el("li"), p = J.el("i", { "aria-hidden": "true" });
      p.style.background = t.farbe;
      li.append(p, J.el("span", {}, t.name), J.el("b", {}, t.text));
      ul.appendChild(li);
    }
    return ul;
  }

  // ------------------------------------------------------------------ counters and key figures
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
  function kachel(titel, gross, klein, klasse) {
    const k = J.el("section", { class: "ls-kachel" + (klasse ? " " + klasse : "") });
    k.append(J.el("h4", {}, titel), J.el("b", { class: "ls-gross" }, gross));
    if (klein) k.appendChild(J.el("small", { class: "ls-klein" }, klein));
    return k;
  }
  // the band on top of the page: what needs the user, what runs, what it used
  function kennzahlen(r) {
    const v = r.verbrauch, aktiv = r.projekte.filter((p) => p.aktiv).length, n = r.wartend + r.offen;
    const out = [
      kachel("Braucht dich", String(n), n ? r.wartend + " warten · " + r.offen + (r.offen === 1 ? " Entscheidung" : " Entscheidungen")
        : "Gerade niemand", n ? "warn" : "ruhig"),
      kachel("Läuft gerade", String(r.arbeitend), r.arbeitend ? "in " + aktiv + (aktiv === 1 ? " Projekt" : " Projekten") : "Alles still", r.arbeitend ? "lebt" : ""),
    ];
    if (!v) return out;
    const zaehlt = v.vollstaendig ? "" : " · wird gezählt …";
    out.push(kachel("Tokens heute", zahl(v.heute.tokens), geld(v.heute.kosten) + " API-Gegenwert" + zaehlt, "akzent"));
    const woche = kachel("7 Tage", zahl(v.summe.tokens), geld(v.summe.kosten) + " geschätzt" + zaehlt, "woche");
    woche.appendChild(saeulen(v.tage.map((t, i) => ({ wert: t.tokens, label: wochentag(t.tag), heute: i === v.tage.length - 1,
      titel: wochentag(t.tag) + ": " + zahl(t.tokens) + " Tokens, " + geld(t.kosten) }))));
    out.push(woche);
    if (v.projekte.length) {
      const k = kachel("Projekte · 7 Tage", v.projekte[0].name, zahl(v.projekte[0].tokens) + " Tokens · " + geld(v.projekte[0].kosten), "projekte");
      const ul = J.el("ul", { class: "ls-rang" }), hoch = v.projekte[0].tokens || 1;
      for (const p of v.projekte.slice(0, 5)) {
        const li = J.el("li"), bar = J.el("i", { "aria-hidden": "true" });
        bar.style.width = Math.max(2, Math.round(p.tokens / hoch * 100)) + "%";
        li.append(J.el("span", {}, p.name), J.el("small", {}, geld(p.kosten)), bar);
        ul.appendChild(li);
      }
      k.appendChild(ul);
      out.push(k);
    }
    if (v.modelle.length) {
      const teile = v.modelle.map((m, i) => ({ wert: m.tokens, farbe: MODELLFARBEN[i % MODELLFARBEN.length],
        name: modellName(m.name), text: geld(m.kosten), titel: m.name + ": " + zahl(m.tokens) + " Tokens" }));
      const k = kachel("Modelle · 7 Tage", modellName(v.modelle[0].name),
        Math.round(v.modelle[0].tokens / (v.summe.tokens || 1) * 100) + " % der Tokens", "modelle");
      k.append(streifenBalken(teile), legende(teile.slice(0, 4)));
      out.push(k);
    }
    return out;
  }
  // "claude-opus-5-5" -> "Opus 5.5"
  function modellName(m) {
    const t = /^claude-([a-z]+)-(\d+(?:-\d+)?)/.exec(m || "");
    return t ? t[1][0].toUpperCase() + t[1].slice(1) + " " + t[2].replace("-", ".") : m;
  }
  // one line for the short view in the Zentrale
  function kurz(r) {
    const v = r.verbrauch, box = J.el("div", { class: "ls-kurz" });
    if (!v) return box;
    const t = J.el("p");
    t.append(J.el("span", {}, "Heute "), J.el("b", {}, zahl(v.heute.tokens)), J.el("span", {}, " Tokens · " + geld(v.heute.kosten)),
      J.el("small", { class: "leise" }, " · 7 Tage " + geld(v.summe.kosten)));
    box.append(t, saeulen(v.tage.map((x, i) => ({ wert: x.tokens, heute: i === v.tage.length - 1,
      titel: wochentag(x.tag) + ": " + zahl(x.tokens) + " Tokens" })), "mini"));
    return box;
  }

  // ------------------------------------------------------------------ decisions and the strip on top
  // a folded part whose state is kept: older sessions, history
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

  // ------------------------------------------------------------------ sessions
  function was(s) {
    return s.zustand === "wartet" && s.grund ? s.grund : s.aufgabe || (s.zustand === "arbeitet" ? s.text : "")
      || (s.zustand === "fertig" || s.zustand === "fehler" ? s.zusammenfassung : "");
  }
  function wer(s) {
    const b = s.bezeichnung || "";
    if (s.werkzeug === "claude-code" && !b) return null;
    const w = J.el("small", { class: "ls-wer" }), punkt = J.el("i", { class: "ls-punkt", "aria-hidden": "true" });
    punkt.style.background = FARBEN[s.werkzeug] || "var(--akzent)";
    w.append(punkt, document.createTextNode(!b ? s.name : b.toLowerCase().includes(s.name.toLowerCase()) ? b : s.name + " · " + b));
    return w;
  }
  // Antigravity: steps of the conversation and of the sub-agents it started
  const schritte = (x) => fmt(x.schritte + x.schritte_unter) + " Schritte" + (x.unter ? " · " + x.unter + " Sub-Agenten" : "");
  // the line under a title: state, since, last, tokens (Antigravity: steps)
  function meta(s) {
    const m = J.el("div", { class: "ls-meta" });
    m.append(J.el("span", { class: "ls-zustand" }, s.zustand_text), J.el("small", { class: "ls-zeit" }, "seit " + s.seit + " · " + s.zuletzt));
    if (s.verbrauch) m.appendChild(J.el("small", { class: "ls-tok" }, zahl(s.verbrauch.tokens) + " Tokens"));
    else if (s.schritte) m.appendChild(J.el("small", { class: "ls-tok" }, schritte(s.schritte)));
    const w = wer(s);
    if (w) m.appendChild(w);
    return m;
  }
  // one session as a row; the whole row opens its detail (oeffnen). kompakt: done or resting, quieter
  function sitzung(s, oeffnen, kompakt) {
    const z = J.el("li", { class: "ls-sitzung z-" + s.zustand + (kompakt ? " kompakt" : "") });
    const knopf = J.el("button", { type: "button", class: "ls-zeile", "aria-haspopup": "dialog" });
    knopf.title = "Details: Verbrauch, Tokens, Zeiten";
    const kopf = J.el("div", { class: "ls-kopfzeile" });
    kopf.appendChild(J.el("strong", { class: "ls-titel" + (s.eigener_titel ? "" : " leise") }, s.titel));
    if (s.verbrauch && s.verbrauch.kosten != null) kopf.appendChild(J.el("span", { class: "ls-preis" }, geld(s.verbrauch.kosten)));
    knopf.append(kopf, meta(s));
    const w = was(s);
    if (w) knopf.appendChild(J.el("p", { class: s.zustand === "wartet" ? "ls-grund" : "ls-was" }, w));
    if (!kompakt && s.naechste.length && s.zustand !== "beendet") knopf.appendChild(J.el("p", { class: "ls-naechster" }, "Nächster Schritt: " + s.naechste[s.naechste.length - 1]));
    if (oeffnen) knopf.addEventListener("click", () => oeffnen(s));
    z.appendChild(knopf);
    return z;
  }
  function zeilen(liste, oeffnen, kompakt, klasse) {
    const ul = J.el("ul", { class: "ls-sitzungen" + (klasse ? " " + klasse : "") });
    for (const s of liste) ul.appendChild(sitzung(s, oeffnen, kompakt));
    return ul;
  }
  // the lane of running sessions over all projects: big cards, the most important thing of the page
  function laufend(r, oeffnen, passt) {
    const out = [];
    for (const p of r.projekte) for (const s of p.sitzungen) {
      if (!LAUFEND.has(s.zustand) || (passt && !passt(p, s))) continue;
      const k = J.el("button", { type: "button", class: "ls-lauf z-" + s.zustand, "aria-haspopup": "dialog" });
      const oben = J.el("div", { class: "ls-lauf-oben" });
      oben.append(J.el("small", { class: "ls-projektname" }, p.name), J.el("span", { class: "ls-zustand" }, s.zustand_text));
      k.append(oben, J.el("strong", { class: "ls-titel" + (s.eigener_titel ? "" : " leise") }, s.titel));
      const w = was(s);
      if (w) k.appendChild(J.el("p", { class: s.zustand === "wartet" ? "ls-grund" : "ls-was" }, w));
      const unten = J.el("div", { class: "ls-lauf-unten" });
      unten.appendChild(J.el("small", {}, "seit " + s.seit + " · " + s.zuletzt));
      if (s.verbrauch) {
        unten.append(J.el("small", { class: "ls-tok" }, zahl(s.verbrauch.tokens) + " Tokens"), J.el("small", { class: "ls-preis" }, geld(s.verbrauch.kosten)));
      } else if (s.schritte) unten.appendChild(J.el("small", { class: "ls-tok" }, schritte(s.schritte)));
      const werk = wer(s);
      if (werk) unten.appendChild(werk);
      k.appendChild(unten);
      if (s.verbrauch) k.appendChild(saeulen(s.verbrauch.tage.map((t) => ({ wert: t })), "mini"));
      k.addEventListener("click", () => oeffnen(s, p));
      out.push(k);
    }
    return out;
  }

  // ------------------------------------------------------------------ the detail of one session
  function feld(name, wert) {
    const d = J.el("div", { class: "ls-feld" });
    d.append(J.el("small", {}, name), J.el("b", {}, wert));
    return d;
  }
  function teil(titel) {
    const s = J.el("section", { class: "ls-dteil" });
    s.appendChild(J.el("h4", {}, titel));
    return s;
  }
  function detail(s, p) {
    const box = J.el("div", { class: "ls-detail z-" + s.zustand });
    const kopf = J.el("header", { class: "ls-dkopf" });
    kopf.append(J.el("span", { class: "ls-zustand" }, s.zustand_text), J.el("h2", {}, s.titel));
    const wo = J.el("p", { class: "ls-wo" });
    wo.append(J.el("b", {}, p ? p.name : ""), J.el("span", {}, " · " + s.name + (s.bezeichnung && s.bezeichnung !== s.name ? " (" + s.bezeichnung + ")" : "")));
    kopf.appendChild(wo);
    if (s.ort) kopf.appendChild(J.el("code", { class: "ls-ort" }, s.ort));
    box.appendChild(kopf);

    const v = s.verbrauch;
    const zeit = teil("Zeit");
    const raster = J.el("div", { class: "ls-felder" });
    raster.append(feld("Start", zeitpunkt(s.start_ts)), feld("Letzte Aktivität", zeitpunkt(s.zuletzt_ts) + " (" + s.zuletzt + ")"),
      feld("Dauer", dauer(s.zuletzt_ts - s.start_ts)));
    if (v) raster.append(feld("Aktive Zeit", dauer(v.aktiv_s)), feld("Züge", fmt(v.zuege)), feld("Antworten", fmt(v.anfragen)),
      feld("Werkzeugaufrufe", fmt(v.werkzeuge)));
    if (v && v.websuchen) raster.appendChild(feld("Websuchen", fmt(v.websuchen)));
    if (s.schritte) {
      raster.appendChild(feld("Schritte", fmt(s.schritte.schritte)));
      if (s.schritte.unter) raster.appendChild(feld("Sub-Agenten", s.schritte.unter + " mit " + fmt(s.schritte.schritte_unter) + " Schritten"));
    }
    zeit.appendChild(raster);
    box.appendChild(zeit);

    if (v) {
      const tok = teil("Tokens");
      const summe = J.el("div", { class: "ls-dsumme" });
      summe.append(J.el("b", {}, zahl(v.tokens)), J.el("span", {}, " Tokens insgesamt"));
      if (v.unteragenten) summe.appendChild(J.el("small", { class: "leise" }, " · davon " + zahl(v.unteragenten) + " durch Sub-Agenten"));
      const teile = ARTEN.map(([k, name, farbe]) => ({ wert: v[k], farbe, name, text: fmt(v[k]), titel: name + ": " + fmt(v[k]) }));
      tok.append(summe, streifenBalken(teile), legende(teile));
      tok.appendChild(J.el("h5", {}, "Letzte 7 Tage"));
      tok.appendChild(saeulen(v.tage.map((t, i) => ({ wert: t, heute: i === v.tage.length - 1,
        label: i === v.tage.length - 1 ? "heute" : "", titel: zahl(t) + " Tokens" })), "detail"));
      box.appendChild(tok);

      const geldteil = teil("Modelle und Kosten");
      const tab = J.el("table", { class: "ls-modelle" });
      const kopfzeile = J.el("tr");
      for (const t of ["Modell", "Tokens", "Ausgabe", "Kosten"]) kopfzeile.appendChild(J.el("th", {}, t));
      tab.appendChild(kopfzeile);
      v.modelle.forEach((m, i) => {
        const tr = J.el("tr"), name = J.el("td"), punkt = J.el("i", { "aria-hidden": "true" });
        punkt.style.background = MODELLFARBEN[i % MODELLFARBEN.length];
        name.append(punkt, J.el("span", {}, m.name));
        tr.append(name, J.el("td", {}, zahl(m.tokens)), J.el("td", {}, zahl(m.ausgabe)), J.el("td", {}, m.kosten == null ? "Preis unbekannt" : geld(m.kosten)));
        tab.appendChild(tr);
      });
      geldteil.appendChild(tab);
      const betrag = J.el("p", { class: "ls-betrag" });
      betrag.append(J.el("b", {}, geld(v.kosten)), J.el("span", {}, " geschätzt nach API-Listenpreis"
        + (v.kosten_unvollstaendig ? " (ohne Modelle mit unbekanntem Preis)" : "")));
      geldteil.append(betrag, J.el("small", { class: "leise" },
        "Schätzung, keine Rechnung: Mit einem Abo (Pro/Max) zahlst du das nicht so, der Wert zeigt den Gegenwert über die API."
        + (v.vollstaendig ? "" : " Die Transkripte werden noch gezählt.")));
      box.appendChild(geldteil);
    } else {
      const leer = teil("Verbrauch");
      leer.appendChild(J.el("p", { class: "leise" }, s.werkzeug === "claude-code"
        ? "Noch keine Token-Zahlen: Das Transkript dieser Session liegt nicht in den letzten 7 Tagen oder wird gerade gezählt."
        : s.werkzeug === "antigravity" ? "Antigravity legt keine Token-Zahlen offen ab. Zu sehen sind Titel, Ordner, Zeiten und Schritte aus seiner Gesprächsliste."
          : s.name + " schreibt keine Token-Zahlen, die Jarvis lesen kann. Zu sehen ist nur, was es meldet."));
      box.appendChild(leer);
    }

    const arbeit = teil("Arbeit");
    const stueck = (name, text, klasse) => { if (text) arbeit.appendChild(feld(name, text)).classList.toggle(klasse || "breit", true); };
    stueck("Aufgabe", s.aufgabe);
    if (s.zustand === "wartet") stueck("Wartet auf", s.grund, "warn");
    stueck("Zuletzt gemeldet", s.text);
    stueck("Ergebnis", s.zusammenfassung);
    if (s.naechste.length) {
      arbeit.appendChild(J.el("small", { class: "ls-feldname" }, "Nächste Schritte"));
      const ol = J.el("ol", { class: "ls-schritte" });
      for (const n of s.naechste.slice().reverse()) ol.appendChild(J.el("li", {}, n));
      arbeit.appendChild(ol);
    }
    if (arbeit.children.length === 1) arbeit.appendChild(J.el("p", { class: "leise" },
      s.gemeldet ? "Keine Aufgabe gemeldet." : "Diese Session hat nichts gemeldet; Jarvis kennt nur Ordner, Zeit, Titel und Zahlen."));
    box.appendChild(arbeit);
    return box;
  }

  // ------------------------------------------------------------------ project cards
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

  // a project card; its head folds it (open by default unless the project rests). danach: redraw after „Erledigt“,
  // oeffnen(s, p): the detail of a session, woche: the project's use over seven days ({tokens, kosten}) or null
  function karte(p, danach, oeffnen, woche) {
    const schluessel = "projekt:" + p.name, v = gemerkt()[schluessel];
    const offen = v === undefined ? !p.ruhig : v;
    const c = J.el("article", { class: "ls-projekt" + (p.braucht_dich ? " dich" : "") + (p.aktiv ? " aktiv" : "") + (offen ? "" : " zu") });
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
    c.appendChild(kopf);
    if (woche && woche.tokens) c.appendChild(J.el("p", { class: "ls-projektzahl" }, "7 Tage: " + zahl(woche.tokens) + " Tokens · " + geld(woche.kosten)));
    c.appendChild(inhalt);
    const auf = (s) => oeffnen && oeffnen(s, p);
    for (const e of p.entscheidungen) {
      const d = J.el("div", { class: "ls-bedarf ls-entscheidung" });
      d.append(J.mitIcon("strong", {}, "warnung", e.werkzeug + " fragt seit " + e.zeit), J.el("p", {}, e.frage));
      if (e.optionen.length) d.appendChild(optionen(e.optionen));
      const fuss = J.el("div", { class: "ls-fuss" });
      fuss.append(J.el("small", { class: "leise" }, "Antworten im Werkzeug selbst."), erledigtKnopf(e.id, danach));
      d.appendChild(fuss);
      inhalt.appendChild(d);
    }
    const laeuft = p.sitzungen.filter((s) => LAUFEND.has(s.zustand)), rest = p.sitzungen.filter((s) => !LAUFEND.has(s.zustand));
    if (laeuft.length) inhalt.appendChild(zeilen(laeuft, auf, false));
    if (rest.length) {
      if (laeuft.length) inhalt.appendChild(J.el("h5", { class: "ls-gruppe" }, "Heute ruhig oder fertig (" + rest.length + ")"));
      inhalt.appendChild(zeilen(rest.slice(0, RUHIG_SICHTBAR), auf, true, "ls-ruhiger"));
      if (rest.length > RUHIG_SICHTBAR) {
        const d = klappe("heute:" + p.name, "weitere von heute (" + (rest.length - RUHIG_SICHTBAR) + ")", "ls-aeltere", false);
        d.appendChild(zeilen(rest.slice(RUHIG_SICHTBAR), auf, true, "ls-ruhiger"));
        inhalt.appendChild(d);
      }
    }
    if (alt) {
      const d = klappe("alt:" + p.name, "ältere (" + alt + ")", "ls-aeltere", false);
      d.appendChild(zeilen(p.aeltere, auf, true));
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

  J.leitstand = { FARBEN, zaehler, kennzahlen, kurz, streifen, laufend, karte, detail, klappe, leerText, alleKlappen,
    zahl, geld, dauer, SEITE: "/plugins/leitstand/web/index.html" };
})();
