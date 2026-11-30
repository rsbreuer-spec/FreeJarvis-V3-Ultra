/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · The window workspace of the Zentrale:
     - geometry of windows, orb and dock (pure, tested without a browser in tests/raum.js)
     - drag and resize frames, used by every window (widgets: app/widgets.js)
     - the chat panel as a window, the orb (stage element .buehne) that can be moved and resized, and the dock that
       can be dragged by its grip or rim
     - windows that Jarvis opens itself: J.jarvisFenster (plugin geminilive; facts and diagrams of the chat). While one
       is open, the orb steps aside to the top right and comes back when the last one is closed.
   Positions stay in this browser, per screen size. Under 900 px everything is stacked. Text only via textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const R = J.raum = {};
  const RAND = 8;                       // distance every window keeps to the screen edge
  const SCHWELLE = 4;                   // px before a press counts as dragging
  const SCHRITT = 16;                   // px per arrow key on the resize handle
  const SCHMAL = "(max-width: 899px)";  // same width as in app/zentrale.css and app/widgets.js
  const MAX_FENSTER = 6;                // windows of Jarvis; the oldest one makes room
  const ORB = { min: 150, max: 760 };
  const DOCK_UNTEN = 24;                // distance of the dock to the bottom edge, as in app/zentrale.css
  const DOCK_SPEICHER = "jarvis-dock";  // one place for every screen size: it is stored relative to the window
  const CHAT = { minB: 300, minH: 260, maxB: 960 };
  const JARVIS = { minB: 260, minH: 140 };
  const VORGABE = { tabelle: [580, 440], diagramm: [560, 420], fakten: [420, 360] };      // [width, height at most]

  const grenze = (v, lo, hi) => Math.max(lo, Math.min(v, hi));          // the lower limit wins if they cross

  // ------------------------------------------------------------------ geometry (pure)
  // fl: {breite, hoehe (screen), oben (first free line under the header), unten? (height kept free for the dock)}.
  // Rects: {x, y, b (width), h (height)}.
  // g: {minB, minH, maxB?, maxH?}
  function masse(fl, g) {
    const maxB = Math.min(g.maxB || Infinity, fl.breite - 2 * RAND), maxH = Math.min(g.maxH || Infinity, fl.hoehe - fl.oben - RAND);
    return { minB: Math.min(g.minB, maxB), maxB, minH: Math.min(g.minH, maxH), maxH };
  }
  /* A rect within its size limits and completely on the screen. */
  R.klemmen = function (r, fl, g) {
    const m = masse(fl, g), b = grenze(r.b, m.minB, m.maxB), h = grenze(r.h, m.minH, m.maxH);
    return { x: Math.round(grenze(r.x, RAND, fl.breite - RAND - b)), y: Math.round(grenze(r.y, fl.oben, fl.hoehe - RAND - h)),
      b: Math.round(b), h: Math.round(h) };
  };
  /* Dragging an edge or corner (kante: n, s, e, w, ne, nw, se, sw) by dx, dy: the opposite side stays where it is. */
  R.groesse = function (start, kante, dx, dy, fl, g) {
    const m = masse(fl, g);
    let l = start.x, t = start.y, r = start.x + start.b, u = start.y + start.h;
    if (kante.includes("e")) r = grenze(r + dx, l + m.minB, Math.min(l + m.maxB, fl.breite - RAND));
    if (kante.includes("w")) l = grenze(l + dx, Math.max(r - m.maxB, RAND), r - m.minB);
    if (kante.includes("s")) u = grenze(u + dy, t + m.minH, Math.min(t + m.maxH, fl.hoehe - RAND));
    if (kante.includes("n")) t = grenze(t + dy, Math.max(u - m.maxH, fl.oben), u - m.minH);
    return { x: Math.round(l), y: Math.round(t), b: Math.round(r - l), h: Math.round(u - t) };
  };
  /* The orb is a square {x, y, d}. */
  R.orbKlemmen = function (o, fl) {
    const d = grenze(o.d, ORB.min, Math.min(ORB.max, fl.breite - 2 * RAND, fl.hoehe - fl.oben - RAND));
    return { x: Math.round(grenze(o.x, RAND, fl.breite - RAND - d)), y: Math.round(grenze(o.y, fl.oben, fl.hoehe - RAND - d)),
      d: Math.round(d) };
  };
  /* Resizing the orb by its handle: it grows around its centre. */
  R.orbGroesse = function (start, delta, fl) {
    const d = R.orbKlemmen({ x: start.x, y: start.y, d: start.d + delta * 2 }, fl).d;
    return R.orbKlemmen({ x: start.x + (start.d - d) / 2, y: start.y + (start.d - d) / 2, d }, fl);
  };
  /* The free middle of the workspace: between the widget columns (links = their right edge) and the chat panel. */
  R.frei = function (fl, links, chat) {
    let l = links, r = fl.breite - 12;
    if (chat) {
      if (chat.x + chat.b / 2 > fl.breite / 2) r = Math.min(r, chat.x - 12);
      else l = Math.max(l, chat.x + chat.b + 12);
    }
    if (r - l < 240) {                                            // no room left: overlap rather than vanish
      const m = grenze((l + r) / 2, RAND + 120, fl.breite - RAND - 120);
      l = m - 120; r = m + 120;
    }
    return { x: Math.round(l), y: fl.oben, b: Math.round(r - l), h: Math.max(200, fl.hoehe - fl.oben - (fl.unten || 34)) };
  };
  /* Where the orb stands if the user never moved it: the middle of the free area. */
  R.orbHeim = function (frei) {
    const d = Math.round(grenze(Math.min(frei.b, frei.h) * 0.52, Math.min(250, frei.b, frei.h), 440));
    return { x: Math.round(frei.x + (frei.b - d) / 2), y: Math.round(frei.y + (frei.h - d) / 2), d };
  };
  /* Where it steps aside to while Jarvis shows windows: smaller, top right of the free area. */
  R.orbSeite = function (frei) {
    const d = Math.round(grenze(R.orbHeim(frei).d * 0.5, ORB.min, 220));
    return { x: Math.round(frei.x + frei.b - d), y: frei.y, d };
  };
  /* A place for a new window inside the free area, not on top of the rects in "belegt". If it only fits lower, it gets
     lower; if there is no free place at all, windows are cascaded (streng: null instead). */
  R.platz = function (masz, belegt, frei, streng) {
    const b = Math.min(masz.b, frei.b), voll = Math.min(masz.h, frei.h), LUECKE = 10;
    const stoesst = (x, y, h) => belegt.some((o) => x < o.x + o.b + LUECKE && o.x < x + b + LUECKE && y < o.y + o.h + LUECKE && o.y < y + h + LUECKE);
    const reihe = (start, ende) => {
      const werte = [];
      for (let v = start; v < ende; v += 20) werte.push(v);
      werte.push(ende);                                           // flush with the far side
      return werte;
    };
    for (const h of [voll, Math.round(voll * 0.75), Math.min(voll, 220)]) {
      for (const y of reihe(frei.y, frei.y + frei.h - h)) {
        for (const x of reihe(frei.x, frei.x + frei.b - b)) if (!stoesst(x, y, h)) return { x, y, b, h };
      }
    }
    if (streng) return null;
    const n = belegt.length;
    return { x: frei.x + (n * 32) % Math.max(1, frei.b - b + 1), y: frei.y + (n * 32) % Math.max(1, frei.h - voll + 1), b, h: voll };
  };

  /* The dock has the size m {b, h}. A place the user chose is kept as the share {x, y} (0..1) of the room it can move
     in, so it keeps its spot in a window of another size (an edge stays an edge) and never leaves the screen. */
  const spiel = (m, fl) => ({ x: Math.max(0, fl.breite - 2 * RAND - m.b), y: Math.max(0, fl.hoehe - RAND - fl.oben - m.h) });
  R.dockPlatz = function (anteil, m, fl) {
    const s = spiel(m, fl);
    return { x: Math.round(RAND + grenze(anteil.x, 0, 1) * s.x), y: Math.round(fl.oben + grenze(anteil.y, 0, 1) * s.y) };
  };
  R.dockAnteil = function (p, m, fl) {
    const s = spiel(m, fl);
    return { x: s.x ? grenze((p.x - RAND) / s.x, 0, 1) : 0.5, y: s.y ? grenze((p.y - fl.oben) / s.y, 0, 1) : 1 };
  };
  /* Where it stands if the user never moved it: at the bottom, in the middle of the free area between the windows. */
  R.dockHeim = function (frei, m, fl) {
    return { x: Math.round(grenze(frei.x + (frei.b - m.b) / 2, RAND, fl.breite - RAND - m.b)), y: fl.hoehe - DOCK_UNTEN - m.h };
  };

  // ------------------------------------------------------------------ which window of Jarvis is meant (pure)
  R.kennung = function (text) {
    const k = String(text || "").toLowerCase().replace(/[^a-z0-9äöüß]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
    return k.replace(/-+$/, "") || "fenster";
  };
  /* liste: [{id, titel, z}]. The window a name means: its id, its title, or a part of the title. */
  R.finden = function (liste, name) {
    const k = R.kennung(name);
    return liste.find((f) => f.id === k) || liste.find((f) => R.kennung(f.titel) === k) ||
      liste.find((f) => k.length >= 3 && (f.id.includes(k) || R.kennung(f.titel).includes(k))) || null;
  };
  /* Ids to close for a request {fenster?, alle?}. Without a name it is the window in front ("mach das Fenster zu"). */
  R.zuSchliessen = function (liste, a) {
    const name = String((a && a.fenster) || "").trim();
    if ((a && (a.alle === true || a.alle === "true")) || /^(alle|alles|all)$/i.test(name)) return liste.map((f) => f.id);
    if (name) { const f = R.finden(liste, name); return f ? [f.id] : []; }
    const vorn = liste.slice().sort((x, y) => (y.z || 0) - (x.z || 0))[0];
    return vorn ? [vorn.id] : [];
  };

  // ------------------------------------------------------------------ storage, stacking, dragging
  /* One arrangement per screen size, and a second one for a window too small for two columns of widgets. */
  R.speicher = function (name) {
    const schluessel = () => name + ":" + screen.width + "x" + screen.height + ":" + (innerWidth >= 1700 ? 2 : 1);
    const lesen = () => { try { return JSON.parse(localStorage.getItem(schluessel())) || {}; } catch (e) { return {}; } };
    return {
      lesen,
      setzen(id, wert) {
        const m = lesen();
        delete m[id];
        if (wert) m[id] = wert;
        const jarvis = Object.keys(m).filter((k) => k.startsWith("jf:"));            // keep the latest 30 windows
        jarvis.slice(0, Math.max(0, jarvis.length - 30)).forEach((k) => delete m[k]);
        try { localStorage.setItem(schluessel(), JSON.stringify(m)); } catch (e) { /* private window */ }
      },
      leeren() { try { localStorage.removeItem(schluessel()); } catch (e) { /* private window */ } },
    };
  };
  const speicher = R.speicher("jarvis-raum");
  const schmal = () => matchMedia(SCHMAL).matches;
  R.flaeche = () => {
    const dock = document.querySelector("body.zentrale > .dock");
    return { breite: innerWidth, hoehe: innerHeight,
      oben: Math.round(document.querySelector(".oben").getBoundingClientRect().bottom) + 12,
      unten: dock ? dock.offsetHeight + DOCK_UNTEN + 10 : 34 };   // the same wherever the dock was dragged to
  };

  // All floating windows share one stack below the header (z-index 10 …); the one touched last is in front.
  R.nachVorn = function (el) {
    const andere = [...document.querySelectorAll(".schwebt")].filter((x) => x !== el)
      .sort((a, b) => (+a.style.zIndex || 10) - (+b.style.zIndex || 10));
    let z = 10;
    for (const x of andere) x.style.zIndex = z++;
    el.style.zIndex = z;
  };

  /* Pointer dragging on one handle. o: aus(event) -> true: ignore, start() -> state, bewegen(dx, dy, state),
     ende(state) after a real movement. */
  R.greifen = function (griff, o) {
    let z = null;
    griff.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || schmal() || (o.aus && o.aus(e))) return;
      e.preventDefault();
      griff.setPointerCapture(e.pointerId);
      z = { sx: e.clientX, sy: e.clientY, bewegt: false, stand: null };
    });
    griff.addEventListener("pointermove", (e) => {
      if (!z) return;
      const dx = e.clientX - z.sx, dy = e.clientY - z.sy;
      if (!z.bewegt) {
        if (Math.hypot(dx, dy) < SCHWELLE) return;
        z.bewegt = true;
        z.stand = o.start();
      }
      o.bewegen(dx, dy, z.stand);
    });
    const los = () => {
      if (!z) return;
      const war = z;
      z = null;
      if (war.bewegt) o.ende(war.stand);
    };
    for (const art of ["pointerup", "pointercancel", "lostpointercapture"]) griff.addEventListener(art, los);
  };

  const rechteck = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, b: r.width, h: r.height }; };

  /* Makes a window movable by its title bar and resizable by edges and corners.
     o: kopf, name, grenzen {minB, minH, …}, setzen(rect, art), fertig(rect, art); art = "ort" or the edge dragged.
     The corner at the bottom right is a button: arrow keys resize, with Shift they move. */
  R.rahmen = function (el, o) {
    el.classList.add("schwebt");
    el.addEventListener("pointerdown", () => R.nachVorn(el), true);
    const rechnen = (start, art, dx, dy) => art === "ort"
      ? R.klemmen({ x: start.x + dx, y: start.y + dy, b: start.b, h: start.h }, R.flaeche(), { minB: start.b, minH: start.h, maxB: start.b, maxH: start.h })
      : R.groesse(start, art, dx, dy, R.flaeche(), o.grenzen);
    const binden = (griff, art, aus) => {
      let letzt = null;
      R.greifen(griff, {
        aus,
        start() { el.classList.add("zieht"); return rechteck(el); },
        bewegen(dx, dy, start) { letzt = rechnen(start, art, dx, dy); o.setzen(letzt, art); },
        ende() { el.classList.remove("zieht"); o.fertig(letzt, art); },
      });
    };
    binden(o.kopf, "ort", (e) => !!e.target.closest("button"));
    for (const kante of ["n", "s", "e", "w", "ne", "nw", "sw", "se"]) {
      const ecke = kante === "se";
      const griff = J.el(ecke ? "button" : "div", { class: "griff griff-" + kante, "aria-hidden": ecke ? null : "true" });
      if (ecke) {
        griff.setAttribute("type", "button");
        griff.setAttribute("aria-label", o.name + ": Größe ändern (Pfeiltasten, mit Umschalt verschieben)");
        griff.title = "Größe ziehen";
        griff.addEventListener("keydown", (e) => {
          const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
          if (!d || schmal()) return;
          e.preventDefault();
          const art = e.shiftKey ? "ort" : "se", r = rechnen(rechteck(el), art, d[0] * SCHRITT, d[1] * SCHRITT);
          o.setzen(r, art);
          o.fertig(r, art);
        });
      }
      el.appendChild(griff);
      binden(griff, kante);
    }
  };

  // "fest": the window has a height of its own, so its content may adapt to the height, too (app/zentrale.css)
  function anwenden(el, r) {
    Object.assign(el.style, { left: r.x + "px", top: r.y + "px", width: r.b + "px", height: r.h + "px", right: "auto", bottom: "auto" });
    if (el.classList.contains("jarvis")) el.classList.add("fest");
  }
  function loesen(el) {
    for (const k of ["left", "top", "width", "height", "right", "bottom"]) el.style[k] = "";
    if (el.classList.contains("jarvis")) el.classList.remove("fest");
  }

  // ------------------------------------------------------------------ chat panel
  let chat = null;
  function chatPlanen() {
    if (!chat || chat.classList.contains("zieht")) return;
    const r = !schmal() && speicher.lesen().chat;
    if (r) anwenden(chat, R.klemmen(r, R.flaeche(), CHAT)); else loesen(chat);
  }
  function chatOeffnen() {
    chat.classList.remove("zu");
    R.nachVorn(chat);
  }
  function chatEinrichten() {
    chat = $("chat-panel");
    if (!chat) return;
    R.rahmen(chat, { kopf: $("chat-kopf"), name: "Chat", grenzen: CHAT,
      setzen: (r) => anwenden(chat, r),
      fertig: (r) => { speicher.setzen("chat", r); planen(); } });
    $("chat-zu").addEventListener("click", () => chat.classList.add("zu"));
    let war = chat.classList.contains("zu");
    new MutationObserver(() => {
      const zu = chat.classList.contains("zu");
      if (zu !== war) { war = zu; if (!zu) R.nachVorn(chat); planen(); }
    }).observe(chat, { attributes: true, attributeFilter: ["class"] });
    // an approval must never hide behind another window
    new MutationObserver((liste) => {
      if (liste.some((m) => [...m.addedNodes].some((k) => k.matches && k.matches(".freigabe")))) chatOeffnen();
    }).observe($("nachrichten"), { childList: true });
  }

  // ------------------------------------------------------------------ orb
  let buehne = null, orbJetzt = null, orbZielJetzt = null, orbBild = 0, orbNot = 0;
  const gleich = (a, b) => !!a && !!b && a.x === b.x && a.y === b.y && a.d === b.d;
  const spaltenRand = () => {
    if (document.body.classList.contains("ohne-widgets")) return 12;
    return innerWidth >= 1700 ? 232 * 2 + 34 : 232 + 24;         // widget columns, as in app/widgets.js
  };
  function freiRaum() {
    const offen = chat && !chat.classList.contains("zu");
    return R.frei(R.flaeche(), spaltenRand(), offen ? rechteck(chat) : null);
  }
  const beiseite = () => offen.size > 0;
  function orbPlatz() {
    const seite = beiseite(), gemerkt = speicher.lesen()[seite ? "orbSeite" : "orb"];
    if (gemerkt) return R.orbKlemmen(gemerkt, R.flaeche());
    return R.orbKlemmen((seite ? R.orbSeite : R.orbHeim)(freiRaum()), R.flaeche());
  }
  function orbAnwenden(o) {
    orbJetzt = o;
    anwenden(buehne, { x: o.x, y: o.y, b: o.d, h: o.d });
    window.dispatchEvent(new CustomEvent("jarvis-buehne"));
  }
  function orbSetzen(ziel, sanft) {
    if (gleich(ziel, orbZielJetzt) && (orbBild || gleich(ziel, orbJetzt))) return;
    cancelAnimationFrame(orbBild); clearTimeout(orbNot); orbBild = 0;
    orbZielJetzt = ziel;
    if (!sanft || !orbJetzt || document.documentElement.dataset.bewegung === "wenig" || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return orbAnwenden(ziel);
    }
    const von = orbJetzt, t0 = performance.now();
    const fertig = () => { cancelAnimationFrame(orbBild); clearTimeout(orbNot); orbBild = 0; orbAnwenden(ziel); };
    const schritt = (jetzt) => {
      const p = Math.max(0, Math.min(1, (jetzt - t0) / 600)), e = 1 - Math.pow(1 - p, 3);
      if (p >= 1) return fertig();
      const mix = (k) => Math.round(von[k] + (ziel[k] - von[k]) * e);
      orbAnwenden({ x: mix("x"), y: mix("y"), d: mix("d") });
      orbBild = requestAnimationFrame(schritt);
    };
    orbBild = requestAnimationFrame(schritt);
    orbNot = setTimeout(fertig, 900);                          // a hidden window draws no frames
  }
  let orbGezogen = false;
  function orbPlanen(sanft) {
    if (!buehne || orbGezogen) return;
    if (schmal()) { loesen(buehne); orbJetzt = orbZielJetzt = null; window.dispatchEvent(new CustomEvent("jarvis-buehne")); return; }
    orbSetzen(orbPlatz(), sanft);
  }
  const orbMerken = (o) => speicher.setzen(beiseite() ? "orbSeite" : "orb", o);
  // What a click on the orb does (plugin geminilive starts and ends a Live call with it), and what its tooltip says.
  // A drag is not a click, and neither is a press that never reached the orb (an orbiting bot took it,
  // app/bots-umlauf.js).
  let orbKlick = null, orbGedrueckt = false;
  J.orbKnopf = function (titel, klick) {
    const griff = document.querySelector("body.zentrale > .buehne > .orb-griff");
    if (!griff) return;
    orbKlick = klick;
    griff.title = titel;
    griff.setAttribute("aria-label", titel);
    griff.setAttribute("role", "button");
    griff.setAttribute("tabindex", "0");
  };
  function orbEinrichten() {
    buehne = document.querySelector("body.zentrale > .buehne");
    if (!buehne) return;
    const kugel = buehne.querySelector(".orb-griff");
    kugel.addEventListener("pointerdown", (e) => { orbGedrueckt = e.button === 0; });
    kugel.addEventListener("click", (e) => {
      const echt = orbGedrueckt || !e.detail;                   // detail 0: pressed without a pointer
      orbGedrueckt = false;
      if (echt && orbKlick) orbKlick();
    });
    kugel.addEventListener("keydown", (e) => {
      if ((e.key !== "Enter" && e.key !== " ") || e.repeat || !orbKlick) return;
      e.preventDefault();
      orbKlick();
    });
    const start = () => { orbGezogen = true; orbGedrueckt = false; buehne.classList.add("zieht"); return orbJetzt || orbPlatz(); };
    const bewegen = (o) => { orbZielJetzt = o; orbAnwenden(o); };
    const ende = () => { orbGezogen = false; buehne.classList.remove("zieht"); orbMerken(orbJetzt); };
    R.greifen(buehne.querySelector(".orb-griff"), { start, ende,
      bewegen: (dx, dy, s) => bewegen(R.orbKlemmen({ x: s.x + dx, y: s.y + dy, d: s.d }, R.flaeche())) });
    const knopf = buehne.querySelector(".orb-groesse");
    R.greifen(knopf, { start, ende, bewegen: (dx, dy, s) => bewegen(R.orbGroesse(s, (dx + dy) / 2, R.flaeche())) });
    knopf.addEventListener("keydown", (e) => {
      const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (!d || schmal() || !orbJetzt) return;
      e.preventDefault();
      const s = orbJetzt;
      bewegen(e.shiftKey ? R.orbKlemmen({ x: s.x + d[0] * SCHRITT, y: s.y + d[1] * SCHRITT, d: s.d }, R.flaeche())
        : R.orbGroesse(s, (d[0] || -d[1]) * SCHRITT / 2, R.flaeche()));
      orbMerken(orbJetzt);
    });
  }

  // ------------------------------------------------------------------ windows of Jarvis
  const offen = new Map();              // id -> {el, titel, inhalt, vorgabe}
  const liste = () => [...offen].map(([id, f]) => ({ id, titel: f.titel, z: +f.el.style.zIndex || 0 }));

  // Content height decides the window height, up to the usual height for this kind of content
  function natuerlich(f) {
    if (f.inhalt.querySelector("canvas, svg.bild-diagramm")) return f.vorgabe[1];      // a diagram fills what it gets
    f.el.style.height = "";
    f.el.classList.remove("fest");                              // measure the content, not the other way round
    return grenze(f.el.offsetHeight, JARVIS.minH, f.vorgabe[1]);
  }
  function jarvisPlatzieren(id, f) {
    const fl = R.flaeche(), gemerkt = speicher.lesen()["jf:" + id];
    let r;
    if (gemerkt) r = R.klemmen(gemerkt, fl, JARVIS);
    else {
      f.el.style.width = Math.min(f.vorgabe[0], freiRaum().b) + "px";
      const masz = { b: f.el.offsetWidth, h: natuerlich(f) };
      const sichtbar = (el) => el !== f.el && el.offsetWidth > 0 && (el.id === "chat-panel" || el.classList.contains("platziert"));
      const alle = [...document.querySelectorAll(".schwebt")].filter(sichtbar);
      const orb = buehne && orbPlatz(), kugel = orb ? [{ x: orb.x, y: orb.y, b: orb.d, h: orb.d }] : [];
      // first beside everything; if that is not possible, over widgets and chat, but not over Jarvis windows or the orb
      const eng = alle.filter((el) => el.classList.contains("jarvis")).map(rechteck).concat(kugel);
      r = R.klemmen(R.platz(masz, alle.map(rechteck).concat(kugel), freiRaum(), true) || R.platz(masz, eng, freiRaum()), fl, JARVIS);
    }
    anwenden(f.el, r);
    f.el.classList.add("platziert");
  }

  function fensterBauen(id) {
    const el = J.el("section", { class: "kachel fenster jarvis", id: "jf-" + id });
    const kopf = J.el("div", { class: "fenster-kopf" }), titel = J.el("h3");
    const zu = J.mitIcon("button", { type: "button", class: "fenster-knopf weg", title: "Schließen" }, "x");
    const rumpf = J.el("div", { class: "rumpf" }), inhalt = J.el("div", { class: "inhalt" });
    kopf.append(titel, zu); rumpf.appendChild(inhalt); el.append(kopf, rumpf);
    $("jarvis-fenster").appendChild(el);
    zu.addEventListener("click", () => J.jarvisFenster.schliessen({ fenster: id }));
    R.rahmen(el, { kopf, name: "Fenster", grenzen: JARVIS,
      setzen: (r) => anwenden(el, r),
      fertig: (r) => speicher.setzen("jf:" + id, r) });
    return { el, titelFeld: titel, zu, inhalt, titel: "", vorgabe: [480, 460] };
  }

  J.jarvisFenster = {
    /* o: {id?, titel, art?, fuellen(box)}. The same id (or without one the same title) updates the open window. */
    zeigen(o) {
      const titel = String(o.titel || o.id || "Fenster").slice(0, 120);
      let id = R.kennung(o.id || titel);
      if (!offen.has(id)) {                      // the title of an open window means that window, too
        const gleich = liste().find((x) => R.kennung(x.titel) === (o.id ? id : R.kennung(titel)));
        if (gleich) id = gleich.id;
      }
      let f = offen.get(id);
      const neu = !f;
      if (neu) {
        while (offen.size >= MAX_FENSTER) this.schliessen({ fenster: offen.keys().next().value });
        f = fensterBauen(id);
        offen.set(id, f);
      }
      f.titel = titel;
      f.titelFeld.textContent = titel;
      f.el.setAttribute("aria-label", titel);
      f.zu.setAttribute("aria-label", titel + " schließen");
      f.vorgabe = VORGABE[o.art] || [480, 460];
      if (neu && !schmal()) f.el.style.width = f.vorgabe[0] + "px";
      f.inhalt.replaceChildren();
      o.fuellen(f.inhalt);
      R.nachVorn(f.el);
      if (schmal()) { f.el.classList.add("platziert"); f.el.scrollIntoView({ block: "nearest" }); }
      else if (neu) {
        jarvisPlatzieren(id, f);
        orbPlanen(true);
      } else if (!speicher.lesen()["jf:" + id]) {                   // updated: grow or shrink where it stands
        const r = rechteck(f.el);
        anwenden(f.el, R.klemmen({ x: r.x, y: r.y, b: r.b, h: natuerlich(f) }, R.flaeche(), JARVIS));
      }
      f.el.classList.remove("neu"); void f.el.offsetWidth; f.el.classList.add("neu");       // a short hint: look here
      return id;
    },
    /* a: {fenster?, alle?} (see raum.zuSchliessen). Returns {zu: [titles closed], offen: [{id, titel}]}. */
    schliessen(a) {
      const zu = [];
      for (const id of R.zuSchliessen(liste(), a)) {
        const f = offen.get(id);
        zu.push(f.titel);
        f.el.remove();
        offen.delete(id);
      }
      if (zu.length) orbPlanen(true);
      return { zu, offen: this.liste() };
    },
    liste: () => liste().map(({ id, titel }) => ({ id, titel })),
  };

  function jarvisPlanen() {
    for (const [id, f] of offen) {
      if (f.el.classList.contains("zieht")) continue;
      if (schmal()) { loesen(f.el); continue; }
      const gemerkt = speicher.lesen()["jf:" + id], r = gemerkt || (f.el.style.left ? rechteck(f.el) : null);
      if (r) anwenden(f.el, R.klemmen(r, R.flaeche(), JARVIS)); else jarvisPlatzieren(id, f);
    }
  }

  // ------------------------------------------------------------------ dock
  let dock = null;
  function dockGemerkt() {
    try {
      const a = JSON.parse(localStorage.getItem(DOCK_SPEICHER));
      return a && Number.isFinite(a.x) && Number.isFinite(a.y) ? a : null;
    } catch (e) { return null; }
  }
  function dockMerken(anteil) {
    try {
      if (anteil) localStorage.setItem(DOCK_SPEICHER, JSON.stringify(anteil)); else localStorage.removeItem(DOCK_SPEICHER);
    } catch (e) { /* private window */ }
  }
  const dockMass = () => ({ b: dock.offsetWidth, h: dock.offsetHeight });
  const dockSetzen = (p) => Object.assign(dock.style, { left: p.x + "px", top: p.y + "px", bottom: "auto", transform: "none" });
  function dockPlanen() {
    if (!dock || dock.classList.contains("zieht")) return;
    if (schmal()) { for (const k of ["left", "top", "bottom", "transform"]) dock.style[k] = ""; return; }     // a bar
    const fl = R.flaeche(), gemerkt = dockGemerkt();
    dockSetzen(gemerkt ? R.dockPlatz(gemerkt, dockMass(), fl) : R.dockHeim(freiRaum(), dockMass(), fl));
  }
  function dockEinrichten() {
    dock = document.querySelector("body.zentrale > .dock");
    const griff = dock && dock.querySelector(".dock-griff");
    if (!griff) return;
    // moves the dock towards p, as far as the screen allows; returns the share to remember
    const nach = (p) => {
      const fl = R.flaeche(), m = dockMass(), anteil = R.dockAnteil(p, m, fl);
      dockSetzen(R.dockPlatz(anteil, m, fl));
      return anteil;
    };
    const ort = () => { const r = rechteck(dock); return { x: r.x, y: r.y }; };
    const ziehen = {
      start() { dock.classList.add("zieht"); return ort(); },
      bewegen(dx, dy, s) { s.anteil = nach({ x: s.x + dx, y: s.y + dy }); },
      ende(s) { dock.classList.remove("zieht"); dockMerken(s.anteil); },
    };
    R.greifen(griff, ziehen);
    R.greifen(dock, Object.assign({ aus: (e) => e.target !== dock }, ziehen));   // the rim, never the entries
    dock.addEventListener("dblclick", (e) => {
      if (e.target !== dock && e.target !== griff) return;
      dockMerken(null);
      dockPlanen();
    });
    griff.addEventListener("keydown", (e) => {
      const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (!d || schmal()) return;
      e.preventDefault();
      const p = ort();
      dockMerken(nach({ x: p.x + d[0] * SCHRITT, y: p.y + d[1] * SCHRITT }));
    });
  }

  // ------------------------------------------------------------------ everything together
  let geplant = false;
  function planen() {
    if (geplant) return;
    geplant = true;
    requestAnimationFrame(() => {
      geplant = false;
      chatPlanen();
      orbPlanen(false);
      dockPlanen();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (!document.querySelector("body.zentrale")) return;
    chatEinrichten();
    orbEinrichten();
    dockEinrichten();
    chatPlanen();
    orbPlanen(false);
    dockPlanen();
    addEventListener("resize", () => { planen(); jarvisPlanen(); });
    new ResizeObserver(planen).observe(document.querySelector(".oben"));
    new MutationObserver(planen).observe(document.body, { attributes: true, attributeFilter: ["class"] });
    window.addEventListener("jarvis-anordnung", () => {                 // "Anordnung zurücksetzen" (app/widgets.js)
      speicher.leeren();
      dockMerken(null);
      document.querySelectorAll(".schwebt").forEach((el) => { el.style.zIndex = ""; });
      chatPlanen();
      orbPlanen(true);
      dockPlanen();
      if (schmal()) return;
      for (const f of offen.values()) f.el.classList.remove("platziert");
      for (const [id, f] of offen) jarvisPlatzieren(id, f);
    });
  });
})();
