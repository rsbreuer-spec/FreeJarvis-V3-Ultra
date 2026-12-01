/* Kalender plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The widget „Kalender“ in the Zentrale (menu „Widgets“): today with the next appointment marked, all-day ones as a
   strip on top, then the next days by day. A coloured dot per calendar. Footer: how old the state is and „Neu
   laden“ (which also says whether the connection works). The widget never sees the calendar address. Appointment
   texts are foreign text: always per textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J || !J.widgetAnmelden) return;                       // only the Zentrale has widgets
  const ID = "kalender", BASE = "/api/plugin/kalender/";
  const FARBEN = ["#5ec8ff", "#ffc65d", "#7dffb0", "#ff7d8f", "#c59dff", "#ffa45d", "#9fe8ff", "#e8f1f8"];
  const TAGE = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];

  // "2026-12-02T10:00" or "2026-12-02" as wall time; the server's "jetzt" is read the same way, so both match
  function zeit(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(s || "");
    return m ? new Date(+m[1], m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0)) : new Date(NaN);
  }
  const uhr = (d) => d.getHours() + ":" + String(d.getMinutes()).padStart(2, "0");
  const tagKey = (d) => d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate();
  function tagName(d, heute) {
    const diff = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - heute) / 86400000);
    const kurz = TAGE[d.getDay()] + ", " + d.getDate() + "." + (d.getMonth() + 1) + ".";
    return diff === 0 ? "Heute" : diff === 1 ? "Morgen · " + kurz : kurz;
  }
  function spaeter(min) {
    if (min < 1) return "jetzt";
    if (min < 60) return "in " + min + " min";
    const h = Math.floor(min / 60), m = min % 60;
    return "in " + h + " h" + (m && h < 3 ? " " + m + " min" : "");
  }
  function stand(s) {
    if (s == null) return "";
    if (s < 90) return "Stand: gerade eben";
    if (s < 5400) return "Stand: vor " + Math.round(s / 60) + " min";
    return "Stand: vor " + Math.round(s / 3600) + " h";
  }

  function punkt(t) {
    const p = J.el("i", { class: "kal-punkt", "aria-hidden": "true" });
    p.style.background = FARBEN[(t.farbe || 0) % FARBEN.length];
    return p;
  }

  function zeile(t, jetzt, naechster) {
    const li = J.el("li", { class: "kal-termin" });
    const start = zeit(t.start), ende = zeit(t.ende);
    const wann = J.el("span", { class: "kal-zeit" }, uhr(start));
    const was = J.el("span", { class: "kal-was" });
    was.appendChild(J.el("b", {}, t.titel));
    const mehr = [t.ort, t.unterkalender].filter(Boolean).join(" · ");
    if (mehr) was.appendChild(J.el("small", {}, mehr));
    li.append(punkt(t), wann, was);
    if (start <= jetzt && ende > jetzt) { li.classList.add("laeuft"); li.appendChild(J.el("em", {}, "läuft")); }
    else if ((ende > start ? ende : start) <= jetzt) li.classList.add("vorbei");
    else if (t === naechster) { li.classList.add("naechster"); li.appendChild(J.el("em", {}, spaeter(Math.round((start - jetzt) / 60000)))); }
    li.title = uhr(start) + (ende > start ? "–" + uhr(ende) : "") + " " + t.titel + (t.ort ? ", " + t.ort : "")
      + (t.quelle ? " (" + t.quelle + ")" : "");
    return li;
  }

  function streifen(t, heute) {
    const s = J.el("div", { class: "kal-ganztag" });
    const bis = zeit(t.ende); bis.setDate(bis.getDate() - 1);
    const text = t.titel + (bis > zeit(t.start) ? " · bis " + TAGE[bis.getDay()] + ", " + bis.getDate() + "." + (bis.getMonth() + 1) + "." : "");
    s.append(punkt(t), J.el("span", {}, text));
    s.title = text + (t.quelle ? " (" + t.quelle + ")" : "");
    return s;
  }

  function zeichnen(box, r, zustand) {
    box.replaceChildren();
    if (!r.ok) { box.appendChild(J.el("small", {}, r.fehler || "Kalender gerade nicht erreichbar.")); return; }
    if (r.hinweis) {
      box.appendChild(J.el("p", { class: "kal-leer" }, r.hinweis));
      box.appendChild(J.el("a", { href: "/einstellungen.html#kalender", class: "kal-link" }, "Zu den Einstellungen"));
      return;
    }
    const jetzt = new Date(zeit(r.jetzt).getTime() + (Date.now() - zustand.geladen));
    const heute = new Date(jetzt.getFullYear(), jetzt.getMonth(), jetzt.getDate());
    for (const f of r.fehler || []) box.appendChild(J.el("p", { class: "warnzeile" }, f));
    const tage = new Map();                                   // day -> {ganztag: [], termine: []}
    const tag = (d) => { const k = tagKey(d); if (!tage.has(k)) tage.set(k, { d, ganztag: [], termine: [] }); return tage.get(k); };
    tag(heute);
    for (const t of r.termine || []) {
      if (t.ganztag) {
        const ab = zeit(t.start);
        tag(ab < heute ? heute : ab).ganztag.push(t);
      } else {
        const ab = zeit(t.start);
        if (zeit(t.ende) <= jetzt && ab < jetzt && tagKey(ab) !== tagKey(heute)) continue;
        tag(ab < heute ? heute : ab).termine.push(t);
      }
    }
    const naechster = (r.termine || []).find((t) => !t.ganztag && zeit(t.start) > jetzt);
    const liste = J.el("div", { class: "kal-liste" });
    for (const { d, ganztag, termine } of [...tage.values()].sort((a, b) => a.d - b.d)) {
      const gruppe = J.el("section", { class: "kal-tag" + (tagKey(d) === tagKey(heute) ? " heute" : "") });
      gruppe.appendChild(J.el("h4", {}, tagName(d, heute)));
      for (const t of ganztag) gruppe.appendChild(streifen(t, heute));
      if (termine.length) {
        const ul = J.el("ul");
        for (const t of termine) ul.appendChild(zeile(t, jetzt, naechster));
        gruppe.appendChild(ul);
      } else if (!ganztag.length) {
        gruppe.appendChild(J.el("small", { class: "kal-leer" }, tagKey(d) === tagKey(heute) ? "Heute keine Termine." : "Keine Termine."));
      }
      liste.appendChild(gruppe);
    }
    if (tage.size === 1 && !(r.termine || []).length) liste.appendChild(J.el("small", { class: "kal-leer" }, "Auch in den nächsten " + r.tage + " Tagen nichts."));
    box.appendChild(liste);
    const fuss = J.el("div", { class: "kal-fuss" });
    const info = J.el("small", { role: "status" }, zustand.meldung || stand(r.vor_s == null ? null : r.vor_s + Math.round((Date.now() - zustand.geladen) / 1000)));
    const knopf = J.el("button", { type: "button", class: "knopf leer klein" }, "Neu laden");
    knopf.addEventListener("click", async () => {
      knopf.disabled = true; info.textContent = "Lade …";
      const n = await J.api(BASE + "neu_laden", {});
      zustand.r = n; zustand.geladen = Date.now(); zustand.meldung = n.text || "";
      zeichnen(box, n, zustand);
    });
    fuss.append(info, knopf);
    box.appendChild(fuss);
  }

  function widget(box, f) {
    const zustand = { r: null, geladen: Date.now(), meldung: "" };
    box.appendChild(J.el("small", {}, "Einen Moment …"));
    f.jede(async () => {
      const r = await J.api(BASE + "termine");
      zustand.r = r; zustand.geladen = Date.now(); zustand.meldung = "";
      zeichnen(box, r, zustand);
    }, 300000);
    // the marks „läuft“ and „in 40 min“ move on without asking the server
    f.jede(() => { if (zustand.r && Date.now() - zustand.geladen > 50000) zeichnen(box, zustand.r, zustand); }, 60000);
  }

  document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/kalender/web/kalender.css" }));
  J.widgetAnmelden(ID, "Kalender", widget);
})();
