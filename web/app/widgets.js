/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Widgets der Zentrale: Uhr, Wetter, System, Netzwerk, Kosten, KI-Schalter, Gedächtnis.
   Each widget is a free floating window: drag it by its title bar, resize it at its edges (app/fenster.js), collapse
   it, hide it. Which ones are shown is the setting „Widgets“ (menu „Widgets“: right click on the background, or in the
   settings); positions, sizes and collapsed state stay in this browser, per screen size, and windows opened by a
   click stay open over a reload until they are closed. Under 900 px they are simply
   stacked below the chat.
   The content follows the size of its window (columns, larger values, less detail): container queries in
   app/zentrale.css, on the classes set here. Alles Text per textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  let werte = {};

  function balken(prozent) {
    const b = J.el("div", { class: "balken" }), i = J.el("i");
    i.style.width = Math.max(0, Math.min(100, prozent || 0)) + "%";
    b.appendChild(i);
    return b;
  }

  // The cloud target of the KI-Schalter by its spoken favourite name (setting "modell_favoriten"), otherwise the
  // model id, never just the provider. Pure, so it can be tested without a browser (tests/fenster.js).
  J.cloudZiel = function (cloud, favoriten) {
    const f = (favoriten || []).find((x) => x.anbieter === cloud.anbieter && x.modell === cloud.modell);
    const name = f && String(f.namen || "").split(",").map((n) => n.trim()).find(Boolean);
    return name || cloud.modell || "Cloud";
  };

  // Where the big number of the cost widget comes from; the provider's US dollars stand behind it. Pure, so it can be
  // tested without a browser (tests/fenster.js).
  J.kostenQuelle = function (s, eur) {
    if (!s.abrechnung) return "gesamt · von Jarvis geschätzt";
    const usd = s.usd > 0 && s.usd < 0.005 ? "< 0,01" : (s.usd || 0).toFixed(2).replace(".", ",");
    const rest = s.rest_geschaetzt >= 0.005 ? " · davon " + eur(s.rest_geschaetzt) + " geschätzt" : "";
    return "gesamt · OpenRouter laut Abrechnung (" + usd + " $)" + rest;
  };

  // The Gemini Live line of the cost widget: the last seven days, per minute, per call, a month at this pace; the
  // tooltip has the days. l: "live" of /api/kosten (plugin geminilive), null without it or without any call.
  // Pure, so it can be tested without a browser (tests/fenster.js).
  J.liveKosten = function (l, eur) {
    if (!l || !l.anzahl) return null;
    const zahl = (v, n) => (v || 0).toLocaleString("de-DE", { minimumFractionDigits: n, maximumFractionDigits: n });
    const cent = (v) => (v == null ? "–" : v < 0.1 ? zahl(v * 100, 1) + " ct" : eur(v));
    const gratis = l.gratis ? " (kostenloser Tarif: nichts gebucht, so viel wäre es)" : "";
    const text = "Gemini Live, 7 Tage: " + l.anzahl + (l.anzahl === 1 ? " Gespräch" : " Gespräche") + " · " +
      zahl(l.minuten, 1) + " min · " + eur(l.eur) + " · " + cent(l.eur_pro_minute) + "/min" + (l.gratis ? " · gratis" : "");
    const tage = (l.tage || []).filter((t) => t.anzahl).map((t) =>
      new Date(t.tag + "T12:00:00").toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "numeric" }) +
      ": " + t.anzahl + " × · " + zahl(t.minuten, 1) + " min · " + eur(t.eur));
    const titel = ["Live-Gespräche der letzten 7 Tage, aus Googles Token-Zählung zu Listenpreisen" + gratis + ":"]
      .concat(tage, ["Je Gespräch " + cent(l.eur_pro_gespraech) + ", je Minute " + cent(l.eur_pro_minute) + ".",
        "Ein Monat in diesem Tempo: ≈ " + eur(l.eur_monat) + "."]);
    if (l.letztes) titel.push("Zuletzt: " + zahl(l.letztes.minuten, 1) + " min für " + cent(l.letztes.eur) + ".");
    return { text, titel: titel.join("\n") };
  };

  // The chain line right below it, so that both can be compared: "Kette, 7 Tage: 4 Gespräche · 9,5 min · 0,05 € ·
  // 0,52 ct/min". k: "kette" of /api/kosten (module kette), list prices whatever the tariff. Pure (tests/kette.js).
  J.ketteKosten = function (k, eur) {
    if (!k || !k.anzahl) return null;
    const zahl = (v, n) => (v || 0).toLocaleString("de-DE", { minimumFractionDigits: n, maximumFractionDigits: n });
    const ct = k.ct_pro_minute == null ? "–" : zahl(k.ct_pro_minute, k.ct_pro_minute < 10 ? 2 : 1) + " ct/min";
    const text = "Kette, 7 Tage: " + k.anzahl + (k.anzahl === 1 ? " Gespräch" : " Gespräche") + " · " +
      zahl(k.minuten, 1) + " min · " + eur(k.eur) + " · " + ct;
    const t = k.teile || {}, st = k.stufen_ms || {}, s = (ms) => (ms == null ? "–" : zahl(ms / 1000, 2) + " s");
    const titel = ["Kettengespräche der letzten 7 Tage (Whisper auf diesem PC, Text-Modell, Gemini Flash), zu "
      + "Googles Listenpreisen:",
      "Text: " + zahl(t.text_ein, 0) + " Token rein, " + zahl(t.text_aus, 0) + " raus, " + (t.text_anfragen || 0) + " Anfragen",
      "Stimme: " + zahl(t.tts_zeichen, 0) + " Zeichen, " + zahl(t.tts_aus, 0) + " Audio-Token, " + zahl(t.tts_sekunden, 0)
        + " s Ton, " + (t.tts_anfragen || 0) + " Anfragen",
      "Ein Monat in diesem Tempo: ≈ " + eur(k.eur_monat) + "."];
    if (k.runden) {
      titel.push("Wartezeit ab deinem Sprechende (Median aus " + k.runden + " Antworten): Text " + s(st.text) + ", erstes Wort "
        + s(st.token) + ", erster Ton " + s(st.audio) + ", fertig gesprochen " + s(st.fertig) + "."
        + (k.unterbrochen ? " Unterbrochen: " + k.unterbrochen + "×." : ""));
    }
    return { text, titel: titel.join("\n") };
  };

  // ------------------------------------------------------------------ weather: now, the next hours, the next days
  function wetterZeigen(box, w) {
    const jetzt = J.el("div", { class: "wetter-jetzt" }), werte = J.el("div"), blick = J.el("div", { class: "wetter-blick" });
    werte.append(J.el("div", { class: "gross" }, w.temp + "°"), J.el("div", { class: "wetter-text" }, w.text));
    jetzt.append(J.wetterBild(w.symbol, w.hell, w.text), werte);
    const zeile = (teile) => J.el("small", {}, teile.filter(Boolean).join(" · "));
    blick.append(jetzt, J.el("div", { class: "wetter-ort" }, w.ort),
      zeile([w.gefuehlt != null && "gefühlt " + w.gefuehlt + "°", "Wind " + w.wind + " km/h"]),
      zeile([w.tmin != null && "heute " + w.tmin + "° bis " + w.tmax + "°", w.regen != null && "Regen " + w.regen + " %"]));
    box.appendChild(blick);
    const vorschau = J.el("div", { class: "wetter-vorschau" });
    if (w.stunden && w.stunden.length) {
      const ul = J.el("ul", { class: "wetter-stunden", "aria-label": "Nächste Stunden" });
      for (const s of w.stunden) {
        const li = J.el("li", { title: s.zeit + " Uhr: " + s.text + (s.regen != null ? ", Regen " + s.regen + " %" : "") });
        li.append(J.el("small", {}, s.zeit.slice(0, 2) + " h"), J.wetterBild(s.symbol, s.hell, s.text), J.el("b", {}, s.temp + "°"),
          J.el("small", { class: "tropfen" }, s.regen >= 20 ? s.regen + " %" : "\u00a0"));
        ul.appendChild(li);
      }
      vorschau.appendChild(ul);
    }
    const tage = (w.vorschau || []).filter((t) => t.tmin != null && t.tmax != null);
    if (tage.length) {
      // all bars share one scale, so warmer and colder days can be compared at a glance
      const tief = Math.min(...tage.map((t) => t.tmin)), spanne = Math.max(1, Math.max(...tage.map((t) => t.tmax)) - tief);
      const ul = J.el("ul", { class: "wetter-tage", "aria-label": "Nächste Tage" });
      for (const t of tage) {
        const li = J.el("li", { title: t.text + (t.regen != null ? ", Regen " + t.regen + " %" : "") });
        const strecke = J.el("span", { class: "strecke" }), balkenTag = J.el("i");
        balkenTag.style.left = (100 * (t.tmin - tief) / spanne) + "%";
        balkenTag.style.right = (100 - 100 * (t.tmax - tief) / spanne) + "%";
        strecke.appendChild(balkenTag);
        li.append(J.el("span", {}, new Date(t.datum + "T12:00").toLocaleDateString("de-DE", { weekday: "short" })),
          J.wetterBild(t.symbol, true, t.text), J.el("small", {}, t.tmin + "°"), strecke, J.el("b", {}, t.tmax + "°"));
        ul.appendChild(li);
      }
      vorschau.appendChild(ul);
    }
    box.appendChild(vorschau);
  }

  // ------------------------------------------------------------------ network: throughput, WLAN, programs online
  // Points of one line of the chart (viewBox 100 x 40): x by age (right edge = now), y by the scale shared by both
  // lines. history: [[age in s, rx, tx]], column: 1 = rx, 2 = tx. Pure, so it can be tested without a browser.
  J.netzPunkte = function (history, column, span, max) {
    return (history || []).map((p) => (100 * Math.max(0, 1 - p[0] / span)).toFixed(2) + "," +
      (39 - 38 * Math.min(1, p[column] / max)).toFixed(2)).join(" ");
  };

  function netzwerk(box, f) {
    const mbit = (v) => (v == null ? "–" : v.toLocaleString("de-DE", { maximumFractionDigits: v < 100 ? 1 : 0 }));
    const svg = (name, attrs) => {
      const e = document.createElementNS("http://www.w3.org/2000/svg", name);
      for (const k in attrs) e.setAttribute(k, attrs[k]);
      return e;
    };
    const links = J.el("div", { class: "netz-links" }), rechts = J.el("div", { class: "netz-rechts" });
    const adapter = J.el("div", { class: "netz-adapter" });
    const bild = J.el("div", { class: "netz-bild", hidden: true });
    const flaecheBild = svg("svg", { viewBox: "0 0 100 40", preserveAspectRatio: "none", role: "img", "aria-label": "Verlauf von Empfang und Senden" });
    const rein = svg("polyline", { class: "rein" }), raus = svg("polyline", { class: "raus" });
    flaecheBild.append(rein, raus);
    const legende = J.el("small", { class: "netz-legende" }), spitze = J.el("span");
    legende.append(J.el("span", { class: "rein" }, "↓ Empfang"), J.el("span", { class: "raus" }, "↑ Senden"), spitze);
    bild.append(flaecheBild, legende);
    const wlan = J.el("div", { class: "netz-wlan" }), hinweise = J.el("div", { class: "netz-hinweise" });
    const programme = J.el("ol", { class: "netz-programme" }), leer = J.el("small", { class: "netz-leer" });
    // the short line stays as long as the list is shown; a low window drops only the details
    const grenze = J.el("small", {}, "Verbindungen, nicht Datenmenge: Ohne Zusatzprogramm liefert Windows keine Bandbreite pro Programm.");
    const erklaerung = J.el("small", { class: "netz-erklaerung" }, "Gezählt werden offene Internet-Verbindungen (TCP). " +
      "Videos laufen oft anders (QUIC) und zählen dann nicht mit.");
    const weg = J.el("small", { class: "warnzeile", hidden: true });
    links.append(adapter, bild, wlan, hinweise);
    rechts.append(J.el("strong", {}, "Wer ist online"), programme, leer, grenze, erklaerung);
    box.append(links, rechts, weg);
    rechts.hidden = true;                                    // until the first answer

    function zeigen(n) {
      adapter.replaceChildren(...n.adapters.map((a) => {
        const z = J.el("div", { class: "netz-zeile", title: a.link ? "Verbindungsrate " + mbit(a.link) + " Mbit/s" : "" });
        const werte = J.el("div", { class: "netz-werte" });
        for (const [klasse, pfeil, wert, name] of [["rein", "↓", a.rx, "Empfang"], ["raus", "↑", a.tx, "Senden"]]) {
          const w = J.el("b", { class: klasse, "aria-label": name + " " + mbit(wert) + " Mbit/s" }, pfeil + " " + mbit(wert));
          werte.appendChild(w);
        }
        werte.appendChild(J.el("small", {}, "Mbit/s"));
        z.append(J.el("span", {}, a.name), werte);
        return z;
      }));
      if (!n.adapters.length) {
        adapter.appendChild(J.el("small", {}, n.available ? "Keine aktive Netzwerkverbindung." : "Durchsatz ist hier nicht messbar (nur unter Windows)."));
      }
      bild.hidden = !n.peak;
      if (n.peak) {
        const max = Math.max(1, n.peak.rx, n.peak.tx) * 1.05;       // at least 1 Mbit/s: idle noise stays flat
        rein.setAttribute("points", J.netzPunkte(n.history, 1, n.window, max));
        raus.setAttribute("points", J.netzPunkte(n.history, 2, n.window, max));
        spitze.textContent = "Spitze ↓ " + mbit(n.peak.rx) + " · ↑ " + mbit(n.peak.tx) + " · " + Math.round(n.window / 60) + " Min";
      }
      wlan.replaceChildren();
      for (const w of n.wlan) {
        const funk = [w.band, w.channel != null && "Kanal " + w.channel].filter(Boolean).join(" · ");
        const rate = w.rx_rate != null && "Rate ↓ " + mbit(w.rx_rate) + (w.tx_rate != null ? " · ↑ " + mbit(w.tx_rate) : "") + " Mbit/s";
        const kopf = J.el("div", { class: "wert" });
        kopf.append(J.el("span", { class: "netz-name" }, w.ssid), J.el("b", {}, "Signal " + w.signal + " %"));
        const teil = J.el("div", { class: w.signal < 50 ? "knapp" : "" });
        teil.append(kopf, balken(w.signal), J.el("small", { class: "netz-funk" }, [funk, rate].filter(Boolean).join(" · ")));
        wlan.appendChild(teil);
      }
      if (n.wlan_error) wlan.appendChild(J.el("small", {}, n.wlan_error));
      hinweise.replaceChildren(...n.hints.map((h) => J.el("small", { class: "warnzeile" }, h)));
      rechts.hidden = false;
      programme.replaceChildren(...(n.programs || []).map((p) => {
        const li = J.el("li", { title: p.connections + (p.connections === 1 ? " Verbindung" : " Verbindungen") });
        li.append(J.el("span", {}, p.name), J.el("b", {}, String(p.connections)));
        return li;
      }));
      leer.textContent = !n.programs ? "Verbindungen gerade nicht lesbar." : n.programs.length ? "" : "Gerade keine Internet-Verbindung.";
      leer.hidden = !leer.textContent;
    }

    let laeuft = false;
    f.jede(async () => {
      if (laeuft) return;                                    // a slow answer must not pile up requests
      laeuft = true;
      const n = await J.api("/api/netzwerk");
      laeuft = false;
      if (f.signal.aborted) return;
      weg.hidden = !!n.ok;
      // an unknown route: the page is newer than the running Jarvis
      if (!n.ok) { weg.textContent = "Gerade keine neuen Werte. Nach einem Update muss Jarvis neu gestartet werden."; return; }
      zeigen(n);
    }, 2000);
  }

  // ------------------------------------------------------------------ memory: add, change and delete notes right here
  function notizen(box, f) {
    const neu = J.el("form", { class: "notiz-neu", autocomplete: "off" });
    const feld = J.el("input", { type: "text", maxlength: 300, placeholder: "Neue Notiz …", "aria-label": "Neue Notiz" });
    const dazu = J.mitIcon("button", { type: "submit", class: "fenster-knopf", title: "Merken", "aria-label": "Notiz merken" }, "plus");
    neu.append(feld, dazu);
    const liste = J.el("ul", { class: "notizen" }), fuss = J.el("small");
    box.append(neu, liste, fuss);
    let eintraege = [], offen = null, stand = null;          // offen: {id, art: "aendern" | "loeschen"}

    const knopf = (text, klasse, fn) => {
      const k = J.el("button", { type: "button", class: "knopf klein" + (klasse ? " " + klasse : "") }, text);
      k.addEventListener("click", fn);
      return k;
    };
    const symbol = (name, titel, fn) => {
      const k = J.mitIcon("button", { type: "button", class: "fenster-knopf", title: titel, "aria-label": titel }, name);
      k.addEventListener("click", fn);
      return k;
    };
    async function senden(pfad, daten) {
      const r = await J.api(pfad, daten);
      if (!r.ok) J.toast(r.fehler || "Nicht gespeichert", true);
      return r;
    }
    function oeffnen(id, art) { offen = id ? { id, art } : null; zeichnen(); }
    async function abschliessen(pfad, daten) {
      if (!(await senden(pfad, daten)).ok) return;
      offen = null;
      await laden(true);
    }

    function zeile(x) {
      const li = J.el("li", { "data-id": x.id });
      // "bis": the note holds until that day, after it no AI gets it any more (it stays in this list)
      const d = new Date(), heute = [d.getFullYear(), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0")].join("-");
      const bis = x.bis ? " (" + (x.bis < heute ? "abgelaufen am " : "gilt bis ") + x.bis.split("-").reverse().join(".") + ")" : "";
      const text = (x.thema ? x.thema + ": " : "") + x.text + bis;
      if (offen && offen.id === x.id && offen.art === "aendern") {
        const t = J.el("textarea", { rows: 3, maxlength: 300, "aria-label": "Text der Notiz" });
        const th = J.el("input", { type: "text", maxlength: 28, placeholder: "Thema (optional)", "aria-label": "Thema" });
        const bi = J.el("input", { type: "date", "aria-label": "Gilt bis (leer: für immer)", title: "Gilt bis (leer: für immer)" });
        t.value = x.text; th.value = x.thema || ""; bi.value = x.bis || "";
        const sichern = () => abschliessen("/api/gedaechtnis/bearbeiten", { id: x.id, text: t.value, thema: th.value, bis: bi.value });
        const zurueck = () => { oeffnen(null); fokus(x.id); };
        li.addEventListener("keydown", (e) => {
          if (e.key === "Escape") { e.preventDefault(); zurueck(); }
          else if (e.key === "Enter" && !e.shiftKey && e.target.tagName !== "BUTTON") { e.preventDefault(); sichern(); }
        });
        const wahl = J.el("div", { class: "notiz-wahl" });
        wahl.append(knopf("Speichern", "", sichern), knopf("Abbrechen", "leer", zurueck));
        li.append(t, th, bi, wahl);
        li.className = "bearbeiten";
      } else if (offen && offen.id === x.id) {
        const wahl = J.el("div", { class: "notiz-wahl" });
        wahl.append(J.el("strong", {}, "Wirklich löschen?"),
          knopf("Löschen", "gefahr", () => abschliessen("/api/gedaechtnis/loeschen", { id: x.id })),
          knopf("Behalten", "leer", () => { oeffnen(null); fokus(x.id); }));
        li.addEventListener("keydown", (e) => { if (e.key === "Escape") { oeffnen(null); fokus(x.id); } });
        li.append(J.el("span", { class: "notiz-text" }, text), wahl);
        li.className = "bearbeiten";
      } else {
        const werkzeug = J.el("span", { class: "notiz-knoepfe" });
        // notes written by hand in the file have no id and cannot be changed here
        if (x.id) werkzeug.append(
          symbol("stift", "Notiz ändern", () => { oeffnen(x.id, "aendern"); liste.querySelector("textarea").focus(); }),
          symbol("muell", "Notiz löschen", () => { oeffnen(x.id, "loeschen"); liste.querySelector(".knopf.leer").focus(); }));
        li.append(J.el("span", { class: "notiz-text" }, text), werkzeug);
      }
      return li;
    }
    function fokus(id) { const k = liste.querySelector('li[data-id="' + id + '"] button'); if (k) k.focus(); }
    function zeichnen() {
      const oben = liste.scrollTop;
      liste.replaceChildren(...eintraege.map(zeile));
      liste.scrollTop = oben;
      liste.hidden = !eintraege.length;
      fuss.textContent = eintraege.length ? eintraege.length + (eintraege.length === 1 ? " Notiz" : " Notizen")
        : "Noch nichts gemerkt. Schreib oben eine Notiz oder sag „Merk dir …“";
    }
    async function laden(immer) {
      if (offen && immer !== true) return;                    // never pull the text away while it is being edited
      const g = await J.api("/api/gedaechtnis");
      if (!g.ok) { fuss.textContent = g.fehler || "Gedächtnis nicht erreichbar"; return; }
      if (offen && immer !== true) return;
      const jetzt = JSON.stringify(g.eintraege || []);
      if (jetzt === stand && immer !== true) return;
      stand = jetzt;
      eintraege = (g.eintraege || []).slice().reverse();       // newest first
      zeichnen();
    }
    neu.addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = feld.value.trim();
      if (!text) return feld.focus();
      dazu.disabled = true;
      const r = await senden("/api/gedaechtnis/merken", { text });
      dazu.disabled = false;
      if (!r.ok) return;
      feld.value = "";
      liste.scrollTop = 0;
      await laden(!offen);
    });
    f.jede(laden, 30000);
    window.addEventListener("jarvis-vorlesen-ende", () => laden(), { signal: f.signal });
    window.addEventListener("jarvis-werkzeug", () => setTimeout(laden, 1500), { signal: f.signal });
  }

  // box: where the content goes. f.jede(fn, ms) repeats while the window is open, f.signal ends with it.
  const WIDGETS = {
    uhr(box, f) {
      const zeit = J.el("div", { class: "gross" }), datum = J.el("small");
      box.append(zeit, datum);
      f.jede(() => {
        const d = new Date();
        zeit.textContent = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
        datum.textContent = d.toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
      }, 10000);
    },
    wetter(box, f) {
      f.jede(async () => {
        const w = await J.api("/api/wetter");
        box.replaceChildren();
        if (!w.ok || w.fehler) { box.appendChild(J.el("small", {}, w.fehler || "Wetter nicht verfügbar")); return; }
        wetterZeigen(box, w);
      }, 600000);
    },
    system(box, f) {
      // Rows are updated in place, so that tooltips and bar animations survive the refresh every few seconds.
      const reihe = (name) => {
        const z = J.el("div"), kopf = J.el("div", { class: "wert" }), n = J.el("span", {}, name), v = J.el("b");
        const lang = J.el("span", { class: "lang" }, "–"), kurz = J.el("span", { class: "kurz" }, "–"), b = balken(0);
        v.append(lang, kurz); kopf.append(n, v); z.append(kopf, b);
        // kurz: what a narrow window shows
        return { z, n, setzen(prozent, text, knapp) { lang.textContent = text; kurz.textContent = knapp || text; b.firstChild.style.width = Math.max(0, Math.min(100, prozent || 0)) + "%"; } };
      };
      const cpu = reihe("CPU"), ram = reihe("Arbeitsspeicher"), platten = J.el("div", { class: "laufwerke" });
      const haupt = J.el("div", { class: "system-haupt" });
      const zeiten = J.el("div", { class: "laufzeiten" }), rechner = J.el("small"), jarvis = J.el("small");
      const weg = J.el("small", { class: "warnzeile", hidden: true }, "Gerade keine neuen Werte.");
      const laufwerke = new Map();
      zeiten.append(rechner, jarvis);
      haupt.append(cpu.z, ram.z);
      box.append(haupt, platten, zeiten, weg);
      const zahl = (n) => (n == null ? "–" : n.toLocaleString("de-DE"));
      f.jede(async () => {
        const s = await J.api("/api/system");
        weg.hidden = !!s.ok;
        if (!s.ok) return;
        cpu.setzen(s.cpu, s.cpu == null ? "nicht messbar" : s.cpu + " %");
        ram.setzen(s.ram, zahl(s.ram_belegt) + " / " + zahl(s.ram_gesamt) + " GB", zahl(s.ram_belegt) + " GB");
        const da = new Set();
        for (const l of s.laufwerke || []) {
          let r = laufwerke.get(l.name);
          if (!r) { r = reihe(l.name); laufwerke.set(l.name, r); platten.appendChild(r.z); }
          da.add(l.name);
          r.n.textContent = l.name + (l.knapp ? " wenig Platz" : "");
          r.z.classList.toggle("knapp", !!l.knapp);
          r.z.title = l.knapp ? "Wenig Platz: unter 10 % oder unter 30 GB frei" : "";
          r.setzen(l.belegt, zahl(l.frei) + " / " + zahl(l.gesamt) + " GB frei", zahl(l.frei) + " GB frei");
        }
        for (const [name, r] of laufwerke) if (!da.has(name)) { r.z.remove(); laufwerke.delete(name); }
        rechner.textContent = s.laufzeit ? (s.windows ? "Windows" : "Rechner") + " läuft seit " + s.laufzeit : "";
        rechner.title = s.windows ? "Mit dem Windows-Schnellstart setzt „Herunterfahren“ diese Zeit nicht zurück, nur „Neu starten“." : "";
        jarvis.textContent = s.jarvis_laufzeit ? "Jarvis läuft seit " + s.jarvis_laufzeit : "";
      }, 3000);
    },
    netzwerk,
    kosten(box, f) {
      let neu = "?neu=1";                              // opening the overview asks the provider again
      f.jede(async () => {
        const k = await J.api("/api/kosten" + neu);
        neu = "";
        box.replaceChildren();
        if (!k.ok) return;
        const eur = (v) => (v || 0).toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
        const oben = J.el("div", { class: "kosten-oben" }), summe = J.el("div"), zahlen = J.el("div", { class: "kosten-zahlen" });
        // big number: the total, billed by the provider where it says so; the periods are Jarvis' count (German time)
        // (without k.summen: the page is newer than the running server, which reads this file from disk)
        const s = k.summen || { gesamt: k.monat.eur, monat: k.monat.eur, heute: k.heute.eur, woche: k.woche.eur }, anbieter = k.anbieter || [];
        const quelle = J.kostenQuelle(s, eur);
        summe.append(J.el("div", { class: "gross" }, eur(s.gesamt)), J.el("small", {}, quelle));
        const zeitTitel = "Von Jarvis geschätzt, nach deutscher Zeit";
        for (const [name, v] of [["Stunde", k.stunde.eur], ["Heute", s.heute], ["Woche", s.woche], ["Monat", s.monat]]) {
          const z = J.el("div", { title: zeitTitel }); z.append(J.el("b", {}, eur(v)), J.el("small", {}, name)); zahlen.appendChild(z);
        }
        oben.append(summe, zahlen);
        box.appendChild(oben);
        const billed = anbieter.find((a) => a.id === "openrouter");
        const mehrText = (a) => a.zeilen.concat(a.info).join("\n");
        if (billed) box.appendChild(J.el("small", { title: mehrText(billed) }, billed.titel));
        if (k.verlauf && k.verlauf.length) {
          const max = Math.max(...k.verlauf.map((x) => x.eur), 0.0001), v = J.el("div", { class: "kosten-verlauf" });
          for (const x of k.verlauf) {
            const s = J.el("i", { title: new Date(x.tag).toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "numeric" }) + ": " + eur(x.eur) });
            s.style.height = Math.max(4, 100 * x.eur / max) + "%";
            v.appendChild(s);
          }
          const bild = J.el("div", { class: "kosten-bild" });
          bild.append(v, J.el("small", {}, "letzte 14 Tage (von Jarvis geschätzt)"));
          box.appendChild(bild);
        }
        const live = J.liveKosten(k.live, eur);
        if (live) box.appendChild(J.el("small", { class: "kosten-live", title: live.titel }, live.text));
        const kette = J.ketteKosten(k.kette, eur);
        if (kette) box.appendChild(J.el("small", { class: "kosten-live", title: kette.titel }, kette.text));
        const mehr = J.el("div", { class: "kosten-mehr" });
        for (const a of anbieter) {
          if (a !== billed) mehr.appendChild(J.el("small", { title: mehrText(a) }, a.titel));
          for (const zeile of a.zeilen) mehr.appendChild(J.el("small", { title: mehrText(a) }, zeile));
        }
        if (k.modelle && k.modelle.length) {
          const ul = J.el("ul", { class: "kosten-modelle" });
          for (const m of k.modelle.slice(0, 3)) {
            const li = J.el("li"); li.append(J.el("span", {}, m.name), J.el("b", {}, eur(m.eur))); ul.appendChild(li);
          }
          mehr.appendChild(ul);
        }
        if (k.limit) mehr.append(balken(100 * k.monat.eur / k.limit), J.el("small", {}, "Limit " + eur(k.limit) + " · von Jarvis gezählt " + eur(k.monat.eur) + (k.gesperrt ? " · erreicht" : "")));
        if (k.rest != null) mehr.appendChild(J.el("small", {}, "Guthaben ca. " + eur(k.rest)));
        box.appendChild(mehr);
      }, 60000);
    },
    async ki(box, f) {
      // KI-Schalter (plugin lokalki): local llama-server on/off, frees GPU and RAM with one click
      f.el.hidden = true;                                       // until the plugin has answered
      const st = await J.api("/api/status");
      if (f.signal.aborted || !(st.module || []).some((m) => m.name === "plugin:lokalki")) return;     // plugin off
      f.jede(async () => {
        const s = await J.api("/api/plugin/lokalki/status");
        if (!s.ok) { f.el.hidden = true; planen(); return; }
        if (f.el.hidden) { f.el.hidden = false; planen(); }
        box.replaceChildren();
        const gb = (mb) => (mb / 1024).toLocaleString("de-DE", { maximumFractionDigits: 1 }) + " GB";
        const zustand = s.laeuft ? (s.bereit ? "läuft" : "lädt …") : "aus";
        const kopf = J.el("div", { class: "ki-kopf" }), messen = J.el("div", { class: "ki-werte" });
        kopf.append(J.el("div", { class: "gross" }, s.aktiv ? "Lokal" : "Cloud"),
          J.el("small", {}, (s.aktiv ? s.name : (s.modell || s.anbieter)) + " · lokaler Server " + zustand));
        box.append(kopf, messen);
        if (s.gpu) {
          const karte = J.el("div", { class: "ki-gpu" });
          karte.append(balken(100 * s.gpu.belegt_mb / s.gpu.gesamt_mb), J.el("small", {}, "Grafikkarte " + gb(s.gpu.belegt_mb) + " / " + gb(s.gpu.gesamt_mb) + (s.ram_mb ? " · RAM " + gb(s.ram_mb) : "")));
          messen.appendChild(karte);
        }
        if (s.gpu_knapp) {
          messen.appendChild(J.el("small", { class: "warnzeile", title: "Reicht der Grafikspeicher nicht, lagert Windows in den Arbeitsspeicher aus: Antworten werden langsam." },
            "Grafikspeicher knapp" + (s.gpu_frei_mb != null ? ": " + gb(s.gpu_frei_mb) + " frei" : "")));
        }
        if (s.kontext) {
          const k = s.kontext, zahl = (n) => n.toLocaleString("de-DE"), teil = J.el("div", { class: "ki-kontext" });
          if (k.belegt != null) teil.appendChild(balken(100 * k.belegt / k.max));
          teil.appendChild(J.el("small", {}, "Kontext " + (k.belegt == null ? "–" : zahl(k.belegt)) + " / " + zahl(k.max) + " Token" +
            (k.schlaeft ? " · Server schläft" : k.belegt == null ? " · Belegung erst nach Neustart des Servers" : "")));
          messen.appendChild(teil);
        }
        if (!s.eingerichtet) { box.appendChild(J.el("small", {}, "Pfad unter Einstellungen → KI-Schalter eintragen.")); return; }
        const ziel = J.cloudZiel(s.cloud, werte.modell_favoriten);
        const knopf = J.el("button", { class: "knopf klein" }, s.laeuft ? "Grafikkarte freigeben → " + ziel : "Lokal laden (" + s.name + ")");
        if (s.laeuft) knopf.title = "Beendet das lokale Modell und stellt Jarvis auf das Cloud-Modell " + ziel + " um.";
        knopf.addEventListener("click", async () => {
          knopf.disabled = true; knopf.textContent = s.laeuft ? "gebe frei …" : "starte …";
          const r = await J.api(s.laeuft ? "/api/plugin/lokalki/freigeben" : "/api/plugin/lokalki/laden", {});
          J.toast(r.ok ? (s.laeuft ? "Grafikkarte frei, Jarvis nutzt jetzt die Cloud." : "Lokale KI startet …") : (r.fehler || "Fehler"), !r.ok);
          setTimeout(() => location.reload(), s.laeuft ? 800 : 6000);
        });
        box.appendChild(knopf);
      }, 15000);
    },
    gedaechtnis(box, f) {
      notizen(box, f);
    },
  };
  const TITEL = { uhr: "Zeit", wetter: "Wetter", system: "System", netzwerk: "Netzwerk", kosten: "Kosten", ki: "KI-Schalter",
    gedaechtnis: "Gedächtnis" };

  // ------------------------------------------------------------------ where the windows stand
  const SCHMAL = matchMedia("(max-width: 899px)");                 // same width as in app/zentrale.css
  const LUECKE = 10;
  const FENSTER = 232;                                             // default width, --fenster in app/zentrale.css
  const GRENZEN = { minB: 190, minH: 96, maxB: 760 };
  const VORRANG = ["system", "uhr", "ki", "netzwerk", "wetter", "kosten", "gedaechtnis"];   // no room: collapse from the end

  // A window stays completely on the screen as far as it fits; its title bar is never under the header.
  function klemmen(x, y, breite, hoehe, fl) {
    return { x: Math.round(Math.max(8, Math.min(x, fl.breite - breite - 8))),
      y: Math.round(Math.max(fl.oben, Math.min(y, fl.hoehe - hoehe - 8))) };
  }

  /* Positions of all windows. liste: [{id, voll, kurz (height open and collapsed), ort?: {x, y, zu, b?, h?} as saved
     (b, h: width and height chosen by the user)}], fl: {breite, hoehe (screen), oben (first free line), fenster (default
     width), spalten}. Saved windows stay where the user put them, in their size, as far as the screen allows; the others
     fill the free columns on the left, collapsing the less important ones if needed. Results carry b and h only for
     sizes the user chose. Pure, so it can be tested without a browser (tests/fenster.js). */
  J.fensterPlaetze = function (liste, fl) {
    const plaetze = {}, belegt = [];
    for (const f of liste.filter((x) => x.ort)) {
      const o = f.ort, zu = !!o.zu;
      const b = o.b ? Math.round(Math.max(GRENZEN.minB, Math.min(o.b, fl.breite - 16))) : undefined;
      const hoch = o.h ? Math.round(Math.max(GRENZEN.minH, Math.min(o.h, fl.hoehe - fl.oben - 8))) : undefined;
      const h = zu ? f.kurz : hoch || f.voll, p = klemmen(o.x, o.y, b || fl.fenster, h, fl);
      plaetze[f.id] = { x: p.x, y: p.y, zu };
      if (b) plaetze[f.id].b = b;
      if (hoch) plaetze[f.id].h = hoch;
      belegt.push({ x: p.x, y: p.y, b: b || fl.fenster, h });
    }
    const frei = liste.filter((x) => !x.ort), zu = new Set();
    function suchen(x, h, schon) {
      let y = fl.oben;
      while (y + h <= fl.hoehe - 12) {
        const im = schon.find((o) => x < o.x + o.b && o.x < x + fl.fenster && y < o.y + o.h + LUECKE && o.y < y + h + LUECKE);
        if (!im) return { x, y };
        y = im.y + im.h + LUECKE;
      }
      return null;
    }
    function packen(spalten) {
      const schon = belegt.slice(), r = {};
      let passt = true;
      for (const f of frei) {
        const h = zu.has(f.id) ? f.kurz : f.voll;
        let p = null;
        for (let s = 0; s < spalten && !p; s++) p = suchen(12 + s * (fl.fenster + LUECKE), h, schon);
        if (!p) { passt = false; p = klemmen(12, fl.oben, fl.fenster, h, fl); }
        schon.push({ x: p.x, y: p.y, b: fl.fenster, h });
        r[f.id] = { x: p.x, y: p.y, zu: zu.has(f.id) };
      }
      return { passt, r };
    }
    let versuch = packen(fl.spalten);
    const rang = (id) => (VORRANG.indexOf(id) + 1) || VORRANG.length + 1;
    for (const f of frei.slice().sort((a, b) => rang(b.id) - rang(a.id))) {
      if (versuch.passt) break;
      zu.add(f.id);
      versuch = packen(fl.spalten);
    }
    // even collapsed they do not fit: use further columns
    for (let s = fl.spalten + 1; !versuch.passt && s * (fl.fenster + LUECKE) < fl.breite; s++) versuch = packen(s);
    return Object.assign(plaetze, versuch.r);
  };

  /* Which windows opened by a click (o.aufKlick) are open: they stay open over a reload or a visit to another page
     until the user closes them. One list for every screen size; where they stand is kept with the arrangement.
     speicher: localStorage (or a stand-in). Pure apart from it, so it can be tested without a browser. */
  J.offeneFenster = function (speicher, schluessel) {
    const k = schluessel || "jarvis-fenster-auf";
    const liste = () => {
      try {
        const v = JSON.parse(speicher.getItem(k) || "[]");
        return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
      } catch (e) { return []; }
    };
    return {
      liste,
      setzen(id, auf) {
        const neu = liste().filter((x) => x !== id).concat(auf ? [id] : []);
        try { speicher.setItem(k, JSON.stringify(neu)); } catch (e) { /* private window: only for now */ }
      },
    };
  };

  // ------------------------------------------------------------------ windows
  const offen = new Map();              // id -> {el, kopf, inhalt, klappen, takte, ende}
  const AUF_KLICK = new Set();          // windows of plugins that only open on a click (J.widgetZeigen)
  const spalten = () => (innerWidth >= 1700 ? 2 : 1);              // same width as in app/zentrale.css
  // One arrangement per screen size, and a second one for a window too small for two columns of widgets
  const speicher = () => "jarvis-fenster:" + screen.width + "x" + screen.height + ":" + spalten();
  let merk = {}, geladen = "", ziehen = null, geplant = false;
  let auf = null;                       // J.offeneFenster(localStorage), once the page is there
  const merkeAuf = (id, offen_) => { if (auf) auf.setzen(id, offen_); };

  function merkLesen() {
    if (geladen === speicher()) return;
    geladen = speicher();
    try { merk = JSON.parse(localStorage.getItem(geladen)) || {}; } catch (e) { merk = {}; }
  }
  function merkSchreiben() { try { localStorage.setItem(speicher(), JSON.stringify(merk)); } catch (e) { /* private window */ } }

  const flaeche = () => Object.assign(J.raum.flaeche(), { fenster: FENSTER, spalten: spalten() });
  const sichtbare = () => [...offen].filter(([, f]) => !f.el.hidden);

  function setzen(f, p) {
    f.el.classList.toggle("zu", p.zu);
    f.el.classList.toggle("fest", !p.zu && !!p.h);
    f.klappen.setAttribute("aria-expanded", String(!p.zu));
    f.klappen.title = p.zu ? "Ausklappen" : "Einklappen";
    f.el.style.left = p.x === undefined ? "" : p.x + "px";
    f.el.style.top = p.y === undefined ? "" : p.y + "px";
    f.el.style.width = p.b ? p.b + "px" : "";
    f.el.style.height = p.h && !p.zu ? p.h + "px" : "";
    f.el.classList.add("platziert");
  }

  function anordnen() {
    geplant = false;
    merkLesen();
    const da = sichtbare();
    document.body.classList.toggle("ohne-widgets", da.every(([id]) => AUF_KLICK.has(id)));
    if (SCHMAL.matches) { for (const [id, f] of da) setzen(f, { zu: !!(merk[id] && merk[id].zu) }); return; }
    const liste = da.map(([id, f]) => {
      const kurz = f.kopf.offsetHeight + 2;
      return { id, kurz, voll: kurz + f.inhalt.offsetHeight, ort: merk[id] };
    });
    // a window opened by a click lies on top: it never moves or collapses the others
    const plaetze = J.fensterPlaetze(liste.filter((x) => !AUF_KLICK.has(x.id)), flaeche());
    for (const x of liste) if (AUF_KLICK.has(x.id)) Object.assign(plaetze, J.fensterPlaetze([x], flaeche()));
    for (const [id, f] of da) if (ziehen !== id) setzen(f, plaetze[id]);
  }
  function planen() { if (!geplant) { geplant = true; requestAnimationFrame(anordnen); } }

  // Before the user's first change, remember where everything stands now: nothing else may jump afterwards.
  function festhalten() {
    if (SCHMAL.matches) return;
    for (const [id, f] of sichtbare()) {
      if (!merk[id]) merk[id] = { x: parseFloat(f.el.style.left) || 12, y: parseFloat(f.el.style.top) || 80, zu: f.el.classList.contains("zu") };
    }
  }

  function umklappen(id) {
    const f = offen.get(id), zu = !f.el.classList.contains("zu");
    festhalten();
    merk[id] = Object.assign({}, merk[id], { zu });
    merkSchreiben();
    J.raum.nachVorn(f.el);
    anordnen();
  }

  // Drag by the title bar, resize at the edges and corners. A width or height the user did not touch stays automatic.
  function beweglich(id, f) {
    J.raum.rahmen(f.el, {
      kopf: f.kopf, name: TITEL[id], grenzen: GRENZEN,
      setzen(r, art) {
        if (!ziehen) festhalten();              // while this window grows, the others must not move out of its way
        ziehen = id;
        f.el.style.left = r.x + "px"; f.el.style.top = r.y + "px";
        if (art === "ort") return;
        f.el.style.width = r.b + "px";
        if (/[ns]/.test(art) && !f.el.classList.contains("zu")) { f.el.style.height = r.h + "px"; f.el.classList.add("fest"); }
      },
      fertig(r, art) {
        ziehen = null;
        festhalten();                           // (a window that appeared meanwhile)
        const neu = Object.assign({}, merk[id], { x: r.x, y: r.y, zu: f.el.classList.contains("zu") });
        if (art !== "ort") {
          if (/[ew]/.test(art)) neu.b = r.b;
          if (/[ns]/.test(art) && !neu.zu) neu.h = r.h;
        }
        merk[id] = neu;
        merkSchreiben();
        planen();
      },
    });
  }

  const groessen = new ResizeObserver(planen);

  function oeffnen(id) {
    if (offen.has(id) || !WIDGETS[id] || (id === "wetter" && werte.strikt_lokal)) return;
    const el = J.el("section", { class: "kachel fenster", id: "w-" + id, "aria-label": TITEL[id] });
    const kopf = J.el("div", { class: "fenster-kopf" }), rumpf = J.el("div", { class: "rumpf" }), inhalt = J.el("div", { class: "inhalt w-" + id });
    const klappen = J.el("button", { type: "button", class: "fenster-knopf klappen", "aria-label": TITEL[id] + " ein- oder ausklappen" });
    klappen.appendChild(J.el("i", { class: "winkel", "aria-hidden": "true" }));
    const wort = AUF_KLICK.has(id) ? "Schließen" : "Ausblenden";
    const weg = J.mitIcon("button", { type: "button", class: "fenster-knopf weg", title: wort, "aria-label": TITEL[id] + " " + wort.toLowerCase() }, "x");
    kopf.append(J.el("h3", {}, TITEL[id]), klappen, weg);
    rumpf.appendChild(inhalt); el.append(kopf, rumpf);
    $("widgets").appendChild(el);
    const ende = new AbortController(), f = { el, kopf, inhalt, klappen, takte: [], ende };
    offen.set(id, f);
    klappen.addEventListener("click", () => umklappen(id));
    weg.addEventListener("click", () => {
      if (AUF_KLICK.has(id)) { schliessen(id); merkeAuf(id, false); planen(); return; }   // closed until the next click
      waehlen(id, false);
      J.toast(TITEL[id] + " ausgeblendet. Wieder einblenden: Rechtsklick auf den Hintergrund oder Einstellungen → Aussehen.", false, 6000);
    });
    beweglich(id, f);
    groessen.observe(inhalt);
    WIDGETS[id](inhalt, { el, signal: ende.signal, jede: (fn, ms) => { fn(); f.takte.push(setInterval(fn, ms)); } });
  }

  function schliessen(id) {
    const f = offen.get(id);
    if (!f) return;
    f.takte.forEach(clearInterval);
    f.ende.abort();
    groessen.unobserve(f.inhalt);
    f.el.remove();
    offen.delete(id);
  }

  // A plugin adds its own widget (a script in plugins/<id>/web): fn(box, f) like the built-in ones above. The plugin
  // scripts load on their own time, so the widget is opened right away if it is switched on and the others are open.
  // o.aufKlick: not part of the setting „Widgets“ and never opened by itself, only by J.widgetZeigen.
  let bereit = false;
  // a window opened by a click that was still open when the user left the page: open again, where it stood
  function wiederAuf(id) { if (bereit && auf && auf.liste().includes(id)) { oeffnen(id); planen(); } }
  J.widgetAnmelden = function (id, titel, fn, o) {
    if (WIDGETS[id]) return;
    WIDGETS[id] = fn;
    TITEL[id] = titel;
    if (o && o.aufKlick) { AUF_KLICK.add(id); wiederAuf(id); }
    else if (bereit && (werte.widgets || []).includes(id)) { oeffnen(id); planen(); }
  };
  /* The click that opens such a window: unfolded and in front. neben {x, y, r}: what was clicked; the window opens
     beside it as long as the user has not put it somewhere else. */
  J.widgetZeigen = function (id, neben) {
    if (!AUF_KLICK.has(id)) return;
    merkLesen();
    if (!merk[id] && neben) {
      const abstand = (neben.r || 0) + 16, rechts = neben.x + abstand;
      merk[id] = { x: rechts + FENSTER <= innerWidth - 8 ? rechts : neben.x - abstand - FENSTER, y: neben.y - 60 };
    }
    if (merk[id]) merk[id] = Object.assign({}, merk[id], { zu: false });
    oeffnen(id);
    merkeAuf(id, true);
    J.raum.nachVorn(offen.get(id).el);
    anordnen();
    if (SCHMAL.matches) offen.get(id).el.scrollIntoView({ block: "nearest" });
  };

  // ------------------------------------------------------------------ menu „Widgets“
  async function waehlen(id, an) {
    const vorher = werte.widgets || [];
    const neu = vorher.filter((x) => x !== id).concat(an ? [id] : []);
    const zeigen = (liste) => { werte.widgets = liste; if (liste.includes(id)) oeffnen(id); else schliessen(id); planen(); };
    zeigen(neu);
    const r = await J.api("/api/einstellungen", { werte: { widgets: neu } });
    if (r.ok) return;
    zeigen(vorher);
    J.toast(r.fehler || "Nicht gespeichert", true);
    const haken = document.querySelector('#widget-menue input[value="' + id + '"]');
    if (haken) haken.checked = !an;
  }

  function menueFuellen(menue) {
    menue.replaceChildren(J.el("strong", {}, "Widgets"));
    for (const [id, titel] of Object.entries(TITEL)) {
      if (AUF_KLICK.has(id)) continue;
      const gesperrt = id === "wetter" && !!werte.strikt_lokal;
      const fehlt = offen.has(id) && offen.get(id).el.hidden;
      const zeile = J.el("label", { class: gesperrt ? "gesperrt" : "" });
      const haken = J.el("input", { type: "checkbox", value: id, disabled: gesperrt });
      haken.checked = (werte.widgets || []).includes(id) && !gesperrt;
      haken.addEventListener("change", () => waehlen(id, haken.checked));
      zeile.append(haken, J.el("span", {}, titel));
      if (gesperrt) zeile.appendChild(J.el("small", {}, "Strikt lokal"));
      else if (fehlt) zeile.appendChild(J.el("small", {}, "Plugin aus"));
      menue.appendChild(zeile);
    }
    const zurueck = J.el("button", { type: "button", id: "widgets-zurueck", class: "knopf klein leer" }, "Anordnung zurücksetzen");
    zurueck.addEventListener("click", () => {
      merk = {};
      try { localStorage.removeItem(speicher()); } catch (e) { /* private window */ }
      // back to automatic sizes before measuring again
      for (const f of offen.values()) { f.el.classList.remove("fest"); f.el.style.width = f.el.style.height = ""; }
      window.dispatchEvent(new CustomEvent("jarvis-anordnung"));       // chat, orb and Jarvis windows (app/fenster.js)
      planen();
      menue.hidePopover();
    });
    menue.appendChild(zurueck);
  }

  // A right click on the background opens the menu at the pointer. Everything with its own content keeps the menu of
  // the browser; the orb counts as background.
  const KEIN_HINTERGRUND = ".oben, .dock, .fenster, .chat-panel, .schublade, .menue, .botkarte, a, button, input, textarea, select";
  function menueEinrichten() {
    const menue = $("widget-menue");
    document.addEventListener("contextmenu", (e) => {
      if (e.target.closest(KEIN_HINTERGRUND)) return;
      e.preventDefault();
      if (menue.matches(":popover-open")) menue.hidePopover();
      menueFuellen(menue);
      menue.showPopover();
      const platz = (wert, mass, gesamt) => Math.round(Math.max(8, Math.min(wert, gesamt - mass - 8))) + "px";
      menue.style.left = platz(e.clientX, menue.offsetWidth, innerWidth);
      menue.style.top = platz(e.clientY, menue.offsetHeight, innerHeight);
    });
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const ws = await J.api("/api/einstellungen");
    werte = ws.werte || {};
    merkLesen();                                     // before the first window: a quick click must not lose them
    try { auf = J.offeneFenster(localStorage); } catch (e) { auf = null; }
    menueEinrichten();
    for (const id of werte.widgets || []) if (!AUF_KLICK.has(id)) oeffnen(id);
    bereit = true;
    for (const id of AUF_KLICK) wiederAuf(id);       // plugins that registered before the page was ready
    groessen.observe(document.querySelector(".oben"));
    addEventListener("resize", planen);
    SCHMAL.addEventListener("change", planen);
    planen();
  });
})();
