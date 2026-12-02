/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Mikrofon und Weckwort. Zwei Wege: die Spracherkennung des Browsers (Chrome/Edge) oder die
   Ersatz-Stimme (app/hoeren-lokal.js + Whisper auf diesem PC), wenn sie eingeschaltet und eingerichtet ist.
   Modi (Einstellung „Mikrofon“): aus = nur auf Klick, nach_antwort = nach jeder Antwort wieder zuhören, immer = dauernd.
   Während Jarvis denkt oder spricht, hört er NICHT zu (sonst würde er seine eigene Stimme hören).
   Gesprächsmodus (Mikrofon „aus“, Einstellung „gespraech_folge_sekunden“): Hat ein Klick oder „Hey Jarvis“ eine Frage
   geöffnet, hört er nach jeder Antwort noch einmal ohne Weckwort zu, bis Stille, Verabschiedung oder Klick es beenden.
   Kette (Einstellung „sprachmodus“ = kette, app/kette.js): der gleiche Weg als Gespräch, mit eigener Wartezeit nach der
   Antwort („kette_nachhoeren“), Stoppuhr je Stufe und Unterbrechen durch Reinreden.
   Datenschutz: Die Spracherkennung von Chrome/Edge läuft über einen Online-Dienst des Herstellers. Bei „Strikt lokal“
   ist sie deshalb gesperrt. Die Ersatz-Stimme bleibt auf dem PC. */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const M = { rec: null, laeuft: false, einmal: false, pause: false, werte: {}, zustand: "bereit", wachBis: 0, pegel: null, neustarts: [],
    lokal: false, testen: false, liveWegBis: 0, danachZuhoeren: false, liveBeobachtet: false,
    gespraech: null, hinweisGesagt: false, klang: null, startet: false };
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
    if (M.einmal || fenster()) return true;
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
    // startet: the microphone is being opened; a second recognition beside it would stay open for good
    if (soll && !M.laeuft && !M.startet) starten(); else if (!soll && (M.laeuft || M.startet)) stoppen();
    knopf();
  }

  function beendet() {
    M.laeuft = false; M.startet = false; M.einmal = false; knopf();
    spricht(false);                                       // a recognition that ended has no sentence going on
    if (darf()) {
      const jetzt = Date.now(); M.neustarts = M.neustarts.filter((x) => jetzt - x < 10000).concat(jetzt);
      setTimeout(abgleichen, M.neustarts.length > 6 ? 3000 : 250);
    } else {
      pegel(false);
      if (M.gespraech && M.gespraech.phase === "frage") M.gespraech = null;      // nothing was asked
    }
    if (M.zustand === "hoeren" && !ersatz() && !fenster()) J.zustand("bereit");
  }

  // The same job done on this PC. Callbacks of a recording that was replaced in the meantime are ignored.
  function lokaleErkennung() {
    let r = null;
    const meine = () => M.rec === r;
    const vorlauf = M.vorlauf; M.vorlauf = null;
    r = J.lokalHoeren.erkennung({
      fortlaufend: fenster() || (!M.einmal && M.werte.mikro !== "aus"), pause: pauseMs(), vorlauf,
      onstart: () => { if (meine()) { M.laeuft = true; M.startet = false; knopf(); fensterOffen(); } },
      onpegel: (p) => { if (meine()) window.dispatchEvent(new CustomEvent("jarvis-pegel", { detail: { pegel: p } })); },
      onsprache: (an) => {
        if (!meine()) return;
        if (an && M.zustand === "bereit") J.zustand("hoeren");
        if (!an) { $("live").textContent = ""; if (M.zustand === "hoeren" && !fenster()) J.zustand("bereit"); }
        spricht(an);
      },
      onverstehen: (ruhe) => { if (!meine()) return; if (J.kette) J.kette.sprechende(ruhe); J.zustand("hoeren", "Ich verstehe …"); },
      ontext: (t) => { if (!meine()) return; if (J.kette) J.kette.marke("text"); if (M.zustand === "hoeren") J.zustand("bereit"); gehoert(t); },
      onfehler: (text) => { if (!meine()) return; M.pause = true; J.toast(text, true, 6000); gespraechEnde("mikro"); },
      onende: () => { if (meine()) beendet(); },
    });
    return r;
  }

  function erkennung() {
    if (M.lokal) return lokaleErkennung();
    const r = new SR();
    r.lang = M.werte.sprache || "de-DE"; r.interimResults = true; r.maxAlternatives = 1;
    r.continuous = fenster() || (!M.einmal && M.werte.mikro !== "aus");
    r.onstart = () => { M.laeuft = true; M.startet = false; knopf(); pegel(true); fensterOffen(); };
    r.onresult = (e) => {
      let zwischen = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) gehoert(t); else zwischen += t;
      }
      if (zwischen.trim()) { $("live").textContent = zwischen; if (M.zustand === "bereit") J.zustand("hoeren"); spricht(true); }
    };
    r.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") { M.pause = true; J.toast("Mikrofon blockiert: links in der Adresszeile erlauben.", true, 6000); gespraechEnde("mikro"); }
      else if (e.error === "audio-capture") { M.pause = true; J.toast("Kein Mikrofon gefunden.", true); gespraechEnde("mikro"); }
      else if (e.error === "network") J.toast("Die Spracheingabe des Browsers braucht Internet.", true);
    };
    r.onend = beendet;
    return r;
  }

  function starten() {
    try { M.startet = true; M.rec = erkennung(); M.rec.start(); } catch (e) { M.startet = false; setTimeout(abgleichen, 600); }
  }
  function stoppen() { try { M.rec && M.rec.abort(); } catch (e) { /* schon aus */ } M.laeuft = false; M.startet = false; pegel(false); }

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
    const g = M.gespraech, folge = !!g && g.phase === "folge";
    if (folge && M.lokal) {                             // only the wake word said into the open window: keep listening
      const rest = J.lokalHoeren.ohneWeckwort(text, (M.werte.weckwort || "Jarvis").toLowerCase());
      const gruss = (t) => t.split(/[^\p{L}\p{N}]+/u).every((x) => !x || VORWORT.has(x.toLowerCase()));
      if (rest !== null && gruss(rest)) { spricht(false); return; }       // "Hey Jarvis" and nothing else
    }
    if (g && J.istSchluss(text, M.werte.geminilive_abschied)) {     // "Danke, tschüss": no answer, the talk is over
      M.wachBis = 0; M.einmalKlick = false;
      if (window.JarvisChat) { window.JarvisChat.blase("user", text); }
      return gespraechEnde("abschied");
    }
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
      gespraechEnde("live");
      return window.JarvisLive.start({ frage: zuruf.rest });          // "Charon, ...": Gemini speaks from here on
    }
    if (zuruf.stimme && window.JarvisChat && window.JarvisChat.zuruf) {
      window.JarvisChat.zuruf(zuruf.stimme);
      text = zuruf.rest;
      if (!text.trim()) { J.zustand("hoeren", "Ja? Ich höre …"); M.einmal = true; M.einmalKlick = true; return; }
    }
    stellen(text, 0);
  }
  // An interrupted answer of the chain may still be winding down for a moment: the new question waits for it
  function stellen(text, versuch) {
    const C = window.JarvisChat;
    if (!C) return;
    if (C.laeuft()) {
      if (J.kette && J.kette.id() && versuch < 40) setTimeout(() => stellen(text, versuch + 1), 50);
      return;
    }
    if (M.gespraech) frageGestellt(text);               // from here on the talk waits for the end of the answer
    C.senden(text, { gesprochen: true });
  }

  // ------------------------------------------------------------------ conversation mode
  // M.gespraech = {phase, runde, ...} while a spoken conversation runs. Phases: "frage" (the microphone waits for the
  // first words), "antwort" (Jarvis thinks or speaks, the microphone is closed), "folge" (the answer is over: a short
  // wait for the echo, a soft tone, then the microphone is open for the next question without the wake word).
  const ECHO_MS = 350;                  // the room is quiet again
  const TON_MS = 220;                   // the tone is over before the microphone opens, so it does not hear it
  const OEFFNEN_MS = 4000;              // at most this long until the browser has opened the microphone
  const HOECHSTENS = 20;                // follow-ups in a row: a television must not keep a conversation open for ever

  const folgeSekunden = () => (J.kette && J.kette.an() && M.werte.mikro !== "immer" ? Number(M.werte.kette_nachhoeren) || 0
    : M.werte.mikro === "aus" ? Number(M.werte.gespraech_folge_sekunden) || 0 : 0);
  const fenster = () => !!(M.gespraech && M.gespraech.mikro);        // the follow-up microphone is to be open
  const log = (e, d) => { if (window.JarvisWeckLog) window.JarvisWeckLog.log("folge." + e, d); };

  function uhrenAus(g) { clearTimeout(g.uhr); clearTimeout(g.frist); clearInterval(g.zaehler); }
  // A pause in speech this long ends what was said (Whisper); a question round waiting for an answer allows more
  const pauseMs = () => Math.min(5000, Math.max(600, Number(M.werte.sprechpause_ms) || 1500) + (M.fragerunde ? 1000 : 0));
  // What the head says while the follow-up microphone is open: that, and how long still
  function nochText(g) {
    const rest = Math.max(0, Math.ceil((g.offenSeit + folgeSekunden() * 1000 - Date.now()) / 1000));
    return g.spricht || g.um ? "Ich höre zu …" : "Ich höre noch " + rest + " s zu …";
  }

  // A click or the wake word asks to be heard: a conversation starts, or the running one gets a new question
  function gespraechNeu() {
    if (M.gespraech) uhrenAus(M.gespraech);
    M.gespraech = folgeSekunden() > 0 ? { phase: "frage", runde: M.gespraech ? M.gespraech.runde : 0 } : null;
  }
  function frageGestellt(text) {
    const g = M.gespraech;
    if (g.phase === "folge") {
      g.runde++;
      log("frage", { runde: g.runde, zeichen: text.length, nach_ms: g.offenSeit ? Date.now() - g.offenSeit : 0 });
    }
    uhrenAus(g);
    g.phase = "antwort"; g.mikro = false; M.einmal = false;
  }

  // The answer may be over: spoken to its end, silent, or failed
  function antwortVorbei() {
    const g = M.gespraech;
    if (!g || g.phase !== "antwort") return;
    clearTimeout(g.uhr);
    if (M.zustand === "denken" || M.zustand === "sprechen") return;
    if (window.JarvisChat && window.JarvisChat.laeuft()) { g.uhr = setTimeout(antwortVorbei, 200); return; }
    if (ersatz()) return gespraechEnde("live");
    if (g.runde >= HOECHSTENS) return gespraechEnde("grenze");
    g.phase = "folge"; g.mikro = false; g.spricht = false; g.um = false; g.offenSeit = 0;
    g.uhr = setTimeout(() => {
      const dauer = M.werte.gespraech_ton === false ? 0 : TON_MS;
      if (dauer) ton([880]);
      g.uhr = setTimeout(() => {
        if (M.gespraech !== g || g.phase !== "folge") return;
        g.mikro = true; M.pause = false; M.einmalKlick = true;
        g.frist = setTimeout(fensterAbgelaufen, folgeSekunden() * 1000 + OEFFNEN_MS);       // if it never opens
        abgleichen();
      }, dauer);
    }, ECHO_MS);
  }
  // The microphone of the follow-up is open: from now on the set time counts
  function fensterOffen() {
    const g = M.gespraech;
    if (!fenster()) return;
    if (g.offenSeit) return J.zustand("hoeren", nochText(g));   // the browser recognition restarts by itself: no new time
    g.offenSeit = Date.now();
    J.zustand("hoeren", nochText(g));
    clearTimeout(g.frist);
    g.frist = setTimeout(fensterAbgelaufen, folgeSekunden() * 1000);
    clearInterval(g.zaehler);
    g.zaehler = setInterval(() => {                        // the countdown, so that it is plain when he stops listening
      if (fenster() && M.zustand === "hoeren" && !g.spricht) J.zustand("hoeren", nochText(g));
    }, 1000);
    log("offen", { runde: g.runde, sekunden: folgeSekunden() });
  }
  // Someone speaks (true), or what was heard turned out to be nothing (false)
  function spricht(an) {
    const g = M.gespraech;
    if (!fenster()) return;
    g.spricht = an;
    if (!an && g.um) gespraechEnde("stille");
    else if (!an && M.zustand === "hoeren") J.zustand("hoeren", nochText(g));
  }
  function fensterAbgelaufen() {
    const g = M.gespraech;
    if (!g || g.phase !== "folge") return;
    if (g.spricht) { g.um = true; return; }                // a sentence that has begun is heard to its end
    gespraechEnde("stille");
  }

  // grund: stille, abschied, knopf, live, mikro, grenze (only for the log)
  function gespraechEnde(grund) {
    const g = M.gespraech;
    if (!g) return;
    uhrenAus(g);
    M.gespraech = null;
    log("ende", { grund, runde: g.runde });
    if (J.kette) J.kette.schliessen(grund);
    if (g.phase === "antwort") return;                      // nothing is open
    M.einmal = false; M.einmalKlick = false;
    stoppen(); knopf();
    $("live").textContent = "";
    // either event tells the wake word listener that it may listen again
    if (M.zustand === "hoeren") J.zustand("bereit"); else window.dispatchEvent(new CustomEvent("jarvis-mikro"));
    if (M.werte.gespraech_ton !== false && (grund === "stille" || grund === "abschied")) ton([660, 440]);
    if (grund === "stille" && !M.hinweisGesagt && window.JarvisChat) {
      M.hinweisGesagt = true;
      window.JarvisChat.hinweis("Gespräch beendet, weil nichts mehr kam. Sag „Hey Jarvis“ oder klick den Orb, wenn du weiterreden willst.");
    }
  }

  // Soft notes: one when the microphone opens again, two falling ones when the conversation is over
  function ton(hoehen) {
    try {
      const c = M.klang || (M.klang = new (window.AudioContext || window.webkitAudioContext)());
      if (c.state === "suspended") c.resume();
      hoehen.forEach((hz, i) => {
        const o = c.createOscillator(), v = c.createGain(), t = c.currentTime + i * 0.09;
        o.frequency.value = hz;
        v.gain.setValueAtTime(0.0001, t);
        v.gain.exponentialRampToValueAtTime(0.05, t + 0.02);
        v.gain.exponentialRampToValueAtTime(0.0001, t + 0.14);
        o.connect(v); v.connect(c.destination);
        o.start(t); o.stop(t + 0.15);
      });
    } catch (e) { /* without the tone */ }
  }

  // A goodbye and nothing else ("Okay, danke, das war's", "Nein danke", "Tschüss Jarvis"). A question that merely ends
  // with one is answered. mehr: further phrases of the user, separated by ";" (setting of plugin geminilive). Pure.
  const SCHLUSS = ["das wars", "das war alles", "das reicht", "das reicht mir", "nein danke", "ne danke", "nee danke",
    "tschüss", "tschüssi", "tschau", "ciao", "bis später", "bis bald", "bis dann", "bis morgen", "auf wiedersehen",
    "machs gut", "gute nacht", "schönen feierabend", "schluss für heute", "wir sind fertig", "ich bin fertig",
    "leg auf", "ende der durchsage", "stopp", "stop", "hör auf"];
  const FUELLWORT = new Set(("ok okay oke jarvis hey danke dankeschön dank vielen dir ihr alles klar gut super dann na ja "
    + "jo nein nee ne so für heute erstmal boss passt prima perfekt top schön schönen tag abend noch mal auch gleichfalls "
    + "und also genau cool jetzt bitte").split(" "));
  const normal = (t) => String(t || "").toLowerCase().replace(/ß/g, "ss").replace(/['’‘`´]/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ").replace(/\bwar es\b/g, "wars").trim();
  J.istSchluss = function (text, mehr) {
    const saetze = SCHLUSS.concat(String(mehr || "").split(";")).map(normal).filter(Boolean)
      .sort((a, b) => b.length - a.length);
    let rest = " " + normal(text) + " ", gefunden = false;
    for (const s of saetze) {
      while (rest.includes(" " + s + " ")) { rest = rest.replace(" " + s + " ", " "); gefunden = true; }
    }
    return gefunden && rest.split(" ").every((w) => !w || FUELLWORT.has(w));
  };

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
    // also true in the moment between an answer and the open follow-up microphone: the wake word stays away from it
    hoert: () => M.laeuft || !!(M.gespraech && M.gespraech.phase === "folge"),
    // opt.vorlauf: sound recorded before (app/kette.js, the words that interrupted Jarvis)
    zuhoeren(opt) {
      M.vorlauf = (opt && opt.vorlauf) || null;
      if (J.kette) J.kette.oeffnen();                   // a chain conversation starts (or goes on)
      gespraechNeu();
      M.pause = false; M.einmal = M.werte.mikro === "aus"; M.einmalKlick = true;
      if (M.zustand === "sprechen") J.zustand("bereit");
      abgleichen();
    },
    aufhoeren() {
      gespraechEnde("knopf");
      M.pause = M.werte.mikro !== "aus"; M.einmal = false; stoppen(); knopf();
    },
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

  window.addEventListener("jarvis-zustand", (e) => {
    M.zustand = (e.detail || {}).zustand || "bereit";
    const g = M.gespraech;
    // something else is being said or worked on while the follow-up waits (a photo answer, a timer, a typed question):
    // the microphone closes and the wait starts again afterwards
    if (g && g.phase === "folge" && (M.zustand === "denken" || M.zustand === "sprechen")) {
      uhrenAus(g); g.phase = "antwort"; g.mikro = false;
    }
    if (g && M.zustand === "bereit") antwortVorbei();
    abgleichen();
  });
  // kern/chat.js: does a question round wait for the answer to this message? (more pause allowed, see pauseMs)
  window.addEventListener("jarvis-fragerunde", (e) => { M.fragerunde = !!(e.detail || {}).an; });
  window.addEventListener("jarvis-vorlesen-ende", () => {
    M.nachAntwort = true;
    if (!M.gespraech && J.kette) J.kette.schliessen("frage");      // no follow-up time: one question, one answer
    antwortVorbei(); abgleichen(); nachAnsage();
  });
  window.addEventListener("jarvis-mikro", () => {
    vorrangEinbauen(); liveBeobachten();
    if (ersatz()) gespraechEnde("live");
    abgleichen();
  });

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
