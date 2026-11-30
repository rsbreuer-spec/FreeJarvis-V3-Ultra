/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Setup assistant, step "Weckwort: nur deine Stimme": guided recording of the own "Hey Jarvis",
   20 s of other sound, learning and a trial. The microphone goes only into the wake word worker of the plugin Gemini
   Live on this PC; what is saved are numbers (module stimmprofil), never sound. */
"use strict";
(function () {
  const J = window.Jarvis;
  const PFAD = "/plugins/geminilive/web/";
  const ANZAHL = 15;                // times "Hey Jarvis"
  const ANTWORT_MAX = 45000;        // ms until the worker must have answered a command
  const KANAL = "jarvis-weckwort";  // the listener of the Zentrale pauses while this page records (weckwort.js)
  const NICHT_DA = "Jarvis ist nicht erreichbar. Starte Jarvis (Doppelklick auf dienst\\jarvis-start.vbs im Jarvis-Ordner) und versuch es dann noch einmal.";
  const zahl = (x) => (x || 0).toFixed(2).replace(".", ",");
  const warte = (ms) => new Promise((r) => setTimeout(r, ms));

  // The listener(s) of the Zentrale, also in other windows of this browser
  function sagen(lernt) {
    if (!window.BroadcastChannel) return;
    const k = new window.BroadcastChannel(KANAL);
    k.postMessage({ lernen: lernt });
    k.close();
  }

  /* h: the building blocks of the assistant: {p, h3, box, knopf, zeile, seite, schalter(), neu()}
     d: {geladen, profil} of /api/einrichtung */
  function bauen(z, d, h) {
    const profil = d.profil || { vorhanden: false };
    const kopfzeile = profil.vorhanden
      ? "Stimmprofil vom " + String(profil.erstellt).replace(/^(\d+)-(\d+)-(\d+)/, "$3.$2.$1") + " (" + profil.aufnahmen + "× „Hey Jarvis“)."
      : "Noch kein Stimmprofil: Jarvis reagiert auf jede Stimme, die „Hey Jarvis“ sagt.";
    const ul = z.appendChild(J.el("ul", { class: "pruefliste" }));
    const li = ul.appendChild(J.el("li", { class: profil.vorhanden ? "gut" : "warn" }));
    li.append(J.icon(profil.vorhanden ? "check" : "warnung"), J.el("span", {}, kopfzeile));
    if (profil.vorhanden) h.schalter();                    // "only my voice" on or off
    h.box(z, "Stimmmerkmale sind biometrische Daten. Es wird kein Ton gespeichert, nur Zahlen auf diesem PC. Das ist "
      + "Komfort, keine Anmeldung: Eine Aufnahme deiner Stimme oder eine sehr ähnliche Stimme kommt durch.", "warn");

    h.h3(z, profil.vorhanden ? "Neu einsprechen" : "Stimme einsprechen");
    h.p(z, "Dauert etwa zwei Minuten: " + ANZAHL + "× „Hey Jarvis“, dann 20 Sekunden anderer Ton, dann eine Probe. "
      + "Sitz und sprich so wie sonst, am selben Mikrofon. Während der ersten " + ANZAHL + " Male sollte es ruhig sein. "
      + "Läuft die Zentrale in einem anderen Browser oder Fenster-Profil, schließe sie dort so lange.");
    const karte = z.appendChild(J.el("div", { class: "lernkarte", role: "status" }));
    const [kopf, gross, mitte, klein] = ["lern-kopf", "anweisung", "countdown", "lern-klein"].map((k) => karte.appendChild(J.el("p", { class: k })));
    const pegel = z.appendChild(J.el("progress", { class: "pegel", max: 100, value: 0, "aria-label": "Mikrofonpegel", hidden: true }));
    const reihe = h.zeile(z);
    const los = h.knopf(reihe, profil.vorhanden ? "Neu einsprechen" : "Einsprechen starten", () => ablauf(), "gross");
    const weiter = h.knopf(reihe, "Nochmal", () => antworten("nochmal"), "gross");
    const vorn = h.knopf(reihe, "Von vorn", () => antworten("vorn"), "leer");
    const ab = h.knopf(reihe, "Abbrechen", () => abbrechen(), "leer");

    let lauf = null;                  // the running session: {worker, strom, ctx, takt, ende, wahl, antwort}
    function knoepfe(...an) {
      for (const k of [los, weiter, vorn, ab]) k.hidden = !an.includes(k);
    }
    function zeigen(art, oben, text, unten, zeichen) {
      karte.className = "lernkarte" + (art ? " " + art : "");
      kopf.textContent = oben; gross.textContent = text; klein.textContent = unten;
      mitte.replaceChildren(...(zeichen ? [J.icon(zeichen)] : []));
    }
    // waits for one of the buttons
    function wahl(...an) {
      knoepfe(...an, ab);
      return new Promise((r) => { lauf.wahl = r; });
    }
    function antworten(x) {
      if (lauf && lauf.wahl) { const r = lauf.wahl; lauf.wahl = null; knoepfe(ab); r(x); }
    }

    function aufraeumen() {
      const l = lauf;
      lauf = null;
      if (!l) return;
      clearInterval(l.takt);
      if (l.strom) l.strom.getTracks().forEach((t) => t.stop());
      if (l.ctx) l.ctx.close();
      if (l.worker) l.worker.terminate();
      h.seite.offen = false;
      pegel.hidden = true;
      sagen(false);
    }
    function abbrechen() {
      aufraeumen();
      zeigen("", "Abgebrochen", "Nichts wurde gespeichert", "");
      knoepfe(los);
    }
    h.seite.ende.push(aufraeumen);

    // Sends a command to the worker and waits for its answer of the wanted type; "rest" messages go to `dabei`
    function fragen(befehl, typ, dabei) {
      const l = lauf;
      return new Promise((ok, nein) => {
        const uhr = setTimeout(() => nein(new Error("Vom Mikrofon kommt nichts an. Ist das richtige Mikrofon angeschlossen?")), ANTWORT_MAX);
        l.antwort = (m) => {
          if (m.typ === "fehler") { clearTimeout(uhr); return nein(new Error(m.text)); }
          if (m.typ !== typ) return;
          if (typ === "aufnahme" && !m.fertig) return dabei && dabei(m);
          clearTimeout(uhr);
          ok(m);
        };
        if (befehl) l.worker.postMessage(befehl);
      });
    }

    async function oeffnen() {
      const l = lauf;
      const status = await J.api("/api/plugin/geminilive/status");
      if (!status.ok) throw new Error(status._status === 0 ? NICHT_DA : status.fehler || "Gemini Live antwortet nicht.");
      l.schwelle = (status.weckwort || {}).schwelle || 0.5;
      l.worker = new Worker(PFAD + "weckwort-worker.js", { type: "module" });
      l.worker.onmessage = (e) => { if (e.data.typ !== "log" && l.antwort) l.antwort(e.data); };
      l.worker.onerror = (e) => { if (l.antwort) l.antwort({ typ: "fehler", text: e.message || "Das Weckwort-Modul startet nicht." }); };
      await fragen({ typ: "laden", schwelle: l.schwelle }, "bereit");
      if (lauf !== l) return;
      // exactly like the listener (weckwort.js), so that the voice sounds the same later
      const strom = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (lauf !== l) return strom.getTracks().forEach((t) => t.stop());
      l.strom = strom;
      l.ctx = new AudioContext({ sampleRate: 16000 });
      await l.ctx.audioWorklet.addModule(PFAD + "weckwort-mikro.js");
      if (lauf !== l) return;
      const knoten = new AudioWorkletNode(l.ctx, "weckwort-mikro"), kanal = new MessageChannel();
      l.worker.postMessage({ typ: "lernton", port: kanal.port1 }, [kanal.port1]);
      knoten.port.postMessage({ ziel: kanal.port2 }, [kanal.port2]);
      knoten.port.onmessage = (e) => { pegel.value = Math.round(Math.sqrt(e.data.pegel) * 100); };
      l.ctx.createMediaStreamSource(strom).connect(knoten);
      if (l.ctx.state !== "running") await l.ctx.resume();
      pegel.hidden = false;
    }

    // true: the take worked; false: given up or "from the start"
    async function aufnehmen(art, vorher, grund, dabei) {
      const l = lauf;
      for (;;) {
        vorher();
        const e = await fragen({ typ: "aufnahme", art, schwelle: l.schwelle }, "aufnahme", dabei);
        if (lauf !== l) return null;
        if (e.ok) return e;
        zeigen("fehler", "Noch nicht", grund(e), "Klick auf „Nochmal“.", "warnung");
        if ((await wahl(weiter, vorn)) === "vorn" || lauf !== l) return null;
      }
    }

    // One round: record, learn, try. Returns true when saved, false for "from the start".
    async function runde(l) {
      for (let n = 0; n < ANZAHL; n++) {
        const e = await aufnehmen("weck",
          () => zeigen("", (n + 1) + " von " + ANZAHL, "Sag jetzt „Hey Jarvis“", "Normal sprechen, wie sonst auch."),
          (x) => (x.grund === "still" ? "Es kam kein Ton an" : "Ich habe kein „Hey Jarvis“ erkannt"));
        if (!e) return false;
        zeigen("gut", (n + 1) + " von " + ANZAHL, "Gehört", "", "check");
        await warte(900);
        if (lauf !== l) return false;
      }
      zeigen("", "Zweiter Teil", "Jetzt 20 Sekunden normal reden oder ein Video laufen lassen",
        "Nicht „Hey Jarvis“ sagen. Starte erst das Video, dann klick auf „Los“.");
      weiter.textContent = "Los";
      const bereit = await wahl(weiter, vorn);
      weiter.textContent = "Nochmal";
      if (bereit === "vorn" || lauf !== l) return false;
      const reden = await aufnehmen("reden",
        () => zeigen("", "Zweiter Teil: noch 20 Sekunden", "Rede weiter oder lass das Video laufen", "Nicht „Hey Jarvis“ sagen."),
        () => "Es war zu still",
        (x) => { kopf.textContent = "Zweiter Teil: noch " + x.rest + " Sekunden"; });
      if (!reden) return false;
      zeigen("", "Einen Moment", "Ich lerne deine Stimme …", "Das Video kannst du jetzt anhalten.");
      knoepfe(ab);
      const gelernt = await fragen({ typ: "lernen" }, "gelernt");
      if (lauf !== l) return false;
      await warte(1500);                                          // time to stop the video
      const probe = await aufnehmen("probe",
        () => zeigen("", "Probe", "Sag „Hey Jarvis“", "Jetzt prüft Jarvis wie später im Betrieb."),
        (x) => (x.grund === "stimme"
          ? "Gehört, aber die Stimme passt nicht genug (" + zahl(x.stimme) + ", nötig " + zahl(gelernt.modell.schwelle) + ")"
          : "Ich habe kein „Hey Jarvis“ erkannt"));
      if (!probe) return false;
      const r = await J.api("/api/stimmprofil", gelernt.modell);
      if (!r.ok) throw new Error(r._status === 0 ? NICHT_DA : r.fehler || "Speichern fehlgeschlagen.");
      zeigen("gut", "Fertig und gespeichert", "„Hey Jarvis“ erkannt", "Deine Stimme: " + zahl(probe.stimme) + " (nötig "
        + zahl(gelernt.modell.schwelle) + "). Ab jetzt zählt nur deine Stimme.", "check");
      return true;
    }

    async function ablauf() {
      aufraeumen();
      const l = (lauf = { takt: 0 });
      h.seite.offen = true;
      knoepfe(ab);
      zeigen("", "Einen Moment", "Weckwort wird geladen …", "");
      sagen(true);
      l.takt = setInterval(() => sagen(true), 2000);
      try {
        for (;;) {
          await oeffnen();
          if (lauf !== l) return;
          if (await runde(l)) break;
          if (lauf !== l) return;
          // "Von vorn": a fresh worker forgets everything
          if (l.strom) l.strom.getTracks().forEach((t) => t.stop());
          if (l.ctx) l.ctx.close();
          l.worker.terminate();
        }
        aufraeumen();
        knoepfe();
        await h.neu();
      } catch (e) {
        if (lauf !== l) return;
        aufraeumen();
        zeigen("fehler", "Fehler", e.name === "NotAllowedError" ? "Mikrofon blockiert: links in der Adresszeile erlauben."
          : e.name === "NotFoundError" ? "Kein Mikrofon gefunden." : e.message || e.name, "", "warnung");
        knoepfe(los);
      }
    }

    zeigen("", ANZAHL + "× „Hey Jarvis“ · 20 Sekunden anderer Ton · Probe", "Klick auf „" + los.textContent + "“", "");
    knoepfe(los);

    if (profil.vorhanden) {
      let sicher = false;
      const weg = h.knopf(h.zeile(z), "Stimmprofil löschen", async () => {
        if (!sicher) { sicher = true; weg.textContent = "Wirklich löschen?"; return; }
        const r = await J.api("/api/stimmprofil/loeschen", {});
        if (!r.ok) return J.toast(r.fehler || "Fehler", true);
        sagen(false);                                             // the Zentrale forgets it at once
        await h.neu();
      }, "leer");
    }
  }

  window.JarvisStimmeLernen = { bauen, ANZAHL };
})();
