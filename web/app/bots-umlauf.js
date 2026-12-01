/* Project FreeJarvis · Kreisende Bots in der Zentrale (wie in 2.1). © Max Kröner
   - Die aktiven Bots kreisen auf schrägen Bahnen um die Mitte der Oberfläche (window.JarvisOrbit, gesetzt vom Kern
     oder von der Bühne). Arbeitet ein Bot, leuchtet eine Leitung zum Kern.
   - Maus über einem Bot: er hält an, eine Karte zeigt Rolle, KI und den letzten Auftrag.
   - Klick: Karte bleibt offen, mit „Bearbeiten“. Gedrückt halten und ziehen: Bot auf eine andere Bahn legen.
   - Plugins stellen eigene Bots dazu (J.botAnmelden): Ein Klick ruft das Plugin auf, ein Punkt zeigt Neues. Sie
     kreisen auch, wenn die Bots des Teams abgeschaltet sind, denn sie sind die Tür zu ihrem Fenster.
   Eigene Leinwand über der Oberfläche, Texte per textContent. Abschaltbar: Einstellungen → Aussehen. */
"use strict";
(function () {
  const J = window.Jarvis, F = window.JarvisFormen;
  if (!J || !F || !document.getElementById("kern")) return;
  const TAU = Math.PI * 2, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const mix = (c, w) => c.map((v) => Math.round(v + (255 - v) * w));
  const rgba = (c, a) => "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")";
  const SPEICHER = "jv3-botbahn";
  const BLOCK = "button, a, input, select, textarea, .glas, .kachel, .botkarte";

  const cv = J.el("canvas", { id: "bots-ebene", "aria-hidden": "true" });
  document.body.appendChild(cv);
  const ctx = cv.getContext("2d");
  const karte = J.el("div", { class: "botkarte glas", role: "dialog", "aria-live": "polite" });
  karte.hidden = true;
  document.body.appendChild(karte);

  const B = { liste: [], stat: {}, an: true, w: 0, h: 0, dpr: 1, px: 0, py: 0, frei: false, hover: null, offen: null, ziehen: null, t: 0, letzt: 0 };
  let bahnen = {};
  try { bahnen = JSON.parse(localStorage.getItem(SPEICHER) || "{}") || {}; } catch (e) { bahnen = {}; }

  function groesse() {
    B.dpr = Math.min(2, window.devicePixelRatio || 1); B.w = innerWidth; B.h = innerHeight;
    cv.width = Math.round(B.w * B.dpr); cv.height = Math.round(B.h * B.dpr);
  }
  function mitte() {
    const o = window.JarvisOrbit;
    if (o && isFinite(o.x)) return o;
    return { x: B.w / 2, y: B.h * 0.46, r: Math.min(B.w, B.h) * 0.2 };
  }
  // Halbe Breite der freien Bühne zwischen Widgets und Chat: dort bleiben die Bahnen (nicht hinter dem Chat)
  const freiHalb = () => Math.max(120, J.buehne().breite / 2);
  function geo() {
    // around a small orb (app/fenster.js) the bots and their orbits shrink with it
    const o = mitte(), half = freiHalb(), R = Math.max(40, Math.min(o.r || 150, half * 0.62)),
      k = clamp(Math.min(B.w, B.h) / 900, 0.65, 1.2) * clamp(half / 300, 0.45, 1);
    return { x: o.x, y: o.y, R, k, sq: 0.42, maxRf: Math.max(1.1, Math.min((half * 0.9) / R, (B.h * 0.42) / (R * 0.42))) };
  }
  const radius = (b, g) => 26 * g.k * clamp(+b.cfg.groesse || 1, 0.4, 2.5);
  function ziel(b, g) {
    const rf = Math.min(b.rf, g.maxRf), tl = b.kipp, ex = Math.cos(b.a) * g.R * rf, ey = Math.sin(b.a) * g.R * rf * g.sq;
    return { x: g.x + ex * Math.cos(tl) - ey * Math.sin(tl), y: g.y + ex * Math.sin(tl) + ey * Math.cos(tl), d: Math.sin(b.a) };
  }

  async function laden() {
    const [r, s] = await Promise.all([J.api("/api/bots"), J.api("/api/bots/status")]);
    if (!r.ok) return;
    B.stat = (s && s.statistik) || {};
    const neu = (r.bots || []).filter((b) => b.aktiv && b.name);
    neu.forEach((cfg, i) => {
      let b = B.liste.find((x) => x.id === cfg.id);
      if (!b) {
        b = neuerBot(cfg.id, (i / Math.max(1, neu.length)) * TAU - Math.PI / 2, 1.45 + (i % 3) * 0.32, -i * 0.15);
        B.liste.push(b);
      }
      b.cfg = cfg; b.rgb = F.rgbOf(cfg.farbe); b.weg = false; b.kipp = ((i % 3) - 1) * 0.16;
    });
    B.liste.forEach((b) => { if (!b.plugin && !neu.some((c) => c.id === b.id)) b.weg = true; });
  }
  // A new body on its orbit; where the user once put it wins over the given angle and distance
  function neuerBot(id, a, rf, geboren) {
    const sv = bahnen[id] || {};
    return { id, a: sv.a ?? a, rf: sv.rf || rf, x: null, y: null, vx: 0, vy: 0, sc: 0, geboren, akt: 0,
      ph: Math.random() * TAU, hov: 0, impuls: 0, arbeitet: false };
  }

  /* A bot of a plugin. o: {id: "plugin:<name>", name, rolle, farbe, form, abzeichen, klick({x, y, r})}. Returns
     {setzen({zeile, punkt}), entfernen()}: zeile is the status in its card, punkt the colour of the dot for news ("" = none). */
  J.botAnmelden = function (o) {
    let b = B.liste.find((x) => x.id === o.id);
    if (!b) { b = neuerBot(o.id, Math.PI * 0.75, 1.2, 0); B.liste.push(b); }
    b.plugin = { klick: o.klick, abzeichen: o.abzeichen || "Plugin", zeile: "", punkt: "" };
    b.cfg = { id: o.id, name: o.name, rolle: o.rolle, farbe: o.farbe, form: o.form };
    b.rgb = F.rgbOf(o.farbe); b.weg = false; b.kipp = 0;
    // entfernen(): the bot fades out (e.g. a tool of the Leitstand that stopped working); botAnmelden brings it back
    return { setzen: (s) => { Object.assign(b.plugin, s); }, entfernen: () => { b.weg = true; } };
  };

  function treffer(x, y) {
    let best = null, bd = 1e9;
    for (const b of B.liste) {
      if (b.weg || b.sc < 0.6 || b.x == null) continue;
      const d = Math.hypot(x - b.x, y - b.y);
      if (d < Math.max(24, (b.r || 20) * 1.3) && d < bd) { best = b; bd = d; }
    }
    return best;
  }

  // ------------------------------------------------------------------ Info-Karte
  const ANB = { "": "wie Jarvis", ollama: "Ollama (lokal)", openai: "ChatGPT", gemini: "Gemini", openrouter: "OpenRouter", claude: "Claude" };
  const ART = { text: "Text", bild: "Bild", sprache: "Sprache", sehen: "Sehen", suche: "Suche", code: "Code" };
  function karteZeigen(b, fest) {
    const c = b.cfg, st = B.stat[c.id] || {};
    karte.replaceChildren();
    karte.style.pointerEvents = fest ? "" : "none";          // in a narrow window it can lie on the bot: clicks pass
    const kopf = J.el("div", { class: "kopf" });
    const punkt = J.el("i"); punkt.style.background = c.farbe; punkt.style.boxShadow = "0 0 10px " + c.farbe;
    kopf.append(punkt, J.el("strong", {}, c.name), J.el("span", { class: "abzeichen" }, b.plugin ? b.plugin.abzeichen : ART[c.art] || "Text"));
    if (b.plugin) {                                          // only on hover: a click opens the window of the plugin
      karte.append(kopf, J.el("p", {}, c.rolle || ""));
      if (b.plugin.zeile) karte.appendChild(J.el("small", {}, b.plugin.zeile));
      karte.appendChild(J.el("small", { class: "leise" }, "Klick: Fenster öffnen · Ziehen: andere Bahn"));
      return hinstellen(b);
    }
    karte.append(kopf, J.el("p", {}, c.rolle || "Ohne Beschreibung."),
      J.el("small", {}, "KI: " + (ANB[c.anbieter || ""] || c.anbieter) + (c.modell ? " · " + c.modell : "")),
      J.el("small", {}, "Erledigt: " + (st.anzahl || 0) + (st.zuletzt ? " · zuletzt " + st.zuletzt : "")));
    if (st.aufgabe) karte.appendChild(J.el("small", { class: "leise" }, "Letzter Auftrag: " + st.aufgabe));
    if (b.arbeitet) karte.appendChild(J.el("small", { class: "arbeitet" }, "arbeitet gerade …"));
    karte.appendChild(J.el("small", { class: "leise" }, "Im Chat: @" + c.name + " … · Ziehen: andere Bahn"));
    if (fest) {
      const z = J.el("div", { class: "zeile" });
      const bearb = J.el("a", { class: "knopf klein", href: "/einstellungen.html" }, "Bearbeiten");
      bearb.addEventListener("click", () => { try { sessionStorage.setItem("jarvis-reiter", "bots"); } catch (e) { /* egal */ } });
      const zu = J.el("button", { type: "button", class: "knopf klein leer" }, "Schließen");
      zu.addEventListener("click", () => { B.offen = null; karte.hidden = true; });
      z.append(bearb, zu); karte.appendChild(z);
    }
    hinstellen(b);
  }
  function hinstellen(b) {
    karte.hidden = false;
    const w = karte.offsetWidth, h = karte.offsetHeight, r = b.r || 24;
    let x = b.x + r + 16; if (x + w > B.w - 10) x = b.x - r - 16 - w;
    karte.style.left = Math.round(clamp(x, 10, Math.max(10, B.w - w - 10))) + "px";
    karte.style.top = Math.round(clamp(b.y - h / 2, 70, Math.max(70, B.h - h - 10))) + "px";
  }

  // ------------------------------------------------------------------ Zeichnen
  function bild(jetzt) {
    const dt = Math.min(0.05, (jetzt - (B.letzt || jetzt)) / 1000); B.letzt = jetzt;
    const wenig = document.documentElement.dataset.bewegung === "wenig";
    B.t += dt * (wenig ? 0.2 : 1);
    ctx.setTransform(B.dpr, 0, 0, B.dpr, 0, 0); ctx.clearRect(0, 0, B.w, B.h);
    if (!B.liste.length) { requestAnimationFrame(bild); return; }
    if (!B.ziehen) {
      const h = B.frei ? treffer(B.px, B.py) : null;
      if (h !== B.hover) { B.hover = h; document.body.classList.toggle("bot-hover", !!h); if (!h && !B.offen) karte.hidden = true; }
    }
    const g = geo(), tempo = wenig ? 0.03 : 0.15;
    const gesehen = {};
    ctx.lineWidth = 1;
    for (const b of B.liste) {                                     // Bahnen
      if (b.weg) continue;
      const rf = Math.min(b.rf, g.maxRf), key = rf.toFixed(2) + "|" + b.kipp;
      if (gesehen[key]) continue; gesehen[key] = 1;
      ctx.beginPath(); ctx.ellipse(g.x, g.y, g.R * rf, g.R * rf * g.sq, b.kipp, 0, TAU);
      ctx.strokeStyle = rgba(b.rgb, 0.1 + b.hov * 0.2 + b.akt * 0.15); ctx.setLineDash([2, 8]); ctx.stroke();
    }
    ctx.setLineDash([]);
    for (const b of B.liste.slice().sort((p, q) => Math.sin(p.a) - Math.sin(q.a))) {
      const zieht = B.ziehen && B.ziehen.b === b;
      b.geboren += dt;
      b.hov += (((B.hover === b || B.offen === b || zieht) ? 1 : 0) - b.hov) * Math.min(1, dt * 10);
      if (!zieht) b.a += dt * tempo * (1 + b.akt * 2) / Math.pow(Math.min(b.rf, g.maxRf), 1.15) * (1 - b.hov);
      const T = zieht ? { x: B.ziehen.x, y: B.ziehen.y, d: 0.6 } : ziel(b, g);
      if (b.x == null) { b.x = g.x; b.y = g.y; }
      const kf = zieht ? 160 : 30, cf = zieht ? 22 : 8.5;
      b.vx += ((T.x - b.x) * kf - b.vx * cf) * dt; b.vy += ((T.y - b.y) * kf - b.vy * cf) * dt;
      b.x += b.vx * dt; b.y += b.vy * dt;
      b.sc = clamp(b.sc + (b.geboren > 0 ? (b.weg ? -1 : 1) : 0) * dt * 2.6, 0, 1);
      b.akt += ((b.arbeitet ? 1 : 0) - b.akt) * Math.min(1, dt * 5);
      b.impuls = Math.max(0, b.impuls - dt * 1.1);
      if (b.sc <= 0) continue;
      const e = b.sc, ease = e < 1 ? 1 - Math.pow(1 - e, 3) + Math.sin(e * Math.PI) * 0.18 : 1;
      const r = radius(b, g) * ease * (1 + 0.13 * T.d) * (1 + b.hov * 0.18);
      b.r = r;
      const leitung = Math.max(b.akt, b.hov * 0.6, b.impuls * 0.8);
      if (leitung > 0.02) {                                       // Leitung zum Kern
        const gr = ctx.createLinearGradient(g.x, g.y, b.x, b.y);
        gr.addColorStop(0, rgba(b.rgb, 0)); gr.addColorStop(0.3, rgba(b.rgb, 0.45 * leitung)); gr.addColorStop(1, rgba(mix(b.rgb, 0.5), 0.85 * leitung));
        ctx.strokeStyle = gr; ctx.lineWidth = 1 + b.akt * 1.5; ctx.beginPath(); ctx.moveTo(g.x, g.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        if (b.akt > 0.05) for (let i = 0; i < 3; i++) {
          const u = (B.t * 0.9 + i / 3) % 1;
          ctx.globalCompositeOperation = "lighter";
          F.glow(ctx, b.x + (g.x - b.x) * u, b.y + (g.y - b.y) * u, 7 + b.akt * 5, mix(b.rgb, 0.6), 0.9 * b.akt * Math.sin(u * Math.PI));
          ctx.globalCompositeOperation = "source-over";
        }
      }
      if (b.impuls > 0) { const q = 1 - b.impuls; ctx.strokeStyle = rgba(mix(b.rgb, 0.5), b.impuls * 0.8); ctx.lineWidth = 2 * b.impuls + 0.5; ctx.beginPath(); ctx.arc(b.x, b.y, r * (1 + q * 2.4), 0, TAU); ctx.stroke(); }
      ctx.globalAlpha = (zieht ? 1 : 0.8 + 0.2 * (0.5 + 0.5 * T.d)) * Math.min(1, e * 1.6);
      F.zeichnen(ctx, b.cfg.form, b.x, b.y, r, b.rgb, B.t, b.ph, Math.max(b.akt, b.hov * 0.5));
      if (b.hov > 0.02) {
        ctx.globalAlpha = b.hov * 0.9; ctx.strokeStyle = rgba(mix(b.rgb, 0.65), 0.95); ctx.lineWidth = 1.4; ctx.setLineDash([4, 4]); ctx.lineDashOffset = -B.t * 14;
        ctx.beginPath(); ctx.arc(b.x, b.y, r * 1.35, 0, TAU); ctx.stroke(); ctx.setLineDash([]);
      }
      ctx.globalAlpha = Math.min(1, e * 1.6) * (0.82 + b.hov * 0.18);
      ctx.font = "600 " + Math.round(clamp(r * 0.42, 10, 14)) + "px " + getComputedStyle(document.body).fontFamily;
      ctx.textAlign = "center"; ctx.textBaseline = "bottom"; ctx.shadowColor = "rgba(0,0,0,.9)"; ctx.shadowBlur = 7; ctx.fillStyle = "#fff";
      ctx.fillText(b.cfg.name, b.x, b.y - r * 1.16 - 2);
      ctx.shadowBlur = 0; ctx.globalAlpha = 1;
      if (b.plugin && b.plugin.punkt) neuPunkt(b, r, wenig);
    }
    B.liste = B.liste.filter((b) => !(b.weg && b.sc <= 0));
    if (B.hover && !B.ziehen && !B.offen) karteZeigen(B.hover, false);
    requestAnimationFrame(bild);
  }

  // A small glowing dot at the upper right of a plugin bot: there is something new
  function neuPunkt(b, r, wenig) {
    const x = b.x + r * 0.78, y = b.y - r * 0.78, d = Math.max(4, r * 0.2), c = F.rgbOf(b.plugin.punkt);
    F.glow(ctx, x, y, d * (wenig ? 2.6 : 2.6 + 0.6 * Math.sin(B.t * 2.4)), c, 0.7);
    ctx.beginPath(); ctx.arc(x, y, d, 0, TAU); ctx.fillStyle = rgba(c, 1); ctx.fill();
    ctx.lineWidth = 1.5; ctx.strokeStyle = "rgba(0,0,0,.55)"; ctx.stroke();
  }

  // ------------------------------------------------------------------ Maus
  const frei = (e) => !(e.target.closest && e.target.closest(BLOCK));
  document.addEventListener("pointermove", (e) => {
    B.px = e.clientX; B.py = e.clientY; B.frei = frei(e);
    if (B.ziehen) { B.ziehen.x = e.clientX; B.ziehen.y = e.clientY; if (Math.hypot(e.clientX - B.ziehen.sx, e.clientY - B.ziehen.sy) > 6) B.ziehen.bewegt = true; }
  }, { passive: true });
  document.addEventListener("pointerdown", (e) => {
    if (e.button || !frei(e)) return;
    const b = treffer(e.clientX, e.clientY);
    if (!b) { if (B.offen) { B.offen = null; karte.hidden = true; } return; }
    e.preventDefault(); e.stopPropagation();
    B.ziehen = { b, x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, bewegt: false };
  }, true);
  const loslassen = () => {
    const z = B.ziehen; if (!z) return; B.ziehen = null;
    const b = z.b;
    if (!z.bewegt) {
      if (!b.plugin) { B.offen = b; karteZeigen(b, true); return; }
      B.offen = null; B.hover = null; karte.hidden = true; b.impuls = 1;
      document.body.classList.remove("bot-hover");
      B.frei = false;                                       // no hover card over the window that opens now
      b.plugin.klick({ x: b.x, y: b.y, r: b.r || 24 });
      return;
    }
    const g = geo(), tl = b.kipp, dx = b.x - g.x, dy = b.y - g.y, ex = dx * Math.cos(tl) + dy * Math.sin(tl), ey = -dx * Math.sin(tl) + dy * Math.cos(tl);
    b.a = Math.atan2(ey / g.sq, ex); b.rf = clamp(Math.hypot(ex, ey / g.sq) / g.R, 0.8, g.maxRf); b.impuls = 0.7;
    bahnen[b.id] = { a: b.a, rf: b.rf };
    try { localStorage.setItem(SPEICHER, JSON.stringify(bahnen)); } catch (e) { /* privat */ }
  };
  document.addEventListener("pointerup", loslassen); document.addEventListener("pointercancel", loslassen);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && B.offen) { B.offen = null; karte.hidden = true; } });

  window.addEventListener("jarvis-bot", (e) => {
    const d = e.detail || {}, b = B.liste.find((x) => x.id === d.id);
    if (b) { b.arbeitet = d.phase === "start"; b.impuls = 1; }
    if (d.phase === "ende") setTimeout(laden, 400);
  });
  window.addEventListener("jarvis-zustand", (e) => { if ((e.detail || {}).zustand === "bereit") B.liste.forEach((b) => { b.arbeitet = false; }); });
  window.addEventListener("resize", groesse);

  document.addEventListener("DOMContentLoaded", async () => {
    const ws = await J.api("/api/einstellungen");
    B.an = !ws.werte || ws.werte.bots_kreisen !== false;
    groesse();
    if (B.an) await laden();
    setInterval(() => { if (B.an && !document.hidden) laden(); }, 30000);
    requestAnimationFrame(bild);
  });
})();
