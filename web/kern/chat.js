/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Chat-Ansicht: Gespräche laden, Nachricht senden, Antwort als Strom anzeigen.
   Alles Text per textContent, nichts als HTML. */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  let gespraech = null, laeuft = false, werte = {}, fuell = { an: false, saetze: {} }, fuellZaehler = 0, fuellGesagt = new Set(), antwortDa = false;
  let ersatzStimme = false;             // offline fallback voice: a local voice speaks instead of the browser voice
  // Voice by call ("Jette, ..."): this Phonon voice reads until nobody has said anything for ZURUF_MS
  const ZURUF_MS = 120000;
  let zurufWer = null, zurufUhr = 0;
  function zuruf(stimme) {
    clearTimeout(zurufUhr);
    zurufWer = stimme === "anton" || stimme === "jette" || stimme === "flash" ? stimme : null;
    if (zurufWer) zurufUhr = setTimeout(() => zuruf(null), ZURUF_MS);
    window.dispatchEvent(new CustomEvent("jarvis-stimme-zuruf", { detail: { stimme: zurufWer } }));
  }
  const zurufStimme = () => (zurufWer !== "flash" && zurufWer) || undefined;       // a called Phonon voice
  // Does Gemini Flash (kern/stimme-gemini.js) read the answers: chosen, or called by name?
  const mitGemini = () => !!J.geminiTon && !botStimme && (zurufWer === "flash" || (!zurufWer && werte.stimme === "gemini"));
  // Which voice reads the answer out, in words for the model ("Mit welcher Stimme sprichst du?")
  const gross = (t) => (t ? t[0].toUpperCase() + t.slice(1) : "");
  function mundName() {
    if (live()) return "Gemini Live, Stimme " + ((window.JarvisLive.stimme && window.JarvisLive.stimme()) || "von Google");
    if (mitGemini()) return "Gemini Flash TTS, Stimme " + (werte.gemini_tts_stimme || "Charon") + (zurufWer ? " (auf Zuruf)" : "");
    if (zurufWer) return "Phonon, Stimme " + gross(zurufWer) + " (auf Zuruf)";
    if (werte.stimme === "phonon") return "Phonon, Stimme " + gross(werte.phonon_stimme || "anton");
    return { browser: "Stimme des Browsers", piper: "Piper", elevenlabs: "ElevenLabs", aus: "keine, die Stimme ist aus" }[werte.stimme] || "";
  }

  // During a Live call (plugin geminilive) the classic chat stays silent and leaves the state display to the call.
  const live = () => !!(window.JarvisLive && window.JarvisLive.aktiv());

  // Another voice standing in for the chosen one (the browser voice only as the last resort), always with the reason
  // in the console and (Zentrale with plugin geminilive) in daten/logs/weckwort.log
  function notnagel(grund, wer) {
    console.warn((wer || "Browser-Stimme") + " als Notnagel: " + grund);
    if (window.JarvisWeckLog) window.JarvisWeckLog.log("stimme.notnagel", { grund, stimme: werte.stimme || "" });
  }

  // Füllsätze: nur zu echten Arbeitsschritten, höchstens 4 je Antwort, keine Wiederholung, nie während Jarvis antwortet
  function fuellsatz(art) {
    if (!fuell.an || werte.stimme === "aus" || antwortDa || fuellZaehler >= 4 || live() || mitGemini()) return;   // Flash: requests are scarce
    if ("speechSynthesis" in window && speechSynthesis.speaking) return;
    const liste = (fuell.saetze[art] || []).filter((x) => !fuellGesagt.has(x));
    if (!liste.length) return;
    const satz = liste[Math.floor(Math.random() * liste.length)];
    fuellGesagt.add(satz); fuellZaehler++;
    if ((werte.stimme === "elevenlabs" || mitPiper()) && !botStimme) return fuellsatzServer(art, (fuell.saetze[art] || []).indexOf(satz), satz);
    browserStimme(satz);
  }

  // Füllsatz mit der eingestellten Stimme (ElevenLabs/Piper). Der Server kennt den Text aus deiner Füllsatz-Liste,
  // der Browser schickt nur Art und Nummer. Kommt die Antwort vorher, wird der Füllsatz nicht mehr abgespielt.
  let fuellAudio = null;
  async function fuellsatzServer(art, nr, satz) {
    const meinNr = Sprecher.nr;
    try {
      const r = await fetch("/api/stimme", { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
        body: JSON.stringify({ fuellsatz: art, nr, ersatz: ersatzWunsch(), phonon_stimme: zurufStimme() }) });
      if (!r.ok) throw new Error(String(r.status));
      const blob = await r.blob();
      if (antwortDa || meinNr !== Sprecher.nr || live()) return;     // zu spät: die Antwort läuft schon
      if (fuellAudio) fuellAudio.pause();
      fuellAudio = new Audio(URL.createObjectURL(blob)); fuellAudio.volume = werte.lautstaerke ?? 1;
      fuellAudio.play().catch(() => { /* Autoplay gesperrt: dann eben still */ });
    } catch (x) {
      if (!antwortDa) { notnagel("Füllsatz: " + (x.message || x)); browserStimme(satz); }      // ElevenLabs/Piper nicht erreichbar
    }
  }
  function fuellsatzStoppen() { if (fuellAudio) { fuellAudio.pause(); fuellAudio = null; } }

  function blase(rolle, text, info) {
    const b = J.el("div", { class: "nachricht " + rolle });
    const t = J.el("span", {}, text || "");
    b.appendChild(t);
    if (info) b.appendChild(J.el("small", {}, info));
    $("nachrichten").appendChild(b);
    $("nachrichten").scrollTop = $("nachrichten").scrollHeight;
    return t;
  }

  function hinweis(text, fehler, symbol) {
    const h = J.el("div", { class: "hinweis" + (fehler ? " fehler" : "") });
    if (symbol) h.appendChild(J.icon(symbol));
    h.appendChild(document.createTextNode(text));
    $("nachrichten").appendChild(h);
    $("nachrichten").scrollTop = $("nachrichten").scrollHeight;
    return h;
  }

  // Aktionen, die der Server erkannt hat, führt der Browser aus. Bei „freigabe“ kommt die Karte zurück.
  function aktion(e) {
    if (e.typ === "gedaechtnis") hinweis("Gedächtnis: " + (e.text || e.aktion));
    else if (e.typ === "timer") timer(e.sek, e.text);
    else if (e.typ === "webseite" && /^https?:\/\/[^\s@]+$/i.test(e.url || "")) {
      // Neuer Tab ohne Verbindung zurück zu Jarvis (noopener). Blockt der Browser das Fenster, bleibt der Link.
      const w = window.open(e.url, "_blank", "noopener,noreferrer");
      const box = J.el("div", { class: "hinweis" });
      box.append(w ? "Geöffnet: " : "Zum Öffnen klicken: ", J.el("a", { href: e.url, target: "_blank", rel: "noopener noreferrer" }, e.url));
      $("nachrichten").appendChild(box);
    } else if (e.typ === "wetter" && e.wetter && !e.wetter.fehler) hinweis("Wetter " + e.wetter.ort + ": " + e.wetter.temp + " °C, " + e.wetter.text);
    else if (e.typ === "ha") hinweis("Home Assistant: " + e.info, !e.ok);
    else if (e.typ === "pc") hinweis("PC · " + e.text + ": " + e.info, !e.ok);
    else if (e.typ === "freigabe") return freigabe(e);
    else if (e.typ === "bild" && /^\/api\/bilder\/datei\?name=[\w.]+$/.test(e.url || "")) {
      const fig = J.el("figure", { class: "bild" });
      fig.append(J.el("img", { src: e.url, alt: e.wunsch || "Bild", loading: "lazy" }), J.el("figcaption", {}, e.wunsch || e.name));
      $("nachrichten").appendChild(fig);
    }
    else if (e.typ === "faehigkeit") hinweis("Fähigkeit: " + e.name);
    else if (e.typ === "karte_flug") {
      const box = hinweis("Weltkarte: " + e.name, false, "welt");
      if (!e.offen) {
        // the open map flies by itself; otherwise open it. Without a click the browser may block that, then the link stays.
        window.open("/welt.html", "jarvis-welt");
        box.append(" · ", J.el("a", { href: "/welt.html", target: "jarvis-welt" }, "Weltkarte öffnen"));
      }
    }
    else if (e.typ === "fakten" && window.JarvisSinne) window.JarvisSinne.fakten(e);
    else if (e.typ === "diagramm" && window.JarvisSinne) window.JarvisSinne.diagramm(e);
    else if (e.typ === "freigabe_abgelehnt") hinweis("Ohne Mensch abgelehnt: " + e.text, true);
    else if (e.typ === "sehen_bot" && window.JarvisSinne) window.JarvisSinne.botSehen(e);
    else if (e.typ === "suche") {
      const box = J.el("div", { class: "hinweis" }); box.append(J.icon("suche"), e.text);
      for (const t of e.treffer || []) {
        if (!/^https?:\/\//i.test(t.url)) continue;
        box.append(" · ", J.el("a", { href: t.url, target: "_blank", rel: "noopener noreferrer" }, t.titel || t.url));
      }
      $("nachrichten").appendChild(box);
    }
  }

  // Mission: Schritte live als Karte. Stopp beendet den Agenten sofort (Not-Aus).
  let karte = null, schrittText = null;
  function mission(e) {
    const box = $("nachrichten");
    if (e.phase === "start") {
      karte = J.el("div", { class: "mission" });
      const kopf = J.el("div", { class: "zeile" });
      kopf.append(J.el("strong", {}, "Mission: " + e.auftrag), J.el("small", {}, (e.cloud ? "Cloud" : "lokal") + " · " + e.modell));
      const stopp = J.el("button", { type: "button", class: "knopf leer", "data-stopp": "1" }, "Stopp");
      stopp.addEventListener("click", () => { stopp.disabled = true; J.api("/api/missionen/stopp", { id: e.id }); });
      kopf.appendChild(stopp);
      karte.append(kopf, J.el("small", {}, "Werkzeuge: " + (e.werkzeuge.join(", ") || "keine") + " · höchstens " + e.grenzen.schritte + " Schritte"));
      box.appendChild(karte);
    } else if (!karte) {
      return;
    } else if (e.phase === "denken") {
      schrittText = J.el("div", { class: "schritt" }, "");
      schrittText.dataset.nr = e.nr;
      karte.appendChild(schrittText);
    } else if (e.phase === "text" && schrittText) {
      schrittText.textContent += e.text;
    } else if (e.phase === "gedanke" && schrittText) {
      schrittText.textContent = e.text;          // bereinigt: ohne Steuerzeile und ohne erfundenen Rest
    } else if (e.phase === "werkzeug") {
      karte.appendChild(J.mitIcon("div", { class: "werkzeug" }, "werkzeug", e.werkzeug + (e.kurz ? " (" + e.kurz + ")" : "")));
    } else if (e.phase === "ergebnis") {
      karte.appendChild(J.mitIcon("div", { class: "werkzeug " + (e.ok ? "ok" : "nein") }, e.ok ? "check" : "x", e.info));
    } else if (e.phase === "ende") {
      const st = { fertig: "erledigt", gestoppt: "gestoppt", grenze: "Grenze erreicht", fehler: "Fehler" }[e.status] || e.status;
      karte.appendChild(J.el("strong", {}, "Mission " + st + (e.dateien.length ? " · Dateien in daten/arbeit/" + e.ordner + ": " + e.dateien.join(", ") : "")));
      const s2 = karte.querySelector("[data-stopp]"); if (s2) s2.remove();
      if (e.status === "fertig") {
        const knopf = J.el("button", { type: "button", class: "knopf leer" }, "Als Fähigkeit speichern");
        knopf.addEventListener("click", async () => {
          const name = (window.prompt("Name der Fähigkeit (später im Chat: Fähigkeit: Name)") || "").trim();
          if (!name) return;
          const r = await J.api("/api/faehigkeiten", { mission: e.id, name });
          knopf.replaceWith(J.el("small", {}, r.ok ? "Gespeichert als Fähigkeit „" + name + "“" : (r.fehler || "Fehler")));
        });
        karte.appendChild(knopf);
      }
      karte = null; schrittText = null;
    }
    box.scrollTop = box.scrollHeight;
  }

  // Freigabe-Karte: Der Mensch entscheidet, nicht die KI. Beim Schreiben steht der vollständige Inhalt da.
  function freigabe(e) {
    const karte = J.el("div", { class: "freigabe" });
    karte.appendChild(J.el("strong", {}, "Jarvis möchte: " + e.text));
    if (e.grund) karte.appendChild(J.el("small", {}, e.grund));
    if (e.vorschau) karte.appendChild(J.el("pre", {}, e.vorschau));
    const zeile = J.el("div", { class: "zeile" });
    const ja = J.el("button", { type: "button", class: "knopf" }, "Erlauben");
    const nein = J.el("button", { type: "button", class: "knopf leer" }, "Ablehnen");
    const antwort = async (ok) => {
      ja.disabled = nein.disabled = true;
      const r = await J.api("/api/freigabe", { id: e.id, ok });
      zeile.replaceChildren(J.el("small", {}, r.ok ? (ok ? "Erlaubt" : "Abgelehnt") : "Zu spät, die Anfrage ist abgelaufen."));
    };
    ja.addEventListener("click", () => antwort(true));
    nein.addEventListener("click", () => antwort(false));
    zeile.append(ja, nein);
    karte.appendChild(zeile);
    $("nachrichten").appendChild(karte);
    $("nachrichten").scrollTop = $("nachrichten").scrollHeight;
    const panel = $("chat-panel");                       // a spoken question: the panel may be closed (Zentrale)
    if (panel) panel.classList.remove("zu");
    return karte;
  }

  // Vorlesen. Browser-Stimme: bei „Strikt lokal“ nur Stimmen, die der Browser als lokal meldet (sonst stumm).
  // ElevenLabs: der Server entscheidet, ob die Antwort dorthin darf; wenn nicht, liest die Browser-Stimme.
  const zustand = (z) => { if (J.zustand && !live()) J.zustand(z); };
  const vorlesenEnde = () => { zustand("bereit"); window.dispatchEvent(new CustomEvent("jarvis-vorlesen-ende")); };

  // Welche Browser-Stimme? Bei „Strikt lokal“ nur eine, die der Browser als lokal meldet (sonst null = stumm).
  let botStimme = null;              // Sprach-Bot: {sprache, stimme} nur für die laufende Antwort
  function stimmeWaehlen() {
    if (!("speechSynthesis" in window) || live()) return null;
    const stimmen = speechSynthesis.getVoices();
    if (botStimme) {
      const s = botStimme, klein = (s.stimme || "").toLowerCase(), basis = s.sprache.split("-")[0];
      const bv = (klein && stimmen.find((x) => x.name.toLowerCase().includes(klein))) || stimmen.find((x) => x.lang === s.sprache && x.localService)
        || stimmen.find((x) => x.lang === s.sprache) || stimmen.find((x) => (x.lang || "").startsWith(basis));
      if (werte.strikt_lokal && (!bv || !bv.localService)) return null;
      return bv || "standard";
    }
    const v = stimmen.find((x) => x.name === werte.browser_stimme) || stimmen.find((x) => x.lang === (werte.sprache || "de-DE") && x.localService);
    if (werte.strikt_lokal && (!v || !v.localService)) return null;
    return v || "standard";
  }
  // Does a local voice on this PC (Phonon or Piper, the server decides) read out? Either chosen as the voice, or as the
  // offline fallback instead of the browser voice. The names with "piper" below mean this local voice.
  // (With Gemini Flash chosen, it reads everything that must not or cannot go to Google.)
  const mitPiper = () => !!zurufWer || werte.stimme === "phonon" || werte.stimme === "piper" || werte.stimme === "gemini" || (ersatzStimme && werte.stimme === "browser");
  const ersatzWunsch = () => (ersatzStimme && werte.stimme !== "elevenlabs") || undefined;

  function aeusserung(text, v) {
    const u = new SpeechSynthesisUtterance(text);
    if (v && v !== "standard") u.voice = v;
    u.lang = (botStimme && botStimme.sprache) || werte.sprache || "de-DE"; u.rate = werte.tempo || 1; u.pitch = werte.tonhoehe || 1; u.volume = werte.lautstaerke ?? 1;
    return u;
  }

  function browserStimme(text, istAntwort) {
    if (istAntwort) fuellsatzStoppen();
    const v = stimmeWaehlen();
    if (!text || !v) {
      if (v === null && werte.strikt_lokal && text) hinweis("Strikt lokal: keine lokale Browser-Stimme gefunden, Jarvis bleibt stumm.");
      if (istAntwort) zustand("bereit");
      return;
    }
    const u = aeusserung(text, v);
    if (istAntwort) { u.onstart = () => zustand("sprechen"); u.onend = u.onerror = vorlesenEnde; }
    speechSynthesis.cancel(); speechSynthesis.speak(u);
  }

  // Satzweise vorlesen mit der Browser-Stimme, schon während die Antwort entsteht (Phase 6): Jeder fertige Satz
  // geht sofort in die Warteschlange des Browsers. Abkürzungen („z. B.“) und Zahlen („1. Mai“) trennen nicht.
  const ABK = new Set(["z", "b", "bzw", "ca", "usw", "etc", "dr", "nr", "st", "vgl", "d", "h", "u", "a", "o", "s", "ggf", "inkl", "evtl", "mio", "mrd", "bspw", "str", "jh", "prof", "hr", "fr", "tel", "abs", "bzgl"]);
  function satzEnden(text) {
    const enden = [];
    for (const m of text.matchAll(/[.!?…:;]+["'»)\]]*\s|\n/g)) {
      const wort = text.slice(0, m.index).split(/\s/).pop() || "";
      if (m[0] !== "\n" && (/\d$/.test(wort) || ABK.has(wort.replace(/^\(/, "").toLowerCase().split(".").pop()))) continue;
      enden.push(m.index + m[0].length);
    }
    return enden;
  }
  const satzGrenze = (text) => satzEnden(text).pop() || 0;
  function inSaetze(text) {
    const grenzen = [0, ...satzEnden(text), text.length];
    return grenzen.slice(1).map((e, i) => text.slice(grenzen[i], e).trim()).filter(Boolean);
  }

  // Piper, sentence by sentence: one sentence is synthesised after the other (ahead of the playback), played in order.
  // A new Sprecher.nr drops everything that is still queued.
  let laden = Promise.resolve(), spielen = Promise.resolve(), serverAudio = null;
  async function piperHolen(text) {
    const r = await fetch("/api/stimme", { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
      body: JSON.stringify({ text, ersatz: ersatzStimme || undefined, phonon_stimme: zurufStimme() }) });
    if (r.status === 400) return false;                 // nothing to say (e.g. only a code block)
    return r.ok ? r.blob() : null;
  }
  function abspielen(blob, nr) {
    return new Promise((fertig) => {
      const audio = serverAudio = new Audio(URL.createObjectURL(blob)); audio.volume = werte.lautstaerke ?? 1;
      audio.onplay = () => { if (nr === Sprecher.nr) zustand("sprechen"); };
      audio.onended = audio.onerror = audio.onpause = fertig;
      audio.play().catch(fertig);
    });
  }
  function browserSatz(text) {                          // Piper failed: the browser voice, if one is allowed
    const v = stimmeWaehlen();
    if (!v) return Promise.resolve();
    return new Promise((fertig) => { const u = aeusserung(text, v); u.onend = u.onerror = fertig; speechSynthesis.speak(u); });
  }
  function piperSagen(text, nr) {
    const geladen = laden = laden.then(() => (nr === Sprecher.nr ? piperHolen(text) : false)).catch(() => null);
    spielen = spielen.then(async () => {
      const blob = await geladen;
      if (nr !== Sprecher.nr || live() || blob === false) return;
      if (!blob) notnagel("lokale Stimme hat diesen Satz nicht geliefert");
      await (blob ? abspielen(blob, nr) : browserSatz(text));
    }).catch(() => { /* one sentence stays silent, the next one follows */ });
    return spielen;
  }
  function verstummen() {
    laden = spielen = Promise.resolve();
    fuellsatzStoppen();
    clearTimeout(Sprecher.uhr);
    if (J.geminiTon) J.geminiTon.stop();
    if (window.JarvisLive && window.JarvisLive.ansageStopp) window.JarvisLive.ansageStopp();
    if (serverAudio) serverAudio.pause();
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  }

  // Gemini Flash: one request per piece; it is asked at once and played when the pieces before it are over. If it
  // fails (limit, no internet, private text), the local voice reads the piece and nur() makes it read the rest too.
  const VORRAT = 2;                     // s: with less than this left to hear, the sentences that wait are asked for
  const HAEPPCHEN = 600;                // characters per request at most (a longer single sentence stays whole)
  function haeppchen(text) {
    const teile = [];
    for (const satz of inSaetze(text)) {
      if (teile.length && teile[teile.length - 1].length + satz.length < HAEPPCHEN) teile[teile.length - 1] += " " + satz;
      else teile.push(satz);
    }
    return teile;
  }
  function flashSagen(text, nr, lokal, nur) {
    const t = lokal ? null : J.geminiTon.teil(text, zurufWer === "flash");
    const vorab = lokal ? piperHolen(text).catch(() => null) : null;
    const fertig = spielen = spielen.then(async () => {
      if (nr !== Sprecher.nr || live()) return;
      if (t) {
        const r = await t.spielen(werte.lautstaerke ?? 1, () => { if (nr === Sprecher.nr) zustand("sprechen"); });
        if (r.ok || nr !== Sprecher.nr) return;
        if (nur) nur();
        notnagel("Gemini Flash: " + r.fehler, "lokale Stimme");
        if (r.gehoert) return;          // part of it was heard: not again from the start
      }
      const blob = await (vorab || piperHolen(text).catch(() => null));
      if (nr !== Sprecher.nr || blob === false) return;
      if (!blob) notnagel("lokale Stimme hat diesen Satz nicht geliefert");
      await (blob ? abspielen(blob, nr) : browserSatz(text));
    }).catch(() => { /* this piece stays silent, the next one follows */ });
    return { teil: t, fertig };
  }
  async function flashAnsage(text) {
    Sprecher.nr++; Sprecher.aktiv = false; verstummen();
    const nr = Sprecher.nr;
    zustand("sprechen");                                // at once, so the microphone does not hear it
    await flashSagen(text, nr, false).fertig;
    if (nr === Sprecher.nr) vorlesenEnde();
  }

  // A whole text at once (announcements, answers about a photo or from Twitch): the local voice if it is chosen or
  // stands in, and the event "jarvis-vorlesen-ende" at the end either way.
  async function ansagen(text, perPiper) {
    if (!perPiper && !mitPiper()) return browserStimme(text, true);
    if (!text || live()) return;
    Sprecher.nr++; Sprecher.aktiv = false; verstummen();
    const nr = Sprecher.nr;
    zustand("sprechen");                                // at once, so the microphone does not hear it
    let letzter = Promise.resolve();
    for (const satz of inSaetze(text)) letzter = piperSagen(satz, nr);
    await letzter;
    if (nr === Sprecher.nr) vorlesenEnde();
  }
  // An announcement in Gemini's voice, without a call (live-kern.js). false: it was not heard, another voice has to.
  async function geminiSagen(text) {
    Sprecher.nr++; Sprecher.aktiv = false; verstummen();
    const nr = Sprecher.nr;
    zustand("sprechen");                                // at once, so the microphone does not hear it
    const gesagt = await window.JarvisLive.ansage(text);
    if (nr !== Sprecher.nr) return true;                // something else is being said by now
    if (gesagt) vorlesenEnde();
    return gesagt;
  }

  const Sprecher = {
    nr: 0, aktiv: false, puffer: "", gesprochen: 0, offen: 0, fertig: false, stimme: null, piper: false, unterbrochen: false,
    gemini: false, geminiAus: false, warte: "", letzter: null, uhr: 0,
    start() {
      this.nr++; this.puffer = ""; this.gesprochen = 0; this.offen = 0; this.fertig = false; this.unterbrochen = false;
      this.geminiAus = false; this.warte = ""; this.letzter = null; clearTimeout(this.uhr);
      const satzweise = werte.satzweise !== false;
      this.gemini = mitGemini() && !live();
      this.piper = !this.gemini && satzweise && mitPiper() && !botStimme && !live();
      this.stimme = !this.gemini && !this.piper && satzweise && werte.stimme === "browser" ? stimmeWaehlen() : null;
      this.aktiv = this.gemini || this.piper || !!this.stimme;
      if (this.aktiv) verstummen();
    },
    // Gemini Flash: the first sentence at once, what follows in as few requests as possible (Google limits them per
    // minute) but early enough that there is no pause
    nachlegen(alles) {
      clearTimeout(this.uhr);
      if (!this.warte || this.unterbrochen) return;
      const satzweise = werte.satzweise !== false, l = this.letzter;
      if (!alles && !(satzweise && (!l || (l.geladen() && l.rest() < VORRAT)))) {
        const nr = this.nr;
        if (satzweise) this.uhr = setTimeout(() => { if (nr === this.nr) this.nachlegen(); }, 200);
        return;
      }
      const text = this.warte; this.warte = "";
      for (const stueck of haeppchen(text)) {
        const nr = this.nr;
        this.offen++;
        const x = flashSagen(stueck, nr, this.geminiAus, () => { if (nr === this.nr) this.geminiAus = true; });
        this.letzter = x.teil;
        x.fertig.then(() => { if (nr !== this.nr) return; this.offen--; if (this.offen <= 0 && this.fertig) vorlesenEnde(); });
      }
    },
    delta(t) {
      if (!this.aktiv || this.unterbrochen) return;
      this.puffer += t;
      const rest = this.puffer.slice(this.gesprochen), g = satzGrenze(rest);
      if (g > 0) { this.gesprochen += g; this.sagen(rest.slice(0, g)); }
    },
    sagen(text) {
      text = text.trim();
      if (!text) return;
      fuellsatzStoppen();
      if (this.gemini) { this.warte += (this.warte ? " " : "") + text; this.nachlegen(); return; }
      const nr = this.nr;
      const gesagt = () => { if (nr !== this.nr) return; this.offen--; if (this.offen <= 0 && this.fertig) vorlesenEnde(); };
      this.offen++;
      if (this.piper) { piperSagen(text, nr).then(gesagt); return; }
      const u = aeusserung(text, this.stimme);
      u.onstart = () => { if (nr === this.nr) zustand("sprechen"); };
      u.onend = u.onerror = gesagt;
      speechSynthesis.speak(u);
    },
    ende(text) {
      if (this.unterbrochen) { vorlesenEnde(); return; }
      // Den Rest sprechen. Endtext und Strom stimmen normalerweise überein; wenn nicht, nur den Rest des Stroms.
      const quelle = text && text.startsWith(this.puffer.slice(0, this.gesprochen)) ? text : this.puffer;
      this.sagen(quelle.slice(this.gesprochen));
      if (this.gemini) this.nachlegen(true);
      this.gesprochen = quelle.length; this.fertig = true;
      if (this.offen <= 0) vorlesenEnde();
    },
  };

  // Server-Stimmen (Piper lokal, ElevenLabs Cloud) satzweise: Teil 0 holen und abspielen, Teil 1 schon laden …
  async function serverStimme(index) {
    fuellsatzStoppen();
    const holen = (teil) => fetch("/api/stimme", { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
      body: JSON.stringify({ gespraech, nachricht: index, teil, ersatz: ersatzWunsch(), phonon_stimme: zurufStimme() }) }).then(async (r) => (r.ok ? { blob: await r.blob(), teile: +(r.headers.get("X-Jarvis-Teile") || 1) } : null));
    const nr = ++Sprecher.nr;
    let jetzt = await holen(0).catch(() => null);
    if (!jetzt) return false;
    const anzahl = Math.min(jetzt.teile, 200);
    for (let i = 0; i < anzahl && jetzt && nr === Sprecher.nr; i++) {
      const naechster = i + 1 < anzahl ? holen(i + 1).catch(() => null) : Promise.resolve(null);
      await new Promise((fertig) => {
        const audio = serverAudio = new Audio(URL.createObjectURL(jetzt.blob)); audio.volume = werte.lautstaerke ?? 1;
        audio.onplay = () => zustand("sprechen");
        audio.onended = audio.onerror = audio.onpause = fertig;
        if (nr !== Sprecher.nr) return fertig();
        audio.play().catch(fertig);
      });
      jetzt = await naechster;
    }
    if (nr === Sprecher.nr) vorlesenEnde();
    return true;
  }

  // The subtitle under the orb goes away a few seconds after Jarvis has finished speaking.
  let untertitelUhr = 0, beschaeftigt = false;
  function untertitelSpaeter() {
    clearTimeout(untertitelUhr);
    if (beschaeftigt) return;
    untertitelUhr = setTimeout(() => { const u = document.getElementById("untertitel"); if (u) u.textContent = ""; }, 4000);
  }
  window.addEventListener("jarvis-zustand", (e) => {
    const z = (e.detail || {}).zustand;
    beschaeftigt = z === "sprechen" || z === "denken";
    untertitelSpaeter();
  });

  async function vorlesen(text, index, fremd) {
    const u = document.getElementById("untertitel");
    if (u) u.textContent = text.length > 240 ? text.slice(0, 237) + " …" : text;
    untertitelSpaeter();
    if (live() || fremd) return;                       // fremd: the asking voice (Gemini Live) says it itself
    if (Sprecher.aktiv) { Sprecher.ende(text); return; }
    if (!text || (werte.stimme === "aus" && !zurufWer)) { vorlesenEnde(); return; }
    if (!botStimme && (werte.stimme === "elevenlabs" || mitPiper()) && gespraech && index !== undefined) {
      try { if (await serverStimme(index)) return; } catch (x) { /* weiter unten */ }
      if (ersatzStimme) return ansagen(text, true);     // e.g. ElevenLabs without internet
      notnagel("Server-Stimme (" + werte.stimme + ") hat die Antwort nicht geliefert");
    }
    browserStimme(text, true);
  }

  // Stops whatever is being read out right now (a Live call starts).
  function still() {
    Sprecher.nr++; Sprecher.aktiv = false;
    verstummen();
    const u = document.getElementById("untertitel");
    if (u) u.textContent = "";
  }

  // The user interrupts (microphone button, fist gesture): quiet now, the rest of a running answer stays unread.
  function unterbrechen() {
    Sprecher.nr++; Sprecher.unterbrochen = true;
    verstummen();
  }

  function timer(sek, text) {
    const bis = Date.now() + sek * 1000;
    const zeile = J.el("div", { class: "hinweis" });
    $("nachrichten").appendChild(zeile);
    const tick = () => {
      const rest = Math.max(0, Math.round((bis - Date.now()) / 1000));
      zeile.replaceChildren(J.icon("uhr"), text + " · noch " + Math.floor(rest / 60) + ":" + String(rest % 60).padStart(2, "0"));
      if (rest > 0) return setTimeout(tick, 1000);
      zeile.replaceChildren(J.icon("wecker"), text);
      zeile.classList.add("fehler");
      document.title = "Wecker: " + text;
      try { if (mitPiper()) ansagen(text); else browserStimme(text); } catch (x) { /* ohne Stimme */ }
    };
    tick();
  }

  function ort(cloud) {
    const o = $("ort");
    o.textContent = cloud ? "CLOUD" : "LOKAL";
    o.className = "abzeichen " + (cloud ? "cloud" : "lokal");
  }

  async function liste() {
    const r = await J.api("/api/chat/gespraeche");
    const nav = $("liste");
    nav.replaceChildren();
    for (const g of r.gespraeche || []) {
      const b = J.el("button", { type: "button", class: g.id === gespraech ? "aktiv" : "", title: g.titel }, g.titel || "Gespräch");
      b.addEventListener("click", () => oeffnen(g.id));
      nav.appendChild(b);
    }
  }

  async function oeffnen(id) {
    const r = await J.api("/api/chat/verlauf?id=" + encodeURIComponent(id));
    if (!r.ok) return hinweis(r.fehler || "Gespräch nicht gefunden", true);
    gespraech = id;
    $("nachrichten").replaceChildren();
    for (const m of r.gespraech.nachrichten) {
      const info = m.rolle === "assistant" ? [m.modell, m.ort === "cloud" ? "Cloud" : "lokal"].filter(Boolean).join(" · ") : (m.privat ? "privat, blieb lokal" : "");
      blase(m.rolle, m.text, info);
    }
    liste();
  }

  // opt.gesprochen: the message was spoken (the answer is kept short), opt.signal: aborts it. Resolves to
  // {text, fehler}: the final answer, or why there is none.
  let abbrecher = null;
  async function senden(text, opt) {
    opt = opt || {};
    // a spoken question of a chain conversation (app/kette.js): its model thinks, the server books it to the conversation
    const kette = () => (opt.gesprochen && !opt.fremd && J.kette && J.kette.id()) || null;
    if (zurufWer) zuruf(zurufWer);                      // still talking: the called voice stays
    if (laeuft) return { text: "", fehler: "Jarvis antwortet gerade noch." };
    laeuft = true; $("senden").disabled = true;
    const ergebnis = { text: "", fehler: "" };
    const abbruch = abbrecher = new AbortController();
    if (opt.signal) { if (opt.signal.aborted) abbruch.abort(); else opt.signal.addEventListener("abort", () => abbruch.abort()); }
    zustand("denken");
    blase("user", text);
    // the chosen model is waking up (app/wach.js): the question waits instead of failing or being cancelled
    if (window.JarvisWach) await window.JarvisWach.warten(abbruch.signal, opt.zwischen);
    let ziel = null;
    fuellZaehler = 0; antwortDa = false; botStimme = null;
    Sprecher.start();
    const fuellStart = setTimeout(() => fuellsatz("start"), 1200);
    let fertigGemeldet = false;
    try {
      const anfrage = () => fetch("/api/chat", {
        method: "POST", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
        body: JSON.stringify(Object.assign(gespraech ? { text, gespraech } : { text }, opt.gesprochen ? { gesprochen: true, mund: mundName() } : {},
          kette() ? { kette: kette() } : {})),
        signal: abbruch.signal,
      });
      let r = await anfrage();
      if (r.status === 404 && gespraech) {
        // the conversation is gone (deleted, or Jarvis restarted with "Chats speichern" off): go on in a new one
        console.warn("Gespräch " + gespraech + " nicht mehr da, neues Gespräch");
        gespraech = null;
        r = await anfrage();
      }
      if (!r.ok || !r.body) {
        const j = await r.json().catch(() => ({}));
        ergebnis.fehler = j.fehler || "Fehler " + r.status;
        hinweis(ergebnis.fehler, true); zustand("bereit"); return ergebnis;
      }
      const leser = r.body.getReader(), dek = new TextDecoder();
      let rest = "";
      for (;;) {
        const { value, done } = await leser.read();
        if (done) break;
        rest += dek.decode(value, { stream: true });
        let i;
        while ((i = rest.indexOf("\n")) >= 0) {
          const zeile = rest.slice(0, i); rest = rest.slice(i + 1);
          if (!zeile.trim()) continue;
          let e; try { e = JSON.parse(zeile); } catch (x) { continue; }
          if (e.t === "aktion" || (e.t === "mission" && e.phase === "werkzeug")) window.dispatchEvent(new CustomEvent("jarvis-werkzeug", { detail: { name: e.typ || e.werkzeug || "" } }));   // für die Oberflächen (kurzer Lichtimpuls)
          if (e.t === "gespraech") gespraech = e.id;
          else if (e.t === "zwischen") {                 // a tool takes a moment: say so (Live: Gemini reads it)
            hinweis(e.text || "", false, "werkzeug");
            if (opt.zwischen) opt.zwischen(e.text || "");
            else if (!live() && Sprecher.aktiv) Sprecher.sagen(e.text || "");
          }
          else if (e.t === "modell") { ort(e.cloud); $("modell").textContent = e.modell; }
          else if (e.t === "privat") { Sprecher.geminiAus = true; hinweis("Private Daten erkannt (" + e.gruende.join(", ") + "): Antwort kommt von der lokalen KI."); }   // and stays on this PC when read out
          else if (e.t === "delta") { if (J.kette) J.kette.marke("token"); antwortDa = true; clearTimeout(fuellStart); if (!ziel) ziel = blase("assistant", ""); ziel.textContent += e.text; $("nachrichten").scrollTop = $("nachrichten").scrollHeight; Sprecher.delta(e.text); }
          else if (e.t === "aktion") { if (e.typ === "suche") fuellsatz(e.treffer ? "treffer" : "suche"); aktion(e); }
          else if (e.t === "mission") { if (e.phase === "werkzeug") fuellsatz(e.werkzeug === "websuche" ? "suche" : "werkzeug"); mission(e); }
          if (e.t === "bot") window.dispatchEvent(new CustomEvent("jarvis-bot", { detail: { id: e.id, phase: e.phase, ok: e.ok } }));   // kreisende Bots
          if (e.t === "bot" && e.phase === "start" && e.sprache && /^[a-z]{2}-[A-Z]{2}$/.test(e.sprache)) {
            botStimme = { sprache: e.sprache, stimme: e.stimme || "" };
            if (Sprecher.aktiv || werte.stimme === "browser") { Sprecher.start(); }
          }
          if (e.t === "bot" && e.phase === "start" && (fuellsatz("bot") || true)) hinweis("Bot " + e.name + " arbeitet (" + (e.cloud ? "Cloud" : "lokal") + ", " + e.modell + ") …", false, "bot");
          else if (e.t === "bot" && e.phase === "ende") hinweis("Bot " + e.name + (e.ok ? " fertig" : " mit Fehler") + " nach " + e.dauer + " s", !e.ok, "bot");
          else if (e.t === "fehler") { ergebnis.fehler = e.text || "Fehler"; hinweis(e.text, true); fertigGemeldet = true; Sprecher.fertig = true; zustand("bereit"); }
          else if (e.t === "fertig") {
            if (J.kette) J.kette.marke("antwort");
            window.dispatchEvent(new CustomEvent("jarvis-fragerunde", { detail: { an: !!e.fragerunde } }));    // app/stimme.js
            ergebnis.text = e.text || ""; fertigGemeldet = true; vorlesen(e.text, e.index, opt.fremd);
          }
        }
      }
    } catch (x) {
      if (abbruch.signal.aborted) ergebnis.fehler = "abgebrochen";
      else { ergebnis.fehler = "Verbindung zum Server unterbrochen."; hinweis(ergebnis.fehler, true); }
    } finally {
      clearTimeout(fuellStart); antwortDa = true;
      if (!fertigGemeldet) zustand("bereit");
      laeuft = false; $("senden").disabled = false; liste();
      if (abbrecher === abbruch) abbrecher = null;
    }
    if (!fertigGemeldet && !ergebnis.fehler) ergebnis.fehler = "keine Antwort";
    return ergebnis;
  }

  // A spoken question from another voice (Gemini Live as the mouth): shown and stored like a typed one, answered by the
  // chosen model, briefly. A question that is still running is cancelled first (the user spoke again). Resolves to the
  // answer text, rejects with the error.
  async function fragen(text, opt) {
    opt = opt || {};
    // While the chosen model wakes up (app/wach.js) the earlier question is kept and answered first, not cancelled
    const wach = !!(window.JarvisWach && window.JarvisWach.laedt());
    if (abbrecher && !wach) abbrecher.abort();
    for (let i = 0; laeuft && i < (wach ? 6000 : 100); i++) await new Promise((fertig) => setTimeout(fertig, 30));
    const r = await senden(text, { gesprochen: true, signal: opt.signal, zwischen: opt.zwischen, fremd: true });
    if (r.fehler && !r.text) throw new Error(r.fehler);
    return r.text;
  }

  window.JarvisChat = { blase, hinweis, aktion, still, unterbrechen, senden, fragen, zuruf, zurufStimme: () => zurufWer, abbrechen: () => { if (abbrecher) abbrecher.abort(); }, laeuft: () => laeuft, gespraech: () => gespraech,
    weiter: (id) => { if (!gespraech && typeof id === "string") gespraech = id; },     // a Live call saved one (live-kern.js)
    werte: () => werte, vorlesen: (t) => ansagen(t) };

  // Short announcements of other parts of the page (e.g. the room watcher): the local voice of this PC, the browser voice
  // where that is not possible. Silent while the voice is off or Gemini Live is talking.
  // opt.gewaehlt: in Gemini's voice while that is the chosen one. The text then goes to Google, so only callers whose
  // text may do that ask for it (not e.g. what the local vision AI saw).
  window.JarvisStimme = {
    sagen: async (text, opt) => {
      if (!text || werte.stimme === "aus" || live()) return;
      const gemini = opt && opt.gewaehlt && !zurufWer && J.liveIstStimme && J.liveIstStimme();
      if (gemini && await geminiSagen(text)) return;
      if (opt && opt.gewaehlt && mitGemini()) return flashAnsage(text);
      if (!ersatzStimme && !mitPiper() && werte.stimme !== "browser") notnagel("Ansage: keine lokale Stimme eingerichtet");
      return ansagen(text, ersatzStimme || mitPiper());
    },
  };

  document.addEventListener("DOMContentLoaded", async () => {
    const ws = await J.api("/api/einstellungen");
    if (ws.werte) { werte = ws.werte; $("titel").textContent = werte.name; }
    const h = await J.api("/api/hoeren");
    ersatzStimme = !!(h.ok && h.stimme);
    const fs = await J.api("/api/fuellsaetze");
    if (fs.ok) fuell = { an: fs.an, saetze: fs.saetze || {} };
    const m = await J.api("/api/ki/modelle");
    if (m.ok) { ort(m.orte[m.anbieter] === "cloud"); $("modell").textContent = m.modell || (m.liste[m.anbieter].modelle[0] || "kein Modell"); }
    $("eingabe").addEventListener("submit", (ev) => { ev.preventDefault(); const t = $("text").value.trim(); if (t) { $("text").value = ""; senden(t); } });
    $("text").addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); $("eingabe").requestSubmit(); } });
    $("neu").addEventListener("click", () => { gespraech = null; $("nachrichten").replaceChildren(); liste(); $("text").focus(); });
    liste();
  });
})();
