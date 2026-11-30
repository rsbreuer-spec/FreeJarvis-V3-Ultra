/* Gemini Live plugin: Live calls right in the Zentrale (main page). Live is the primary voice; when Google refuses
   (quota, rate limit, key), the microphone button goes back to the classic path for the rest of the browser session. Loaded by the core only while the plugin is active
   (plugin.json "zentrale"). The call itself lives in live-kern.js; this file connects it to the orb, the chat panel,
   the header buttons and the canvas overlay. Text only via textContent. */
"use strict";
(function () {
  const J = window.Jarvis, L = window.JarvisLive;
  const $ = (id) => document.getElementById(id);
  const ZUSTAND = { verbinden: ["denken", "Live verbindet …"], hoeren: ["hoeren", "Live · ich höre …"],
    denken: ["denken", "Live · denke nach …"], sprechen: ["sprechen", "Live · spreche …"], aus: ["bereit"] };
  const BILDKNOEPFE = { kamera: "k-kamera", bildschirm: "k-bildschirm" };
  const INFO = { nutzer: ["user", "gesprochen · Live"], jarvis: ["assistant", "Gemini Live · Cloud"] };
  const AUSFALL = "jarvis-live-ausfall";              // sessionStorage: why Live is off for this session
  const GRUENDE = { kontingent: ["Gemini-Kontingent erschöpft", "Der bezahlte Tarif hebt das Limit an."],
    schluessel: ["Gemini-Schlüssel ungültig", "Prüf ihn unter Einstellungen → KI."] };

  let modus = "klassisch";              // setting "sprachmodus": which call the microphone button starts
  let ui = null, ort = null, ausfall = "";
  const zeilen = {};                    // current caption bubble per speaker
  const karten = new Map();             // tool call id -> approval cards in the chat

  const chat = () => window.JarvisChat;
  const unten = () => { const n = $("nachrichten"); n.scrollTop = n.scrollHeight; };
  const umschalten = () => (L.aktiv() ? L.stop("Aufgelegt.") : L.start());

  function stil(name) {
    document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/geminilive/web/" + name }));
  }

  function aufbauen() {
    const box = J.el("span", { class: "live-leiste" });
    const anruf = J.mitIcon("button", { type: "button", id: "live-anruf", class: "knopf klein" }, "mikro", "Live starten");
    const stumm = J.el("button", { type: "button", id: "live-stumm", class: "knopf klein leer", hidden: true }, "Stumm");
    const kosten = J.el("small", { id: "live-kosten", class: "leise" });
    anruf.addEventListener("click", umschalten);
    stumm.addEventListener("click", () => L.stummSchalten(!L.stumm()));
    box.append(anruf, stumm, kosten);
    const kopf = document.querySelector(".oben");
    kopf.insertBefore(box, kopf.querySelector(".werkzeuge"));

    const flaeche = J.el("section", { class: "live-leinwand glas", "aria-label": "Leinwand", hidden: true });
    const zu = J.el("button", { type: "button", class: "knopf klein leer zu" }, "Schließen");
    zu.addEventListener("click", () => { flaeche.hidden = true; });
    flaeche.append(zu, J.el("div", { id: "leinwand", class: "leinwand" }));
    document.body.appendChild(flaeche);
    return { anruf, text: anruf.querySelector("span"), stumm, kosten, flaeche };
  }

  // Approvals must be visible even when the chat panel is closed
  function chatZeigen() {
    $("chat-panel").classList.remove("zu");
    const k = document.querySelector('.schiene [data-ziel="chat"]');
    if (k) k.classList.add("aktiv");
  }

  function merken(grund) {
    ausfall = grund;
    try { if (grund) sessionStorage.setItem(AUSFALL, grund); else sessionStorage.removeItem(AUSFALL); } catch (e) { /* egal */ }
    window.dispatchEvent(new CustomEvent("jarvis-mikro"));          // the microphone button changes its job
  }

  // One line in the chat with a retry button. Returns the short sentence, so that it can also be said.
  function ausfallMelden(detail) {
    const [was, rat] = GRUENDE[ausfall];
    const wie = $("ort").textContent === "LOKAL" ? "spreche jetzt lokal" : "mache jetzt klassisch";
    const satz = was + ", ich " + wie + " weiter.";
    const knopf = J.el("button", { type: "button", class: "knopf klein live-erneut" }, "Live erneut versuchen");
    knopf.addEventListener("click", () => L.start());
    document.querySelectorAll(".live-erneut").forEach((k) => k.remove());       // only the newest line offers it
    const zeile = chat().hinweis(satz + " " + rat, true);
    if (detail) zeile.title = detail;
    zeile.append(" ", knopf);
    return satz;
  }

  function verdrahten() {
    L.on("zustand", (x) => {
      const [zustand, text] = ZUSTAND[x] || ["bereit"];
      const an = x !== "aus";
      ui.text.textContent = an ? "Auflegen" : "Live starten";
      ui.anruf.classList.toggle("an", an);
      ui.stumm.hidden = !an;
      J.zustand(zustand, text);
      // header badge "where do your messages go?": a Live call always goes to the cloud
      const o = $("ort");
      if (an) {
        if (!ort) ort = { text: o.textContent, klasse: o.className };
        o.textContent = "CLOUD"; o.className = "abzeichen cloud";
      } else if (ort) { o.textContent = ort.text; o.className = ort.klasse; ort = null; }
      if (x === "hoeren" && ausfall) {                    // Live works again
        merken("");
        document.querySelectorAll(".live-erneut").forEach((k) => k.remove());
      }
      window.dispatchEvent(new CustomEvent("jarvis-mikro"));
    });
    L.on("ende", (e) => {
      if (GRUENDE[e.grund]) {
        merken(e.grund);
        J.klassisch.sprechen(ausfallMelden(e.text));      // afterwards the classic path listens as it is set up
      } else if (e.text) chat().hinweis(e.text, e.fehler);
    });
    L.on("stumm", (an) => { ui.stumm.classList.toggle("aktiv", an); ui.stumm.textContent = an ? "Mikro an" : "Stumm"; });
    L.on("pegel", (p) => window.dispatchEvent(new CustomEvent("jarvis-pegel",
      { detail: { pegel: Math.min(1, p.ein * 2), ausgabe: L.aktiv() ? p.aus : undefined } })));
    L.on("bild", (art) => {
      for (const [a, id] of Object.entries(BILDKNOEPFE)) $(id).classList.toggle("aktiv", a === art);
    });
    L.on("transkript", (t) => {
      let z = zeilen[t.wer];
      if (t.neu || !z || !z.isConnected) z = zeilen[t.wer] = chat().blase(INFO[t.wer][0], "", INFO[t.wer][1]);
      z.textContent += z.textContent ? t.teil : t.teil.replace(/^\s+/, "");
      unten();
    });
    L.on("werkzeug", (w) => {
      if (!w.name.startsWith("leinwand_")) chat().hinweis("Werkzeug: " + w.name, false, "werkzeug");
      window.dispatchEvent(new CustomEvent("jarvis-werkzeug", { detail: { name: w.name } }));
    });
    L.on("ereignis", ({ id, ereignis }) => {
      if (ereignis.t === "aktion") {                       // same cards as in the chat, approvals via /api/freigabe
        if (ereignis.typ === "freigabe") chatZeigen();
        const karte = chat().aktion(ereignis);
        if (karte) karten.set(id, (karten.get(id) || []).concat(karte));
      } else if (ereignis.t === "mission" && ereignis.phase === "ergebnis" && !ereignis.ok) {
        chat().hinweis(ereignis.info, true);
      }
    });
    L.on("werkzeug-ende", (w) => {                         // an unanswered approval card can no longer be answered
      for (const k of karten.get(w.id) || []) {
        const z = k.querySelector(".zeile");
        if (z && z.querySelector("button:not(:disabled)")) z.replaceChildren(J.el("small", {}, "Nicht mehr offen."));
      }
      karten.delete(w.id);
    });
    L.on("leinwand", (c) => {
      ui.flaeche.hidden = c.name !== "leinwand_zeigen";    // visible before drawing: the diagram measures its width
      if (c.name === "leinwand_zeigen") chat().hinweis("Leinwand: " + (c.args.titel || ""));
    });
    L.on("hinweis", (text) => chat().hinweis(text, true));
    L.on("kosten", (text) => { ui.kosten.textContent = text; });
  }

  async function los() {
    const s = await J.api("/api/plugin/geminilive/status");
    if (!s.ok) return;                                     // plugin off: stay invisible
    modus = s.modus;
    stil("leinwand.css"); stil("zentrale.css");
    ui = aufbauen();
    verdrahten();
    // A call silences everything the classic chat would say out loud
    L.on("zustand", (x) => { if (x === "verbinden") chat().still(); });
    J.mikroErsatz = {                                      // the microphone button below the chat (app/stimme.js)
      an: () => L.aktiv() || (modus === "gemini_live" && !ausfall),
      laeuft: () => L.aktiv(),
      titel: () => (L.aktiv() ? "Live-Gespräch läuft · klicken zum Auflegen" : "Live-Gespräch mit Jarvis starten"),
      klick: umschalten,
    };
    let gemerkt = "";
    try { gemerkt = sessionStorage.getItem(AUSFALL) || ""; } catch (e) { /* egal */ }
    if (modus === "gemini_live" && GRUENDE[gemerkt]) { merken(gemerkt); ausfallMelden(); }        // page reloaded
    else window.dispatchEvent(new CustomEvent("jarvis-mikro"));
  }

  los();
})();
