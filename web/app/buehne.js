/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Bühne: spielt die übernommenen Oberflächen aus 2.1 als Hintergrund der Zentrale ab.
   Die Szenen (web/themen/<id>.js) kennen nur einen kleinen Adapter (window.JarvisBuehne): Zustand, Lautstärke,
   Leucht-Sprites, Name. Sie bekommen keinen Zugriff auf die API des Servers außer einer Leseliste (siehe api()).
   Farbe: Standard ist „Grundfarbe“ – die Szene wird per Farbton-Drehung auf die eigene Grundfarbe gebracht. */
"use strict";
(function () {
  const cv = document.getElementById("kern");
  if (!cv || !window.JarvisThemen) return;
  const ctx = cv.getContext("2d");
  const ZUSTAND = { bereit: "idle", hoeren: "listening", denken: "thinking", sprechen: "speaking" };

  // ------------------------------------------------------------------ Adapter für die Szenen
  const ls = {};
  const B = window.JarvisBuehne = {
    state: "idle", settings: { name: "Jarvis" }, theme: null, started: true, orbit: null, titel: "",
    S: { level: 0, mic: 0, speak: 0, think: 0, listen: 0, pulse: 0, t: 0, dt: 0.016 },
    on(ev, fn) { (ls[ev] = ls[ev] || []).push(fn); },
    emit(ev, d) { (ls[ev] || []).forEach((f) => { try { f(d); } catch (e) { console.error(e); } }); },
    registerTheme(t) { B.theme = t; },
    maus: { x: innerWidth / 2, y: innerHeight / 2, sx: innerWidth / 2, sy: innerHeight / 2, an: 0, frei: true, waves: [] },
    store: {
      get(k, d) { try { const v = localStorage.getItem("jv3-" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
      set(k, v) { try { localStorage.setItem("jv3-" + k, JSON.stringify(v)); } catch (e) { /* privat */ } }
    }
  };
  // Szenen dürfen nur lesen, und nur das Nötigste.
  const LESBAR = new Set(["/api/system"]);
  B.api = (pfad) => LESBAR.has(pfad) ? window.Jarvis.api(pfad).then((r) => { if (!r.ok && r.ok !== undefined) throw new Error(r.fehler || "Fehler"); return r; })
    : Promise.reject(new Error("Für Oberflächen nicht freigegeben"));

  // Elemente der alten Seiten (Beschriftungen, HUD) gibt es hier nicht. Die Szene bekommt ein unsichtbares Ersatz-
  // element – außer „gl“: das ist die WebGL-Leinwand der 3D-Oberflächen, die bekommt eine echte Leinwand.
  const ersatz = {};
  B.feld = (id) => {
    if (ersatz[id]) return ersatz[id];
    if (id === "gl") {
      const c = document.createElement("canvas");
      c.id = "thema-gl"; c.className = "thema-gl"; c.setAttribute("aria-hidden", "true");
      cv.parentNode.insertBefore(c, cv);
      return (ersatz[id] = c);
    }
    return (ersatz[id] = document.createElement("div"));
  };

  const SPR = {};
  B.sprite = function (r, g, b, hart) {
    const k = r + "," + g + "," + b + (hart ? "h" : ""); if (SPR[k]) return SPR[k];
    const c = document.createElement("canvas"); c.width = c.height = 64; const x = c.getContext("2d");
    const gr = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, `rgba(${r},${g},${b},1)`); gr.addColorStop(hart ? 0.22 : 0.1, `rgba(${r},${g},${b},${hart ? 0.9 : 0.55})`);
    gr.addColorStop(0.42, `rgba(${r},${g},${b},.16)`); gr.addColorStop(1, `rgba(${r},${g},${b},0)`);
    x.fillStyle = gr; x.fillRect(0, 0, 64, 64); return (SPR[k] = c);
  };
  const hsh = (n) => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
  B.noise = (x) => { const i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f); return hsh(i) * (1 - u) + hsh(i + 1) * u; };
  const glowRoh = (c, spr, x, y, size, alpha) => { if (alpha <= 0.003 || size <= 0) return; c.globalAlpha = Math.min(1, alpha); c.drawImage(spr, x - size / 2, y - size / 2, size, size); };

  // ------------------------------------------------------------------ Maus (wie in 2.1, für jede Oberfläche)
  // Jedes Leuchtteilchen läuft über glowAt: Hier reagiert es auf den Zeiger („abstossen“, „anziehen“, „wirbel“,
  // eingestellt von der Szene über registerTheme({maus})) und auf Klick-Wellen. Abschaltbar: Option maus_effekt.
  const RM = 140, WELLE_V = 560, WELLE_T = 1.7;
  const MITTE_Y = 0.46;                       // the scenes of 2.1 place their centre here (see "Zeichnen")
  let mausAn = true;
  B.glowAt = (c, spr, x, y, size, alpha) => {
    const m = B.maus, modus = (B.theme && B.theme.maus) || "abstossen";
    if (mausAn && size < 56 && modus !== "aus") {
      let dx = 0, dy = 0, plus = 0;
      if (m.an > 0.01) {
        const ex = x - m.sx, ey = y - m.sy, d2 = ex * ex + ey * ey;
        if (d2 < RM * RM && d2 > 0.01) {
          const d = Math.sqrt(d2), f = 1 - d / RM, f2 = f * f * m.an, ux = ex / d, uy = ey / d;
          if (modus === "anziehen") { const q = Math.min(f2 * 40, d * 0.85); dx = -ux * q; dy = -uy * q; }
          else if (modus === "wirbel") { const a = f2 * 1.1, co = Math.cos(a), si = Math.sin(a); dx = (ex * co - ey * si) - ex - ux * f2 * 8; dy = (ex * si + ey * co) - ey - uy * f2 * 8; }
          else { dx = ux * f2 * 54; dy = uy * f2 * 54; }
          plus += f2 * 0.35;
        }
      }
      for (const w of m.waves) {
        const ex = x - w.x, ey = y - w.y, d = Math.hypot(ex, ey) || 1, df = d - w.t * WELLE_V;
        if (df > -90 && df < 90) { const q = Math.exp(-(df * df) / 1300) * Math.max(0, 1 - w.t / WELLE_T); dx += ex / d * q * 34; dy += ey / d * q * 34; plus += q * 0.55; }
      }
      x += dx; y += dy; if (plus) { alpha += plus; size *= 1 + plus * 0.8; }
    }
    glowRoh(c, spr, x, y, size, alpha);
  };
  function wellenZeichnen(c) {
    const m = B.maus; if (!m.waves.length || !mausAn) return;
    const akzent = getComputedStyle(document.documentElement).getPropertyValue("--akzent").trim() || "#36d6ff";
    c.save(); c.globalCompositeOperation = "lighter"; c.strokeStyle = akzent;
    for (const w of m.waves) {
      const a = Math.max(0, 1 - w.t / WELLE_T);
      c.globalAlpha = a * 0.5; c.lineWidth = 1.5 + a * 2.5; c.beginPath(); c.arc(w.x, w.y, w.t * WELLE_V, 0, Math.PI * 2); c.stroke();
      c.globalAlpha = a * 0.16; c.lineWidth = 14 * a; c.stroke();
    }
    c.restore();
  }
  // Leichtes Kippen der ganzen Szene zum Zeiger (gedämpfte Feder, kein Scharnier-Gefühl)
  const kipp = { kx: 0, ky: 0, vx: 0, vy: 0 };
  function kippen(dt) {
    const m = B.maus, ok = mausAn && !(B.theme && B.theme.kippen === false) && m.an > 0.05;
    const kurve = (v) => { const a = Math.max(-1, Math.min(1, v)); return a * (0.35 + 0.65 * a * a); };
    const zx = ok ? kurve((m.sx * mass + versatz - mitte.x) / (innerWidth / 2)) : 0, zy = ok ? kurve((m.sy * mass + voben - mitte.y) / (innerHeight / 2)) : 0;
    const h = Math.min(0.04, dt);
    for (const [w, k, v, z] of [[3.1, "kx", "vx", zx], [2.7, "ky", "vy", zy]]) { kipp[v] += (w * w * (z - kipp[k]) - 2 * w * kipp[v]) * h; kipp[k] += kipp[v] * h; }
    const ziele = [cv, ersatz.gl].filter(Boolean);
    if (Math.abs(kipp.kx) + Math.abs(kipp.ky) < 0.0015 && Math.abs(kipp.vx) + Math.abs(kipp.vy) < 0.01) {
      kipp.kx = kipp.ky = kipp.vx = kipp.vy = 0; ziele.forEach((z) => { if (z.style.transform) z.style.transform = ""; }); return;
    }
    const t = "perspective(1600px) rotateX(" + (-kipp.ky * 3.2).toFixed(3) + "deg) rotateY(" + (kipp.kx * 4.2).toFixed(3) + "deg) scale(1.06)";
    ziele.forEach((z) => { z.style.transformOrigin = "50% " + MITTE_Y * 100 + "%"; z.style.transform = t; });
  }

  // ------------------------------------------------------------------ Signale aus der Zentrale
  let pegel = 0, ausgabe = null, wort = 0;
  window.addEventListener("jarvis-zustand", (e) => {
    const z = (e.detail || {}).zustand;
    if (z === "fehler") return orbFehler();                    // a flash only, the state underneath stays
    const s = ZUSTAND[z] || "idle";
    if (s !== B.state) { B.state = s; B.S.pulse = Math.min(1, B.S.pulse + 0.5); B.emit("state", s); }
    ansicht = ANSICHT[z] || "ruhe";
    orbZeigen();
    orbBewegen();
  });
  window.addEventListener("jarvis-pegel", (e) => {
    const d = e.detail || {};
    pegel = Math.max(0, Math.min(1, d.pegel || 0));
    ausgabe = typeof d.ausgabe === "number" ? Math.max(0, Math.min(1, d.ausgabe * 1.6)) : null;
  });
  window.addEventListener("jarvis-werkzeug", (e) => { B.S.pulse = 1; B.emit("module", (e.detail || {}).name || ""); });
  const BLOCK = "button, a, input, select, textarea, .glas, .kachel, .botkarte";
  addEventListener("pointermove", (e) => {
    const m = B.maus;
    m.frei = !(e.target.closest && e.target.closest(BLOCK));
    if (!m.frei) return;
    m.x = (e.clientX - versatz) / mass; m.y = (e.clientY - voben) / mass; m.zuletzt = performance.now();
  }, { passive: true });
  addEventListener("pointerdown", (e) => {
    if (e.button || (e.target.closest && e.target.closest(BLOCK))) return;   // nur Klicks auf den freien Hintergrund
    B.maus.waves.push({ x: (e.clientX - versatz) / mass, y: (e.clientY - voben) / mass, t: 0 }); if (B.maus.waves.length > 5) B.maus.waves.shift();
  });

  // ------------------------------------------------------------------ Zustandsfarben (Kern und jede Oberfläche)
  // Three layers above the animation (styles in app/zentrale.css): hue, dimming at rest, glow around the orb. The
  // colours come from the settings "zustand_…"; "fehler" only flashes.
  const ANSICHT = { bereit: "ruhe", hoeren: "hoeren", denken: "denken", sprechen: "sprechen" };
  const FARBEN = { ruhe: "#5c7a99", hoeren: "#14e394", denken: "#ffb020", fehler: "#ff3347" };
  const FEHLER_MS = 1400;
  let ansicht = "ruhe", orbWerte = {}, fehlerZeit = 0, orbPegel = 0, orbLaeuft = false;
  const schicht = (klasse) => { const d = document.createElement("div"); d.className = klasse; d.setAttribute("aria-hidden", "true"); return d; };
  const glanz = schicht("orb-glanz");
  cv.after(schicht("orb-farbe"), schicht("orb-dunkel"), glanz);

  const inGrundfarbe = (z) => z === "sprechen" && orbWerte.zustand_sprechen !== "eigene";   // speaking: the accent colour
  const farbeVon = (z) => (inGrundfarbe(z) ? "var(--akzent)" : orbWerte["zustand_farbe_" + z] || FARBEN[z] || "var(--akzent)");
  function orbZeigen() {
    const z = fehlerZeit ? "fehler" : ansicht;
    document.body.dataset.orb = z;
    document.body.style.setProperty("--orb-farbe", farbeVon(z));
    // all state colours by name, for whatever else shows the state (the status in the header)
    for (const name of ["ruhe", "hoeren", "denken", "sprechen", "fehler"]) document.body.style.setProperty("--zustand-" + name, farbeVon(name));
    document.body.classList.toggle("orb-original", inGrundfarbe(z) && orbWerte.oberflaeche_farbe === "original");
  }
  function orbFehler() {
    if (fehlerZeit) { clearTimeout(fehlerZeit); delete document.body.dataset.orb; void glanz.offsetWidth; }   // flash again
    fehlerZeit = setTimeout(() => { fehlerZeit = 0; orbZeigen(); }, FEHLER_MS);
    orbZeigen();
  }
  // Listening and speaking: the glow follows the level of the microphone or of the voice
  function orbBewegen() {
    if (orbLaeuft || (ansicht !== "hoeren" && ansicht !== "sprechen")) return;
    orbLaeuft = true;
    const schritt = (jetzt) => {
      if (ansicht !== "hoeren" && ansicht !== "sprechen") { orbLaeuft = false; glanz.style.removeProperty("--orb-pegel"); return; }
      const t = jetzt / 1000;
      // the browser voice does not tell its level: imitated while Jarvis speaks. Gemini Live delivers the real one.
      const ziel = ansicht === "hoeren" ? pegel : ausgabe !== null ? ausgabe : 0.2 + 0.75 * B.noise(t * 7) * (0.6 + 0.4 * Math.sin(t * 4.9));
      orbPegel += (ziel - orbPegel) * (ziel > orbPegel ? 0.35 : 0.12);
      glanz.style.setProperty("--orb-pegel", orbPegel.toFixed(3));
      requestAnimationFrame(schritt);
    };
    requestAnimationFrame(schritt);
  }
  function orbOrt() {
    const b = window.Jarvis.buehne();
    glanz.style.left = b.x + "px"; glanz.style.top = b.y + "px";
    glanz.style.setProperty("--orb-d", Math.round(Math.min(b.breite, b.hoehe) * 1.15) + "px");
  }
  // Errors that show up as a flash: a Live call that cannot be reached or breaks off, and error lines in the chat
  let liveGehoert = false;
  window.addEventListener("jarvis-mikro", () => {
    const L = window.JarvisLive;
    if (!L || liveGehoert) return;
    liveGehoert = true;
    L.on("ende", (e) => { if (e.fehler || e.grund) orbFehler(); });
  });
  document.addEventListener("DOMContentLoaded", () => {
    const buehne = document.querySelector(".buehne"), verlauf = document.getElementById("nachrichten");
    if (buehne) new ResizeObserver(orbOrt).observe(buehne);
    addEventListener("resize", orbOrt);
    window.addEventListener("jarvis-buehne", orbOrt);              // the orb was moved (app/fenster.js)
    if (verlauf) new MutationObserver((liste) => {
      if (liste.some((m) => [...m.addedNodes].some((k) => k.matches && k.matches(".hinweis.fehler")))) orbFehler();
    }).observe(verlauf, { childList: true });
    orbOrt();
  });
  orbZeigen();

  // ------------------------------------------------------------------ Zeichnen
  // A scene does not fill the screen: it is a square around the orb (app/fenster.js moves and resizes it) that fades
  // into the page (mask in app/zentrale.css). It draws in at least VIRTUELL pixels and is scaled down, so that a small
  // orb looks like a large one, only smaller.
  const SZENE = 1.35;                // side of the square, in sides of the orb stage
  const VIRTUELL = 640;
  let W = 0, H = 0, DPR = 1, versatz = 0, voben = 0, mass = 1, mitte = { x: 0, y: 0, breite: 0, hoehe: 0 };
  let letzt = performance.now(), aktiv = false, farbe = "grundfarbe", basis = "#36d6ff";

  function groesse(neu) {
    // (a window without a size, e.g. a tab that is still hidden, must not turn the numbers into NaN: scenes would stop)
    const b = window.Jarvis.buehne(), seite = Math.max(1, Math.round(Math.min(b.breite, b.hoehe) * SZENE) || 1);
    const virtuell = Math.max(VIRTUELL, seite);
    mass = seite / virtuell; versatz = b.x - seite / 2; voben = b.y - MITTE_Y * seite;
    DPR = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt((B.theme && B.theme.scharf ? 1.2e7 : 2.8e6) / (seite * seite)));
    const punkte = Math.max(1, Math.round(seite * DPR));
    if (cv.width !== punkte || cv.height !== punkte) cv.width = cv.height = punkte;
    const lage = { left: versatz + "px", top: voben + "px", width: seite + "px", height: seite + "px" };
    Object.assign(cv.style, lage);
    if (ersatz.gl) Object.assign(ersatz.gl.style, lage);
    // the colour and dimming layers of a scene cover the same square
    for (const [name, wert] of [["x", lage.left], ["y", lage.top], ["l", lage.width]]) document.body.style.setProperty("--szene-" + name, wert);
    if (virtuell !== W || neu === true) {
      W = H = virtuell;
      if (B.theme && B.theme.resize) { try { B.theme.resize(W, H); } catch (e) { console.error(e); } }
    }
    mitte = b;
  }

  function bild(jetzt) {
    if (!aktiv) return;
    const S = B.S, dt = Math.min(0.05, Math.max(0.001, (jetzt - letzt) / 1000)); letzt = jetzt;
    const wenig = document.documentElement.dataset.bewegung === "wenig";
    S.t += dt * (wenig ? 0.15 : 1); S.dt = dt * (wenig ? 0.15 : 1);
    const k = (x) => Math.min(1, dt * x);
    S.speak += ((B.state === "speaking" ? 1 : 0) - S.speak) * k(4);
    S.think += ((B.state === "thinking" ? 1 : 0) - S.think) * k(3);
    S.listen += ((B.state === "listening" ? 1 : 0) - S.listen) * k(4);
    // Die Browser-Stimme verrät keine Lautstärke: lebendig nachgeahmt, solange Jarvis spricht. Gemini Live liefert die echte.
    wort += dt * 7;
    const lv = B.state !== "speaking" ? 0 : ausgabe !== null ? 0.15 + 0.8 * ausgabe
      : 0.25 + 0.55 * B.noise(wort) * (0.6 + 0.4 * Math.sin(wort * 0.7));
    S.level += (lv - S.level) * k(lv > S.level ? 22 : 8);
    S.mic += (pegel - S.mic) * k(pegel > S.mic ? 20 : 6);
    S.pulse *= Math.exp(-dt * 2.2);
    const m = B.maus; m.sx += (m.x - m.sx) * k(6); m.sy += (m.y - m.sy) * k(6);
    m.an += (((m.zuletzt && jetzt - m.zuletzt < 2500) ? 1 : 0) - m.an) * k(3);
    for (let i = m.waves.length - 1; i >= 0; i--) { m.waves[i].t += dt; if (m.waves[i].t > 3) m.waves.splice(i, 1); }
    const b = window.Jarvis.buehne();                     // chat closed, widgets hidden, header taller …
    if (["x", "y", "breite", "hoehe"].some((n) => Math.abs(b[n] - mitte[n]) > 1)) groesse();
    if (B.theme && B.theme.draw) {
      const k = cv.width / W;
      ctx.setTransform(k, 0, 0, k, 0, 0);
      ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
      try { B.theme.draw(ctx, W, H, S); } catch (e) { console.error(e); B.theme.draw = null; }
      ctx.globalAlpha = 1; wellenZeichnen(ctx);
    }
    kippen(dt);
    // Mittelpunkt für die kreisenden Bots (bots-umlauf.js), in Bildschirm-Koordinaten
    const o = B.orbit || { x: W / 2, y: H * 0.46, r: Math.min(W, H) * 0.2 };
    window.JarvisOrbit = { x: versatz + o.x * mass, y: voben + o.y * mass, r: (o.r || 150) * mass };
    if (wenig) setTimeout(() => requestAnimationFrame(bild), 250); else requestAnimationFrame(bild);
  }

  // Farbton der Szene auf die Grundfarbe drehen (Helligkeit und Weiß bleiben erhalten).
  function farbton(hex) {
    const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || ""); if (!m) return 0;
    const [r, g, b] = [1, 2, 3].map((i) => parseInt(m[i], 16) / 255), mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    if (!d) return 0;
    const h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return (h * 60 + 360) % 360;
  }
  function faerben() {
    const akzent = getComputedStyle(document.documentElement).getPropertyValue("--akzent").trim();
    const f = farbe === "grundfarbe" ? "hue-rotate(" + Math.round(farbton(akzent) - farbton(basis)) + "deg)" : "";
    cv.style.filter = f;
    if (ersatz.gl) ersatz.gl.style.filter = f;
  }
  window.addEventListener("jarvis-akzent", () => { if (aktiv) faerben(); });

  // ------------------------------------------------------------------ Laden
  async function starten() {
    const ws = await window.Jarvis.api("/api/einstellungen");
    const w = ws.werte || {};
    orbWerte = w; orbZeigen();
    let t =window.JarvisThemen.find((x) => x.id === w.oberflaeche);
    let quelle = t ? "/themen/" + t.id + ".js" : "";
    if (!t && /^p_[a-z][a-z0-9_]{1,30}$/.test(w.oberflaeche || "")) {
      // Oberfläche aus einem Plugin: nur, wenn der Server sie als aktiv meldet, und nur von /plugins/<id>/oberflaeche.js
      const po = await window.Jarvis.api("/api/plugins/oberflaechen");
      t = (po.oberflaechen || []).find((x) => x.id === w.oberflaeche);
      quelle = t && /^\/plugins\/[a-z][a-z0-9_]{1,30}\/oberflaeche\.js$/.test(t.skript || "") ? t.skript : "";
    }
    if (!t || t.id === "kern" || !quelle || !/^(p_)?[a-z][a-z0-9_]{1,30}$/.test(t.id)) return;   // Standard: der Kern (orb.js)
    B.settings = { name: w.name || "Jarvis" };
    mausAn = w.maus_effekt !== false;
    farbe = w.oberflaeche_farbe || "grundfarbe"; basis = t.farben[1];
    const s = document.createElement("script");
    s.src = quelle;
    s.onload = () => {
      if (!B.theme) return;
      aktiv = true; document.body.dataset.thema = t.id;
      window.dispatchEvent(new CustomEvent("jarvis-thema", { detail: { id: t.id } }));
      groesse(true);
      if (B.theme.init) { try { B.theme.init(B); } catch (e) { console.error(e); } groesse(true); }
      faerben();
      addEventListener("resize", () => groesse(true));
      requestAnimationFrame(bild);
    };
    s.onerror = () => console.warn("Oberfläche nicht gefunden: " + t.id);
    document.head.appendChild(s);
  }
  document.addEventListener("DOMContentLoaded", starten);
})();
