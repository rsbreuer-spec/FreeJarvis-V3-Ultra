/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Mikrofon und Weckwort. Zwei Wege: die Spracherkennung des Browsers (Chrome/Edge) oder die
   Ersatz-Stimme (app/hoeren-lokal.js + Whisper auf diesem PC), wenn sie eingeschaltet und eingerichtet ist.
   Modi (Einstellung „Mikrofon“): aus = nur auf Klick, nach_antwort = nach jeder Antwort wieder zuhören, immer = dauernd.
   Während Jarvis denkt oder spricht, hört er NICHT zu (sonst würde er seine eigene Stimme hören).
   Datenschutz: Die Spracherkennung von Chrome/Edge läuft über einen Online-Dienst des Herstellers. Bei „Strikt lokal“
   ist sie deshalb gesperrt. Die Ersatz-Stimme bleibt auf dem PC. */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const M = { rec: null, laeuft: false, einmal: false, pause: false, werte: {}, zustand: "bereit", wachBis: 0, pegel: null, neustarts: [],
    lokal: false, testen: false, liveWegBis: 0, danachZuhoeren: false, liveBeobachtet: false };
  const LIVE_PAUSE = 5 * 60000;        // after a connection error the microphone button stays local this long

  // A plugin may take over the microphone button (Gemini Live): J.mikroErsatz = {an(), laeuft(), titel(), klick()}.
  // While it does, the classic speech recognition stays off. It announces changes with the event "jarvis-mikro".
  const ersatz = () => (J.mikroErsatz && J.mikroErsatz.an() ? J.mikroErsatz : null);

  // The offline fallback voice takes the button back while it is being tested and for a while after Live could not be
  // reached. Everyone who asks the plugin an() then sees that (its wake word "Hey Jarvis" pauses, too). A running call
  // always keeps the button.
  const vorrang = () => M.lokal && (M.testen || Date.now() < M.liveWegBis);
  function vorrangEinbauen() {
    const x = J.mikroErsatz;
    if (!x || x.mitVorrang) return;
    const an = x.an;
    x.an = () => (x.laeuft() || !vorrang()) && an();
    x.mitVorrang = true;
  }

  function darf() {
    if (ersatz()) return false;
    if (!M.lokal && (!SR || M.werte.strikt_lokal)) return false;
    if (M.zustand === "denken" || M.zustand === "sprechen") return false;
    if (M.einmal) return true;
    // Live mode, but the plugin has not taken the button over yet (its scripts load after this one): never start
    // listening on our own in that gap. Afterwards ersatz() decides: the classic path runs only as the fallback.
    if (M.werte.sprachmodus === "gemini_live" && !J.mikroErsatz) return false;
    if (M.pause || M.werte.mikro === "aus") return false;
    return M.werte.mikro === "immer" || (M.werte.mikro === "nach_antwort" && M.nachAntwort);
  }

  function knopf() {
    const k = $("mikro"); if (!k) return;
    const x = ersatz();
    if (x) { k.classList.toggle("an", x.laeuft()); k.classList.remove("gesperrt"); k.title = x.titel(); return; }
    k.classList.toggle("an", M.laeuft);
    if (M.lokal) {
      k.classList.remove("gesperrt");
      k.title = (M.testen ? "Test der Ersatz-Stimme · " : "") +
        (M.laeuft ? "Ich höre zu (Whisper, auf diesem PC) · klicken zum Stoppen" : "Klicken und sprechen (bleibt auf diesem PC)");
      return;
    }
    k.classList.toggle("gesperrt", !SR || !!M.werte.strikt_lokal);
    k.title = !SR ? "Spracheingabe gibt es nur in Chrome oder Edge" :
      M.werte.strikt_lokal ? "Strikt lokal: Spracheingabe des Browsers ist gesperrt (läuft über einen Online-Dienst)" :
      M.laeuft ? "Ich höre zu · klicken zum Stoppen" : "Klicken und sprechen";
  }

  function abgleichen() {
    const soll = darf();
    if (soll && !M.laeuft) starten(); else if (!soll && M.laeuft) stoppen();
    knopf();
  }

  function beendet() {
    M.laeuft = false; M.einmal = false; knopf();
    if (darf()) {
      const jetzt = Date.now(); M.neustarts = M.neustarts.filter((x) => jetzt - x < 10000).concat(jetzt);
      setTimeout(abgleichen, M.neustarts.length > 6 ? 3000 : 250);
    } else pegel(false);
    if (M.zustand === "hoeren" && !ersatz()) J.zustand("bereit");
  }

  // The same job done on this PC. Callbacks of a recording that was replaced in the meantime are ignored.
  function lokaleErkennung() {
    let r = null;
    const meine = () => M.rec === r;
    r = J.lokalHoeren.erkennung({
      fortlaufend: !M.einmal && M.werte.mikro !== "aus",
      onstart: () => { if (meine()) { M.laeuft = true; knopf(); } },
      onpegel: (p) => { if (meine()) window.dispatchEvent(new CustomEvent("jarvis-pegel", { detail: { pegel: p } })); },
      onsprache: (an) => {
        if (!meine()) return;
        if (an && M.zustand === "bereit") J.zustand("hoeren");
        if (!an) { $("live").textContent = ""; if (M.zustand === "hoeren") J.zustand("bereit"); }
      },
      onverstehen: () => { if (meine()) J.zustand("hoeren", "Ich verstehe …"); },
      ontext: (t) => { if (!meine()) return; if (M.zustand === "hoeren") J.zustand("bereit"); gehoert(t); },
      onfehler: (text) => { if (!meine()) return; M.pause = true; J.toast(text, true, 6000); },
      onende: () => { if (meine()) beendet(); },
    });
    return r;
  }

  function erkennung() {
    if (M.lokal) return lokaleErkennung();
    const r = new SR();
    r.lang = M.werte.sprache || "de-DE"; r.interimResults = true; r.maxAlternatives = 1;
    r.continuous = !M.einmal && M.werte.mikro !== "aus";
    r.onstart = () => { M.laeuft = true; knopf(); pegel(true); };
    r.onresult = (e) => {
      let zwischen = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) gehoert(t); else zwischen += t;
      }
      if (zwischen.trim()) { $("live").textContent = zwischen; if (M.zustand === "bereit") J.zustand("hoeren"); }
    };
    r.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") { M.pause = true; J.toast("Mikrofon blockiert: links in der Adresszeile erlauben.", true, 6000); }
      else if (e.error === "audio-capture") { M.pause = true; J.toast("Kein Mikrofon gefunden.", true); }
      else if (e.error === "network") J.toast("Die Spracheingabe des Browsers braucht Internet.", true);
    };
    r.onend = beendet;
    return r;
  }

  function starten() { try { M.rec = erkennung(); M.rec.start(); } catch (e) { setTimeout(abgleichen, 600); } }
  function stoppen() { try { M.rec && M.rec.abort(); } catch (e) { /* schon aus */ } M.laeuft = false; pegel(false); }

  // Lautstärke für den Kern (pulsiert beim Zuhören). Eigener Mikrofon-Strom, nur solange zugehört wird.
  async function pegel(an) {
    if (an && !M.pegel && navigator.mediaDevices) {
      try {
        const st = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
        const ac = new (window.AudioContext || window.webkitAudioContext)();
        const an2 = ac.createAnalyser(); an2.fftSize = 512; ac.createMediaStreamSource(st).connect(an2);
        M.pegel = { st, ac, an: an2, d: new Uint8Array(512) };
        const tick = () => {
          if (!M.pegel) return;
          M.pegel.an.getByteTimeDomainData(M.pegel.d);
          let s = 0; for (const x of M.pegel.d) { const v = (x - 128) / 128; s += v * v; }
          window.dispatchEvent(new CustomEvent("jarvis-pegel", { detail: { pegel: Math.min(1, Math.sqrt(s / M.pegel.d.length) * 5) } }));
          requestAnimationFrame(tick);
        };
        tick();
      } catch (e) { M.pegel = null; }
    } else if (!an && M.pegel) {
      M.pegel.st.getTracks().forEach((t) => t.stop()); try { M.pegel.ac.close(); } catch (e) { /* egal */ }
      M.pegel = null; window.dispatchEvent(new CustomEvent("jarvis-pegel", { detail: { pegel: 0 } }));
    }
  }

  function gehoert(text) {
    text = text.trim(); $("live").textContent = "";
    if (!text) return;
    if (M.werte.weckwort_an && !M.einmalKlick) {
      const w = (M.werte.weckwort || "Jarvis").toLowerCase(), i = text.toLowerCase().indexOf(w);
      const rest = M.lokal ? J.lokalHoeren.ohneWeckwort(text, w)
        : i < 0 ? null : (text.slice(0, i) + text.slice(i + w.length)).replace(/^[\s,.!?]+|[\s,]+$/g, "");
      if (rest === null && Date.now() > M.wachBis) return;
      if (rest !== null) text = rest;
      if (text.length < 2) { M.wachBis = Date.now() + 8000; J.zustand("hoeren", "Ja? Ich höre …"); return; }
    }
    M.wachBis = 0; M.einmalKlick = false; M.nachAntwort = false;
    const zuruf = J.stimmeAusZuruf(text, M.werte.weckwort);
    if (zuruf.stimme === "live" && window.JarvisLive && !window.JarvisLive.aktiv()) {
      return window.JarvisLive.start({ frage: zuruf.rest });          // "Charon, ...": Gemini speaks from here on
    }
    if (zuruf.stimme && window.JarvisChat && window.JarvisChat.zuruf) {
      window.JarvisChat.zuruf(zuruf.stimme);
      text = zuruf.rest;
      if (!text.trim()) { J.zustand("hoeren", "Ja? Ich höre …"); M.einmal = true; M.einmalKlick = true; return; }
    }
    if (window.JarvisChat && !window.JarvisChat.laeuft()) window.JarvisChat.senden(text, { gesprochen: true });
  }

  // Voice by call: right after the wake word the first word may name a voice. "Jette, wie wird das Wetter?" ->
  // {stimme: "jette", rest: "wie wird das Wetter?"}. Tolerant: case, punctuation, a leading greeting or the rest of the
  // wake word ("Hallo Jette", "Jarvis, Anton, ..."), and what Whisper makes of the names. Pure (tests/stimmwahl.js).
  // weckwort: the wake word as set (it is not always "Hey Jarvis"). Without a name: stimme null, rest = the text.
  const ZURUF = { jette: "jette", jetta: "jette", jetter: "jette", yette: "jette", jete: "jette", anton: "anton",
    charon: "live", sharon: "live", karon: "live", charron: "live", gemini: "live", dschemini: "live",
    flash: "flash", flasch: "flash", flesh: "flash", flesch: "flash" };       // Gemini Flash reads out
  const VORWORT = new Set(["hey", "hei", "hi", "hallo", "ok", "okay", "na", "du", "also", "jarvis"]);
  J.stimmeAusZuruf = function (text, weckwort) {
    const t = String(text || "");
    const wort = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const extra = new Set(String(weckwort || "").split(/\s+/).map(wort).filter(Boolean));
    const re = /[\p{L}\p{N}']+/gu;
    let m, rest = 0;
    for (let i = 0; i < 4 && (m = re.exec(t)); i++) {
      const w = wort(m[0]);
      if (ZURUF[w]) {
        rest = m.index + m[0].length;
        const danach = t.slice(rest).replace(/^[\s,.!?:;-]+/, "");
        return { stimme: ZURUF[w], rest: danach };
      }
      if (!VORWORT.has(w) && !extra.has(w)) break;
    }
    return { stimme: null, rest: t };
  };

  // The classic voice path behind a small interface: whoever replaces the speech stack replaces this object. Its users
  // are the microphone button and the fallback of plugin geminilive. (Chat answers are read out by kern/chat.js.)
  J.klassisch = {
    hoert: () => M.laeuft,
    zuhoeren() {
      M.pause = false; M.einmal = M.werte.mikro === "aus"; M.einmalKlick = true;
      if (M.zustand === "sprechen") J.zustand("bereit");
      abgleichen();
    },
    aufhoeren() { M.pause = M.werte.mikro !== "aus"; M.einmal = false; stoppen(); knopf(); },
    sprechen(text) { if (M.werte.stimme !== "aus" && window.JarvisChat) window.JarvisChat.vorlesen(text); },
  };

  function klick() {
    const x = ersatz();
    if (x) return x.klick();
    if (!M.lokal && !SR) return J.toast("Spracheingabe gibt es nur in Chrome oder Edge. Schreiben geht überall.", true, 5000);
    if (!M.lokal && M.werte.strikt_lokal) return J.toast("Strikt lokal ist an: Die Spracheingabe des Browsers läuft über einen Online-Dienst und ist deshalb gesperrt.", true, 6000);
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    if (window.JarvisChat && window.JarvisChat.unterbrechen) window.JarvisChat.unterbrechen();
    if (J.klassisch.hoert()) J.klassisch.aufhoeren(); else J.klassisch.zuhoeren();
  }

  // Plugin geminilive switches to the classic mode itself when the quota or the key is the problem (event "ende" with a
  // reason). Any other failed call - no internet, an error at Google - is handled here: say so and listen locally.
  function liveBeobachten() {
    const L = window.JarvisLive;
    if (!L || M.liveBeobachtet) return;
    M.liveBeobachtet = true;
    L.on("zustand", (x) => { if (x === "hoeren") M.liveWegBis = 0; });
    L.on("ende", (e) => {
      if (!M.lokal || !e.fehler || e.grund || /permission|mikro|requested device/i.test(e.text)) return;    // not the network
      M.liveWegBis = Date.now() + LIVE_PAUSE;
      M.pause = false;
      setTimeout(() => window.dispatchEvent(new CustomEvent("jarvis-mikro")), LIVE_PAUSE + 500);    // back to Live
      window.JarvisChat.hinweis("Gemini Live ist nicht erreichbar, ich höre jetzt auf diesem PC zu. Ein Klick auf den Orb versucht es erneut.", true);
      M.danachZuhoeren = true;
      if (M.werte.stimme === "aus") nachAnsage();
      else J.klassisch.sprechen("Live ist nicht erreichbar, ich mache lokal weiter.");
      window.dispatchEvent(new CustomEvent("jarvis-mikro"));
    });
  }
  function nachAnsage() {
    if (!M.danachZuhoeren) return;
    M.danachZuhoeren = false;
    J.klassisch.zuhoeren();
  }

  window.addEventListener("jarvis-zustand", (e) => { M.zustand = (e.detail || {}).zustand || "bereit"; abgleichen(); });
  window.addEventListener("jarvis-vorlesen-ende", () => { M.nachAntwort = true; abgleichen(); nachAnsage(); });
  window.addEventListener("jarvis-mikro", () => { vorrangEinbauen(); liveBeobachten(); abgleichen(); });

  document.addEventListener("DOMContentLoaded", async () => {
    const ws = await J.api("/api/einstellungen");
    const h = await J.api("/api/hoeren");
    M.werte = ws.werte || {};
    M.lokal = !!(h.ok && h.erkennung && J.lokalHoeren && J.lokalHoeren.geht());
    M.testen = M.lokal && !!h.testen;
    M.nachAntwort = M.werte.mikro === "immer";
    $("mikro").addEventListener("click", klick);
    window.dispatchEvent(new CustomEvent("jarvis-mikro"));
    if (M.testen && window.JarvisChat) {
      window.JarvisChat.hinweis("Test der Ersatz-Stimme ist an: Der Mikrofon-Knopf hört mit Whisper zu. Ausschalten unter Einstellungen → Stimme & Mikrofon.");
    }
  });
})();
