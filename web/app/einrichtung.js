/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Setup assistant. One step per screen; every step shows its real state from /api/einrichtung.
   It changes things only through the existing routes (settings, plugins, restart, faces). Text only via textContent.
   Keys are typed into password fields, sent once to /api/einstellungen and never shown or logged again. */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const GESEHEN = "jarvis-einrichtung-gesehen";
  const STATUS = { erledigt: "erledigt", offen: "offen", uebersprungen: "übersprungen" };
  const TEXTE = {
    jarvis: ["Jarvis und lokale KI", "Beide müssen laufen, damit Jarvis auf deinem PC antworten kann."],
    plugins: ["Neue Funktionen einschalten", "Erst mit diesen Plugins gibt es Live-Gespräche, Projekte, den KI-Schalter und den Raumwächter."],
    kischalter: ["Lokale KI verbinden", "Damit Jarvis Bonsai mit einem Klick laden und die Grafikkarte wieder freigeben kann."],
    schluessel: ["Schlüssel für die Cloud", "Mit dem Gemini-Schlüssel kannst du in Echtzeit mit Jarvis sprechen."],
    projekte: ["Deine Projekte", "So kann Jarvis dir offene Aufgaben nennen und Claude Code zu deinen Projekten fragen."],
    stimme: ["Sprechen und Zuhören", "Du legst fest, wann Jarvis zuhört, und prüfst, ob du ihn hörst."],
    live: ["Live-Gespräch testen", "Ein kurzes Gespräch zeigt, ob Mikrofon, Schlüssel und Ton zusammenspielen."],
    weckwort: ["Weckwort: nur deine Stimme", "Damit Videos und andere Leute Jarvis nicht aufwecken, lernt er, wie du „Hey Jarvis“ sagst."],
    kosten: ["Kostenlimit", "Ein Monatslimit schützt dich vor unerwarteten Ausgaben für Cloud-KI."],
    kamera: ["Kamera (optional)", "Mit Kamera begrüßt dich Jarvis, wenn du in den Raum kommst. Ohne Kamera: einfach überspringen."],
    handy: ["Handy (optional)", "So erreichst du Jarvis auch vom Sofa oder von unterwegs."],
    abschluss: ["Zusammenfassung", "Das ist eingerichtet, und das ist noch offen."],
  };

  let stand = null, schema = {}, werte = {}, aktuell = "jarvis", beschaeftigt = false, nummer = 0;
  let seite = null;                    // state of the step on screen: forms, cleanup functions
  const meldungen = {};                // step -> {text, art}: survives the redraw after saving

  const warte = (ms) => new Promise((r) => setTimeout(r, ms));
  const eintrag = (id) => stand.schritte.find((s) => s.id === id);
  const liste = () => stand.schritte.map((s) => s.id);

  // ---------------------------------------------------------------- small building blocks
  function p(ziel, text, klasse) { return ziel.appendChild(J.el("p", { class: klasse }, text)); }
  function h3(ziel, text) { return ziel.appendChild(J.el("h3", {}, text)); }
  function box(ziel, text, art) {
    const b = ziel.appendChild(J.el("div", { class: "box" + (art ? " " + art : "") }));
    if (text) p(b, text);
    return b;
  }
  function knopf(ziel, text, klick, klasse) {
    const b = J.el("button", { type: "button", class: "knopf" + (klasse ? " " + klasse : "") }, text);
    b.addEventListener("click", klick);
    ziel.appendChild(b);
    return b;
  }
  function link(ziel, text, href, klasse) {
    return ziel.appendChild(J.el("a", { href, target: "_blank", rel: "noopener noreferrer", class: klasse }, text));
  }
  function pruefliste(ziel, zeilen) {
    const ul = ziel.appendChild(J.el("ul", { class: "pruefliste" }));
    for (const [gut, text] of zeilen) {
      const li = J.el("li", { class: gut ? "gut" : "warn" });
      li.append(J.icon(gut ? "check" : "warnung"), J.el("span", {}, text));
      ul.appendChild(li);
    }
  }
  function nummernliste(ziel, punkte) {
    const ol = ziel.appendChild(J.el("ol"));
    for (const teile of punkte) {
      const li = ol.appendChild(J.el("li"));
      for (const t of [].concat(teile)) li.append(t);
    }
    return ol;
  }
  const zeile = (ziel) => ziel.appendChild(J.el("div", { class: "zeile" }));
  const zuSchritt = (ziel, id, text) => knopf(ziel, text, () => zeigen(id, true));
  function brauchtPlugin(ziel, name) {
    const b = box(ziel, "Dafür muss zuerst das Plugin „" + name + "“ laufen.", "warn");
    zuSchritt(b, "plugins", "Zu den Plugins");
  }

  // ---------------------------------------------------------------- forms from the server's settings schema
  // vorschlaege: prefilled values for empty settings. They count as unsaved until the user saves.
  function formular(ziel, schluessel, opt) {
    opt = opt || {};
    const felder = [];
    let vorbelegt = false;
    for (const k of schluessel) {
      const o = schema[k];
      if (!o) continue;
      const alt = o.geheim ? "" : werte[k];
      let start = alt;
      const vorschlag = (opt.vorschlaege || {})[k];
      if ((alt === "" || alt === 0) && vorschlag) { start = vorschlag; vorbelegt = true; }
      const id = "f-" + k;
      const feld = J.el("div", { class: "feld" + (o.typ === "bool" ? " mit-schalter" : "") });
      let eingabe, lesen;
      if (o.typ === "bool") {
        const s = J.el("span", { class: "schalter" });
        eingabe = J.el("input", { type: "checkbox", id });
        eingabe.checked = !!start;
        s.append(eingabe, J.el("span"));
        feld.appendChild(s);
        lesen = () => eingabe.checked;
      }
      feld.appendChild(J.el("label", { for: id }, o.titel));
      if (o.typ === "wahl") {
        eingabe = J.el("select", { id });
        for (const w of o.wahl) eingabe.appendChild(J.el("option", { value: w }, (o.namen && o.namen[w]) || w));
        eingabe.value = start;
        lesen = () => eingabe.value;
      } else if (o.typ === "int" || o.typ === "float") {
        eingabe = J.el("input", { type: "number", id, min: o.minimum, max: o.maximum, step: o.typ === "int" ? 1 : "any", inputmode: "decimal" });
        eingabe.value = start;
        lesen = () => parseFloat(String(eingabe.value).replace(",", "."));
      } else if (o.geheim) {
        eingabe = J.el("input", { type: "password", id, autocomplete: "off", spellcheck: "false", maxlength: 300,
          placeholder: werte[k] ? "gespeichert – nur zum Ändern neu einfügen" : "Schlüssel hier einfügen" });
        lesen = () => eingabe.value.trim();
      } else if (o.typ !== "bool") {
        const lang = (o.max_laenge || 0) > 500;
        eingabe = J.el(lang ? "textarea" : "input", lang ? { id, rows: 4, maxlength: o.max_laenge, spellcheck: "false" }
          : { id, type: "text", maxlength: o.max_laenge, spellcheck: "false" });
        eingabe.value = start || "";
        lesen = () => eingabe.value.trim();
      }
      if (o.typ !== "bool") feld.appendChild(eingabe);
      if (o.hilfe) feld.appendChild(J.el("small", {}, o.hilfe));
      const fehler = feld.appendChild(J.el("span", { class: "feldfehler", role: "alert" }));
      ziel.appendChild(feld);
      felder.push({ k, o, alt, lesen, eingabe, fehler });
    }
    if (vorbelegt) p(ziel, "Der Vorschlag ist schon eingetragen. Er gilt erst, wenn du speicherst.", "leise");
    const f = {
      felder, danach: opt.danach, knopf: null,
      neu() {
        const n = {};
        for (const x of felder) {
          const v = x.lesen();
          if (x.o.geheim ? v !== "" : !Object.is(v, x.alt)) n[x.k] = v;
        }
        return n;
      },
    };
    if (felder.length) {
      f.knopf = knopf(zeile(ziel), opt.knopfText || "Speichern", () => speichernUndZeigen(f));
      seite.formulare.push(f);
      for (const x of felder) for (const art of ["input", "change"]) x.eingabe.addEventListener(art, fussZeichnen);
    }
    return f;
  }

  const schmutzig = () => !!seite && seite.formulare.some((f) => Object.keys(f.neu()).length > 0);

  // Saves the changes of the given forms (default: all) in one request. True when everything worked.
  async function speichern(nur) {
    const formulare = nur ? [nur] : seite.formulare;
    const neu = Object.assign({}, ...formulare.map((f) => f.neu()));
    if (!Object.keys(neu).length) return true;
    const schritt = aktuell;
    delete meldungen[schritt];
    for (const f of formulare) for (const x of f.felder) x.fehler.textContent = "";
    sperren(true);
    const r = await J.api("/api/einstellungen", { werte: neu });
    if (!r.ok) {
      sperren(false);
      let gezeigt = false;
      for (const f of formulare) for (const x of f.felder) if ((r.felder || {})[x.k]) { x.fehler.textContent = x.o.titel + ": " + r.felder[x.k]; gezeigt = true; }
      if (!gezeigt) J.toast(r.fehler || "Speichern fehlgeschlagen.", true, 6000);
      return false;
    }
    for (const f of formulare) for (const x of f.felder) if (x.o.geheim) x.eingabe.value = "";
    meldungen[schritt] = { text: "Gespeichert.", art: "gut" };
    let gut = true;
    for (const f of formulare) if (f.danach) gut = (await f.danach(neu)) !== false && gut;
    await laden();
    sperren(false);
    return gut;
  }
  async function speichernUndZeigen(f) {
    if (!Object.keys(f.neu()).length) return J.toast("Nichts geändert.");
    const schritt = aktuell;
    const gut = await speichern(f);
    if (gut || meldungen[schritt]) zeigen(schritt);       // on field errors the inputs stay as typed
  }

  // ---------------------------------------------------------------- loading and progress
  async function laden() {
    const [st, sc, ws] = await Promise.all([J.api("/api/einrichtung"), J.api("/api/einstellungen/schema"), J.api("/api/einstellungen")]);
    if (!st.ok || !sc.optionen || !ws.werte) return st.fehler || sc.fehler || ws.fehler || "Jarvis antwortet nicht.";
    stand = st; werte = ws.werte;
    schema = Object.fromEntries(sc.optionen.map((o) => [o.schluessel, o]));
    return "";
  }

  async function merken(id, status) {
    if (!stand.am_pc) { eintrag(id).status = status; return true; }
    const r = await J.api("/api/einrichtung/schritt", { schritt: id, status });
    if (!r.ok) { J.toast(r.fehler || "Fehler", true); return false; }
    eintrag(id).status = status;
    return true;
  }

  function sperren(an) {
    beschaeftigt = an;
    document.querySelectorAll(".punkte button, .a-fuss button, #inhalt button").forEach((b) => {
      if (an) { if (!b.disabled) { b.disabled = true; b.dataset.gesperrt = "1"; } }
      else if (b.dataset.gesperrt) { b.disabled = false; delete b.dataset.gesperrt; }
    });
    if (!an) fussZeichnen();
  }

  function kopfZeichnen() {
    const ids = liste(), zaehlbar = ids.filter((x) => x !== "abschluss"), i = ids.indexOf(aktuell);
    $("zaehler").textContent = aktuell === "abschluss" ? "Geschafft: Zusammenfassung" : "Schritt " + (i + 1) + " von " + zaehlbar.length;
    $("erledigt").textContent = zaehlbar.filter((x) => eintrag(x).status === "erledigt").length + " von " + zaehlbar.length + " erledigt";
    const nav = $("punkte");
    nav.replaceChildren();
    zaehlbar.forEach((id, n) => {
      const s = eintrag(id).status, name = "Schritt " + (n + 1) + ": " + TEXTE[id][0] + " – " + STATUS[s];
      const b = J.el("button", { type: "button", "data-status": s, title: name, "aria-label": name, "aria-current": id === aktuell ? "step" : false });
      b.appendChild(J.el("i"));
      b.addEventListener("click", () => zeigen(id, true));
      nav.appendChild(b);
    });
    const marke = $("s-status"), e = eintrag(aktuell);
    marke.hidden = aktuell === "abschluss";
    marke.className = "abzeichen " + e.status;
    marke.textContent = STATUS[e.status];
  }

  function fussZeichnen() {
    if (!stand || beschaeftigt) return;
    const ids = liste(), s = eintrag(aktuell).status, ende = aktuell === "abschluss", offen = schmutzig();
    $("zurueck").disabled = ids.indexOf(aktuell) === 0;
    $("ueberspringen").hidden = ende || s === "erledigt";
    const w = $("weiter");
    w.hidden = ende;
    w.disabled = false;
    w.textContent = offen ? "Speichern & weiter" : "Weiter";
    // the primary look goes to what the user most likely does next
    w.className = "knopf" + (offen || s !== "offen" ? "" : " leer");
    for (const f of seite.formulare) if (f.knopf) f.knopf.classList.toggle("leer", Object.keys(f.neu()).length === 0);
  }

  function aufraeumen() {
    if (!seite) return;
    for (const f of seite.ende) { try { f(); } catch (e) { /* camera or timer already gone */ } }
    seite = null;
  }

  function zeigen(id, fokus) {
    if (!liste().includes(id)) id = "abschluss";
    if (id !== aktuell) delete meldungen[aktuell];
    aufraeumen();
    aktuell = id;
    seite = { nr: ++nummer, formulare: [], ende: [], offen: false };
    try { history.replaceState(null, "", "#" + id); } catch (e) { /* not important */ }
    kopfZeichnen();
    $("s-titel").textContent = TEXTE[id][0];
    $("s-warum").textContent = TEXTE[id][1];
    const inhalt = $("inhalt");
    inhalt.replaceChildren();
    if (meldungen[id]) box(inhalt, meldungen[id].text, meldungen[id].art).setAttribute("role", "status");
    BAUEN[id](inhalt, stand.daten[id] || {});
    fussZeichnen();
    if (fokus) { window.scrollTo(0, 0); $("s-titel").focus({ preventScroll: true }); }
  }

  function gehen(richtung) {
    const ids = liste(), i = ids.indexOf(aktuell) + richtung;
    if (i >= 0 && i < ids.length) zeigen(ids[i], true);
  }

  // Confirmed by the user: steps the server cannot check itself
  function bestaetigen(ziel, frage) {
    if (!stand.am_pc) return;
    const id = aktuell, fertig = eintrag(id).status === "erledigt";
    h3(ziel, fertig ? "Als erledigt markiert" : frage);
    knopf(zeile(ziel), fertig ? "Doch noch nicht" : "Ja, hat geklappt", async () => {
      if (await merken(id, fertig ? "offen" : "erledigt")) zeigen(id);
    }, fertig ? "leer" : "");
  }

  // ---------------------------------------------------------------- restart
  async function neustarten(ziel) {
    const meldung = box(ziel, "Jarvis startet neu …"), text = meldung.firstChild, alt = stand.instanz;
    meldung.setAttribute("role", "status");
    sperren(true);
    const r = await J.api("/api/system/neustart", {});
    if (!r.ok) { sperren(false); meldung.className = "box fehler"; text.textContent = r.fehler || "Neustart nicht möglich."; return; }
    const t0 = Date.now();
    while (Date.now() - t0 < 90000) {
      await warte(1500);
      const s = await J.api("/api/einrichtung/stand");
      if (s.ok && s.instanz !== alt) { location.reload(); return; }       // the new process answers
      text.textContent = "Jarvis startet neu … " + Math.round((Date.now() - t0) / 1000) + " Sekunden";
    }
    sperren(false);
    meldung.className = "box fehler";
    text.textContent = "Jarvis meldet sich nicht. Doppelklick auf dienst\\jarvis-start.vbs im Jarvis-Ordner, dann diese Seite neu laden.";
  }

  // ---------------------------------------------------------------- voice output
  async function testsatz(ergebnis) {
    const satz = "Hallo, ich bin " + (werte.name || "Jarvis") + ". Wenn du das hörst, funktioniert die Sprachausgabe.";
    const melden = (t) => { ergebnis.textContent = t; };
    if (werte.stimme === "phonon" || werte.stimme === "piper" || werte.stimme === "elevenlabs") {
      melden("Erzeuge die Stimme …");
      try {
        const r = await fetch("/api/stimme", { method: "POST", cache: "no-store", credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-Jarvis": "1" }, body: JSON.stringify({ text: satz }) });
        if (r.ok) {
          const audio = new Audio(URL.createObjectURL(await r.blob()));
          audio.volume = werte.lautstaerke ?? 1;
          await audio.play();
          return melden("Der Satz wird abgespielt.");
        }
        const j = await r.json().catch(() => ({}));
        J.toast((j.fehler || "Die Stimme antwortet nicht.") + " Ich nehme die Browser-Stimme.", true, 6000);
      } catch (e) { J.toast("Die Stimme antwortet nicht. Ich nehme die Browser-Stimme.", true, 6000); }
    }
    if (!("speechSynthesis" in window)) return melden("Dieser Browser kann nicht vorlesen. Nimm Chrome oder Edge.");
    const stimmen = speechSynthesis.getVoices(), sprache = werte.sprache || "de-DE";
    const v = stimmen.find((x) => x.name === werte.browser_stimme) || stimmen.find((x) => x.lang === sprache && x.localService);
    if (werte.strikt_lokal && (!v || !v.localService)) return melden("Strikt lokal ist an und es gibt keine lokale Browser-Stimme. Jarvis bleibt stumm.");
    const u = new SpeechSynthesisUtterance(satz);
    if (v) u.voice = v;
    u.lang = sprache; u.rate = werte.tempo || 1; u.pitch = werte.tonhoehe || 1; u.volume = werte.lautstaerke ?? 1;
    u.onstart = () => melden("Der Satz wird gesprochen.");
    u.onerror = (e) => { if (e.error !== "interrupted" && e.error !== "canceled") melden("Vorlesen nicht möglich (" + e.error + ")."); };
    melden("Vorlesen gestartet …");
    speechSynthesis.cancel();
    speechSynthesis.speak(u);
  }

  // ---------------------------------------------------------------- camera and face
  async function faceLaden() {
    if (!window.faceapi) await new Promise((ok, nein) => { const s = document.createElement("script"); s.src = "/vendor/faceapi/face-api.js"; s.onload = ok; s.onerror = () => nein(new Error("face-api fehlt")); document.head.appendChild(s); });
    await faceapi.nets.tinyFaceDetector.loadFromUri("/vendor/faceapi");
    await faceapi.nets.faceLandmark68Net.loadFromUri("/vendor/faceapi");
    await faceapi.nets.faceRecognitionNet.loadFromUri("/vendor/faceapi");
  }
  const lesen = (k) => { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } };
  const gemerkteKamera = () => lesen("anwesenheit-kamera");
  const virtuell = (g) => /virtual/i.test(g.label || "");          // virtual cameras come last: often without a picture
  // Taught one after the other; "links" and "rechts" are the person's own left and right
  const WINKEL = [
    { id: "frontal", titel: "Frontal", bitte: "Bitte schau jetzt direkt in die Kamera", hinweis: "Halte den Kopf gerade und ruhig." },
    { id: "links", titel: "Halb links", bitte: "Bitte dreh den Kopf jetzt etwas nach links", hinweis: "Zu deiner linken Schulter, etwa halb. Die Kamera sieht noch beide Augen." },
    { id: "rechts", titel: "Halb rechts", bitte: "Bitte dreh den Kopf jetzt etwas nach rechts", hinweis: "Zu deiner rechten Schulter, etwa halb. Die Kamera sieht noch beide Augen." },
  ];
  const JE_WINKEL = 3;             // captures per angle
  const VERSUCHE = 20;             // searches for a face before a step gives up
  const ANSAGE_MAX = 9000;         // ms the teaching waits for a spoken instruction at most
  const NICHT_DA = "Jarvis ist nicht erreichbar. Starte Jarvis (Doppelklick auf dienst\\jarvis-start.vbs im Jarvis-Ordner) und versuch es dann noch einmal.";

  // The instructions are also read out, through the existing voice output: the server voice, else the browser's.
  // Resolves when the sentence is over; a voice that fails or hangs never stops the teaching.
  let ansageNr = 0, ansageTon = null;
  function verstummen() {
    ansageNr++;
    if (ansageTon) ansageTon.pause();
    ansageTon = null;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  }
  async function vomServer(text, nr) {
    try {
      const r = await fetch("/api/stimme", { method: "POST", cache: "no-store", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-Jarvis": "1" }, body: JSON.stringify({ text }) });
      if (!r.ok) return false;
      const ton = await r.blob();
      if (nr !== ansageNr) return true;                  // meanwhile something else is to be said
      const audio = ansageTon = new Audio(URL.createObjectURL(ton));
      audio.volume = werte.lautstaerke ?? 1;
      await new Promise((fertig, nein) => { audio.onended = audio.onpause = fertig; audio.onerror = nein; audio.play().catch(nein); });
      return true;
    } catch (e) { return false; }
  }
  function vomBrowser(text, nr) {
    if (nr !== ansageNr || !("speechSynthesis" in window)) return;
    const stimmen = speechSynthesis.getVoices(), sprache = werte.sprache || "de-DE";
    const v = stimmen.find((x) => x.name === werte.browser_stimme) || stimmen.find((x) => x.lang === sprache && x.localService);
    if (werte.strikt_lokal && (!v || !v.localService)) return;
    return new Promise((fertig) => {
      const u = new SpeechSynthesisUtterance(text);
      if (v) u.voice = v;
      u.lang = sprache; u.rate = werte.tempo || 1; u.pitch = werte.tonhoehe || 1; u.volume = werte.lautstaerke ?? 1;
      u.onend = u.onerror = fertig;
      speechSynthesis.speak(u);
    });
  }
  function ansagen(text) {
    verstummen();
    if (werte.stimme === "aus") return Promise.resolve();
    const nr = ansageNr;
    const gesagt = (async () => { if (werte.stimme === "browser" || !(await vomServer(text, nr))) await vomBrowser(text, nr); })();
    return Promise.race([gesagt.catch(() => { /* the text is on the screen anyway */ }), warte(ANSAGE_MAX)]);
  }

  function kameraBereich(ziel, d) {
    const meine = seite;
    let strom = null, lernt = false, nochmal = false, schritt = 0;      // schritt: next angle in WINKEL
    h3(ziel, "Kamera wählen");
    const wahl = J.el("select", { "aria-label": "Kamera" });
    wahl.appendChild(J.el("option", { value: "" }, "Kamera noch nicht freigegeben"));
    const video = J.el("video", { class: "vorschau", muted: true, playsinline: true, hidden: true });
    video.muted = true;
    const meldung = J.el("p", { class: "leise", role: "status" });
    const reihe = zeile(ziel);
    const start = knopf(reihe, "Kamera testen", () => an());
    const stopp = knopf(reihe, "Kamera aus", () => aus(), "leer");
    stopp.hidden = true;
    ziel.append(wahl, video, meldung);
    p(ziel, "Die Wahl gilt für diesen Browser. Das Jarvis-Monitor-Fenster merkt sich seine eigene: dort oben in der Leiste wählen.", "leise");

    function aus() {
      if (strom) strom.getTracks().forEach((t) => t.stop());
      strom = null; meine.offen = false; video.hidden = true; stopp.hidden = true; pruefen();
    }
    async function kameras() {
      return (await navigator.mediaDevices.enumerateDevices()).filter((x) => x.kind === "videoinput" && x.deviceId)
        .sort((a, b) => virtuell(a) - virtuell(b));
    }
    // Selected: the running camera, else the saved choice, else the one the room watcher runs with, else the first
    async function fuellen(laeuft) {
      const geraete = await kameras();
      if (!geraete.length || seite !== meine) return;     // not allowed yet: the browser names no camera
      wahl.replaceChildren(...geraete.map((g, i) => J.el("option", { value: g.deviceId }, g.label || "Kamera " + (i + 1))));
      const waechter = geraete.find((g) => g.deviceId === lesen("anwesenheit-kamera-laeuft") && !virtuell(g));
      wahl.value = [laeuft, gemerkteKamera(), waechter && waechter.deviceId]
        .find((id) => id && geraete.some((g) => g.deviceId === id)) || geraete[0].deviceId;
    }
    // 1280×720 like the room watcher: the camera's own person tracking needs it
    const oeffnen = (id) => navigator.mediaDevices.getUserMedia({ audio: false,
      video: Object.assign({ width: { ideal: 1280 }, height: { ideal: 720 } }, id ? { deviceId: { exact: id } } : {}) });
    async function an() {
      aus();
      const id = wahl.value || gemerkteKamera() || lesen("anwesenheit-kamera-laeuft");
      try {
        let neu = null;
        if (id) { try { neu = await oeffnen(id); } catch (e) { if (e.name === "NotAllowedError") throw e; } }
        const ersatz = !!id && !neu;                      // the wanted camera is gone or taken
        if (!neu) neu = await oeffnen("");
        // The browser's own default can be a virtual camera: then take a real one, if there is one
        if ((!id || ersatz) && virtuell(neu.getVideoTracks()[0])) {
          const echt = (await kameras()).find((g) => !virtuell(g));
          if (echt) {
            try { const besser = await oeffnen(echt.deviceId); neu.getTracks().forEach((t) => t.stop()); neu = besser; }
            catch (e) { /* stay with the running one */ }
          }
        }
        if (seite !== meine) return neu.getTracks().forEach((t) => t.stop());     // step already left
        strom = neu; meine.offen = true; video.srcObject = strom; video.hidden = false; stopp.hidden = false;
        await video.play();
        const spur = strom.getVideoTracks()[0];
        await fuellen(spur.getSettings ? spur.getSettings().deviceId : id);
        meldung.textContent = (ersatz ? "Die gewählte Kamera ließ sich nicht öffnen. " : "") + "Die Kamera „" + (spur.label || "ohne Namen")
          + "“ läuft. Es wird nichts gespeichert.";
      } catch (e) {
        meldung.textContent = e.name === "NotFoundError" ? "Keine Kamera gefunden." : e.name === "NotAllowedError" ? "Kamera blockiert: links in der Adresszeile erlauben." : "Kamera: " + (e.message || e.name);
      }
      pruefen();
    }
    wahl.addEventListener("change", () => {
      try { localStorage.setItem("anwesenheit-kamera", wahl.value); } catch (e) { /* only a convenience */ }
      if (strom) an();
    });
    meine.ende.push(aus, verstummen);
    if (navigator.mediaDevices) fuellen().catch(() => { /* the list fills when the camera starts */ });

    h3(ziel, "Gesicht anlernen");
    const personen = J.el("p", { class: "leise" });
    const beschreiben = (x) => x.name + " (" + x.aufnahmen + (x.winkel
      ? ": " + WINKEL.map((w) => w.titel.toLowerCase() + " " + (x.winkel[w.id] || 0)).join(", ") : "") + ")";
    const personenZeigen = (l) => { personen.textContent = l.length ? "Angelernt: " + l.map(beschreiben).join(", ") : "Noch niemand angelernt."; };
    personenZeigen(d.personen || []);
    ziel.appendChild(personen);
    box(ziel, "Gesichtsmerkmale sind biometrische Daten. Lerne nur Personen an, die zugestimmt haben, und sag allen, die vor die Kamera treten, dass der Raumwächter läuft. Gespeichert werden nur Zahlen auf diesem PC, keine Fotos.", "warn");
    const feld = ziel.appendChild(J.el("div", { class: "feld" }));
    feld.appendChild(J.el("label", { for: "g-name" }, "Name der Person"));
    const name = feld.appendChild(J.el("input", { type: "text", id: "g-name", maxlength: 40, value: werte.nutzer || "" }));
    const haken = ziel.appendChild(J.el("label", { class: "haken" }));
    const einverstanden = haken.appendChild(J.el("input", { type: "checkbox" }));
    haken.appendChild(J.el("span", {}, "Diese Person ist einverstanden, dass ihre Gesichtsmerkmale gespeichert werden."));
    const ablauf = ziel.appendChild(J.el("ol", { class: "winkel" }));
    const karte = ziel.appendChild(J.el("div", { class: "lernkarte", role: "status" }));
    const [kopf, gross, zahl, klein] = ["lern-kopf", "anweisung", "countdown", "lern-klein"].map((k) => karte.appendChild(J.el("p", { class: k })));
    const lernen = knopf(zeile(ziel), "", () => aufnehmen(), "gross");
    const grund = ziel.appendChild(J.el("p", { class: "leise" }));
    link(p(ziel, "", "leise"), "Angelernte Personen löschen (Einstellungen)", "/einstellungen.html#_gesichter");
    function anzeigen(art, oben, text, unten) {
      karte.className = "lernkarte" + (art ? " " + art : "");
      kopf.textContent = oben; gross.textContent = text; klein.textContent = unten; zahl.textContent = "";
    }
    const anfang = () => anzeigen("", "Drei Schritte: frontal, halb links, halb rechts",
      "Klick auf „Anlernen starten“", "Danach sage ich dir jeden Schritt an. Es geht von selbst weiter.");
    function zeichnen() {
      ablauf.replaceChildren(...WINKEL.map((w, i) => {
        const li = J.el("li", { class: i < schritt ? "fertig" : i === schritt ? "jetzt" : "" });
        li.append(...(i < schritt ? [J.icon("check"), w.titel] : [w.titel]));
        return li;
      }));
      lernen.textContent = lernt ? "Läuft …" : nochmal ? "Nochmal" : schritt < WINKEL.length ? "Anlernen starten" : "Noch eine Runde";
    }
    // All angles in a row. Captures are only taken while the camera runs, the step is open and the consent box is ticked.
    // A step that fails stays: "Nochmal" starts there again.
    async function aufnehmen() {
      if (schritt >= WINKEL.length) schritt = 0;
      const wer = name.value;
      const weiter = () => seite === meine && !!strom && einverstanden.checked;
      const scheitern = (oben, text, unten) => { nochmal = true; anzeigen("fehler", oben, text, unten); };
      const abgebrochen = () => scheitern("Abgebrochen", "Kamera oder Einwilligung ist aus", "Beides wieder einschalten, dann „Nochmal“.");
      const fehler = (r, n) => (r._status !== 0 ? scheitern("Fehler", r.fehler || "Fehler", "")
        : scheitern("Keine Verbindung", NICHT_DA, n ? "Schon gespeichert: " + n + " Aufnahme(n)." : "Nichts wurde gespeichert."));
      let gesamt = 0;
      lernt = true; nochmal = false; zeichnen(); pruefen();
      try {
        anzeigen("", "Einen Moment", "Gesichtserkennung wird geladen …", "");
        const vorher = await J.api("/api/gesicht");
        if (!vorher.ok) return fehler(vorher, 0);
        if (!vorher.winkel_moeglich) return scheitern("Noch nicht bereit", "Jarvis muss erst neu gestartet werden", "Sonst kann er die Winkel nicht speichern.");
        await faceLaden();
        while (schritt < WINKEL.length) {
          const w = WINKEL[schritt], nummer = "Schritt " + (schritt + 1) + " von " + WINKEL.length;
          if (!weiter()) return abgebrochen();
          zeichnen();
          anzeigen("", nummer, w.bitte, w.hinweis);
          karte.scrollIntoView({ block: "center", behavior: "smooth" });
          await ansagen(w.bitte + ".");
          for (let s = 3; s > 0 && weiter(); s--) { zahl.textContent = String(s); await warte(1000); }
          zahl.textContent = "";
          let n = 0;
          for (let i = 0; i < VERSUCHE && n < JE_WINKEL && weiter(); i++) {
            klein.textContent = n ? "Aufnahme " + n + " von " + JE_WINKEL + " gespeichert. Bleib so." : "Ich suche dein Gesicht …";
            const f = await faceapi.detectSingleFace(video, new faceapi.TinyFaceDetectorOptions({ inputSize: 512, scoreThreshold: 0.4 })).withFaceLandmarks().withFaceDescriptor();
            if (!weiter()) break;
            if (f) {
              const r = await J.api("/api/gesicht/anlernen", { name: wer, deskriptor: Array.from(f.descriptor), winkel: w.id });
              if (!r.ok) return fehler(r, gesamt);
              n++; gesamt++;
            }
            if (n < JE_WINKEL) await warte(700);
          }
          if (n < JE_WINKEL) {
            if (!weiter()) return abgebrochen();
            scheitern(nummer + " hat nicht geklappt", "Ich habe dein Gesicht nicht gut genug gesehen",
              "Näher an die Kamera, mehr Licht, beim Drehen etwas weniger weit. Dann „Nochmal“.");
            ansagen("Das hat noch nicht geklappt. Klick auf Nochmal.");
            return;
          }
          schritt++;
          zeichnen();
          anzeigen("gut", nummer, w.titel + " ist angelernt", "");
          zahl.replaceChildren(J.icon("check"));
          if (schritt < WINKEL.length) await warte(1200);
        }
        anzeigen("gut", "Fertig", "Alle drei Schritte sind angelernt", "Du kannst wieder normal schauen.");
        zahl.replaceChildren(J.icon("check"));
        ansagen("Fertig. Du kannst wieder normal schauen.");
      } catch (e) { scheitern("Fehler", "Gesicht: " + (e.message || e.name), ""); }
      finally {
        lernt = false;
        if (gesamt) {
          const alle = await J.api("/api/gesicht");
          if (alle.ok) personenZeigen(alle.personen);
          await laden();                                   // tick the step without stopping the camera
          if (seite === meine) { kopfZeichnen(); fussZeichnen(); }
        }
        zeichnen(); pruefen();
      }
    }
    function pruefen() {
      const fehlt = !werte.gesicht_an ? "Erst „Gesichtserkennung“ einschalten." : !strom ? "Erst „Kamera testen“." : !name.value.trim() ? "Name fehlt." : !einverstanden.checked ? "Einwilligung fehlt." : "";
      lernen.disabled = lernt || !!fehlt;
      name.disabled = lernt;
      grund.textContent = fehlt;
    }
    // another person starts at the front
    name.addEventListener("input", () => { schritt = 0; nochmal = false; anfang(); zeichnen(); pruefen(); });
    einverstanden.addEventListener("change", pruefen);
    anfang();
    zeichnen();
    pruefen();
  }

  // ---------------------------------------------------------------- the steps
  const BAUEN = {
    jarvis(z, d) {
      const ki = { bereit: "Lokale KI (Bonsai) ist bereit.", laedt: "Lokale KI (Bonsai) lädt gerade …", aus: "Lokale KI (Bonsai) ist nicht erreichbar." };
      pruefliste(z, [[true, "Jarvis läuft (Version " + d.version + ")."], [d.bonsai === "bereit", ki[d.bonsai] + " Port " + d.port]]);
      if (d.bonsai === "aus") {
        const b = box(z, stand.am_pc ? "So startest du sie: Doppelklick auf dienst\\jarvis-start.vbs im Jarvis-Ordner. Das Laden dauert etwas. Willst du nur Cloud-KI nutzen, überspringe den Schritt."
          : "Die lokale KI startest du am PC.", "warn");
        b.setAttribute("role", "status");
      }
      if (werte.modell) p(z, "Gewähltes Modell im Chat: " + werte.modell, "leise");
      knopf(zeile(z), "Erneut prüfen", async () => { sperren(true); await laden(); sperren(false); zeigen("jarvis"); }, d.bonsai === "bereit" ? "leer" : "");
      if (d.bonsai === "laedt") {
        const t = setTimeout(async () => { if (!beschaeftigt && !(await laden()) && aktuell === "jarvis") zeigen("jarvis"); }, 5000);
        seite.ende.push(() => clearTimeout(t));
      }
    },

    plugins(z, d) {
      const wahl = [];
      for (const pl of d.liste) {
        const zustand = pl.fehler ? ["Fehler", "warn"] : pl.aktiv && pl.geladen ? ["läuft", "gut"] : pl.aktiv ? ["Neustart fehlt", "warn"]
          : pl.geaendert ? ["verändert, aus", "warn"] : pl.geladen ? ["aus nach Neustart", "warn"] : ["aus", ""];
        const karte = z.appendChild(J.el("label", { class: "wahlkarte" }));
        const cb = karte.appendChild(J.el("input", { type: "checkbox", "aria-label": pl.name + " einschalten" }));
        cb.checked = pl.aktiv || (pl.vorhanden && !pl.fehler);
        cb.disabled = pl.aktiv || !pl.vorhanden || !!pl.fehler;
        const kopf = karte.appendChild(J.el("span", { class: "kopfzeile" }));
        kopf.append(J.el("strong", {}, pl.name), J.el("span", { class: "abzeichen " + zustand[1] }, zustand[0]));
        if (pl.beschreibung) p(karte, pl.beschreibung, "leise");
        if (pl.fehler) p(karte, pl.fehler, "fehlertext");
        if (pl.geaendert) p(karte, "Die Dateien wurden nach dem Einschalten geändert. Zur Sicherheit ist es aus, bis du es erneut bestätigst.", "leise");
        if (!cb.disabled) wahl.push([pl, cb]);
      }
      const unten = z.appendChild(J.el("div"));
      if (wahl.length) {
        box(unten, "Ein Plugin ist ein Programm mit denselben Rechten wie Jarvis. Mit dem Klick unten bestätigst du, dass du den angehakten Plugins vertraust.", "warn");
        const los = knopf(zeile(unten), "", async () => {
          sperren(true);
          for (const [pl, cb] of wahl) {
            if (!cb.checked) continue;
            const r = await J.api("/api/plugins/schalten", { id: pl.id, an: true, bestaetigt: true });
            if (!r.ok) {
              await laden(); sperren(false);
              meldungen.plugins = { text: pl.name + ": " + (r.fehler || "ließ sich nicht einschalten."), art: "fehler" };
              return zeigen("plugins");
            }
          }
          sperren(false);
          if (d.neustart_moeglich) return neustarten(unten);
          await laden(); zeigen("plugins");
        });
        const beschriften = () => {
          const n = wahl.filter(([, cb]) => cb.checked).length;
          los.disabled = !n;
          los.textContent = (n === 1 ? "1 Plugin" : n + " Plugins") + " einschalten" + (d.neustart_moeglich ? " und neu starten" : "");
        };
        for (const [, cb] of wahl) cb.addEventListener("change", beschriften);
        beschriften();
      } else if (d.neustart_noetig) {
        box(unten, "Damit die Änderung wirkt, muss Jarvis neu starten.", "warn");
        if (d.neustart_moeglich) knopf(zeile(unten), "Jetzt neu starten", () => neustarten(unten));
      } else if (d.liste.every((x) => x.aktiv && x.geladen)) box(unten, "Alle vier Plugins laufen.", "gut");
      if (!d.neustart_moeglich && (wahl.length || d.neustart_noetig)) p(unten, "Neu starten geht hier nicht automatisch: Jarvis beenden und wieder starten.", "leise");
    },

    kischalter(z, d) {
      if (!d.geladen) return brauchtPlugin(z, "KI-Schalter");
      pruefliste(z, [[d.programm_ok, d.programm_ok ? "llama-server gefunden." : "Noch kein gültiges llama-server-Programm gespeichert."],
        [d.modell_ok, d.modell_ok ? "Modelldatei gefunden." : "Noch keine gültige Modelldatei (.gguf) gespeichert."]]);
      if (!d.programm_ok && !d.vorschlag.lokalki_programm && !werte.lokalki_programm) box(z, "Am üblichen Ort liegt kein llama-server. Trag den Pfad selbst ein.", "warn");
      formular(z, ["lokalki_programm", "lokalki_modell", "lokalki_cloud_anbieter", "lokalki_cloud_modell"], { vorschlaege: d.vorschlag });
      p(z, "Der Cloud-Anbieter springt ein, wenn du die Grafikkarte freigibst. Er braucht seinen Schlüssel (nächster Schritt).", "leise");
    },

    schluessel(z, d) {
      if (d.strikt) {
        const b = box(z, "„Strikt lokal“ ist an: Jarvis schickt nichts in die Cloud, auch mit Schlüssel nicht.", "warn");
        link(b, "Unter Datenschutz ändern", "/einstellungen.html#datenschutz");
      }
      const testen = async (anbieter, titel) => {
        const r = await J.api("/api/ki/testen", { anbieter });
        meldungen.schluessel = { text: titel + ": " + (r.ok ? r.text : "Test fehlgeschlagen. " + (r.text || r.fehler || "")), art: r.ok ? "gut" : "fehler" };
        return r.ok;
      };
      const anbieterTeil = (ziel, anbieter, titel, k, gespeichert) => {
        const f = formular(ziel, [k], { knopfText: "Speichern und testen", danach: (neu) => (k in neu ? testen(anbieter, titel) : true) });
        if (gespeichert && f.knopf) knopf(f.knopf.parentNode, "Gespeicherten Schlüssel testen", async () => {
          sperren(true); await testen(anbieter, titel); sperren(false); zeigen("schluessel");
        }, "leer");
      };
      pruefliste(z, [[d.gemini, d.gemini ? "Gemini-Schlüssel ist gespeichert." : "Noch kein Gemini-Schlüssel."]]);
      const erster = J.el("span"); erster.append("Öffne "); link(erster, "aistudio.google.com/apikey", "https://aistudio.google.com/apikey"); erster.append(" und melde dich bei Google an.");
      nummernliste(z, [erster, "Klick auf „Create API key“ und kopiere den Schlüssel.", "Füge ihn hier ein und speichere."]);
      anbieterTeil(z, "gemini", "Gemini", "gemini_key", d.gemini);
      const mehr = z.appendChild(J.el("details"));
      mehr.appendChild(J.el("summary", {}, "OpenRouter (optional)" + (d.openrouter ? " – gespeichert" : "")));
      const t = p(mehr, "Ein Schlüssel für viele Modelle, bezahlt über Guthaben. Den bekommst du auf ", "leise");
      link(t, "openrouter.ai/keys", "https://openrouter.ai/keys"); t.append(".");
      anbieterTeil(mehr, "openrouter", "OpenRouter", "openrouter_key", d.openrouter);
      p(z, "Schlüssel bleiben auf diesem PC (daten\\schluessel.json) und werden nie wieder angezeigt.", "leise");
    },

    projekte(z, d) {
      if (!d.geladen) return brauchtPlugin(z, "Claude Code & Projekte");
      pruefliste(z, [[d.anzahl > 0, d.anzahl > 0 ? d.anzahl + (d.anzahl === 1 ? " Projekt" : " Projekte") + " gefunden." : "Noch keine Projekte gefunden."],
        [d.programm, d.programm ? "Claude Code ist installiert." : "Claude Code wurde nicht gefunden."]]);
      if (d.namen.length) {
        const det = z.appendChild(J.el("details"));
        det.appendChild(J.el("summary", {}, "Welche Projekte?"));
        p(det, d.namen.join(", ") + (d.anzahl > d.namen.length ? " …" : ""), "leise");
      }
      if (!werte.claudecode_ordner && d.vorschlag.length) box(z, "Mit den vorgeschlagenen Ordnern findet Jarvis " + d.vorschlag_anzahl + " Projekte.");
      formular(z, ["claudecode_ordner"], { vorschlaege: { claudecode_ordner: d.vorschlag.join("\n") } });
      h3(z, "Claude Code anmelden (einmalig)");
      if (d.programm) {
        const a = J.el("span"); a.append("Öffne PowerShell und starte:", J.el("code", { class: "befehl" }, d.befehl));
        const b = J.el("span"); b.append("Tippe ", J.el("code", {}, "/login"), " und folge dem Fenster im Browser.");
        nummernliste(z, [a, b, "Danach kannst du PowerShell schließen."]);
        p(z, "Jarvis meldet dich nicht selbst an und sieht auch nicht, ob du angemeldet bist.", "leise");
      } else {
        const f = p(z, "Ist Claude Code installiert, kannst du den Pfad zu claude.exe eintragen: ", "leise");
        link(f, "Einstellungen → Claude Code", "/einstellungen.html#claudecode");
      }
    },

    stimme(z) {
      if (werte.strikt_lokal) box(z, "„Strikt lokal“ ist an: Die Spracheingabe des Browsers ist gesperrt, weil sie über einen Online-Dienst läuft.", "warn");
      if (stand.darf_speichern) formular(z, ["mikro", "weckwort_an", "weckwort"]);
      p(z, "Zuhören klappt in Chrome und Edge (dort läuft die Erkennung über einen Dienst des Herstellers). Beim ersten Mal fragt der Browser nach dem Mikrofon.", "leise");
      h3(z, "Stimme testen");
      if (werte.stimme === "aus") {
        const b = box(z, "Das Vorlesen ist ausgeschaltet.", "warn");
        link(b, "Unter Stimme & Mikrofon einschalten", "/einstellungen.html#stimme");
      } else {
        const reihe = zeile(z);
        const ergebnis = J.el("span", { class: "leise", role: "status" });
        knopf(reihe, "Testsatz sprechen", () => testsatz(ergebnis));
        reihe.appendChild(ergebnis);
        seite.ende.push(() => { if ("speechSynthesis" in window) speechSynthesis.cancel(); });
      }
      bestaetigen(z, "Hast du den Satz gehört?");
    },

    live(z, d) {
      if (!d.geladen) return stand.am_pc ? brauchtPlugin(z, "Gemini Live") : void box(z, "Gemini Live ist am PC noch nicht eingeschaltet.", "warn");
      pruefliste(z, [[d.schluessel, d.schluessel ? "Gemini-Schlüssel ist gespeichert." : "Der Gemini-Schlüssel fehlt noch."],
        [!d.strikt, d.strikt ? "„Strikt lokal“ ist an, Gemini Live ist gesperrt." : "Cloud ist erlaubt."]]);
      if (!d.schluessel && stand.am_pc) zuSchritt(zeile(z), "schluessel", "Zum Schlüssel");
      if (!d.schluessel || d.strikt) return;
      if (stand.darf_speichern) formular(z, ["sprachmodus"]);
      nummernliste(z, ["Zentrale öffnen (neuer Tab).", "Auf den Orb in der Mitte klicken (oder den Mikrofon-Knopf unter dem Chat) und das Mikrofon erlauben.",
        "Sag zum Beispiel: „Hallo Jarvis, was kannst du?“ Mit Kopfhörern klappt das Unterbrechen am besten.", "Auflegen und zurück in diesen Tab."]);
      link(zeile(z), "Zentrale öffnen", "/", "knopf");
      bestaetigen(z, "Hat Jarvis geantwortet?");
    },

    weckwort(z, d) {
      if (!d.geladen) return brauchtPlugin(z, "Gemini Live");
      const meine = seite;
      window.JarvisStimmeLernen.bauen(z, d, {                 // app/einrichtung-stimme.js
        p, h3, box, knopf, zeile, seite: meine,
        schalter: () => { if (stand.darf_speichern) formular(z, ["weckwort_nur_meine_stimme"]); },
        neu: async () => { await laden(); if (seite === meine) zeigen("weckwort"); },
      });
    },

    kosten(z, d) {
      const frei = box(z, "Gemini hat einen kostenlosen Tarif mit begrenzten Anfragen. Solange dein Schlüssel diesen nutzt, kostet er nichts. Die Grenzen stehen bei Google: ");
      link(frei.lastChild, "Preise und Tarife", "https://ai.google.dev/gemini-api/docs/pricing");
      const limit = Number(werte.kosten_limit) || 0;
      pruefliste(z, [[limit > 0, limit > 0 ? "Monatslimit: " + limit.toLocaleString("de-DE") + " €" : "Noch kein Limit gesetzt."]]);
      formular(z, ["kosten_limit", "geminilive_kostenlos"], { vorschlaege: { kosten_limit: 10 } });
      const w = box(z, "Gut zu wissen: Mit Limit sendet Jarvis im Chat nur an Cloud-Modelle, deren Preis er kennt (Claude, OpenRouter, "
        + "gängige Gemini-Modelle). Sonst trägst du unter Kosten → „Eigene Preise“ einen ein. Nutzt du bei Gemini den bezahlten "
        + "Tarif, schalte „Kostenloser Tarif“ aus. Gemini Live ist vom Limit je Modell nicht betroffen. ", d.gemini_ohne_preis ? "warn" : "");
      link(w.lastChild, "Zu den Kosten-Einstellungen", "/einstellungen.html#kosten");
    },

    kamera(z, d) {
      pruefliste(z, [[werte.sehen_an, "Kamera und Bildschirm: " + (werte.sehen_an ? "an" : "aus")],
        [werte.gesicht_an, "Gesichtserkennung: " + (werte.gesicht_an ? "an" : "aus")],
        [d.geladen && werte.anwesenheit_an, "Raumwächter: " + (!d.geladen ? "Plugin läuft noch nicht" : werte.anwesenheit_an ? "an" : "aus")],
        [d.personen.length > 0, d.personen.length ? d.personen.length + " Person(en) angelernt" : "Noch kein Gesicht angelernt"]]);
      if (!d.geladen) brauchtPlugin(z, "Anwesenheit (Raumwächter)");
      const schalter = ["sehen_an", "gesicht_an", "anwesenheit_an"].filter((k) => schema[k]);
      if (schalter.some((k) => !werte[k])) {
        knopf(zeile(z), d.geladen ? "Alle drei einschalten" : "Kamera und Gesichtserkennung einschalten", async () => {
          sperren(true);
          const r = await J.api("/api/einstellungen", { werte: Object.fromEntries(schalter.map((k) => [k, true])) });
          if (r.ok) await laden();
          sperren(false);
          meldungen.kamera = r.ok ? { text: "Eingeschaltet.", art: "gut" } : { text: r.fehler || "Speichern fehlgeschlagen.", art: "fehler" };
          zeigen("kamera");
        });
      }
      const einzeln = z.appendChild(J.el("details"));
      einzeln.appendChild(J.el("summary", {}, "Einzeln schalten"));
      formular(einzeln, schalter);
      kameraBereich(z, d);
    },

    handy(z, d) {
      if (!stand.am_pc) {
        pruefliste(z, [[true, "Dieses Gerät ist gekoppelt."]]);
        nummernliste(z, ["Für die App ohne Warnung: auf der Kopplungsseite „Zertifikat herunterladen“ und installieren.",
          "Android (Chrome): Menü → „App installieren“. iPhone (Safari): Teilen → „Zum Home-Bildschirm“.",
          "Für unterwegs: Tailscale auf PC und Handy, dann das Handy einmal über die 100er-Adresse koppeln."]);
        return;
      }
      pruefliste(z, [[d.modus === "heimnetz", d.modus === "heimnetz" ? "Heimnetz-Zugang ist eingeschaltet." : "Jarvis ist nur von diesem PC erreichbar."],
        [d.geraete > 0, d.geraete ? d.geraete + " Gerät(e) gekoppelt." : "Noch kein Handy gekoppelt."]]);
      if (d.modus === "heimnetz" && !d.aktiv) {
        const b = box(z, "Der Heimnetz-Zugang wirkt erst nach einem Neustart.", "warn");
        if (stand.daten.plugins.neustart_moeglich) knopf(b, "Jetzt neu starten", () => neustarten(z));
      }
      h3(z, "Zu Hause im WLAN");
      const eins = J.el("span"); link(eins, "Einstellungen → Netz", "/einstellungen.html#netz"); eins.append(": Erreichbarkeit „auch Heimnetz (Handy)“, speichern, Jarvis neu starten.");
      const drei = J.el("span"); link(drei, "Einstellungen → Geräte (Handy)", "/einstellungen.html#_geraete"); drei.append(": Name eingeben, „Code erzeugen“, QR-Code mit dem Handy scannen, „Koppeln“.");
      nummernliste(z, [eins, "Fragt Windows nach dem Netzwerk, erlaube nur „Private Netzwerke“.", drei,
        "Die Zertifikatswarnung ist normal. Dauerhaft weg: auf der Kopplungsseite das Zertifikat herunterladen, Fingerabdruck vergleichen, installieren."]);
      h3(z, "Unterwegs mit Tailscale");
      nummernliste(z, ["Tailscale auf PC und Handy installieren, mit demselben Konto anmelden.",
        "Zeigt Jarvis die 100er-Adresse nicht unter Geräte: bei Netz → „Eigene Namen“ eintragen und neu starten.",
        "Das Handy noch einmal über diese Adresse koppeln."]);
      box(z, "Nie eine Portfreigabe im Router einrichten, und weder „Tailscale Funnel“ noch „Tailscale Serve“ nutzen.", "warn");
      p(z, "Ausführlich: docs\\HANDY.md im Jarvis-Ordner.", "leise");
    },

    abschluss(z) {
      const ids = liste().filter((x) => x !== "abschluss");
      const anzahl = (s) => ids.filter((x) => eintrag(x).status === s).length;
      p(z, anzahl("erledigt") + " erledigt · " + anzahl("uebersprungen") + " übersprungen · " + anzahl("offen") + " offen");
      const ul = z.appendChild(J.el("ul", { class: "uebersicht" }));
      for (const id of ids) {
        const s = eintrag(id).status, li = ul.appendChild(J.el("li"));
        li.append(J.el("span", { class: "name" }, TEXTE[id][0]), J.el("span", { class: "abzeichen " + s }, STATUS[s]));
        knopf(li, "Öffnen", () => zeigen(id, true), "leer").setAttribute("aria-label", TEXTE[id][0] + " öffnen");
      }
      if (stand.am_pc) {
        h3(z, "Zwei Dinge außerhalb von Jarvis");
        const l = z.appendChild(J.el("ul", { class: "punktliste" }));
        l.append(J.el("li", {}, "In der Claude-App die geplanten Aufgaben „Haru-4B beobachten“ und „KI-Radar“ einmal mit „Jetzt ausführen“ starten und die Freigaben bestätigen."),
          J.el("li", {}, "In der Claude-App die Desktop-Erweiterungen von Hostinger und PDF-Viewer ausschalten, wenn du sie nicht nutzt."));
      }
      const reihe = zeile(z);
      reihe.style.marginTop = "20px";
      if (stand.am_pc && !stand.fertig) {
        knopf(reihe, "Einrichtung abschließen", async () => {
          const r = await J.api("/api/einrichtung/abschliessen", { fertig: true });
          if (r.ok) location.assign("/"); else J.toast(r.fehler || "Fehler", true);
        });
        reihe.appendChild(J.el("a", { class: "knopf leer", href: "/" }, "Zur Zentrale"));
        p(z, "Nach dem Abschließen öffnet sich der Assistent nicht mehr von selbst. Du findest ihn unten in der Zentrale und in den Einstellungen.", "leise");
      } else {
        reihe.appendChild(J.el("a", { class: "knopf", href: "/" }, "Zur Zentrale"));
        if (stand.am_pc) {
          knopf(reihe, "Wieder beim Start anzeigen", async () => {
            const r = await J.api("/api/einrichtung/abschliessen", { fertig: false });
            if (!r.ok) return J.toast(r.fehler || "Fehler", true);
            stand.fertig = false; zeigen("abschluss");
          }, "leer");
          if (stand.fertig_am) p(z, "Abgeschlossen am " + stand.fertig_am.split("-").reverse().join(".") + ".", "leise");
        }
      }
    },
  };

  // ---------------------------------------------------------------- start
  async function starten() {
    const fehler = await laden();
    if (fehler) {
      $("s-titel").textContent = "Jarvis antwortet nicht";
      $("inhalt").replaceChildren();
      box($("inhalt"), fehler, "fehler");
      knopf(zeile($("inhalt")), "Erneut versuchen", () => location.reload());
      return;
    }
    const anker = (location.hash || "").slice(1);
    const offen = stand.schritte.find((s) => s.status === "offen" && s.id !== "abschluss");
    aktuell = liste().includes(anker) ? anker : offen && !stand.fertig ? offen.id : "abschluss";
    zeigen(aktuell);
  }

  document.addEventListener("DOMContentLoaded", () => {
    // Opened once in this browser tab: the Zentrale then no longer jumps here by itself
    try { sessionStorage.setItem(GESEHEN, "1"); } catch (e) { /* the Zentrale then does not redirect either */ }
    $("zurueck").addEventListener("click", () => gehen(-1));
    $("weiter").addEventListener("click", async () => {
      const schritt = aktuell;
      if (schmutzig() && !(await speichern())) { if (meldungen[schritt]) zeigen(schritt); return; }
      gehen(1);
    });
    $("ueberspringen").addEventListener("click", async () => { if (await merken(aktuell, "uebersprungen")) gehen(1); });
    // Back from the settings or the Live page: check the real state again, but never throw away typed input
    document.addEventListener("visibilitychange", async () => {
      const ruhig = () => !document.hidden && stand && seite && !beschaeftigt && !seite.offen && !schmutzig();
      if (ruhig() && !(await laden()) && ruhig()) zeigen(aktuell);
    });
    starten();
  });
})();
