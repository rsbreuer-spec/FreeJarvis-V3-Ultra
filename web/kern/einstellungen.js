/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Einstellungen. Das Formular entsteht aus dem Schema des Servers (/api/einstellungen/schema):
   Jede Option bringt Typ, Grenzen, Titel und Hilfe mit. Dazu eigene Bereiche für Bots, Gedächtnis und Gesichter.
   Gespeichert wird je Bereich, ganz oder gar nicht (der Server prüft jeden Wert). Alles Text per textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const T = window.JarvisEinstTexte;      // plain words and layout rules (einstellungen-texte.js)
  const BEREICHE = [
    ["allgemein", "allgemein", "Allgemein"], ["ki", "ki", "KI & Modelle"], ["lokalki", "tempo", "Lokale KI (Bonsai)"], ["persona", "persona", "Persönlichkeit"], ["aussehen", "aussehen", "Aussehen"],
    ["stimme", "stimme", "Stimme & Mikrofon"], ["geminilive", "sprache", "Gemini Live (Sprache)"], ["gedaechtnis", "gehirn", "Gedächtnis"], ["befehle", "befehle", "Befehle & Links"],
    ["bots", "team", "Bots (dein KI-Team)"], ["agenten", "agenten", "Missionen"], ["zeitplaene", "zeitplaene", "Zeitpläne"], ["claudecode", "code", "Claude Code & Projekte"], ["websuche", "suche", "Websuche"],
    ["welt", "welt", "Nachrichten & Welt"], ["homeassistant", "haus", "Home Assistant"], ["pc", "pc", "PC-Steuerung"], ["mail", "mail", "Mail"], ["mailbot", "mail", "Mail-Bot"], ["kalender", "zeitplaene", "Kalender"],
    ["sehen", "auge", "Kamera, Gesicht, Gesten"], ["anwesenheit", "check", "Raumwächter"], ["systemwaechter", "schild", "Systemwächter"], ["leitstand", "agenten", "Leitstand"],["twitch", "stream", "Twitch"], ["kosten", "euro", "Kosten"], ["datenschutz", "schild", "Datenschutz"],
    ["netz", "netz", "Netz"], ["_gedaechtnis", "notiz", "Notizen verwalten"], ["_gesichter", "gesicht", "Gesichter verwalten"],
    ["_geraete", "handy", "Geräte (Handy)"], ["_tempo", "tempo", "Tempo & Hardware"], ["_plugins", "plugin", "Updates & Plugins"],
    ["_ueber", "info", "Über & Lizenz"],
  ];
  // Kurze Erklärung mit Beispiel für Bereiche, die für Einsteiger neu sind
  const ERKLAERUNG = {
    agenten: ["Eine Mission ist ein größerer Auftrag, den Jarvis selbstständig in mehreren Schritten erledigt. Er plant, "
      + "benutzt dabei Werkzeuge (Websuche, Dateien, Wetter …), prüft sein Ergebnis und meldet sich, wenn er fertig ist. "
      + "Du siehst jeden Schritt live im Chat und kannst jederzeit auf „Stopp“ drücken. Fachleute nennen das einen KI-Agenten.",
      "Schreib im Chat: Mission: Vergleiche drei E-Bikes unter 2.000 Euro und schreib mir eine Tabelle in eine Datei."],
    bots: ["Bots sind Spezialisten in deinem Team, jeder mit eigener Aufgabe und auf Wunsch eigener KI. Du sprichst sie mit "
      + "@Name an, oder Jarvis gibt passende Aufgaben selbst ab. Arten: Text, Bild, Sprache (antwortet in einer festen Sprache), "
      + "Sehen (schaut auf Kamera oder Bildschirm), Suche (sucht zuerst im Web) und Code (schreibt und erklärt Code).",
      "@Übersetzer Wie sagt man „Wo ist der Bahnhof?“ auf Spanisch?"],
    zeitplaene: ["Zeitpläne führen einen Satz zu einer festen Uhrzeit aus, so als hättest du ihn selbst geschrieben.",
      "Jeden Morgen um 07:00: „Wie wird das Wetter heute?“"],
    befehle: ["Befehle erledigt Jarvis sofort, ganz ohne KI. Das ist schnell und kostet nichts.",
      "„Öffne YouTube“ oder eine eigene Routine „Feierabend“, die mehrere Dinge nacheinander tut."],
  };
  const FARBEN = ["#36d6ff", "#4f8cff", "#a66bff", "#ff5fa2", "#ff7a2f", "#ffc65d", "#5dffa8", "#e8f1f8"];
  const WIDGETS = { uhr: "Zeit", wetter: "Wetter", system: "System", netzwerk: "Netzwerk", kosten: "Kosten", ki: "KI-Schalter",
    gedaechtnis: "Gedächtnis" };
  let schema = [], werte = {}, aktiv = "allgemein", status = {};

  function schalter(wert) {
    const box = J.el("span", { class: "schalter" }), inp = J.el("input", { type: "checkbox" });
    inp.checked = !!wert; box.append(inp, J.el("span"));
    return [box, inp];
  }

  // Ein Eingabefeld je Typ. Gibt [Element, lesen()] zurück.
  function feld(o, wert) {
    if (o.typ === "bool") { const [box, inp] = schalter(wert); return [box, () => inp.checked]; }
    if (o.schluessel === "oberflaeche" && window.JarvisThemen) return galerie(o, wert);
    if (o.schluessel === "sehen_anbieter") return bildKi(o, wert);
    if (o.schluessel === "widgets") return widgetWahl(wert || []);
    if (o.typ === "wahl" && !o._tabelle && o.wahl.length <= 4 && o.wahl.every((w) => ((o.namen && o.namen[w]) || w || "x").length <= 26)) return segmente(o, wert);
    if (o.typ === "wahl") {
      const s = J.el("select");
      for (const w of o.wahl) { const op = J.el("option", { value: w }, (o.namen && o.namen[w]) || w || "(wie Jarvis)"); if (w === wert) op.selected = true; s.appendChild(op); }
      return [s, () => s.value];
    }
    if (o.typ === "farbe") {
      const box = J.el("div", { class: "farben" }), inp = J.el("input", { type: "color", value: wert });
      for (const f of FARBEN) {
        const b = J.el("button", { type: "button", title: f }); b.style.background = f;
        b.addEventListener("click", () => { inp.value = f; vorschau(); });
        box.appendChild(b);
      }
      // Nur die Grundfarbe färbt sofort die Seite (Bot-Farben nicht)
      const vorschau = () => { if (o.schluessel === "akzentfarbe") J.aussehen(Object.assign({}, werte, { akzentfarbe: inp.value })); };
      inp.addEventListener("input", vorschau);
      box.appendChild(inp);
      return [box, () => inp.value];
    }
    if ((o.typ === "int" || o.typ === "float") && o.regler) return regler(o, wert);
    if (o.typ === "int" || o.typ === "float") {
      const inp = J.el("input", { type: "number", value: wert, min: o.minimum, max: o.maximum, step: o.typ === "int" ? 1 : "any" });
      return [inp, () => (o.typ === "int" ? parseInt(inp.value, 10) : parseFloat(String(inp.value).replace(",", ".")))];
    }
    if (o.typ === "liste") {
      const inp = J.el("input", { type: "text", value: (wert || []).join(", ") });
      return [inp, () => inp.value.split(",").map((x) => x.trim()).filter(Boolean)];
    }
    if (o.typ === "objekte") return tabelle(o, wert || []);
    if (o.geheim) {
      const inp = J.el("input", { type: "password", value: wert || "", autocomplete: "new-password", placeholder: wert ? "gespeichert" : "nicht gesetzt" });
      return [inp, () => inp.value];
    }
    if ((o.max_laenge || 0) > 300) {
      const t = J.el("textarea", { rows: 4, maxlength: o.max_laenge }); t.value = wert || "";
      return [t, () => t.value];
    }
    const inp = J.el("input", { type: o.typ === "url" ? "url" : "text", value: wert || "", maxlength: o.max_laenge, spellcheck: "false" });
    return [inp, () => inp.value];
  }

  // Widgets of the Zentrale: one box each (names as in app/widgets.js). Entries this page does not know stay.
  function widgetWahl(wert) {
    const box = J.el("div", { class: "chips", role: "group", "aria-label": "Widgets" }), haken = [];
    for (const [id, titel] of Object.entries(WIDGETS)) {
      const zeile = J.el("label"), inp = J.el("input", { type: "checkbox", value: id });
      inp.checked = wert.includes(id);
      zeile.append(inp, J.el("span", {}, titel));
      box.appendChild(zeile);
      haken.push(inp);
    }
    return [box, () => {                                     // the order of the saved list is kept
      const an = haken.filter((x) => x.checked).map((x) => x.value);
      return wert.filter((id) => !(id in WIDGETS) || an.includes(id)).concat(an.filter((id) => !wert.includes(id)));
    }];
  }

  // Schieberegler mit Zahl daneben (beides bleibt verbunden). Für Werte, die man eher „fühlt“ als eintippt.
  function regler(o, wert) {
    const box = J.el("div", { class: "regler" }), r = o.regler, schritt = r.schritt;
    const nachkomma = String(schritt).includes(".") ? String(schritt).split(".")[1].length : 0;
    const zeigen = (v) => r.einheit === "%" ? Math.round(v * 100) + " %" : r.einheit === "€"
      ? v.toLocaleString("de-DE", { minimumFractionDigits: Math.max(2, nachkomma), maximumFractionDigits: Math.max(2, nachkomma) }) + " €"
      : v.toLocaleString("de-DE", { maximumFractionDigits: nachkomma }) + (r.einheit ? " " + r.einheit : "");
    const bereich = J.el("input", { type: "range", min: o.minimum, max: o.maximum, step: schritt, value: wert ?? o.standard, "aria-label": o.titel });
    const anzeige = J.el("output", { class: "regler-wert" }, zeigen(parseFloat(bereich.value)));
    bereich.addEventListener("input", () => {
      anzeige.textContent = zeigen(parseFloat(bereich.value));
      bereich.style.setProperty("--anteil", ((bereich.value - o.minimum) / (o.maximum - o.minimum) * 100) + "%");
    });
    bereich.style.setProperty("--anteil", (((wert ?? o.standard) - o.minimum) / (o.maximum - o.minimum) * 100) + "%");
    box.append(bereich, anzeige);
    const lesen = () => { const v = parseFloat(bereich.value); return o.typ === "int" ? Math.round(v) : Math.round(v / schritt) * schritt > o.maximum ? o.maximum : parseFloat(v.toFixed(Math.max(nachkomma, 2))); };
    return [box, lesen];
  }
  // Wenige Möglichkeiten: Umschalt-Knöpfe statt Aufklappliste (alles auf einen Blick)
  function segmente(o, wert) {
    const box = J.el("div", { class: "segmente", role: "radiogroup", "aria-label": o.titel });
    let gewaehlt = o.wahl.includes(wert) ? wert : o.wahl[0];
    for (const w of o.wahl) {
      const b = J.el("button", { type: "button", role: "radio", "aria-checked": String(w === gewaehlt), class: w === gewaehlt ? "aktiv" : "" },
        (o.namen && o.namen[w]) || w || "(wie Jarvis)");
      b.addEventListener("click", () => {
        gewaehlt = w;
        box.querySelectorAll("button").forEach((x) => { x.classList.toggle("aktiv", x === b); x.setAttribute("aria-checked", String(x === b)); });
        box.dispatchEvent(new Event("change"));
      });
      box.appendChild(b);
    }
    return [box, () => gewaehlt];
  }

  // Oberflächen als Karten mit echtem Vorschaubild (web/themen/vorschau/<id>.jpg). Fehlt eines, zeigt die Karte
  // einen Farbverlauf aus den Farben der Oberfläche.
  function galerie(o, wert) {
    const box = J.el("div", { class: "galerie", role: "radiogroup", "aria-label": o.titel });
    let gewaehlt = wert;
    for (const t of window.JarvisThemen) {
      if (!o.wahl.includes(t.id)) continue;
      const k = J.el("button", { type: "button", class: "thema-karte" + (t.id === wert ? " aktiv" : ""), role: "radio", "aria-checked": String(t.id === wert), title: t.beschreibung });
      const probe = J.el("span", { class: "probe", "aria-hidden": "true" });
      probe.style.background = "radial-gradient(circle at 50% 55%, " + t.farben[2] + " 0, " + t.farben[1] + " 22%, " + t.farben[0] + " 70%)";
      const img = J.el("img", { src: t.vorschau || "/themen/vorschau/" + t.id + ".jpg", alt: "", loading: "lazy", decoding: "async" });
      if (t.plugin) k.appendChild(J.el("span", { class: "abzeichen plugin-marke" }, "Plugin"));
      img.addEventListener("error", () => img.remove());
      probe.appendChild(img);
      k.append(probe, J.el("strong", {}, t.name), J.el("small", {}, t.beschreibung));
      k.addEventListener("click", () => {
        gewaehlt = t.id;
        box.querySelectorAll(".thema-karte").forEach((x) => { x.classList.remove("aktiv"); x.setAttribute("aria-checked", "false"); });
        k.classList.add("aktiv"); k.setAttribute("aria-checked", "true");
      });
      box.appendChild(k);
    }
    return [box, () => gewaehlt];
  }

  // Liste von Einträgen mit festen Feldern (Routinen, Links, Ordner, Zeitpläne, Profile …)
  // Ordner und Programme (PC-Steuerung) bekommen neben dem Pfad „Durchsuchen…“: den Auswahl-Dialog von Windows.
  function tabelle(o, liste) {
    const art = T.AUSWAHL[o.schluessel];
    const box = J.el("div"), tab = J.el("table", { class: "tabelle" + (art ? " pfade" : "") }), kopf = J.el("tr"), leser = [];
    for (const f of o.felder) kopf.appendChild(J.el("th", {}, f.titel));
    kopf.appendChild(J.el("th"));
    tab.appendChild(kopf);
    const leer = art ? J.el("p", { class: "leise leer-hinweis" }, "Noch nichts freigegeben.") : null;
    const leerZeigen = () => { if (leer) { leer.hidden = leser.length > 0; tab.hidden = !leser.length; } };
    function zeile(eintrag) {
      const tr = J.el("tr"), lesen = {}, felder = {};
      for (const f of o.felder) {
        const [el, l] = feld(Object.assign({}, f, { max_laenge: Math.min(f.max_laenge || 200, 300), _tabelle: true }), eintrag[f.schluessel] ?? f.standard);
        lesen[f.schluessel] = l; felder[f.schluessel] = el;
        el.setAttribute("aria-label", f.titel);
        const td = J.el("td"); td.appendChild(el); tr.appendChild(td);
      }
      if (art && felder.pfad && !status.geraet) {         // the dialog opens on the PC, so no button on paired devices
        const zelle = felder.pfad.parentNode, reihe = J.el("div", { class: "pfad-wahl" });
        felder.pfad.setAttribute("placeholder", art === "ordner" ? "z. B. C:\\Users\\…\\Documents" : "z. B. C:\\…\\programm.exe");
        reihe.append(felder.pfad, durchsuchen(art, felder));
        zelle.appendChild(reihe);
      }
      const weg = J.el("button", { type: "button", class: "knopf leer klein", title: "Zeile löschen", "aria-label": "Zeile löschen" }); weg.appendChild(J.icon("x"));
      const eintragLeser = () => Object.fromEntries(Object.entries(lesen).map(([k, l]) => [k, l()]));
      leser.push(eintragLeser);
      weg.addEventListener("click", () => { tr.remove(); leser.splice(leser.indexOf(eintragLeser), 1); leerZeigen(); });
      const td = J.el("td"); td.appendChild(weg); tr.appendChild(td);
      tab.appendChild(tr);
      leerZeigen();
    }
    liste.forEach(zeile);
    const neu = J.mitIcon("button", { type: "button", class: "knopf leer" }, "plus",
      art === "ordner" ? "Ordner hinzufügen" : art === "programm" ? "Programm hinzufügen" : "Zeile");
    neu.addEventListener("click", () => zeile({}));
    box.append(tab);
    if (leer) box.appendChild(leer);
    box.appendChild(neu);
    leerZeigen();
    return [box, () => { const z = leser.map((l) => l()); return art ? T.pfadZeilen(z) : z; }];
  }

  // Opens the Windows dialog on this PC and puts the choice into the row. The name is filled in only while empty.
  function durchsuchen(art, felder) {
    const b = J.el("button", { type: "button", class: "knopf leer durchsuchen" }, "Durchsuchen…");
    b.addEventListener("click", async () => {
      b.disabled = true;
      J.toast("Das Auswahl-Fenster öffnet sich auf dem PC (siehe auch die Taskleiste).", false, 4000);
      const r = await J.api("/api/pc/waehlen", { art });
      b.disabled = false;
      if (r.ok) {
        felder.pfad.value = r.pfad;
        if (felder.name && !felder.name.value.trim()) felder.name.value = r.name || T.nameAusPfad(r.pfad);
        J.toast("Übernommen. Zum Behalten unten auf „Speichern“ klicken.", false, 4000);
      } else if (!r.abgebrochen) J.toast(r.fehler || "Auswahl nicht möglich.", true, 7000);
    });
    return b;
  }

  // Bild-KI: Auswahl mit ehrlichem Stand darunter (ist „lokal“ überhaupt eingerichtet, fehlt der Gemini-Schlüssel?)
  function bildKi(o, wert) {
    const box = J.el("div", { class: "bild-ki" });
    const [wahl, lesen] = segmente(T.bildWahl(o, wert), wert);
    const stand = J.el("p", { class: "leise stand", role: "status" }, "Prüfe, was bereit ist …");
    box.append(wahl, stand);
    let s = null;
    box.dataset.wahl = lesen();
    const zeigen = () => {
      box.dataset.wahl = lesen();
      box.dispatchEvent(new Event("change", { bubbles: true }));
      if (!s) return;
      if (!s.ok) { stand.textContent = ""; return; }
      const l = s.lokal;
      const lokal = l.bereit ? (l.weg === "bonsai" ? "Lokal ist bereit: Bonsai kann Bilder lesen." : "Lokal ist bereit und nutzt Ollama.")
        : "Lokal geht noch nicht: Bonsai läuft ohne Bild-Modul. Dafür braucht es die Datei Ternary-Bonsai-2.5-27B-mmproj-Q8_0.gguf (0,6 GB, "
          + "Hugging Face: prism-ml/Ternary-Bonsai-2.5-27B-GGUF) und beim Start von Bonsai den Zusatz --mmproj mit dem Pfad dieser Datei.";
      stand.textContent = lesen() === "gemini" ? (s.gemini.schluessel ? "Gemini ist eingerichtet. „Bilder an Cloud-KI“ muss dafür an sein."
        : "Für Gemini fehlt noch der Zugangsschlüssel (Bereich „KI & Modelle“).") : lesen() === "lokal" ? lokal : "Nutzt dieselbe KI wie der Chat. Sie muss Bilder verstehen.";
    };
    wahl.addEventListener("change", zeigen);
    J.api("/api/sehen/status").then((r) => {
      s = r;
      if (r.ok && !r.lokal.bereit) {
        const knopf = wahl.querySelectorAll("button")[T.bildWahl(o, wert).wahl.indexOf("lokal")];
        if (knopf) { knopf.textContent += " – noch nicht eingerichtet"; knopf.classList.add("fehlt"); }
      }
      zeigen();
    });
    return [box, lesen];
  }

  function kopf(id, titelExtra) {
    const [, symbol, titel] = BEREICHE.find((b) => b[0] === id) || [0, "info", id];
    const teil = document.createDocumentFragment();
    teil.appendChild(J.mitIcon("h2", { class: "mit-ic" }, symbol, titelExtra || titel));
    if (T.BEREICHE[id]) teil.appendChild(J.el("p", { class: "zweck" }, T.BEREICHE[id]));
    return teil;
  }
  function erklaerung(ziel, id) {
    const e = ERKLAERUNG[id];
    if (!e) return;
    const box = J.el("div", { class: "erklaerung" });
    box.append(J.el("p", {}, e[0]));
    const bsp = J.el("p", { class: "beispiel" }); bsp.append(J.el("strong", {}, "Beispiel: "), e[1]);
    box.appendChild(bsp);
    ziel.appendChild(box);
  }

  // One option as a row: title, explanation, input, error line
  function optionZeile(roh, lesen, quelle) {
    const o = T.anzeigen(roh);
    const zeile = J.el("div", { class: "option" + (o.typ === "objekte" || o.schluessel === "oberflaeche" ? " breit" : ""), "data-option": o.schluessel });
    const lab = J.el("label", { class: "titel" }, o.titel);
    if (o.hilfe) lab.appendChild(J.el("small", {}, o.hilfe));
    const [el, l] = feld(o, (quelle || werte)[o.schluessel]);
    lesen[o.schluessel] = l;
    zeile.append(lab, el, J.el("div", { class: "fehler", "data-fehler": o.schluessel }));
    return zeile;
  }
  // Rarely needed options, folded away
  function erweitert(liste, lesen) {
    const d = J.el("details", { class: "erweitert" });
    d.appendChild(J.el("summary", {}, "Erweitert (" + liste.length + ") – brauchst du selten"));
    for (const o of liste) d.appendChild(optionZeile(o, lesen));
    return d;
  }
  // Saves exactly the options of this section. Returns true when the server accepted them.
  async function speichern(inhalt, lesen, meldung, anpassen) {
    let neu = {};
    for (const [k, l] of Object.entries(lesen)) neu[k] = l();
    if (anpassen) neu = anpassen(neu);
    inhalt.querySelectorAll("[data-fehler]").forEach((x) => (x.textContent = ""));
    const r = await J.api("/api/einstellungen", { werte: neu });
    if (r.ok) {
      werte = r.werte; J.aussehen(werte);
      meldung.textContent = r.geaendert.length ? "Gespeichert." + (r.geaendert.some((k) => (schema.find((o) => o.schluessel === k) || {}).neustart) ? " Wirkt nach einem Neustart." : "") : "Keine Änderung.";
      return true;
    }
    meldung.textContent = r.fehler || "Fehler";
    for (const [k, v] of Object.entries(r.felder || {})) {
      const f = inhalt.querySelector('[data-fehler="' + k + '"]');
      if (!f) continue;
      f.textContent = v;
      const d = f.closest("details"); if (d) d.open = true;
    }
    return false;
  }

  function bereichSchema() {
    const lesen = {}, inhalt = $("inhalt");
    inhalt.replaceChildren(kopf(aktiv));
    erklaerung(inhalt, aktiv);
    if (aktiv === "mail" && schema.some((o) => o.gruppe === "mail")) return bereichMail(inhalt, lesen);
    const { basis, mehr } = T.aufteilen(aktiv, schema, werte);
    for (const o of basis) inhalt.appendChild(optionZeile(o, lesen));
    if (mehr.length) inhalt.appendChild(erweitert(mehr, lesen));
    if (aktiv === "sehen") {                    // the permission for the cloud only matters while a cloud AI is chosen
      const wahl = inhalt.querySelector(".bild-ki"), erlaubnis = inhalt.querySelector('[data-option="sehen_cloud"]');
      const zeigen = () => { if (erlaubnis) erlaubnis.hidden = (wahl && wahl.dataset.wahl) === "lokal"; };
      if (wahl) wahl.addEventListener("change", zeigen);
      zeigen();
    }
    const unten = J.el("div", { class: "leiste-unten" });
    const knopf = J.el("button", { type: "button", class: "knopf" }, "Speichern");
    const meldung = J.el("span", { role: "status" });
    knopf.addEventListener("click", async () => {
      if (await speichern(inhalt, lesen, meldung) && aktiv === "datenschutz") datenschutzBild(inhalt);
    });
    unten.append(knopf, meldung);
    if (aktiv === "datenschutz") datenschutzBild(inhalt);
    if (aktiv === "ki") for (const [a, n] of [["openai", "lokale KI / ChatGPT"], ["gemini", "Gemini"], ["openrouter", "OpenRouter"], ["claude", "Claude"], ["ollama", "Ollama"]]) {
      if ((a === "ollama" || a === "claude") && !T.nutzt(werte, a) && !werte[a + "_key"]) continue;     // not in use
      unten.appendChild(testknopf("Test " + n, "/api/ki/testen", { anbieter: a }));
    }
    if (aktiv === "stimme") unten.appendChild(testknopf("Ersatz-Stimme prüfen", "/api/hoeren/testen", {}));
    if (!basis.length && !mehr.length) inhalt.appendChild(J.el("p", { class: "leise" }, "Keine Einstellungen in diesem Bereich."));
    else inhalt.appendChild(unten);
  }

  // Mail: the short Gmail path (address and app password) or, for other providers, with the server settings
  function bereichMail(inhalt, lesen) {
    const option = (k) => schema.find((o) => o.schluessel === k);
    inhalt.appendChild(optionZeile(option("mail_an"), lesen));
    const wahlZeile = J.el("div", { class: "option" }), flaeche = J.el("div", { class: "mail-flaeche" });
    let art = T.istGmail(werte) ? "gmail" : "andere";
    const [wahl, artLesen] = segmente({ titel: "Mail-Anbieter", wahl: ["gmail", "andere"], namen: { gmail: "Gmail", andere: "anderer Anbieter" } }, art);
    const lab = J.el("label", { class: "titel" }, "Wo liegt dein Postfach?");
    lab.appendChild(J.el("small", {}, "Bei Gmail reichen deine Adresse und ein App-Passwort, den Rest stellt Jarvis selbst ein."));
    wahlZeile.append(lab, wahl);
    // typed values survive switching between the two paths
    const entwurf = Object.assign({}, werte);
    let felder = {};
    function bauen() {
      felder = {};
      flaeche.replaceChildren();
      const gmail = art === "gmail";
      if (gmail) {
        const box = J.el("div", { class: "erklaerung gmail" });
        box.appendChild(J.el("p", {}, "So verbindest du Gmail (einmalig, etwa 3 Minuten):"));
        const schritte = J.el("ol");
        for (const s of T.GMAIL.schritte) schritte.appendChild(J.el("li", {}, s));
        const link = J.el("a", { class: "knopf", href: T.GMAIL.seite, target: "_blank", rel: "noopener noreferrer" }, "Google: App-Passwort erstellen");
        box.append(schritte, link, J.el("p", { class: "leise" }, T.GMAIL.hinweis));
        flaeche.appendChild(box);
      }
      const keys = gmail ? ["mail_benutzer", "mail_passwort"] : ["mail_benutzer", "mail_passwort", "mail_server", "mail_port", "mail_ssl"];
      for (const k of keys.concat("mail_cloud")) {
        if (!option(k)) continue;
        const o = gmail && k === "mail_benutzer" ? Object.assign({}, option(k), { titel: "Deine Gmail-Adresse" }) : option(k);
        flaeche.appendChild(optionZeile(o, felder, entwurf));
      }
    }
    wahl.addEventListener("change", () => {
      for (const [k, l] of Object.entries(felder)) entwurf[k] = l();
      art = artLesen(); bauen();
    });
    bauen();
    const unten = J.el("div", { class: "leiste-unten" }), meldung = J.el("span", { role: "status" });
    const sichern = () => speichern(inhalt, Object.assign({}, lesen, felder), meldung, (neu) => T.mailWerte(art, neu));
    const nur = J.el("button", { type: "button", class: "knopf leer" }, "Speichern");
    nur.addEventListener("click", sichern);
    const testen = J.el("button", { type: "button", class: "knopf" }, "Speichern und Verbindung testen");
    testen.addEventListener("click", async () => {
      testen.disabled = true;
      if (await sichern()) {
        meldung.textContent = "Teste die Verbindung …";
        const r = await J.api("/api/mail/testen", {});
        meldung.textContent = r.ok ? "Verbunden. Jarvis kann deine Mails lesen." : "Keine Verbindung: " + (r.text || r.fehler || "unbekannter Fehler");
      }
      testen.disabled = false;
    });
    unten.append(testen, nur, meldung);
    inhalt.append(wahlZeile, flaeche, unten);
  }

  function testknopf(text, pfad, daten) {
    const b = J.el("button", { type: "button", class: "knopf leer" }, text);
    b.addEventListener("click", async () => { b.disabled = true; const r = await J.api(pfad, daten); J.toast(r.text || r.fehler || "?", !r.ok, 5000); b.disabled = false; });
    return b;
  }

  // ---------- Bots: Team-Editor mit Vorlagen, Bot-Art, Form als Bildauswahl mit lebender Vorschau (wie in 2.1)
  const VORLAGEN = [
    { name: "Recherche", art: "suche", rolle: "Sucht aktuelle Infos im Web und nennt Quellen", auftrag: "Du recherchierst gründlich. Nenne die wichtigsten Fakten zuerst und sag klar, was gesichert ist.", stichwoerter: "recherchiere, such heraus", form: "globus", farbe: "#4fb6ff" },
    { name: "Coder", art: "code", rolle: "Schreibt, erklärt und prüft Code", auftrag: "", stichwoerter: "programmiere, schreib ein skript", form: "wuerfel", farbe: "#39e6a8" },
    { name: "Übersetzer", art: "sprache", sprache: "en-US", rolle: "Übersetzt und spricht Englisch", auftrag: "Du übersetzt genau und natürlich.", stichwoerter: "übersetze", form: "ring", farbe: "#ffc93c" },
    { name: "Auge", art: "sehen", quelle: "kamera", rolle: "Schaut durch die Kamera und beschreibt, was er sieht", auftrag: "", stichwoerter: "", form: "auge", farbe: "#35d6e8" },
    { name: "Grafik", art: "bild", rolle: "Erzeugt Bilder", auftrag: "", stichwoerter: "mal mir, zeichne", form: "stern", farbe: "#ff5fa2", anbieter: "openai", modell: "gpt-image-1" },
    { name: "Texter", art: "text", rolle: "Schreibt Texte, Mails und Posts", auftrag: "Du schreibst klare, lebendige Texte auf Deutsch und lieferst einen fertigen Entwurf.", stichwoerter: "formuliere", form: "diamant", farbe: "#c77dff" },
    { name: "Planer", art: "text", rolle: "Plant Tage, Projekte und To-dos", auftrag: "Du machst aus Vorhaben konkrete Pläne mit Schritten, Zeitbedarf und dem nächsten kleinen Schritt.", stichwoerter: "plane", form: "pyramide", farbe: "#ff8a1f" },
  ];
  const BOT_FARBEN = ["#4fb6ff", "#39e6a8", "#ffc93c", "#ff8a1f", "#ff5fa2", "#ff3d6e", "#c77dff", "#7c8cff", "#35d6e8", "#e8f1ff"];
  const NUR_ART = { bild_groesse: "bild", bild_preis: "bild", sprache: "sprache", stimme: "sprache", quelle: "sehen" };
  const vorschauen = new Set();
  function vorschauLeinwand(groesse, form, farbe) {
    const d = Math.min(2, devicePixelRatio || 1), c = J.el("canvas", { class: "form-vorschau", width: groesse * d, height: groesse * d, "aria-hidden": "true" });
    c.style.width = c.style.height = groesse + "px";
    c.dataset.form = form; c.dataset.farbe = farbe; vorschauen.add(c);
    return c;
  }
  (function vorschauSchleife() {
    const t = performance.now() / 1000;
    for (const c of vorschauen) {
      if (!c.isConnected) { if (c.dataset.weg) vorschauen.delete(c); c.dataset.weg = "1"; continue; }
      if (!window.JarvisFormen) break;
      const x = c.getContext("2d"), w = c.width;
      x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, w, w);
      window.JarvisFormen.zeichnen(x, c.dataset.form, w / 2, w / 2, w * 0.3, c.dataset.farbe, t, 0, c.classList.contains("an") ? 0.6 : 0.15);
    }
    requestAnimationFrame(vorschauSchleife);
  })();

  async function bereichBots() {
    const inhalt = $("inhalt"), r = await J.api("/api/bots");
    if (!r.ok) { inhalt.appendChild(J.el("p", { class: "fehler" }, r.fehler || "Bots nicht verfügbar.")); return; }
    const S = Object.fromEntries((r.schema || []).map((f) => [f.schluessel, f]));
    const formen = (window.JarvisFormen && window.JarvisFormen.FORMEN) || (r.formen || []).map((f) => [f, f]);
    inhalt.appendChild(J.mitIcon("h3", { class: "mit-ic" }, "team", "Dein Team"));
    const liste = J.el("div", { class: "bot-liste" }), leser = [];

    function feldZeile(ziel, key, wert, extraKlasse) {
      const o = S[key]; if (!o) return null;
      const [el, l] = feld(o, wert ?? o.standard);
      const z = J.el("label", { class: "feld" + (extraKlasse ? " " + extraKlasse : "") }, o.titel);
      if (NUR_ART[key]) z.dataset.art = NUR_ART[key];
      z.appendChild(el); ziel.appendChild(z);
      return l;
    }

    function bot(b) {
      const karte = J.el("div", { class: "bot" }), lesen = { id: () => b.id || "" };
      // Kopf: lebende Vorschau, Name, Art, Aktiv
      const kopfZ = J.el("div", { class: "bot-kopf" });
      const gross = vorschauLeinwand(64, b.form || "kugel", b.farbe || "#4fb6ff"); gross.classList.add("an");
      const name = J.el("input", { type: "text", value: b.name || "", maxlength: 32, placeholder: "Name, z. B. Recherche", "aria-label": "Name des Bots" });
      lesen.name = () => name.value;
      const artBox = J.el("div", { class: "art-wahl" });
      const [artSel, artL] = feld(S.art, b.art || "text"); lesen.art = artL; artBox.appendChild(artSel);
      const [aktivBox, aktivInp] = schalter(b.aktiv !== false); lesen.aktiv = () => aktivInp.checked;
      const aktivL = J.el("label", { class: "umschalter" }); aktivL.append(aktivBox, " aktiv");
      const weg = J.mitIcon("button", { type: "button", class: "knopf gefahr klein" }, "x", "Löschen");
      const titelBox = J.el("div", { class: "bot-titel" }); titelBox.append(name, J.el("small", { class: "leise" }, "Im Chat: @" + (b.name || "Name")));
      name.addEventListener("input", () => { titelBox.lastChild.textContent = "Im Chat: @" + (name.value || "Name"); });
      kopfZ.append(gross, titelBox, artBox, aktivL, weg);

      // Aufgabe
      const aufgabe = J.el("div", { class: "raster" });
      lesen.rolle = feldZeile(aufgabe, "rolle", b.rolle);
      lesen.stichwoerter = feldZeile(aufgabe, "stichwoerter", b.stichwoerter);
      const auftragZ = J.el("label", { class: "feld breit" }, "Auftrag (genaue Anweisung an den Bot)");
      const auftrag = J.el("textarea", { rows: 3, maxlength: 4000, placeholder: "z. B. Du antwortest kurz und nennst immer eine Quelle." }); auftrag.value = b.auftrag || "";
      auftragZ.appendChild(auftrag); aufgabe.appendChild(auftragZ); lesen.auftrag = () => auftrag.value;
      // Felder je Art
      const artFelder = J.el("div", { class: "raster" });
      for (const k of ["sprache", "stimme", "quelle", "bild_groesse", "bild_preis"]) lesen[k] = feldZeile(artFelder, k, b[k]);
      const artHinweis = J.el("p", { class: "leise art-hinweis" });
      const HINWEIS = {
        text: "Antwortet mit Text.", bild: "Braucht als KI „ChatGPT (OpenAI oder kompatibel)“ mit Bild-Modell, z. B. gpt-image-1.",
        sprache: "Antwortet immer in der gewählten Sprache und liest mit passender Stimme vor. Ideal als Dolmetscher oder Sprachlehrer.",
        sehen: "Fragt vor jedem Foto nach deiner Freigabe. Braucht eine KI, die Bilder versteht (z. B. Gemini).",
        suche: "Sucht vor jeder Antwort im Web (Einstellungen → Websuche). Danach braucht jede PC-Aktion einen Klick.",
        code: "Schreibt und erklärt Code, führt aber nie etwas aus. In Missionen schreibt er Dateien nur in seinen Arbeitsordner.",
      };
      const artZeigen = () => {
        const a = artSel.value;
        artFelder.querySelectorAll("[data-art]").forEach((z) => { z.hidden = z.dataset.art !== a; });
        artFelder.hidden = !["bild", "sprache", "sehen"].includes(a);
        artHinweis.textContent = HINWEIS[a] || "";
      };
      artSel.addEventListener("change", artZeigen);

      // KI des Bots (aufklappbar)
      const ki = J.el("details", { class: "bot-teil" }); ki.appendChild(J.el("summary", {}, "KI des Bots (Standard: wie Jarvis)"));
      const kiR = J.el("div", { class: "raster" }); ki.appendChild(kiR);
      lesen.anbieter = feldZeile(kiR, "anbieter", b.anbieter);
      lesen.modell = feldZeile(kiR, "modell", b.modell);
      const [keyEl, keyL] = feld({ geheim: true, typ: "text" }, b.api_key || "");
      const keyZ = J.el("label", { class: "feld" }, "Eigener Schlüssel (leer = wie Jarvis)"); keyZ.appendChild(keyEl); kiR.appendChild(keyZ); lesen.api_key = keyL;
      lesen.api_url = feldZeile(kiR, "api_url", b.api_url);
      if (b.anbieter || b.modell || b.api_url) ki.open = true;

      // Missionen (aufklappbar)
      const mis = J.el("details", { class: "bot-teil" }); mis.appendChild(J.el("summary", {}, "Rechte in Missionen"));
      const misR = J.el("div", { class: "raster" }); mis.appendChild(misR);
      lesen.werkzeuge = feldZeile(misR, "werkzeuge", b.werkzeuge);
      lesen.max_eur = feldZeile(misR, "max_eur", b.max_eur);
      misR.appendChild(J.el("p", { class: "leise breit" }, "Leer = der Bot arbeitet nur in seinem eigenen Arbeitsordner. Möglich z. B.: websuche, wetter, systemwerte, pc."));

      // Aussehen: Form als Bildauswahl mit lebender Vorschau
      const aus = J.el("div", { class: "bot-aussehen" });
      let form = b.form || "kugel", farbe = b.farbe || "#4fb6ff";
      const galerieF = J.el("div", { class: "form-galerie", role: "radiogroup", "aria-label": "Form" });
      for (const [fid, ftitel] of formen) {
        const k = J.el("button", { type: "button", class: "form-karte" + (fid === form ? " aktiv" : ""), role: "radio", "aria-checked": String(fid === form), title: ftitel });
        const c = vorschauLeinwand(54, fid, farbe); if (fid === form) c.classList.add("an");
        k.append(c, J.el("small", {}, ftitel));
        k.addEventListener("click", () => {
          form = fid; gross.dataset.form = fid;
          galerieF.querySelectorAll(".form-karte").forEach((x) => { x.classList.remove("aktiv"); x.setAttribute("aria-checked", "false"); x.querySelector("canvas").classList.remove("an"); });
          k.classList.add("aktiv"); k.setAttribute("aria-checked", "true"); c.classList.add("an");
        });
        galerieF.appendChild(k);
      }
      const farbBox = J.el("div", { class: "farben" }), farbInp = J.el("input", { type: "color", value: farbe, "aria-label": "Eigene Farbe" });
      const farbeSetzen = (f) => { farbe = f; farbInp.value = f; gross.dataset.farbe = f; galerieF.querySelectorAll("canvas").forEach((c) => { c.dataset.farbe = f; }); };
      for (const f of BOT_FARBEN) { const fb = J.el("button", { type: "button", title: f, "aria-label": "Farbe " + f }); fb.style.background = f; fb.addEventListener("click", () => farbeSetzen(f)); farbBox.appendChild(fb); }
      farbInp.addEventListener("input", () => farbeSetzen(farbInp.value)); farbBox.appendChild(farbInp);
      const groesseZ = J.el("label", { class: "feld" }, "Größe auf der Oberfläche");
      const groesse = J.el("input", { type: "range", min: 0.5, max: 2.2, step: 0.05, value: b.groesse || 1 }); groesseZ.appendChild(groesse);
      aus.append(J.el("strong", {}, "Form"), galerieF, J.el("strong", {}, "Farbe"), farbBox, groesseZ);
      lesen.form = () => form; lesen.farbe = () => farbe; lesen.groesse = () => parseFloat(groesse.value);

      const l = () => Object.fromEntries(Object.entries(lesen).filter(([, f]) => f).map(([k, f]) => [k, f()]));
      leser.push(l);
      weg.addEventListener("click", () => { if (!confirm("Bot „" + (name.value || "ohne Namen") + "“ löschen? Gelöscht wird erst beim Speichern.")) return; karte.remove(); leser.splice(leser.indexOf(l), 1); });
      karte.append(kopfZ, artHinweis, aufgabe, artFelder, aus, ki, mis);
      artZeigen();
      liste.appendChild(karte);
      return name;
    }
    (r.bots || []).forEach(bot);
    if (!(r.bots || []).length) liste.appendChild(J.el("p", { class: "leise leer-hinweis" }, "Noch kein Bot im Team. Nimm eine Vorlage oder lege einen leeren Bot an."));

    const vorlagen = J.el("div", { class: "vorlagen" });
    vorlagen.appendChild(J.el("span", { class: "leise" }, "Neuer Bot aus Vorlage:"));
    for (const v of VORLAGEN.concat([{ name: "", art: "text", leer: true }])) {
      const k = J.el("button", { type: "button", class: "knopf leer klein" });
      if (!v.leer) { const punkt = J.el("i", { class: "punkt" }); punkt.style.background = v.farbe; k.appendChild(punkt); }
      k.appendChild(document.createTextNode(v.leer ? "Leerer Bot" : v.name));
      k.addEventListener("click", () => {
        const leer = liste.querySelector(".leer-hinweis"); if (leer) leer.remove();
        const basis = v.leer ? { farbe: BOT_FARBEN[leser.length % BOT_FARBEN.length], form: formen[leser.length % formen.length][0] } : v;
        const n = bot(Object.assign({ aktiv: true, groesse: 1 }, basis, { leer: undefined }));
        n.focus(); n.scrollIntoView({ block: "center", behavior: "smooth" });
      });
      vorlagen.appendChild(k);
    }
    const speichern = J.el("button", { type: "button", class: "knopf" }, "Team speichern"), meldung = J.el("span", { role: "status" });
    speichern.addEventListener("click", async () => {
      const a = await J.api("/api/bots", { bots: leser.map((l) => l()) });
      meldung.textContent = a.ok ? "Gespeichert." : (a.fehler || "Fehler");
      if (a.ok) zeigen("bots");
    });
    const unten = J.el("div", { class: "leiste-unten" }); unten.append(speichern, meldung);
    inhalt.append(vorlagen, liste, unten);
  }

  // ---------- Notizen (Gedächtnis)
  async function bereichNotizen() {
    const inhalt = $("inhalt"), r = await J.api("/api/gedaechtnis");
    inhalt.replaceChildren(kopf("_gedaechtnis"));
    for (const e of (r.eintraege || []).slice().reverse()) {
      const z = J.el("div", { class: "eintrag" });
      const thema = J.el("input", { type: "text", value: e.thema || "", maxlength: 28, placeholder: "Thema" }); thema.style.maxWidth = "150px";
      const text = J.el("input", { type: "text", value: e.text, maxlength: 300 });
      const ok = J.el("button", { type: "button", class: "knopf leer", title: "Speichern", "aria-label": "Speichern" }); ok.appendChild(J.icon("check"));
      const weg = J.el("button", { type: "button", class: "knopf gefahr", title: "Löschen", "aria-label": "Löschen" }); weg.appendChild(J.icon("x"));
      ok.addEventListener("click", async () => { const a = await J.api("/api/gedaechtnis/bearbeiten", { id: e.id, text: text.value, thema: thema.value }); J.toast(a.ok ? "Gespeichert" : a.fehler, !a.ok); });
      weg.addEventListener("click", async () => { await J.api("/api/gedaechtnis/loeschen", { id: e.id }); z.remove(); });
      const t = J.el("div", { class: "text" }); t.append(text, J.el("small", { class: "leise" }, e.datum + (e.quelle === "ki" ? " · von Jarvis gelernt" : "")));
      z.append(thema, t, ok, weg);
      inhalt.appendChild(z);
    }
    if (!(r.eintraege || []).length) inhalt.appendChild(J.el("p", { class: "leise" }, "Noch keine Notizen."));
  }

  // ---------- Gesichter
  async function bereichGesichter() {
    const inhalt = $("inhalt"), r = await J.api("/api/gesicht");
    inhalt.replaceChildren(kopf("_gesichter"));
    for (const p of r.personen || []) {
      const z = J.el("div", { class: "eintrag" });
      const weg = J.el("button", { type: "button", class: "knopf gefahr" }, "Löschen");
      weg.addEventListener("click", async () => { await J.api("/api/gesicht/loeschen", { name: p.name }); z.remove(); });
      z.append(J.el("div", { class: "text" }, p.name + " · " + p.aufnahmen + " Aufnahme(n) · seit " + p.erstellt), weg);
      inhalt.appendChild(z);
    }
    const alle = J.el("button", { type: "button", class: "knopf gefahr" }, "Alle Gesichtsdaten löschen");
    alle.addEventListener("click", async () => { if (confirm("Alle Gesichtsdaten löschen?")) { await J.api("/api/gesicht/loeschen", { alle: true }); bereichGesichter(); } });
    inhalt.appendChild(J.el("div", { class: "leiste-unten" })).appendChild(alle);
  }

  // ---------- Geräte (Heimnetz): koppeln, Rechte, entfernen. Nur am PC.
  function qrZeichnen(zeilen) {
    const n = zeilen.length, rand = 4, punkt = Math.max(4, Math.floor(260 / (n + 2 * rand)));
    const c = J.el("canvas", { class: "qr", width: (n + 2 * rand) * punkt, height: (n + 2 * rand) * punkt, role: "img", "aria-label": "QR-Code zum Koppeln" });
    const x = c.getContext("2d");
    x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height); x.fillStyle = "#000";
    zeilen.forEach((z, y) => { for (let i = 0; i < n; i++) if (z[i] === "1") x.fillRect((i + rand) * punkt, (y + rand) * punkt, punkt, punkt); });
    return c;
  }

  async function bereichGeraete() {
    const inhalt = $("inhalt"), r = await J.api("/api/geraete");
    inhalt.replaceChildren(kopf("_geraete", "Geräte (Handy und andere PCs)"));
    if (!r.ok) { inhalt.appendChild(J.el("p", { class: "fehler" }, r.fehler || "Nicht verfügbar.")); return; }
    if (!r.an) {
      inhalt.append(J.el("p", {}, "Der Heimnetz-Modus ist aus. Jarvis ist nur von diesem PC erreichbar – das ist der sicherste Zustand."),
        J.el("p", { class: "leise" }, r.modus === "heimnetz" ? "Eingeschaltet, aber noch nicht aktiv: bitte Jarvis neu starten."
          : "Zum Einschalten: Bereich „Netz“ → Erreichbarkeit „auch Heimnetz (Handy)“, speichern, Jarvis neu starten. Danach kannst du hier Geräte koppeln."));
    } else {
      inhalt.appendChild(J.el("p", { class: "leise" }, "Erreichbar im Heimnetz unter " + r.adressen.map((a) => "https://" + a + ":" + r.port).join(" · ") +
        ". Jedes Gerät muss einmal gekoppelt werden. Aus dem Internet ist Jarvis nicht erreichbar."));
      const box = J.el("div", { class: "koppeln glas" });
      const name = J.el("input", { type: "text", maxlength: 40, value: "Handy", "aria-label": "Name des Geräts" });
      const rechte = J.el("div", { class: "rechte" }), haken = {};
      for (const [k, titel] of Object.entries(r.rechte)) {
        const l = J.el("label"), cb = J.el("input", { type: "checkbox" }); haken[k] = cb; l.append(cb, " " + titel); rechte.appendChild(l);
      }
      const adresse = J.el("select", { "aria-label": "Adresse für den QR-Code" });
      for (const a of r.adressen) adresse.appendChild(J.el("option", { value: a }, a));
      const los = J.el("button", { type: "button", class: "knopf" }, "Code erzeugen");
      const ziel = J.el("div", { class: "qr-ziel" });
      los.addEventListener("click", async () => {
        const a = await J.api("/api/geraete/neu", { name: name.value, rechte: Object.keys(haken).filter((k) => haken[k].checked), adresse: adresse.value });
        ziel.replaceChildren();
        if (!a.ok) { ziel.appendChild(J.el("p", { class: "fehler" }, a.fehler)); return; }
        const text = J.el("div", { class: "qr-text" });
        text.append(J.el("p", {}, "Mit der Handy-Kamera scannen. Oder am Handy öffnen und den Code eingeben:"),
          J.el("code", {}, a.url.split("#")[0]), J.el("p", { class: "code-gross" }, a.code),
          J.el("p", { class: "leise" }, "Gilt 5 Minuten und nur einmal. Beim ersten Öffnen warnt der Browser vor dem Zertifikat – das ist bei einem eigenen Zertifikat normal. Fingerabdruck der Jarvis-CA zum Vergleichen: " + a.fingerabdruck));
        const weg = J.el("button", { type: "button", class: "knopf leer" }, "Code verwerfen");
        weg.addEventListener("click", async () => { await J.api("/api/geraete/verwerfen", {}); ziel.replaceChildren(); });
        text.appendChild(weg);
        ziel.append(qrZeichnen(a.qr), text);
        setTimeout(() => { if (ziel.isConnected) bereichGeraete(); }, a.gueltig * 1000);
      });
      box.append(J.el("h3", {}, "Neues Gerät koppeln"), J.el("label", { class: "feld" }, "Name"), name,
        J.el("p", { class: "leise" }, "Rechte (Chat, Stimme, Missionen gehen immer):"), rechte,
        J.el("label", { class: "feld" }, "Adresse"), adresse, los, ziel);
      inhalt.appendChild(box);
    }
    inhalt.appendChild(J.el("h3", {}, "Gekoppelte Geräte"));
    for (const g of r.geraete) {
      const z = J.el("div", { class: "eintrag" });
      const weg = J.el("button", { type: "button", class: "knopf gefahr" }, "Entfernen");
      weg.addEventListener("click", async () => { if (!confirm("„" + g.name + "“ entfernen? Das Gerät muss sich dann neu koppeln.")) return; await J.api("/api/geraete/entfernen", { id: g.id }); z.remove(); });
      const rechteText = (g.rechte || []).map((k) => r.rechte[k] || k).join(", ") || "nur Nutzung";
      z.append(J.el("div", { class: "text" }, g.name + " · " + rechteText + " · zuletzt " + new Date(g.zuletzt * 1000).toLocaleString("de-DE")), weg);
      inhalt.appendChild(z);
    }
    if (!r.geraete.length) inhalt.appendChild(J.el("p", { class: "leise" }, "Noch keine Geräte gekoppelt."));
  }

  // ---------- Tempo & Hardware: was der PC kann, was Ollama gerade nutzt, Messung je Modell
  async function bereichTempo() {
    const inhalt = $("inhalt");
    inhalt.replaceChildren(kopf("_tempo"), J.el("p", { class: "leise" }, "Prüfe …"));
    const [r, m] = await Promise.all([J.api("/api/ki/hardware"), J.api("/api/ki/modelle")]);
    inhalt.replaceChildren(kopf("_tempo"));
    if (!r.ok) { inhalt.appendChild(J.el("p", { class: "fehler" }, r.fehler || "Nicht verfügbar.")); return; }
    const box = J.el("div", { class: "eintrag" });
    box.appendChild(J.el("div", { class: "text" }, "Gemessen an: " + r.quelle + (r.ram_gb ? " · Arbeitsspeicher " + r.ram_gb + " GB" : "")));
    inhalt.appendChild(box);
    for (const h of r.hinweise || []) inhalt.appendChild(J.mitIcon("p", { class: "warnung" }, "warnung", h));
    if (r.geladen && r.geladen.length) {
      inhalt.appendChild(J.el("h3", {}, "Gerade geladen"));
      for (const g of r.geladen) inhalt.appendChild(J.el("p", {}, g.name + " · " + g.groesse_gb + " GB · " + g.gpu_anteil + " % auf der Grafikkarte"));
    }
    inhalt.appendChild(J.el("h3", {}, "Empfehlung für diesen PC"));
    inhalt.appendChild(J.el("p", {}, r.empfehlung.modelle.join(" oder ") + " – " + r.empfehlung.text));
    if (!r.empfehlung.installiert.length) inhalt.appendChild(J.el("p", { class: "leise" }, "Installieren im Terminal, z. B.: ollama pull " + r.empfehlung.modelle[0]));
    const liste = (m.ok && m.liste.ollama && m.liste.ollama.ok) ? m.liste.ollama.modelle : [];
    inhalt.appendChild(J.el("h3", {}, "Tempo messen"));
    inhalt.appendChild(J.el("p", { class: "leise" }, "Feste kurze Frage an das Modell. Die erste Messung enthält das Laden, die zweite zeigt das Tempo im Alltag."));
    if (!liste.length) inhalt.appendChild(J.el("p", { class: "leise" }, "Keine Ollama-Modelle gefunden."));
    for (const name of liste) {
      const z = J.el("div", { class: "eintrag" }), ergebnis = J.el("div", { class: "text" }, name);
      const los = J.el("button", { type: "button", class: "knopf leer" }, "Messen");
      los.addEventListener("click", async () => {
        los.disabled = true; ergebnis.textContent = name + " · misst …";
        const t = await J.api("/api/ki/tempo", { modell: name });
        los.disabled = false;
        ergebnis.textContent = t.ok ? name + " · erstes Wort nach " + t.erstes_wort_s + " s · " + (t.token_s ?? "?") + " Token/s" + (t.laden_s > 0.5 ? " · Laden " + t.laden_s + " s" : "")
          : name + " · " + (t.fehler || "Fehler");
      });
      z.append(ergebnis, los);
      inhalt.appendChild(z);
    }
  }

  // ---------- Datenschutz: auf einen Blick, was den PC verlässt (wie in 2.1, mit Grafik)
  async function datenschutzBild(inhalt) {
    const r = await J.api("/api/datenschutz/uebersicht");
    let box = inhalt.querySelector(".ds-bild");
    if (!box) { box = J.el("section", { class: "ds-bild", "aria-label": "Was verlässt deinen PC?" }); inhalt.appendChild(box); }
    box.replaceChildren();
    if (!r.ok) { box.appendChild(J.el("p", { class: "fehler" }, r.fehler || "Übersicht nicht verfügbar.")); return; }
    box.appendChild(J.mitIcon("h3", { class: "mit-ic" }, "schild", "Was verlässt gerade deinen PC?"));
    const ganz = r.raus === 0;
    const kopfzeile = J.el("div", { class: "ds-kopf " + (ganz ? "gut" : "teil") });
    kopfzeile.append(J.icon(ganz ? "schild" : "wolke"), J.el("strong", {}, ganz ? "Alles bleibt auf deinem PC." :
      r.lokal + " Bereiche bleiben lokal, " + r.raus + (r.raus === 1 ? " Bereich verlässt" : " Bereiche verlassen") + " den PC."));
    box.appendChild(kopfzeile);
    // Balken: Anteil lokal / Internet
    const balken = J.el("div", { class: "ds-balken", role: "img", "aria-label": r.lokal + " lokal, " + r.raus + " ins Internet" });
    const l = J.el("i", { class: "lokal" }), w = J.el("i", { class: "raus" });
    l.style.flex = String(r.lokal || 0.0001); w.style.flex = String(r.raus || 0.0001);
    balken.append(l, w); box.appendChild(balken);
    // Zwei Spalten: Dein PC | Internet, dazwischen ein Pfeil
    const spalten = J.el("div", { class: "ds-spalten" });
    const spalte = (titel, symbol, klasse, eintraege) => {
      const s = J.el("div", { class: "ds-spalte " + klasse });
      s.appendChild(J.mitIcon("h4", { class: "mit-ic" }, symbol, titel));
      if (!eintraege.length) s.appendChild(J.el("p", { class: "leise" }, klasse === "raus" ? "Nichts." : "–"));
      for (const z of eintraege) {
        const k = J.el("div", { class: "ds-karte" });
        k.append(J.icon(z.symbol || "info"));
        const t = J.el("div"); t.append(J.el("strong", {}, z.bereich), J.el("small", {}, z.text)); k.appendChild(t);
        s.appendChild(k);
      }
      return s;
    };
    const pfeil = J.el("div", { class: "ds-pfeil", "aria-hidden": "true" }); pfeil.appendChild(J.icon("pfeil-rechts"));
    spalten.append(spalte("Bleibt auf deinem PC", "pc", "lokal", r.zeilen.filter((z) => !z.raus)), pfeil,
      spalte("Verlässt den PC (Internet)", "wolke", "raus", r.zeilen.filter((z) => z.raus)));
    box.appendChild(spalten);
    if (r.hinweis) box.appendChild(J.el("p", { class: "leise" }, r.hinweis));
    if (!r.strikt && r.raus) box.appendChild(J.el("p", { class: "leise" }, "Alles lokal halten: oben „Strikt lokal“ einschalten und speichern."));
  }

  // ---------- Updates & Plugins
  function dateiLesen(datei) {
    return new Promise((ok, nein) => { const fr = new FileReader(); fr.onload = () => ok(String(fr.result)); fr.onerror = () => nein(fr.error); fr.readAsDataURL(datei); });
  }
  function neustartKnopf(ziel, moeglich) {
    const box = J.el("div", { class: "neustart warnung" });
    box.append(J.icon("update"), " Damit die Änderung wirkt, muss Jarvis neu starten. ");
    if (moeglich) {
      const b = J.mitIcon("button", { type: "button", class: "knopf klein" }, "update", "Jetzt neu starten");
      b.addEventListener("click", async () => {
        b.disabled = true; b.lastChild.textContent = "Startet neu …";
        await J.api("/api/system/neustart", {});
        const t0 = Date.now();
        const warten = async () => {
          await new Promise((r) => setTimeout(r, 1500));
          const s = await J.api("/api/status");
          if (s.ok) { location.reload(); return; }
          if (Date.now() - t0 < 60000) return warten();
          b.lastChild.textContent = "Bitte Jarvis von Hand starten (start.bat).";
        };
        warten();
      });
      box.appendChild(b);
    } else box.appendChild(document.createTextNode("Bitte Jarvis beenden und neu starten."));
    ziel.appendChild(box);
  }
  async function bereichPlugins() {
    const inhalt = $("inhalt");
    inhalt.replaceChildren(kopf("_plugins"));
    const r = await J.api("/api/plugins");
    if (!r.ok) { inhalt.appendChild(J.el("p", { class: "fehler" }, r.fehler || "Nicht verfügbar.")); return; }
    inhalt.appendChild(J.el("div", { class: "erklaerung" })).append(
      J.el("p", {}, "Project FreeJarvis " + r.version + " ist die feste Grundlage. Neue Funktionen und Oberflächen kommen als Plugins dazu, Fehlerbehebungen als Update. "
        + "Beides lässt deine Daten (Einstellungen, Gedächtnis, Gespräche, Bots, Geräte) und deine Plugins unangetastet."));
    if (r.neustart) neustartKnopf(inhalt, r.neustart_moeglich);

    // Update
    const up = J.el("section", { class: "karte-block" });
    up.appendChild(J.mitIcon("h3", { class: "mit-ic" }, "update", "Update einspielen"));
    up.appendChild(J.el("p", { class: "leise" }, "Wähle das heruntergeladene Paket (FreeJarvis-x.y.z.zip). Jarvis prüft jede Datei, sichert den alten Stand im Ordner sicherung/ und ersetzt nur die Programmdateien."));
    const upDatei = J.el("input", { type: "file", accept: ".zip,application/zip", "aria-label": "Update-Paket wählen" });
    const upErg = J.el("div", { class: "ergebnis", role: "status" });
    upDatei.addEventListener("change", async () => {
      const f = upDatei.files[0]; upErg.replaceChildren(); if (!f) return;
      upErg.textContent = "Prüfe " + f.name + " …";
      const daten = await dateiLesen(f);
      const p = await J.api("/api/update/pruefen", { datei: daten });
      upErg.replaceChildren();
      if (!p.ok) { upErg.appendChild(J.mitIcon("p", { class: "warnung" }, "warnung", p.fehler)); return; }
      upErg.append(J.mitIcon("p", { class: "gut-text" }, "check", "Paket in Ordnung: Version " + p.version + " (" + p.dateien + " Dateien, jede geprüft). Du hast " + p.jetzt + "."),
        J.el("p", { class: "leise" }, "Prüfsumme des Pakets (mit der veröffentlichten vergleichen): "), J.el("code", { class: "sha" }, p.sha256));
      if (p.gleich) upErg.appendChild(J.el("p", { class: "leise" }, "Gleiche Version: Das Paket repariert deine Installation."));
      const los = J.mitIcon("button", { type: "button", class: "knopf" }, "update", "Update installieren");
      los.addEventListener("click", async () => {
        los.disabled = true; los.lastChild.textContent = "Installiere …";
        const i = await J.api("/api/update/installieren", { datei: daten, bestaetigt: true });
        upErg.replaceChildren();
        if (!i.ok) { upErg.appendChild(J.mitIcon("p", { class: "warnung" }, "warnung", i.fehler)); return; }
        upErg.appendChild(J.mitIcon("p", { class: "gut-text" }, "check", "Update auf " + i.version + " installiert. Alter Stand gesichert: " + i.sicherung));
        neustartKnopf(upErg, r.neustart_moeglich);
      });
      upErg.appendChild(los);
    });
    up.append(upDatei, upErg);
    inhalt.appendChild(up);

    // Plugins
    const pl = J.el("section", { class: "karte-block" });
    pl.appendChild(J.mitIcon("h3", { class: "mit-ic" }, "plugin", "Plugins"));
    pl.appendChild(J.el("p", { class: "leise" }, "Plugin installieren: .zip wählen. Oder den Plugin-Ordner nach " + r.ordner + " kopieren, er erscheint dann hier. Neue Plugins sind zuerst aus."));
    const plDatei = J.el("input", { type: "file", accept: ".zip,application/zip", "aria-label": "Plugin wählen" });
    const plErg = J.el("div", { role: "status" });
    plDatei.addEventListener("change", async () => {
      const f = plDatei.files[0]; if (!f) return;
      plErg.textContent = "Installiere " + f.name + " …";
      const a = await J.api("/api/plugins/installieren", { datei: await dateiLesen(f) });
      if (!a.ok) { plErg.replaceChildren(J.mitIcon("p", { class: "warnung" }, "warnung", a.fehler)); return; }
      J.toast("Plugin „" + a.plugin.name + "“ installiert. Jetzt prüfen und einschalten.");
      bereichPlugins();
    });
    pl.append(plDatei, plErg);
    for (const b of r.bericht || []) pl.appendChild(J.mitIcon("p", { class: "warnung" }, "warnung", b));
    if (!r.plugins.length) pl.appendChild(J.el("p", { class: "leise" }, "Noch keine Plugins installiert."));
    for (const p of r.plugins) {
      const k = J.el("div", { class: "plugin-karte" + (p.aktiv ? " an" : "") });
      const kopfP = J.el("div", { class: "zeile" });
      kopfP.append(J.icon("plugin"), J.el("strong", {}, p.name || p.ordner), J.el("span", { class: "leise" }, p.version ? "Version " + p.version : ""),
        J.el("span", { class: "abzeichen " + (p.aktiv ? "lokal" : "") }, p.fehler ? "Fehler" : p.aktiv ? "an" : p.geaendert ? "verändert, aus" : "aus"));
      if (p.python) kopfP.appendChild(J.el("span", { class: "abzeichen cloud", title: "Enthält Python-Code, der mit den Rechten von Jarvis läuft" }, "Programmcode"));
      k.appendChild(kopfP);
      if (p.beschreibung) k.appendChild(J.el("p", {}, p.beschreibung));
      k.appendChild(J.el("small", { class: "leise" }, [p.autor ? "von " + p.autor : "", p.hat_oberflaeche ? "bringt eine Oberfläche mit" : "", p.sha256 ? "Prüfsumme " + p.sha256.slice(0, 16) + "…" : ""].filter(Boolean).join(" · ")));
      if (p.fehler) k.appendChild(J.mitIcon("p", { class: "warnung" }, "warnung", p.fehler));
      if (p.geaendert) k.appendChild(J.mitIcon("p", { class: "warnung" }, "warnung", "Dateien wurden nach dem Einschalten verändert. Zur Sicherheit ist das Plugin aus, bis du es erneut bestätigst."));
      const knoepfe = J.el("div", { class: "zeile" });
      if (p.id && !p.fehler) {
        const sch = J.el("button", { type: "button", class: "knopf klein" + (p.aktiv ? " leer" : "") }, p.aktiv ? "Ausschalten" : "Einschalten");
        sch.addEventListener("click", async () => {
          let bestaetigt = false;
          if (!p.aktiv) {
            bestaetigt = confirm("Plugin „" + p.name + "“ einschalten?\n\nEin Plugin ist ein Programm" + (p.python ? " mit Python-Code, der dieselben Rechte wie Jarvis hat" : "")
              + ". Schalte es nur ein, wenn es aus einer Quelle stammt, der du vertraust.");
            if (!bestaetigt) return;
          }
          const a = await J.api("/api/plugins/schalten", { id: p.id, an: !p.aktiv, bestaetigt });
          if (!a.ok) return J.toast(a.fehler, true);
          bereichPlugins();
        });
        knoepfe.appendChild(sch);
      }
      if (p.aktiv && p.seite) knoepfe.appendChild(J.el("a", { class: "knopf klein leer", href: "/plugins/" + p.id + "/web/" + p.seite }, "Öffnen"));
      if (p.id) {
        const weg = J.el("button", { type: "button", class: "knopf klein gefahr" }, "Entfernen");
        weg.addEventListener("click", async () => {
          if (!confirm("Plugin „" + (p.name || p.ordner) + "“ entfernen? Der Plugin-Ordner wird gelöscht. Deine Daten bleiben.")) return;
          const a = await J.api("/api/plugins/entfernen", { id: p.id });
          if (!a.ok) return J.toast(a.fehler, true);
          bereichPlugins();
        });
        knoepfe.appendChild(weg);
      }
      k.appendChild(knoepfe);
      pl.appendChild(k);
    }
    pl.appendChild(J.el("p", { class: "leise" }, "Eigene Plugins bauen: docs/PLUGINS.md und das Beispiel in docs/plugin-beispiel/."));
    inhalt.appendChild(pl);
  }

  // ---------- Über & Lizenz
  const SPENDEN_URL = "";            // PayPal-Link folgt. Leer = Hinweis statt Link.
  function bereichUeber() {
    const inhalt = $("inhalt");
    inhalt.replaceChildren(kopf("_ueber"));
    const box = J.el("div", { class: "ueber" });
    box.append(J.el("p", { class: "marke-gross" }, "Project FreeJarvis"),
      J.el("p", {}, "Version " + ($("version").textContent || "?") + " · Dein persönlicher KI-Assistent, der auf deinem eigenen PC läuft."),
      J.el("p", {}, "Erstellt von Max Kröner. © Max Kröner. Alle Rechte vorbehalten, soweit die Lizenz nichts anderes erlaubt."));
    const lizenz = J.mitIcon("a", { class: "knopf leer", href: "/lizenz.html" }, "lizenz", "Lizenz verständlich erklärt");
    const zeile = J.el("div", { class: "zeile" }); zeile.appendChild(lizenz);
    box.appendChild(zeile);
    const spende = J.el("div", { class: "spende" });
    spende.append(J.mitIcon("h3", { class: "mit-ic" }, "herz", "Projekt unterstützen"),
      J.el("p", { class: "leise" }, "Project FreeJarvis ist für private Nutzung kostenlos. Wenn es dir gefällt, freut sich der Entwickler über eine kleine Spende."));
    if (/^https:\/\/(www\.)?paypal\.(com|me)\//.test(SPENDEN_URL)) spende.appendChild(J.mitIcon("a", { class: "knopf", href: SPENDEN_URL, target: "_blank", rel: "noopener noreferrer" }, "herz", "Spenden über PayPal"));
    else spende.appendChild(J.el("p", { class: "leise" }, "Spendenlink über PayPal folgt in Kürze."));
    box.appendChild(spende);
    box.appendChild(J.el("p", { class: "leise" }, "Mitgelieferte Bibliotheken: MapLibre GL JS (BSD-3), satellite.js (MIT), face-api.js (MIT), MediaPipe (Apache 2.0). Karte: OpenFreeMap © OpenMapTiles, Daten © OpenStreetMap-Mitwirkende."));
    inhalt.appendChild(box);
  }

  // ---------- Leitstand (plugin): one key per coding tool. Shown once; Jarvis keeps only its SHA-256. Only on the PC.
  async function bereichLeitstand() {
    if (status.geraet) return;
    const r = await J.api("/api/plugin/leitstand/schluessel");
    if (aktiv !== "leitstand" || !r.ok) return;
    const inhalt = $("inhalt"), box = J.el("div", { class: "koppeln glas leitstand-schluessel" }), ziel = J.el("div");
    box.append(J.mitIcon("h3", { class: "mit-ic" }, "schild", "Werkzeuge verbinden"),
      J.el("p", { class: "leise" }, "Jedes Werkzeug bekommt einen eigenen Schlüssel. Er wird nur einmal angezeigt, Jarvis speichert nur "
        + "einen Fingerabdruck davon. Meldungen nimmt Jarvis nur von diesem PC an. Anleitung je Werkzeug: " + r.anleitung));
    async function erzeugen(id) {
      const a = await J.api("/api/plugin/leitstand/schluessel", { werkzeug: id, aktion: "neu" });
      ziel.replaceChildren();
      if (!a.ok) { ziel.appendChild(J.el("p", { class: "fehler" }, a.fehler || "Nicht erzeugt.")); return; }
      const kopie = J.el("button", { type: "button", class: "knopf klein leer" }, "Kopieren");
      kopie.addEventListener("click", () => navigator.clipboard.writeText(a.schluessel).then(() => J.toast("Kopiert."), () => J.toast("Bitte von Hand kopieren.", true)));
      ziel.append(J.el("p", {}, "Schlüssel für " + a.werkzeug + " (nur jetzt sichtbar):"), J.el("code", { class: "code-gross" }, a.schluessel), kopie,
        J.el("p", { class: "leise" }, "Am einfachsten im Terminal: python werkzeuge\leitstand-mcp\leitstand_melden.py einrichten " + a.werkzeug
          + ", dann den Schlüssel einfügen. Er landet in %APPDATA%\leitstand-mcp\konfig.json, nie in einem Projekt."));
    }
    for (const w of r.werkzeuge) {
      const z = J.el("div", { class: "eintrag" });
      const neu = J.el("button", { type: "button", class: "knopf klein leer" }, "Neu erzeugen");
      const weg = J.el("button", { type: "button", class: "knopf klein gefahr" }, "Löschen");
      neu.addEventListener("click", () => erzeugen(w.id));
      weg.addEventListener("click", async () => {
        if (!confirm("Schlüssel für " + w.name + " löschen? Das Werkzeug kann danach nichts mehr melden.")) return;
        await J.api("/api/plugin/leitstand/schluessel", { werkzeug: w.id, aktion: "loeschen" });
        zeigen("leitstand");
      });
      z.append(J.el("div", { class: "text" }, w.name + " · erstellt " + w.erstellt + " · " + (w.zuletzt ? "zuletzt gemeldet " + w.zuletzt : "noch nichts gemeldet")), neu, weg);
      box.appendChild(z);
    }
    const wahl = J.el("select", { "aria-label": "Werkzeug" });
    for (const v of r.vorschlaege) wahl.appendChild(J.el("option", { value: v.id }, v.name));
    wahl.appendChild(J.el("option", { value: "" }, "Anderes …"));
    const eigen = J.el("input", { type: "text", maxlength: 31, placeholder: "name-des-werkzeugs", "aria-label": "Name des Werkzeugs", hidden: true });
    wahl.addEventListener("change", () => { eigen.hidden = !!wahl.value; });
    const los = J.el("button", { type: "button", class: "knopf" }, "Schlüssel erzeugen");
    los.addEventListener("click", () => erzeugen(wahl.value || eigen.value.trim().toLowerCase()));
    box.append(J.el("label", { class: "feld" }, "Werkzeug"), wahl, eigen, los, ziel);
    inhalt.appendChild(box);
  }

  function zeigen(id) {
    aktiv = id;
    document.querySelectorAll("#reiter button").forEach((b) => b.classList.toggle("aktiv", b.dataset.id === id));
    if (id === "bots") { bereichSchema(); bereichBots(); } else if (id === "leitstand") { bereichSchema(); bereichLeitstand(); } else if (id === "_gedaechtnis") bereichNotizen(); else if (id === "_gesichter") bereichGesichter(); else if (id === "_geraete") bereichGeraete(); else if (id === "_tempo") bereichTempo(); else if (id === "_ueber") bereichUeber(); else if (id === "_plugins") bereichPlugins(); else bereichSchema();
    try { sessionStorage.setItem("jarvis-reiter", id); } catch (e) { /* egal */ }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const [st, sc, ws, po] = await Promise.all([J.api("/api/status"), J.api("/api/einstellungen/schema"), J.api("/api/einstellungen"), J.api("/api/plugins/oberflaechen")]);
    if (po.ok && window.JarvisThemen) for (const t of po.oberflaechen || []) if (!window.JarvisThemen.some((x) => x.id === t.id)) window.JarvisThemen.push(t);
    if (!st.ok) { $("inhalt").textContent = st.fehler || "Server nicht erreichbar"; return; }
    status = st;
    $("version").textContent = st.version;
    schema = sc.optionen || []; werte = ws.werte || {};
    J.aussehen(werte);
    const gruppen = new Set(schema.map((o) => o.gruppe));
    const nav = $("reiter");
    // the setup assistant: since the Zentrale has no button of its own for it, this is the way there
    nav.appendChild(J.mitIcon("a", { href: "/einrichtung.html", class: "einrichtung-start" }, "check", "Einrichtung starten"));
    for (const [id, symbol, titel] of BEREICHE) {
      if (!id.startsWith("_") && !gruppen.has(id)) continue;
      if ((id === "_geraete" || id === "_tempo" || id === "_plugins") && st.geraet) continue;   // Verwaltung und Messung nur am PC
      if (id === "_gedaechtnis" || id === "_plugins") nav.appendChild(J.el("div", { class: "trenner" }));
      const b = J.mitIcon("button", { type: "button", "data-id": id }, symbol, titel);
      b.addEventListener("click", () => zeigen(id));
      nav.appendChild(b);
    }
    for (const g of gruppen) if (!BEREICHE.some((b) => b[0] === g)) {     // Gruppen neuer Module erscheinen automatisch
      const b = J.mitIcon("button", { type: "button", "data-id": g }, "allgemein", g); b.addEventListener("click", () => zeigen(g)); nav.appendChild(b);
    }
    // Direkt-Link auf einen Bereich, z. B. einstellungen.html#bots (auch aus dem Handbuch)
    let start = "allgemein";
    try { start = sessionStorage.getItem("jarvis-reiter") || start; } catch (e) { /* egal */ }
    const anker = (location.hash || "").slice(1);
    if (/^_?[a-z]{2,20}$/.test(anker) && (gruppen.has(anker) || BEREICHE.some((b) => b[0] === anker))) start = anker;
    if (!gruppen.has(start) && !BEREICHE.some((b) => b[0] === start && b[0].startsWith("_"))) start = "allgemein";
    zeigen(start);
  });
})();
