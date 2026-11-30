/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Widgets der Zentrale: Uhr, Wetter, System, Kosten, KI-Schalter, Gedächtnis.
   Each widget is a free floating window: drag it by its title bar, collapse it, hide it. Which ones are shown is the
   setting „Widgets“ (menu „Widgets“ in the header); positions and collapsed state stay in this browser, per screen
   size. Under 900 px they are simply stacked below the chat. Alles Text per textContent. */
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
        box.append(J.el("div", { class: "gross" }, w.temp + "°"), J.el("div", {}, w.text + " · " + w.ort),
          J.el("small", {}, (w.tmin != null ? w.tmin + "° bis " + w.tmax + "° · " : "") + "Wind " + w.wind + " km/h"));
      }, 600000);
    },
    system(box, f) {
      // Rows are updated in place, so that tooltips and bar animations survive the refresh every few seconds.
      const reihe = (name) => {
        const z = J.el("div"), kopf = J.el("div", { class: "wert" }), n = J.el("span", {}, name), v = J.el("b", {}, "–");
        const b = balken(0);
        kopf.append(n, v); z.append(kopf, b);
        return { z, n, v, setzen(prozent, text) { v.textContent = text; b.firstChild.style.width = Math.max(0, Math.min(100, prozent || 0)) + "%"; } };
      };
      const cpu = reihe("CPU"), ram = reihe("Arbeitsspeicher"), platten = J.el("div", { class: "laufwerke" });
      const zeiten = J.el("div", { class: "laufzeiten" }), rechner = J.el("small"), jarvis = J.el("small");
      const weg = J.el("small", { class: "warnzeile", hidden: true }, "Gerade keine neuen Werte.");
      const laufwerke = new Map();
      zeiten.append(rechner, jarvis);
      box.append(cpu.z, ram.z, platten, zeiten, weg);
      const zahl = (n) => (n == null ? "–" : n.toLocaleString("de-DE"));
      f.jede(async () => {
        const s = await J.api("/api/system");
        weg.hidden = !!s.ok;
        if (!s.ok) return;
        cpu.setzen(s.cpu, s.cpu == null ? "nicht messbar" : s.cpu + " %");
        ram.setzen(s.ram, zahl(s.ram_belegt) + " / " + zahl(s.ram_gesamt) + " GB");
        const da = new Set();
        for (const l of s.laufwerke || []) {
          let r = laufwerke.get(l.name);
          if (!r) { r = reihe(l.name); laufwerke.set(l.name, r); platten.appendChild(r.z); }
          da.add(l.name);
          r.n.textContent = l.name + (l.knapp ? " wenig Platz" : "");
          r.z.classList.toggle("knapp", !!l.knapp);
          r.z.title = l.knapp ? "Wenig Platz: unter 10 % oder unter 30 GB frei" : "";
          r.setzen(l.belegt, zahl(l.frei) + " / " + zahl(l.gesamt) + " GB frei");
        }
        for (const [name, r] of laufwerke) if (!da.has(name)) { r.z.remove(); laufwerke.delete(name); }
        rechner.textContent = s.laufzeit ? (s.windows ? "Windows" : "Rechner") + " läuft seit " + s.laufzeit : "";
        rechner.title = s.windows ? "Mit dem Windows-Schnellstart setzt „Herunterfahren“ diese Zeit nicht zurück, nur „Neu starten“." : "";
        jarvis.textContent = s.jarvis_laufzeit ? "Jarvis läuft seit " + s.jarvis_laufzeit : "";
      }, 3000);
    },
    kosten(box, f) {
      f.jede(async () => {
        const k = await J.api("/api/kosten");
        box.replaceChildren();
        if (!k.ok) return;
        const eur = (v) => (v || 0).toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
        box.append(J.el("div", { class: "gross" }, eur(k.monat.eur)), J.el("small", {}, "diesen Monat"));
        const zahlen = J.el("div", { class: "kosten-zahlen" });
        for (const [name, v] of [["Stunde", k.stunde], ["Heute", k.heute], ["Woche", k.woche]]) {
          const z = J.el("div"); z.append(J.el("b", {}, eur(v && v.eur)), J.el("small", {}, name)); zahlen.appendChild(z);
        }
        box.appendChild(zahlen);
        if (k.verlauf && k.verlauf.length) {
          const max = Math.max(...k.verlauf.map((x) => x.eur), 0.0001), v = J.el("div", { class: "kosten-verlauf" });
          for (const x of k.verlauf) {
            const s = J.el("i", { title: new Date(x.tag).toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "numeric" }) + ": " + eur(x.eur) });
            s.style.height = Math.max(4, 100 * x.eur / max) + "%";
            v.appendChild(s);
          }
          box.append(v, J.el("small", {}, "letzte 14 Tage"));
        }
        if (k.modelle && k.modelle.length) box.appendChild(J.el("small", {}, k.modelle.slice(0, 3).map((m) => m.name + " " + eur(m.eur)).join(" · ")));
        if (k.limit) box.append(balken(100 * k.monat.eur / k.limit), J.el("small", {}, "Limit " + eur(k.limit) + (k.gesperrt ? " · erreicht" : "")));
        if (k.rest != null) box.appendChild(J.el("small", {}, " · Guthaben ca. " + eur(k.rest)));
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
        box.append(J.el("div", { class: "gross" }, s.aktiv ? "Lokal" : "Cloud"),
          J.el("small", {}, (s.aktiv ? s.name : (s.modell || s.anbieter)) + " · lokaler Server " + zustand));
        if (s.gpu) box.append(balken(100 * s.gpu.belegt_mb / s.gpu.gesamt_mb), J.el("small", {}, "Grafikkarte " + gb(s.gpu.belegt_mb) + " / " + gb(s.gpu.gesamt_mb) + (s.ram_mb ? " · RAM " + gb(s.ram_mb) : "")));
        if (s.gpu_knapp) {
          box.appendChild(J.el("small", { class: "warnzeile", title: "Reicht der Grafikspeicher nicht, lagert Windows in den Arbeitsspeicher aus: Antworten werden langsam." },
            "Grafikspeicher knapp" + (s.gpu_frei_mb != null ? ": " + gb(s.gpu_frei_mb) + " frei" : "")));
        }
        if (s.kontext) {
          const k = s.kontext, zahl = (n) => n.toLocaleString("de-DE");
          if (k.belegt != null) box.append(balken(100 * k.belegt / k.max));
          box.append(J.el("small", {}, "Kontext " + (k.belegt == null ? "–" : zahl(k.belegt)) + " / " + zahl(k.max) + " Token" +
            (k.schlaeft ? " · Server schläft" : k.belegt == null ? " · Belegung erst nach Neustart des Servers" : "")));
        }
        const harness = J.el("button", { class: "knopf klein" }, "Bonsai-Harness öffnen");
        harness.addEventListener("click", async () => {
          harness.disabled = true;
          const r = await J.api("/api/plugin/lokalki/harness", { modus: "code" });
          J.toast(r.ok ? "Bonsai-Harness wird am PC geöffnet …" : (r.fehler || "Fehler"), !r.ok);
          setTimeout(() => { harness.disabled = false; }, 5000);
        });
        box.appendChild(harness);
        if (!s.eingerichtet) { box.appendChild(J.el("small", {}, "Pfad unter Einstellungen → KI-Schalter eintragen.")); return; }
        const knopf = J.el("button", { class: "knopf klein" }, s.laeuft ? "Grafikkarte freigeben → " + (s.cloud.modell || s.cloud.anbieter) : "Lokal laden (" + s.name + ")");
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
      const laden = async () => {
        const g = await J.api("/api/gedaechtnis");
        box.replaceChildren();
        const e = (g.eintraege || []).slice(-4).reverse();
        if (!e.length) { box.appendChild(J.el("small", {}, "Noch nichts gemerkt. Sag „Merk dir …“")); return; }
        const ul = J.el("ul");
        for (const x of e) ul.appendChild(J.el("li", {}, (x.thema ? x.thema + ": " : "") + x.text));
        box.append(ul, J.el("small", {}, (g.eintraege || []).length + " Notizen"));
      };
      f.jede(laden, 30000);
      window.addEventListener("jarvis-vorlesen-ende", laden, { signal: f.signal });
    },
  };
  const TITEL = { uhr: "Zeit", wetter: "Wetter", system: "System", kosten: "Kosten", ki: "KI-Schalter", gedaechtnis: "Gedächtnis" };

  // ------------------------------------------------------------------ where the windows stand
  const SCHMAL = matchMedia("(max-width: 899px)");                 // same width as in app/zentrale.css
  const LUECKE = 10;
  const VORRANG = ["system", "uhr", "ki", "wetter", "kosten", "gedaechtnis"];   // not enough room: collapse from the end

  // A window stays completely on the screen as far as it fits; its title bar is never under the header.
  function klemmen(x, y, hoehe, fl) {
    return { x: Math.round(Math.max(8, Math.min(x, fl.breite - fl.fenster - 8))),
      y: Math.round(Math.max(fl.oben, Math.min(y, fl.hoehe - hoehe - 8))) };
  }

  /* Positions of all windows. liste: [{id, voll, kurz (height open and collapsed), ort?: {x, y, zu} as saved}],
     fl: {breite, hoehe (screen), oben (first free line), fenster (width), spalten}. Saved windows stay where the user
     put them; the others fill the free columns on the left, collapsing the less important ones if needed.
     Pure, so it can be tested without a browser (tests/fenster.js). */
  J.fensterPlaetze = function (liste, fl) {
    const plaetze = {}, belegt = [];
    for (const f of liste.filter((x) => x.ort)) {
      const zu = !!f.ort.zu, h = zu ? f.kurz : f.voll, p = klemmen(f.ort.x, f.ort.y, h, fl);
      plaetze[f.id] = { x: p.x, y: p.y, zu };
      belegt.push({ x: p.x, y: p.y, h });
    }
    const frei = liste.filter((x) => !x.ort), zu = new Set();
    function suchen(x, h, schon) {
      let y = fl.oben;
      while (y + h <= fl.hoehe - 12) {
        const im = schon.find((o) => x < o.x + fl.fenster && o.x < x + fl.fenster && y < o.y + o.h + LUECKE && o.y < y + h + LUECKE);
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
        if (!p) { passt = false; p = klemmen(12, fl.oben, h, fl); }
        schon.push({ x: p.x, y: p.y, h });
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

  // ------------------------------------------------------------------ windows
  const offen = new Map();              // id -> {el, kopf, inhalt, klappen, takte, ende}
  const spalten = () => (innerWidth >= 1700 ? 2 : 1);              // same width as in app/zentrale.css
  // One arrangement per screen size, and a second one for a window too small for two columns of widgets
  const speicher = () => "jarvis-fenster:" + screen.width + "x" + screen.height + ":" + spalten();
  let merk = {}, geladen = "", vorn = 1, ziehen = null, geplant = false;

  function merkLesen() {
    if (geladen === speicher()) return;
    geladen = speicher();
    try { merk = JSON.parse(localStorage.getItem(geladen)) || {}; } catch (e) { merk = {}; }
  }
  function merkSchreiben() { try { localStorage.setItem(speicher(), JSON.stringify(merk)); } catch (e) { /* private window */ } }

  const flaeche = () => {
    const kopf = document.querySelector(".oben"), erstes = offen.values().next().value;
    return { breite: innerWidth, hoehe: innerHeight, oben: Math.round(kopf.getBoundingClientRect().bottom) + 12,
      fenster: (erstes && erstes.el.offsetWidth) || 232, spalten: spalten() };
  };
  const sichtbare = () => [...offen].filter(([, f]) => !f.el.hidden);

  function setzen(f, p) {
    f.el.classList.toggle("zu", p.zu);
    f.klappen.setAttribute("aria-expanded", String(!p.zu));
    f.klappen.title = p.zu ? "Ausklappen" : "Einklappen";
    f.el.style.left = p.x === undefined ? "" : p.x + "px";
    f.el.style.top = p.y === undefined ? "" : p.y + "px";
    f.el.classList.add("platziert");
  }

  function anordnen() {
    geplant = false;
    merkLesen();
    const da = sichtbare();
    document.body.classList.toggle("ohne-widgets", !da.length);
    if (SCHMAL.matches) { for (const [id, f] of da) setzen(f, { zu: !!(merk[id] && merk[id].zu) }); return; }
    const liste = da.map(([id, f]) => {
      const kurz = f.kopf.offsetHeight + 2;
      return { id, kurz, voll: kurz + f.inhalt.offsetHeight, ort: merk[id] };
    });
    const plaetze = J.fensterPlaetze(liste, flaeche());
    for (const [id, f] of da) if (!ziehen || ziehen.id !== id) setzen(f, plaetze[id]);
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
    f.el.style.zIndex = ++vorn;
    anordnen();
  }

  function ziehbar(id, f) {
    f.kopf.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || SCHMAL.matches || e.target.closest("button")) return;
      e.preventDefault();
      f.kopf.setPointerCapture(e.pointerId);
      const r = f.el.getBoundingClientRect();
      ziehen = { id, dx: e.clientX - r.left, dy: e.clientY - r.top, sx: e.clientX, sy: e.clientY, bewegt: false };
    });
    f.kopf.addEventListener("pointermove", (e) => {
      if (!ziehen || ziehen.id !== id) return;
      if (!ziehen.bewegt && Math.hypot(e.clientX - ziehen.sx, e.clientY - ziehen.sy) < 4) return;
      ziehen.bewegt = true;
      f.el.classList.add("zieht");
      const p = klemmen(e.clientX - ziehen.dx, e.clientY - ziehen.dy, f.el.offsetHeight, flaeche());
      f.el.style.left = p.x + "px"; f.el.style.top = p.y + "px";
    });
    const loslassen = () => {
      if (!ziehen || ziehen.id !== id) return;
      const bewegt = ziehen.bewegt;
      ziehen = null;
      f.el.classList.remove("zieht");
      if (!bewegt) return;
      festhalten();
      merk[id] = { x: parseFloat(f.el.style.left), y: parseFloat(f.el.style.top), zu: f.el.classList.contains("zu") };
      merkSchreiben();
      planen();
    };
    for (const art of ["pointerup", "pointercancel", "lostpointercapture"]) f.kopf.addEventListener(art, loslassen);
  }

  const groessen = new ResizeObserver(planen);

  function oeffnen(id) {
    if (offen.has(id) || !WIDGETS[id] || (id === "wetter" && werte.strikt_lokal)) return;
    const el = J.el("section", { class: "kachel fenster", id: "w-" + id, "aria-label": TITEL[id] });
    const kopf = J.el("div", { class: "fenster-kopf" }), rumpf = J.el("div", { class: "rumpf" }), inhalt = J.el("div", { class: "inhalt" });
    const klappen = J.el("button", { type: "button", class: "fenster-knopf klappen", "aria-label": TITEL[id] + " ein- oder ausklappen" });
    klappen.appendChild(J.el("i", { class: "winkel", "aria-hidden": "true" }));
    const weg = J.mitIcon("button", { type: "button", class: "fenster-knopf weg", title: "Ausblenden", "aria-label": TITEL[id] + " ausblenden" }, "x");
    kopf.append(J.el("h3", {}, TITEL[id]), klappen, weg);
    rumpf.appendChild(inhalt); el.append(kopf, rumpf);
    $("widgets").appendChild(el);
    const ende = new AbortController(), f = { el, kopf, inhalt, klappen, takte: [], ende };
    offen.set(id, f);
    el.addEventListener("pointerdown", () => { el.style.zIndex = ++vorn; });
    klappen.addEventListener("click", () => umklappen(id));
    weg.addEventListener("click", () => {
      waehlen(id, false);
      J.toast(TITEL[id] + " ausgeblendet. Über „Widgets“ oben wieder einblenden.");
    });
    ziehbar(id, f);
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
    menue.replaceChildren();
    for (const [id, titel] of Object.entries(TITEL)) {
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
      for (const f of offen.values()) f.el.style.zIndex = "";
      planen();
      menue.hidePopover();
    });
    menue.appendChild(zurueck);
  }

  function menueEinrichten() {
    const menue = $("widget-menue"), knopf = $("widget-knopf");
    menue.addEventListener("beforetoggle", (e) => {
      if (e.newState !== "open") return;
      menueFuellen(menue);
      const r = knopf.getBoundingClientRect();
      menue.style.top = Math.round(r.bottom + 8) + "px";
      menue.style.right = Math.round(Math.max(8, innerWidth - r.right)) + "px";
    });
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const ws = await J.api("/api/einstellungen");
    werte = ws.werte || {};
    merkLesen();                                     // before the first window: a quick click must not lose them
    menueEinrichten();
    for (const id of werte.widgets || []) oeffnen(id);
    groessen.observe(document.querySelector(".oben"));
    addEventListener("resize", planen);
    SCHMAL.addEventListener("change", planen);
    planen();
  });
})();
