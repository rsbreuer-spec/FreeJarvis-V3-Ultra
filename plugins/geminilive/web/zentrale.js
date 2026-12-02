/* Gemini Live plugin: Live calls right in the Zentrale (main page). Live is the primary voice; when Google refuses
   (quota, rate limit, key), the microphone button goes back to the classic path for the rest of the browser session. Loaded by the core only while the plugin is active
   (plugin.json "zentrale"). The call itself lives in live-kern.js; this file connects it to the orb and the chat
   panel: a click on the orb starts and ends a call. What Jarvis shows (leinwand.js) opens as windows of the Zentrale.
   Voice only (the default): every question goes through the chat panel to the model chosen in the header
   (JarvisChat.fragen), so question and answer appear there like typed ones; Gemini's own captions only show as the
   live subtitle. With "Gemini denkt selbst" Gemini's captions are the chat lines, as before.
   Text only via textContent. */
"use strict";
(function () {
  const J = window.Jarvis, L = window.JarvisLive;
  const $ = (id) => document.getElementById(id);
  const ZUSTAND = { verbinden: ["denken", "Live verbindet …"], hoeren: ["hoeren", "Live · ich höre …"],
    denken: ["denken", "Live · denke nach …"], sprechen: ["sprechen", "Live · spreche …"], aus: ["bereit"] };
  const BILDKNOEPFE = { kamera: "k-kamera", bildschirm: "k-bildschirm" };
  const INFO = { nutzer: ["user", "gesprochen · Live"], jarvis: ["assistant", "Gemini Live denkt selbst · Cloud"] };
  const AUSFALL = "jarvis-live-ausfall";              // sessionStorage: why Live is off for this session
  const GRUENDE = { kontingent: ["Gemini-Kontingent erschöpft", "Der bezahlte Tarif hebt das Limit an."],
    schluessel: ["Gemini-Schlüssel ungültig", "Prüf ihn unter Einstellungen → KI."] };

  let modus = "klassisch";              // setting "sprachmodus": which call the microphone button starts
  let ui = null, ort = null, ausfall = "";
  let anruf = false, kosten = "", weckwort = false;      // what the tooltip of the orb says
  const zeilen = {};                    // current caption bubble per speaker
  const karten = new Map();             // tool call id -> approval cards in the chat

  const chat = () => window.JarvisChat;
  // diagnostic log (weckwort-log.js)
  const log = (e, d) => { if (window.JarvisWeckLog) window.JarvisWeckLog.log("zentrale." + e, d); };
  const unten = () => { const n = $("nachrichten"); n.scrollTop = n.scrollHeight; };
  // While the classic path listens (its follow-up time after an answer) a click means "stop listening", not "start a
  // Live call": on 01.12. 22:46 such a click opened a Live call that heard a dictation meant for another program.
  // With the chain (sprachmodus "kette", app/kette.js) the orb opens the chain's conversation instead of a Live call;
  // while Jarvis thinks or speaks, a click interrupts him and listens.
  const umschalten = () => {
    const klassisch = !L.aktiv() && J.klassisch && J.klassisch.hoert();
    const kette = !L.aktiv() && !klassisch && modus === "kette" && J.klassisch;
    log("knopf", { macht: L.aktiv() ? "auflegen" : klassisch ? "zuhoeren-beenden" : kette ? "kette" : "starten" });
    if (klassisch) return J.klassisch.aufhoeren();
    if (kette) return ketteHoeren();
    return L.aktiv() ? L.stop("Aufgelegt.") : L.start();
  };
  function ketteHoeren() {
    const C = chat();
    if (C && C.laeuft && C.laeuft() && C.abbrechen) C.abbrechen();
    if (C && C.unterbrechen) C.unterbrechen();
    J.zustand("hoeren", "Ja? Ich höre …");
    J.klassisch.zuhoeren();
  }
  // The orb is the call button (app/fenster.js). weckwort.js says whether "Hey Jarvis" is switched on here.
  function orb() {
    J.orbKnopf(anruf ? "Klicken zum Auflegen" + (kosten ? " · " + kosten : "")
      : (modus === "kette" ? "Klicken zum Reden (Kette)" : "Klicken für Live") + (weckwort ? " · oder sag „Hey Jarvis“" : ""), umschalten);
  }
  J.liveWeckwort = (an) => { if (an !== weckwort) { weckwort = an; orb(); } };

  function stil(name) {
    document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/geminilive/web/" + name }));
  }

  // Below the orb, and only while needed: mute during a call, and the wake word chip of weckwort.js on a problem
  function aufbauen() {
    const box = J.el("div", { class: "live-leiste" });
    const stumm = J.el("button", { type: "button", id: "live-stumm", class: "knopf klein leer", hidden: true }, "Stumm");
    stumm.addEventListener("click", () => L.stummSchalten(!L.stumm()));
    box.append(stumm);
    document.querySelector(".buehne-texte").appendChild(box);
    return { stumm };
  }

  // Approvals must be visible even when the chat panel is closed
  const chatZeigen = () => $("chat-panel").classList.remove("zu");

  function merken(grund) {
    log("rueckfall", { grund: grund || "vorbei, wieder Live" });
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
      ui.stumm.hidden = !an;
      anruf = an;
      if (!an) kosten = "";
      orb();
      J.zustand(zustand, text);
      // the (hidden) mark "where do your messages go?": a Live call always goes to the cloud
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
    // "Hey Jarvis": the call records already while it connects, so the orb listens at once
    L.on("weckruf", () => J.zustand("hoeren", ZUSTAND.hoeren[1]));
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
      if (L.mund()) {                                      // the chat panel shows the question and the answer itself
        const live = $("live");
        if (t.wer === "nutzer" && live) live.textContent = t.neu ? t.teil.replace(/^\s+/, "") : live.textContent + t.teil;
        return;
      }
      let z = zeilen[t.wer];
      if (t.neu || !z || !z.isConnected) z = zeilen[t.wer] = chat().blase(INFO[t.wer][0], "", INFO[t.wer][1]);
      z.textContent += z.textContent ? t.teil : t.teil.replace(/^\s+/, "");
      unten();
    });
    L.on("werkzeug", (w) => {
      if (w.name === "antwort_holen") { const live = $("live"); if (live) live.textContent = ""; return; }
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
    L.on("leinwand", (c) => {                              // the window itself: leinwand.js
      if (c.name !== "leinwand_zeigen") return;
      const zeile = chat().hinweis("Fenster: " + (c.args.titel || c.args.fenster || ""));
      const knopf = J.el("button", { type: "button", class: "knopf klein leer" }, "Wieder zeigen");
      knopf.addEventListener("click", () => window.Leinwand.zeigen(c.args));
      zeile.append(" ", knopf);
    });
    L.on("hinweis", (text) => chat().hinweis(text, true));
    L.on("kosten", (text) => { kosten = text; orb(); });
  }

  async function los() {
    const frage = Date.now();
    const s = await J.api("/api/plugin/geminilive/status");
    if (!s.ok) return;                                     // plugin off: stay invisible
    if (window.JarvisWeckLog) window.JarvisWeckLog.an(s.diagnose);
    modus = s.modus;
    log("status", { ms: Date.now() - frage, modus, live_bereit: s.bereit, grund: s.grund });
    stil("leinwand.css"); stil("zentrale.css");
    ui = aufbauen();
    weckwort = !!(s.weckwort && s.weckwort.an);
    orb();
    verdrahten();
    // Voice only: the chosen model answers through the chat panel (approvals, actions and history as when typing)
    // Is Gemini's voice the chosen one right now? Then it also reads the page's announcements (kern/chat.js)
    J.liveIstStimme = () => modus === "gemini_live" && !ausfall;
    L.gehirn = async (text, signal, id, zwischen) => {
      const zuruf = J.stimmeAusZuruf ? J.stimmeAusZuruf(text) : { stimme: null, rest: text };
      const andere = { anton: "Anton", jette: "Jette", flash: "Gemini Flash" }[zuruf.stimme];
      if (andere) {
        // "Jette, ...", "Flash, ...": that voice takes over this conversation; Gemini Live hangs up, the chat reads out
        log("zuruf.andere", { stimme: zuruf.stimme });
        chat().zuruf(zuruf.stimme);
        L.stop("Stimme gewechselt: " + andere + ".");
        if (zuruf.rest.trim()) setTimeout(() => chat().senden(zuruf.rest), 0);
        else if (J.klassisch) J.klassisch.zuhoeren();
        return "";
      }
      return chat().fragen(zuruf.stimme ? zuruf.rest : text, { signal, zwischen });
    };
    // A call silences everything the classic chat would say out loud
    L.on("zustand", (x) => {
      if (x !== "verbinden") return;
      chat().still();
      if (window.JarvisWach) window.JarvisWach.pruefen("anruf");          // the chosen model may be asleep (wach.js)
    });
    // hung up while the chosen model was still thinking: its answer comes anyway, in the chosen voice
    L.on("spaet", (x) => {
      log("spaet", { zeichen: x.text.length });
      if (window.JarvisStimme) window.JarvisStimme.sagen(x.text, { gewaehlt: true });
    });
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
