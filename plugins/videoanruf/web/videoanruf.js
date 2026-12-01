/* Videoanruf plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* WhatsApp calls in the Zentrale.
   - The card: while a question waits ("Soll ich Daniel Klimke per Video anrufen?"), name and a shortened number with
     „Anrufen“ / „Abbrechen“. A click counts as the yes, just like a spoken one.
   - Gemini Live: the user's own words (the transcript of the microphone, never Jarvis' words) go to the server while a
     question waits. Whether they are a yes is decided there, not here and not by the AI.
   - During the call Jarvis is deaf and silent: Live ends, the classic microphone stops, the wake word pauses
     (plugin geminilive listens to "jarvis-videoanruf"), announcements are dropped, and for a video call the room
     watcher turns the camera up and releases it (JarvisWaechter.extern). Afterwards everything comes back.
   - The window „Anrufliste“ (menu Widgets): the people Jarvis may call, and the setup checklist.
   Text only via textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J || !J.widgetAnmelden) return;                       // only the Zentrale
  const ID = "videoanruf", BASE = "/api/plugin/videoanruf/";
  const S = { stand: null, timer: 0, aus: false, aktiv: "", hoerteVorher: false, karte: null, leiste: null, zeigt: "" };
  const views = new Set();
  const warte = (ms) => new Promise((ok) => setTimeout(ok, ms));
  window.JarvisVideoanruf = { laeuft: () => !!S.aktiv };

  // ------------------------------------------------------------------ server state
  async function laden() {
    if (S.aus) return;
    const r = await J.api(BASE + "status");
    if (r._status === 403 || r._status === 404) { S.aus = true; clearTimeout(S.timer); return; }   // paired device, plugin off
    if (!r.ok) return;
    S.stand = r;
    karteZeigen(r.anfrage);
    await anrufAbgleichen(r);
    for (const v of views) v(r);
  }
  function takt() {
    clearTimeout(S.timer);
    if (S.aus) return;
    const r = S.stand, eilig = r && (r.anfrage || r.anruf);
    S.timer = setTimeout(async () => { await laden(); takt(); }, eilig ? 700 : r && r.an ? 5000 : 30000);
  }
  async function senden(route, daten) {
    const r = await J.api(BASE + route, daten || {});
    if (!r.ok && r.fehler) J.toast(r.fehler, true, 8000);
    else if (r.text) J.toast(r.text, false, 6000);
    await laden();
    takt();
    return r;
  }

  // ------------------------------------------------------------------ the card
  function karteZeigen(a) {
    if (!a) { if (S.karte) { S.karte.remove(); S.karte = null; } return; }
    const art = a.art === "video" ? "Videoanruf" : "Sprachanruf";
    if (!S.karte || S.karte.dataset.id !== a.id) {
      if (S.karte) S.karte.remove();
      const k = J.el("div", { class: "va-karte", role: "alertdialog", "aria-label": "WhatsApp-" + art });
      k.dataset.id = a.id;
      const ja = J.el("button", { type: "button", class: "knopf" }, "Anrufen");
      const nein = J.el("button", { type: "button", class: "knopf leer" }, "Abbrechen");
      ja.addEventListener("click", () => { ja.disabled = nein.disabled = true; senden("zusage", { id: a.id, klick: true }); });
      nein.addEventListener("click", () => { ja.disabled = nein.disabled = true; senden("abbrechen"); });
      const knoepfe = J.el("div", { class: "va-knoepfe" });
      knoepfe.append(ja, nein);
      k.append(J.el("strong", {}, "WhatsApp-" + art), J.el("p", {}, a.name + " (" + a.nummer + ") "
        + (a.art === "video" ? "per Video anrufen?" : "anrufen?")), J.el("small", { class: "va-rest" }, ""), knoepfe,
        J.el("small", {}, "Oder sag „Ja“ bzw. „Nein“."));
      document.body.appendChild(k);
      S.karte = k;
    }
    S.karte.querySelector(".va-rest").textContent = "Gilt noch " + a.rest + " s";
  }

  // ------------------------------------------------------------------ deaf and silent during the call
  function leisteZeigen(r) {
    const a = r && r.anruf;
    if (!a) { if (S.leiste) { S.leiste.remove(); S.leiste = null; } return; }
    if (!S.leiste) {
      const l = J.el("div", { class: "va-leiste", role: "status" });
      const text = J.el("span", { class: "va-text" }, "");
      const hinweis = J.el("small", { class: "va-hinweis" }, "");
      const vorbei = J.el("button", { type: "button", class: "knopf klein" }, "Anruf ist vorbei");
      vorbei.addEventListener("click", () => { vorbei.disabled = true; senden("ende"); });
      l.append(text, hinweis, vorbei);
      document.body.appendChild(l);
      S.leiste = l;
    }
    const was = (a.art === "video" ? "Videoanruf" : "Anruf") + " mit " + a.name;
    S.leiste.querySelector(".va-text").textContent = a.phase === "laeuft" ? "📞 " + was + " · Jarvis hört nicht zu"
      : "📞 " + was + " wird gestartet …";
    S.leiste.querySelector(".va-hinweis").textContent = a.hinweis || "";
  }

  async function pausieren(a) {
    S.aktiv = a.id;
    window.dispatchEvent(new CustomEvent("jarvis-videoanruf", { detail: { an: true } }));      // wake word pauses
    const L = window.JarvisLive, K = J.klassisch, C = window.JarvisChat;
    if (L && L.aktiv && L.aktiv()) L.stop("WhatsApp-Anruf");
    S.hoerteVorher = !!(K && K.hoert && K.hoert());
    if (K && S.hoerteVorher) K.aufhoeren();
    if (C && C.unterbrechen) C.unterbrechen();
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    const W = window.JarvisWaechter;
    if (a.art === "video" && W && W.extern) {
      try { await Promise.race([W.extern(true), warte(4500)]); } catch (e) { console.warn(e); }
    }
    await J.api(BASE + "kamera_frei", { id: a.id });
  }
  function fortsetzen(letzter) {
    const id = S.aktiv;
    S.aktiv = "";
    window.dispatchEvent(new CustomEvent("jarvis-videoanruf", { detail: { an: false } }));
    const W = window.JarvisWaechter;
    if (W && W.extern) W.extern(false).catch((e) => console.warn(e));
    if (S.hoerteVorher && J.klassisch) J.klassisch.zuhoeren();
    S.hoerteVorher = false;
    if (letzter && letzter.id === id) {
      if (letzter.grund === "fehler") J.toast("Anruf nicht gestartet: " + letzter.text, true, 10000);
      else J.toast("Anruf beendet. Ich höre wieder zu.", false, 5000);
    }
  }
  async function anrufAbgleichen(r) {
    const a = r.anruf;
    if (a && S.aktiv !== a.id) await pausieren(a);             // also after a reload of the page during a call
    else if (!a && S.aktiv) fortsetzen(r.letzter);
    leisteZeigen(r);
  }
  // Announcements (room watcher and others) stay silent during the call, and nothing is read out
  const St = window.JarvisStimme;
  if (St && St.sagen) {
    const sagen = St.sagen;
    St.sagen = function () { return S.aktiv ? Promise.resolve() : sagen.apply(this, arguments); };
  }
  window.addEventListener("jarvis-zustand", (e) => {
    const C = window.JarvisChat;
    if (S.aktiv && (e.detail || {}).zustand === "sprechen" && C && C.unterbrechen) C.unterbrechen();
  });

  // ------------------------------------------------------------------ the yes in a Gemini Live call
  let zeile = "", pause = 0;
  async function zeileSenden() {
    const text = zeile.trim().slice(-200);
    if (!text) return;
    if (!(S.stand && S.stand.anfrage)) await laden();          // the question may be younger than our last look
    const a = S.stand && S.stand.anfrage;
    if (!a) return;
    const r = await J.api(BASE + "zusage", { id: a.id, text });
    if (r.gestartet || (r.ok && r.text)) { await laden(); takt(); }
  }
  function liveHoeren() {
    const L = window.JarvisLive;
    if (!L || !L.on) return false;
    L.on("transkript", (t) => {
      if (!t || t.wer !== "nutzer") return;                    // only what the microphone heard, never Jarvis
      zeile = t.neu ? String(t.teil || "") : zeile + String(t.teil || "");
      clearTimeout(pause);
      pause = setTimeout(zeileSenden, 600);
    });
    return true;
  }
  if (!liveHoeren()) setTimeout(liveHoeren, 3000);             // the Live plugin may load after this one

  window.addEventListener("jarvis-werkzeug", (e) => {
    const name = (e.detail || {}).name;
    if (name === "videoanruf" || name === "videoanruf_vorbereiten") laden().then(takt);
  });

  // ------------------------------------------------------------------ window „Anrufliste“
  const PRUEFLISTE = [
    "WhatsApp-App ist angemeldet und läuft (auch im Hintergrund genügt).",
    "In WhatsApp unter Einstellungen → Anrufe einmal Kamera EMEET PIXY, Mikrofon DGM20 und Lautsprecher wählen.",
    "Nicht die „EMEET Virtual Camera“ wählen, die zeigt oft nur Schwarz.",
    "Windows: DGM20 als Standard-Kommunikationsgerät (Sound → Aufnahme).",
    "Windows-Datenschutz: Kamera und Mikrofon für Desktop-Apps erlauben.",
    "„WhatsApp-Name“ = so, wie die Person oben im WhatsApp-Chat heißt. Nur bei genau diesem Namen wird angerufen.",
  ];
  function widget(box, f) {
    const kopf = J.el("div", { class: "va-stand" }), liste = J.el("div", { class: "va-liste" });
    const fuss = J.el("div", { class: "va-fuss" });
    box.append(kopf, liste, fuss);
    let zeilen = [], geladen = false;

    function feld(wert, platz, breit) {
      return J.el("input", { type: "text", value: wert || "", placeholder: platz, spellcheck: "false", class: breit ? "breit" : "" });
    }
    function zeileBauen(k) {
      const z = J.el("div", { class: "va-zeile" });
      const name = feld(k.name, "Name"), nummer = feld(k.nummer, "+49 …"), ruf = feld((k.rufnamen || []).join(", "), "Rufnamen, mit Komma");
      const wa = feld(k.whatsapp && k.whatsapp !== k.name ? k.whatsapp : "", "WhatsApp-Name (falls anders)");
      const weg = J.el("button", { type: "button", class: "knopf klein leer", title: "Entfernen" }, "✕");
      weg.addEventListener("click", () => { zeilen = zeilen.filter((x) => x.el !== z); z.remove(); });
      z.append(name, nummer, ruf, wa, weg);
      zeilen.push({ el: z, lesen: () => ({ name: name.value, nummer: nummer.value, rufnamen: ruf.value, whatsapp: wa.value }) });
      liste.appendChild(z);
    }
    async function holen() {
      const r = await J.api(BASE + "kontakte");
      if (!r.ok) { liste.replaceChildren(J.el("small", {}, r.fehler || "Jarvis ist nicht erreichbar.")); return; }
      liste.replaceChildren();
      zeilen = [];
      r.kontakte.forEach(zeileBauen);
      if (!r.kontakte.length) zeileBauen({});
      geladen = true;
    }
    const neu = J.el("button", { type: "button", class: "knopf klein leer" }, "+ Kontakt");
    neu.addEventListener("click", () => zeileBauen({}));
    const speichern = J.el("button", { type: "button", class: "knopf klein" }, "Speichern");
    speichern.addEventListener("click", async () => {
      if (!geladen) return;
      const daten = zeilen.map((x) => x.lesen()).filter((k) => k.name.trim() || k.nummer.trim());
      speichern.disabled = true;
      const r = await J.api(BASE + "kontakte", { kontakte: daten });
      speichern.disabled = false;
      if (!r.ok) return J.toast(r.fehler || "Nicht gespeichert.", true, 8000);
      J.toast("Anrufliste gespeichert (" + r.kontakte.length + ").", false, 4000);
      holen();
    });
    const knoepfe = J.el("div", { class: "va-knoepfe" });
    knoepfe.append(neu, speichern);
    const pruef = J.el("details", { class: "va-pruef" });
    const ul = J.el("ul");
    PRUEFLISTE.forEach((t) => ul.appendChild(J.el("li", {}, t)));
    pruef.append(J.el("summary", {}, "Einrichtung prüfen"), ul);
    const log = J.el("details", { class: "va-pruef" });
    const logListe = J.el("ul");
    log.append(J.el("summary", {}, "Letzte Anrufe"), logListe);
    fuss.append(knoepfe, pruef, log);

    function view(r) {
      const warn = !r.an ? "Aus: Einstellungen → Videoanruf → „WhatsApp-Anrufe per Sprache“." : r.hindernis || "";
      kopf.replaceChildren(...(warn ? [J.el("p", { class: "warnzeile" }, warn)] : []),
        J.el("small", {}, "Nur diese Personen ruft Jarvis an, und nur nach deinem Ja."));
      logListe.replaceChildren(...(r.protokoll.length ? r.protokoll.slice().reverse() : ["Noch keine."])
        .map((t) => J.el("li", {}, t)));
    }
    views.add(view);
    f.signal.addEventListener("abort", () => views.delete(view));
    if (S.stand) view(S.stand);
    holen();
  }

  document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/videoanruf/web/videoanruf.css" }));
  J.widgetAnmelden(ID, "Anrufliste", widget);
  laden().then(takt);
})();
