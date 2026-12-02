/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Zentrale: Rahmen (Aussehen, Navigation, Modellwahl, Zustand).
   Zustände kommen als Ereignis "jarvis-zustand" (detail: {zustand: bereit|hoeren|denken|sprechen, text?}). */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const ZUSTAND = { bereit: "Bereit", hoeren: "Ich höre …", denken: "Denke nach …", sprechen: "Spreche …" };

  // Where the orb belongs: the stage element of the Zentrale (app/zentrale.css), in page coordinates, so that it does
  // not move while a narrow page scrolls. Used by orb.js, buehne.js and bots-umlauf.js.
  J.buehne = function () {
    const e = document.querySelector("body.zentrale > .buehne"), r = e && e.getBoundingClientRect();
    if (!r || !r.width || !r.height) return { x: innerWidth / 2, y: innerHeight * 0.47, breite: innerWidth, hoehe: innerHeight };
    return { x: r.left + scrollX + r.width / 2, y: r.top + scrollY + r.height / 2, breite: r.width, hoehe: r.height };
  };

  J.toast = function (text, fehler, ms) {
    const t = J.el("div", { class: "toast" + (fehler ? " fehler" : ""), role: "status" }, text);
    document.body.appendChild(t);
    setTimeout(() => t.remove(), ms || 3500);
  };
  J.zustand = function (zustand, text) {
    window.dispatchEvent(new CustomEvent("jarvis-zustand", { detail: { zustand, text } }));
  };

  // Aussehen aus den Einstellungen: Grundfarbe, Farbschema, Bewegung. Auch die Einstellungsseite nutzt das.
  J.aussehen = function (w) {
    J.akzent(w.akzentfarbe);
    const html = document.documentElement;
    const dunkelSystem = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches;
    html.dataset.schema = w.farbschema === "auto" ? (dunkelSystem ? "dunkel" : "hell") : (w.farbschema || "dunkel");
    html.dataset.bewegung = w.bewegung || "voll";
    window.dispatchEvent(new CustomEvent("jarvis-akzent"));
  };

  const ANBIETER = { ollama: "Ollama", openai: "ChatGPT", gemini: "Gemini", openrouter: "OpenRouter", claude: "Claude" };
  const UMSCHALTEN = "__umschalten";    // the entry that switches between favourites and all models
  let modelle = null, alleZeigen = false;

  // What the model list in the header shows, from /api/ki/modelle: only the favourites, or every model if asked for
  // (or if there are no favourites). Pure, so it can be tested without a browser (tests/modellwahl.js).
  J.modellEintraege = function (r, alle) {
    const favoriten = r.favoriten || [], aktuell = r.anbieter + "|" + (r.modell || "");
    let gruppen;
    if (favoriten.length && !alle) {
      // "orte" judges a provider by the current settings. A favourite that brings its own local server address (the
      // model of the KI-Schalter) is local whatever that address is right now.
      const lokal = (f) => /^http:\/\/127\.0\.0\.1[:/]/.test((f.werte || {}).openai_url || "") || r.orte[f.anbieter] !== "cloud";
      gruppen = [["Lokal", favoriten.filter(lokal)], ["Cloud", favoriten.filter((f) => !lokal(f))]]
        .filter(([, liste]) => liste.length)
        .map(([titel, liste]) => ({ titel, eintraege: liste.map((f) => ({ wert: f.anbieter + "|" + f.modell,
          text: f.name + (f.verfuegbar ? "" : " – " + f.grund), tipp: f.modell, gesperrt: !f.verfuegbar })) }));
    } else {
      gruppen = Object.keys(ANBIETER).filter((a) => r.liste[a]).map((a) => {
        const info = r.liste[a];
        return { titel: ANBIETER[a] + (r.orte[a] === "cloud" ? " (Cloud)" : " (lokal)"), eintraege: info.ok
          ? info.modelle.map((m) => ({ wert: a + "|" + m, text: m }))
          : [{ wert: "", text: "– " + (info.fehler || "nicht verfügbar").slice(0, 60), gesperrt: true }] };
      });
    }
    const da = gruppen.some((g) => g.eintraege.some((e) => e.wert === aktuell));
    return {
      gruppen,
      gewaehlt: da ? aktuell : "",
      zusatz: da ? "" : r.modell || "automatisch",        // the current model, if the list does not have it
      schalter: favoriten.length ? (alle ? "Nur Favoriten anzeigen" : "Alle Modelle anzeigen") : "",
    };
  };

  // ------------------------------------------------------------------ who thinks, who speaks (header, #kopf-wer)
  // The model chosen in the header always answers; the voice only reads out. The one exception is the setting
  // "Gemini denkt selbst" of plugin geminilive during Live calls, and that is shown plainly. Pure (tests/kopfstatus.js).
  J.werAnzeige = function (l) {
    if (!l.gehirn) return { text: "", titel: "", art: "" };
    const mund = l.mund ? l.mund + " spricht" : "stumm";
    if (l.wach === "laedt") {                                // the local model wakes up (app/wach.js)
      return { text: l.gehirn + " lädt … · " + mund, art: "laedt",
        titel: l.gehirn + " hat geschlafen und lädt gerade wieder in die Grafikkarte. Deine Frage wartet und wird gleich beantwortet." };
    }
    if (l.wach === "bereit") return { text: l.gehirn + " bereit · " + mund, art: "bereit", titel: l.gehirn + " ist wach." };
    if (l.kette) {                                          // the chain thinks with its own model (module kette)
      return { text: l.kette + " denkt · " + mund, art: "kette",
        titel: "Kette (günstig): Whisper auf diesem PC hört, " + l.kette + " denkt, " + (l.mund || "die Stimme") + " spricht. "
          + "Geschriebene Nachrichten beantwortet " + l.gehirn + "." };
    }
    if (l.selbst) {
      return { text: "Gemini Live denkt · " + mund, art: "selbst",
        titel: "Im Sprachgespräch antwortet Gemini Live selbst (Einstellung „Gemini denkt selbst“), nicht " + l.gehirn
          + ". Geschriebene Nachrichten beantwortet " + l.gehirn + "." };
    }
    return { text: l.gehirn + " denkt · " + mund, art: "",
      titel: "Jede Antwort kommt von " + l.gehirn + ", geschrieben wie gesprochen." + (l.mund ? " " + l.mund + " liest sie nur vor." : "")
        + (l.gerufen ? " Diese Stimme hast du gerufen; nach zwei Minuten Pause gilt wieder die Stimme aus der Liste." : "") };
  };
  // The name of the model in use: its favourite's name, else the model itself
  J.gehirnName = function (r) {
    if (!r) return "";
    const f = (r.favoriten || []).find((x) => x.anbieter === r.anbieter && x.modell === r.modell);
    return (f && f.name) || r.modell || "";
  };
  const wer = { gehirn: "", mund: "", selbst: false, zuruf: "", wach: "", kette: "" };
  window.addEventListener("jarvis-gehirn-wach", (e) => { wer.wach = (e.detail || {}).zustand || ""; werZeigen(); });
  // a voice called by name (kern/chat.js) speaks instead of the chosen one until the conversation pauses
  window.addEventListener("jarvis-stimme-zuruf", (e) => {
    const s = (e.detail || {}).stimme;
    wer.zuruf = s === "jette" ? "Jette" : s === "anton" ? "Anton" : s === "flash" ? "Gemini Flash" : "";
    werZeigen();
  });
  function werZeigen() {
    const feld = $("kopf-wer");
    if (!feld) return;
    const a = J.werAnzeige(wer.zuruf ? Object.assign({}, wer, { mund: wer.zuruf, selbst: false, gerufen: true }) : wer);
    feld.textContent = a.text; feld.title = a.titel; feld.dataset.art = a.art;
  }

  function zeichnen() {
    const sel = $("modellwahl"), l = J.modellEintraege(modelle, alleZeigen);
    wer.gehirn = J.gehirnName(modelle); werZeigen();
    if (!sel) return;
    sel.replaceChildren();
    if (l.zusatz) sel.appendChild(J.el("option", { value: "" }, l.zusatz));
    for (const g of l.gruppen) {
      const gruppe = J.el("optgroup", { label: g.titel });
      for (const e of g.eintraege) gruppe.appendChild(J.el("option", { value: e.wert, disabled: !!e.gesperrt, title: e.tipp || "" }, e.text));
      sel.appendChild(gruppe);
    }
    if (l.schalter) sel.appendChild(J.el("option", { value: UMSCHALTEN }, l.schalter));
    sel.value = l.gewaehlt;
  }

  async function modelleLaden() {
    if (!$("modellwahl")) return;
    const r = await J.api("/api/ki/modelle");
    if (!r.ok) return;
    modelle = r;
    zeichnen();
  }

  // The voice list next to the model list: which voice Jarvis speaks with. Every entry writes existing settings:
  // "stimme" (with "phonon_stimme"; "gemini" speaks with the voice set as "gemini_tts_stimme"), "sprachmodus" (plugin
  // geminilive: a Live call or the classic path for the microphone button) and "ersatz_stimme_lokal" (module hoeren).
  // live: the status of the plugin, or null without it. Pure, so it can be tested without a browser
  // (tests/stimmwahl.js).
  const ANDERE_STIMME = { elevenlabs: "ElevenLabs", piper: "Piper (lokal)", gemini: "Gemini Flash", aus: "Stimme aus" };
  J.stimmEintraege = function (w, live) {
    const plugin = "sprachmodus" in w;                      // plugin geminilive is on
    const alt = !("ersatz_stimme_lokal" in w);              // a server that was started before that setting existed
    const eintraege = [];
    if (plugin && live) {
      // a real conversation: Gemini Live hears, thinks and speaks itself (commands through Jarvis' tools)
      eintraege.push({ wert: "live", mund: w.geminilive_stimme, text: "Gemini Live · Gespräch (" + w.geminilive_stimme + ")" + (live.bereit ? "" : " – nicht verfügbar"),
        gesperrt: !live.bereit, tipp: live.grund || "Hört, denkt und spricht selbst, mit Jarvis' Werkzeugen und Befehlen; Rückfall: Phonon Anton",
        werte: { sprachmodus: "gemini_live", geminilive_selbst_denken: true, stimme: "phonon", phonon_stimme: "anton" } });
    }
    if (plugin && live && "gemini_tts_stimme" in w && "kette_modell" in w) {
      // the cheaper conversation: Whisper on this PC hears, the chain's text model thinks, Gemini Flash speaks
      const modell = w.kette_modell || "Modell im Kopf";
      eintraege.push({ wert: "kette", mund: "Gemini Flash " + w.gemini_tts_stimme, kette: modell,
        text: "Kette (günstig) · " + modell + " + Flash " + w.gemini_tts_stimme + (live.bereit ? "" : " – nicht verfügbar"),
        gesperrt: !live.bereit, tipp: live.grund || "Gespräch aus Bausteinen: Whisper hört lokal, " + modell
          + " denkt, Gemini Flash spricht. Reinreden unterbricht. Rückfall der Stimme: Phonon",
        werte: { sprachmodus: "kette", stimme: "gemini" } });
    }
    for (const [id, name] of [["anton", "Anton"], ["jette", "Jette"]]) {
      eintraege.push({ wert: id, mund: name, text: "Phonon · " + name, tipp: "Stimme auf diesem PC",
        werte: { stimme: "phonon", phonon_stimme: id } });
    }
    const flash = "gemini_tts_stimme" in w;                 // not on a server started before this voice existed
    if (flash) {
      eintraege.push({ wert: "gemini", mund: "Gemini Flash " + w.gemini_tts_stimme, gesperrt: !!w.strikt_lokal,
        text: "Gemini Flash · " + w.gemini_tts_stimme + (w.strikt_lokal ? " – nicht bei „Strikt lokal“" : ""),
        tipp: "Stimme aus der Cloud: der Antworttext geht an Google. Fällt sie aus, liest Phonon.",
        werte: { stimme: "gemini" } });
    }
    // such a server reads with the local voice instead of the browser voice while the fallback voice is on
    const nochNicht = alt && !!w.ersatz_an;
    eintraege.push({ wert: "browser", mund: "Browser-Stimme", text: "Browser" + (nochNicht ? " – erst nach Jarvis-Neustart" : ""),
      gesperrt: nochNicht, tipp: "Stimme des Browsers, als Notnagel", werte: { stimme: "browser" } });
    for (const e of eintraege) {
      if (plugin && e.wert !== "live" && e.wert !== "kette") e.werte.sprachmodus = "klassisch";
      if (!alt) e.werte.ersatz_stimme_lokal = e.wert !== "browser";
    }
    const lokalStattBrowser = !!w.ersatz_an && w.ersatz_stimme_lokal !== false;
    const gewaehlt = live && live.modus === "gemini_live" ? "live"
      : live && live.modus === "kette" && eintraege.some((e) => e.wert === "kette") ? "kette"
      : w.stimme === "phonon" ? w.phonon_stimme
      : w.stimme === "gemini" && flash ? "gemini"
      : w.stimme === "browser" && !lokalStattBrowser ? "browser" : "";
    const zusatz = gewaehlt ? "" : ANDERE_STIMME[w.stimme] || "lokal (Ersatz-Stimme)";
    const mund = gewaehlt ? eintraege.find((e) => e.wert === gewaehlt).mund : w.stimme === "aus" ? "" : zusatz;
    // "Gemini denkt selbst" only matters while Live is the voice
    return { eintraege, gewaehlt, zusatz, mund, selbst: gewaehlt === "live" && live.gehirn === "gemini",
      kette: gewaehlt === "kette" ? eintraege.find((e) => e.wert === "kette").kette : "" };
  };

  async function stimmwahl(werte) {
    const sel = $("stimmwahl");
    if (!sel) return;
    const status = "sprachmodus" in werte ? await J.api("/api/plugin/geminilive/status") : null;
    const l = J.stimmEintraege(werte, status && status.ok ? status : null);
    wer.mund = l.mund; wer.selbst = l.selbst; wer.kette = l.kette; werZeigen();
    sel.replaceChildren();
    if (l.zusatz) sel.appendChild(J.el("option", { value: "" }, l.zusatz));
    for (const e of l.eintraege) sel.appendChild(J.el("option", { value: e.wert, disabled: !!e.gesperrt, title: e.tipp }, e.text));
    sel.value = l.gewaehlt;
    sel.addEventListener("change", async () => {
      const e = l.eintraege.find((x) => x.wert === sel.value);
      if (!e) return;
      const r = await J.api("/api/einstellungen", { werte: e.werte });
      J.toast(r.ok ? "Stimme gewechselt: " + e.text : (r.fehler || "Fehler"), !r.ok);
      if (r.ok) location.reload();                          // the microphone button and the chat read the settings once
      else sel.value = l.gewaehlt;
    });
  }

  // Jarvis switched the model itself (voice command or tool): update the list and the LOKAL/CLOUD mark without a
  // reload. During a Live call the mark belongs to the call and is set when it ends.
  let ortOffen = false;
  async function nachWechsel() {
    ortOffen = true;
    await modelleLaden();
    ortZeigen();
  }
  function ortZeigen() {
    const o = $("ort");
    if (!ortOffen || !modelle || !o || (J.mikroErsatz && J.mikroErsatz.laeuft())) return;
    ortOffen = false;
    const cloud = modelle.orte[modelle.anbieter] === "cloud";
    o.textContent = cloud ? "CLOUD" : "LOKAL";
    o.className = "abzeichen " + (cloud ? "cloud" : "lokal");
  }
  window.addEventListener("jarvis-werkzeug", (e) => {
    const name = (e.detail || {}).name;
    if (name === "modell_gewechselt") J.modellAbgleich();
    else if (name === "ki_modell_wechseln") setTimeout(() => J.modellAbgleich(), 1500);  // announced before the tool has run
  });
  window.addEventListener("jarvis-mikro", ortZeigen);

  // The one source of truth for the model are the settings of the server. They change in many places (voice command,
  // tool of a Live call, KI-Schalter, settings in another tab, room watcher, system watcher) and not every one of them
  // announces it, so the page keeps comparing what the list shows with the settings.
  const ABGLEICH_TAKT = 2000;
  let gleicht = false;
  J.modellAbgleich = async function () {
    if (gleicht || !$("modellwahl")) return;
    gleicht = true;
    try {
      if (!modelle) return await modelleLaden();
      const r = await J.api("/api/einstellungen"), w = r.ok && r.werte;
      if (w && (w.anbieter !== modelle.anbieter || (w.modell || "") !== (modelle.modell || ""))) {
        Object.assign(modelle, { anbieter: w.anbieter, modell: w.modell || "" });
        zeichnen();                 // at once: the lists below ask every provider and can take seconds
        nachWechsel();
      }
    } finally { gleicht = false; }
  };

  // The dock at the bottom opens and closes the conversations and the chat. The dot under an entry follows the window
  // itself, whoever opened or closed it (its close button, an approval card, plugins).
  function navigation() {
    if (!$("liste") || !$("schublade")) return;          // nur in der Zentrale
    const knoepfe = document.querySelectorAll(".dock button[data-ziel]");
    const offen = { gespraeche: () => !$("schublade").hidden, chat: () => !$("chat-panel").classList.contains("zu") };
    const punkte = () => knoepfe.forEach((b) => {
      const an = offen[b.dataset.ziel]();
      b.classList.toggle("offen", an);
      b.setAttribute("aria-pressed", String(an));
    });
    knoepfe.forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.ziel === "gespraeche") $("schublade").hidden = !$("schublade").hidden;
      else $("chat-panel").classList.toggle("zu");
      punkte();
    }));
    $("liste").addEventListener("click", (e) => { if (e.target.closest("button")) $("schublade").hidden = true; });
    const waechter = new MutationObserver(punkte);
    waechter.observe($("schublade"), { attributes: true, attributeFilter: ["hidden"] });
    waechter.observe($("chat-panel"), { attributes: true, attributeFilter: ["class"] });
    punkte();
  }

  // Plugins mit „zentrale“ in plugin.json (z. B. Gemini Live) ergänzen die Zentrale mit eigenen Skripten. Der Server
  // nennt nur die aktiver Plugins; geladen wird nur aus deren web/-Ordner, in der genannten Reihenfolge.
  async function pluginsLaden() {
    const r = await J.api("/api/plugins/zentrale");
    for (const src of (r.ok && r.skripte) || []) {
      if (!/^\/plugins\/[a-z][a-z0-9_]{1,30}\/web\/[A-Za-z0-9_-]+\.js$/.test(src)) continue;
      const s = document.createElement("script");
      s.src = src; s.async = false;
      document.head.appendChild(s);
    }
  }

  // The page below the header starts under its real height.
  function kopfzeile() {
    const kopf = document.querySelector("body.zentrale > .oben");
    if (!kopf) return;
    const anpassen = () => document.body.style.setProperty("--kopf", kopf.offsetHeight + "px");
    new ResizeObserver(anpassen).observe(kopf);
    anpassen();
  }

  // ------------------------------------------------------------------ status in the header
  // Is Jarvis there, and is he listening? Pure (tests/kopfstatus.js). l is what the page knows right now: da (the
  // server answers), zustand and text (event "jarvis-zustand"), anruf and stumm (Live call), hoert (the classic
  // microphone is open), wort (its wake word, if it only waits for that), weckwort ("Hey Jarvis" is listened for),
  // gesperrt (microphone blocked), hinweis (what the wake word of the plugin says about itself).
  // art picks the colour: ruhe, wach (waiting for a wake word), hoeren, denken, sprechen, fehler.
  J.statusAnzeige = function (l) {
    const anzeige = (art, text, titel) => ({ art, text, titel: titel || text });
    const wartet = (wort) => anzeige("wach", "Hört auf „" + wort + "“", "Das Mikrofon ist offen und wartet auf das Weckwort.");
    if (!l.da) return anzeige("fehler", "Offline", "Jarvis ist nicht erreichbar. Läuft das schwarze Fenster noch?");
    if (l.zustand === "sprechen") return anzeige("sprechen", "Spricht", l.text);
    if (l.zustand === "denken") return anzeige("denken", "Denkt", l.text);
    if (l.anruf && l.stumm) return anzeige("ruhe", "Mikrofon stumm", "Live läuft, Jarvis hört dich gerade nicht.");
    if (l.zustand === "hoeren") return anzeige("hoeren", "Hört zu", l.text);
    if (l.gesperrt) return anzeige("fehler", "Mikrofon blockiert", "Mikrofon links in der Adresszeile erlauben.");
    if (l.anruf) return anzeige("hoeren", "Hört zu", l.text);
    if (l.hoert) return l.wort ? wartet(l.wort) : anzeige("hoeren", "Hört zu");
    if (l.weckwort) return wartet("Hey Jarvis");
    return anzeige("ruhe", "Bereit", l.hinweis);
  };

  // Live call, wake word and classic microphone are only read, never steered. Plugin geminilive does not announce every
  // change (its wake word shows it only on its chip below the orb), so the page looks twice a second.
  const BLICK_TAKT = 500, DA_TAKT = 5000;
  const stand = { da: true, zustand: "bereit", text: "", gesperrt: false, werte: {} };
  function lage() {
    const L = window.JarvisLive, anruf = !!(L && L.aktiv()), w = stand.werte;
    // not an element of the page itself: plugins/geminilive/web/weckwort.js adds it, if the plugin is on
    const chip = document.getElementById("live-weck"), sichtbar = !!chip && !chip.hidden;
    return {
      da: stand.da, zustand: stand.zustand, text: stand.text, anruf, stumm: anruf && !!L.stumm(),
      hoert: !!(J.klassisch && J.klassisch.hoert()),
      wort: w.mikro === "immer" && w.weckwort_an ? w.weckwort || "Jarvis" : "",
      weckwort: sichtbar && chip.classList.contains("hoert"),
      gesperrt: stand.gesperrt || (sichtbar && chip.classList.contains("fehler") && chip.title.startsWith("Mikrofon blockiert")),
      hinweis: sichtbar ? chip.title : "",
    };
  }
  function standZeigen() {
    const feld = $("kopf-status");
    if (!feld) return;
    const a = J.statusAnzeige(lage()), text = feld.querySelector("span");
    if (feld.dataset.art !== a.art) feld.dataset.art = a.art;
    if (text.textContent !== a.text) text.textContent = a.text;
    if (feld.title !== a.titel) feld.title = a.titel;
  }
  function standBeobachten(werte) {
    if (!$("kopf-status")) return;                       // nur in der Zentrale
    stand.werte = werte;
    if (navigator.permissions) {
      navigator.permissions.query({ name: "microphone" }).then((p) => {
        const lesen = () => { stand.gesperrt = p.state === "denied"; standZeigen(); };
        p.addEventListener("change", lesen);
        lesen();
      }).catch(() => { /* this browser does not tell */ });
    }
    setInterval(standZeigen, BLICK_TAKT);
    setInterval(async () => { stand.da = (await J.api("/api/status"))._status !== 0; standZeigen(); }, DA_TAKT);
    standZeigen();
  }

  let zustandText = null;               // the status line before an error flash
  window.addEventListener("jarvis-zustand", (e) => {
    const z = e.detail || {}, feld = $("zustand");
    if (z.zustand === "fehler") {                        // a short flash (app/buehne.js), then back
      if (!feld) return;
      if (zustandText === null) zustandText = feld.textContent;
      feld.textContent = z.text || "Fehler";
      setTimeout(() => { if (zustandText !== null) { feld.textContent = zustandText; zustandText = null; } }, 1400);
      return;
    }
    zustandText = null;
    if (feld) feld.textContent = z.text || ZUSTAND[z.zustand] || "";
    if (z.zustand !== "hoeren" && $("live")) $("live").textContent = "";
    stand.zustand = z.zustand;
    stand.text = z.text || "";
    standZeigen();
  });

  document.addEventListener("DOMContentLoaded", async () => {
    kopfzeile();
    if ($("chat-panel")) pluginsLaden();                 // nur in der Zentrale
    const ws = await J.api("/api/einstellungen");
    if (ws.werte) J.aussehen(ws.werte);
    navigation();
    modelleLaden();
    if ($("modellwahl")) setInterval(() => { if (!document.hidden) J.modellAbgleich(); }, ABGLEICH_TAKT);
    if (ws.werte) stimmwahl(ws.werte);
    standBeobachten(ws.werte || {});
    // Zentrale geöffnet: Modell im Hintergrund laden, damit die erste Antwort schnell kommt (Phase 6).
    if ($("modellwahl")) J.api("/api/ki/vorwaermen", {});
    if ($("modellwahl")) $("modellwahl").addEventListener("change", async (e) => {
      const wert = e.target.value;
      if (wert === UMSCHALTEN) {
        alleZeigen = !alleZeigen;
        zeichnen();
        try { e.target.showPicker(); } catch (x) { /* the user opens the list again */ }
        return;
      }
      const [anbieter, ...rest] = wert.split("|");
      if (!anbieter) return;
      const fav = (modelle.favoriten || []).find((f) => f.anbieter + "|" + f.modell === wert);
      const r = await J.api("/api/einstellungen", { werte: fav ? fav.werte : { anbieter, modell: rest.join("|") } });
      J.toast(r.ok ? "KI gewechselt: " + (fav ? fav.name : rest.join("|")) : (r.fehler || "Fehler"), !r.ok);
      if (r.ok) location.reload();
    });
    // Als App installierbar (Handy über den HTTPS-Zugang). Am PC (http://localhost) braucht es das nicht.
    if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("/sw.js").catch(() => { /* ohne gültiges Zertifikat nicht möglich */ });
    if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => ws.werte && J.aussehen(ws.werte));
  });
})();
