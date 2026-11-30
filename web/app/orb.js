/* Project FreeJarvis · Der Kern: lebendige Mitte der Zentrale (Standard-Oberfläche). © Max Kröner
   Aufbau von hinten nach vorn:
     1. Volumen-Licht: weiches Leuchten und langsam kreisende Lichtstrahlen
     2. Rückseite der Datenkugel (gedämpft) und hintere Hälfte der Orbitalbahnen
     3. Plasmakern: verästelte Energieblitze, atmender Lichtkern
     4. Glashülle mit Fresnel-Rand und Glanzlicht
     5. Vorderseite der Datenkugel (1100 Lichtpunkte, nach Tiefe gestaffelt) und vordere Bahnen mit Lichtperlen
     6. HUD: Skala, segmentierte Ringe, Lauflichter; beim Sprechen ein Spektrum-Kranz, beim Zuhören ein Pegelring
     7. Bloom: ein verkleinertes Abbild der Leinwand wird weich darübergelegt
   Maus: Die Kugel neigt sich zum Zeiger, Punkte weichen aus, ein Klick schickt eine Druckwelle.
   Farbe = Grundfarbe. „Bewegung: wenig“ = fast still. Reines Canvas mit vorberechneten Leucht-Sprites. */
"use strict";
(function () {
  const cv = document.getElementById("kern");
  if (!cv) return;
  const ctx = cv.getContext("2d");
  const TAU = Math.PI * 2;
  const K = { zustand: "bereit", pegel: 0, ausgabe: null, mic: 0, sprache: 0, denken: 0, hoeren: 0, puls: 0, t: 0, farbe: [54, 214, 255],
    breite: 0, hoehe: 0, dpr: 1, rx: 0, ry: 0, drehung: 0, stimme: 0 };
  const M = { x: -1e4, y: -1e4, sx: -1e4, sy: -1e4, an: 0, zuletzt: 0, wellen: [] };

  // ------------------------------------------------------------------ Farbe und Sprites
  let SPR = {};
  function sprite(r, g, b, hart) {
    const c = document.createElement("canvas"); c.width = c.height = 64; const x = c.getContext("2d");
    const gr = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, "rgba(255,255,255,1)");
    gr.addColorStop(hart ? 0.14 : 0.06, "rgba(" + r + "," + g + "," + b + "," + (hart ? 0.95 : 0.65) + ")");
    gr.addColorStop(hart ? 0.38 : 0.3, "rgba(" + r + "," + g + "," + b + ",0.16)");
    gr.addColorStop(1, "rgba(" + r + "," + g + "," + b + ",0)");
    x.fillStyle = gr; x.fillRect(0, 0, 64, 64); return c;
  }
  function farbeLesen() {
    const v = getComputedStyle(document.documentElement).getPropertyValue("--akzent").trim();
    const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(v);
    if (m) K.farbe = [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)];
    const [r, g, b] = K.farbe, hell = (w) => [r, g, b].map((c) => Math.round(c + (255 - c) * w));
    const tief = [r, g, b].map((c) => Math.round(c * 0.55));
    SPR = { weich: sprite(r, g, b, false), hart: sprite(r, g, b, true), hell: sprite(...hell(0.55), true),
      weiss: sprite(255, 255, 255, true), tief: sprite(...tief, false) };
  }
  const rgba = (a, w) => {
    const c = w ? K.farbe.map((v) => Math.round(v + (255 - v) * w)) : K.farbe;
    return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")";
  };
  const leuchten = (spr, x, y, s, a) => { if (a <= 0.004 || s <= 0) return; ctx.globalAlpha = Math.min(1, a); ctx.drawImage(spr, x - s / 2, y - s / 2, s, s); };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  // ------------------------------------------------------------------ Geometrie
  const KUGEL = [];
  (function () {
    const n = 1100, gold = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < n; i++) {
      const y = 1 - (i / (n - 1)) * 2, r = Math.sqrt(1 - y * y), w = gold * i;
      KUGEL.push({ x: Math.cos(w) * r, y, z: Math.sin(w) * r, ph: Math.random() * TAU, s: 0.55 + Math.random() * 0.75, hell: Math.random() < 0.05 });
    }
  })();
  // drei Orbitalbahnen im Raum, jede mit Lichtperlen
  const BAHNEN = [
    { r: 1.42, kx: 1.18, kz: 0.25, v: 0.35, perlen: 3 },
    { r: 1.58, kx: 1.42, kz: -0.9, v: -0.27, perlen: 2 },
    { r: 1.3, kx: 0.32, kz: 1.95, v: 0.46, perlen: 2 }
  ];
  const STRAHLEN = [];
  for (let i = 0; i < 18; i++) STRAHLEN.push({ w: Math.random() * TAU, b: 0.02 + Math.random() * 0.05, l: 2.2 + Math.random() * 1.8, a: 0.25 + Math.random() * 0.75, v: (Math.random() - 0.5) * 0.08 });
  const STAUB = [];
  for (let i = 0; i < 70; i++) STAUB.push({ w: Math.random() * TAU, r: 1.9 + Math.random() * 2.2, y: (Math.random() - 0.5) * 0.9, v: 0.02 + Math.random() * 0.06, s: 0.5 + Math.random(), ph: Math.random() * TAU });
  let BLITZE = [];
  function blitzNeu() {
    // verästelter Blitz vom Zentrum zur Hülle, in Kugelkoordinaten (wird mit der Kugel gedreht)
    const u = Math.random() * TAU, v = Math.acos(2 * Math.random() - 1);
    const zx = Math.sin(v) * Math.cos(u), zy = Math.cos(v), zz = Math.sin(v) * Math.sin(u);
    const pkt = [[0, 0, 0]], n = 9;
    for (let i = 1; i <= n; i++) {
      const f = i / n, j = 0.16 * Math.sin(f * Math.PI);
      pkt.push([zx * f * 0.92 + (Math.random() - 0.5) * j, zy * f * 0.92 + (Math.random() - 0.5) * j, zz * f * 0.92 + (Math.random() - 0.5) * j]);
    }
    return { pkt, t: 0, l: 0.25 + Math.random() * 0.45 };
  }

  // Bloom: kleines Abbild der Leinwand
  const blo = document.createElement("canvas"), bctx = blo.getContext("2d");
  const blo2 = document.createElement("canvas"), bctx2 = blo2.getContext("2d");

  function groesse() {
    K.dpr = Math.min(2, window.devicePixelRatio || 1);
    K.breite = innerWidth; K.hoehe = innerHeight;
    cv.width = Math.round(K.breite * K.dpr); cv.height = Math.round(K.hoehe * K.dpr);
    blo.width = Math.max(1, Math.round(cv.width / 4)); blo.height = Math.max(1, Math.round(cv.height / 4));
    blo2.width = Math.max(1, Math.round(cv.width / 10)); blo2.height = Math.max(1, Math.round(cv.height / 10));
    ctx.setTransform(K.dpr, 0, 0, K.dpr, 0, 0);
  }

  // ------------------------------------------------------------------ Zeichnen
  function bild(jetzt) {
    if (aus) return;
    const wenig = document.documentElement.dataset.bewegung === "wenig";
    const dt0 = Math.min(0.05, (jetzt - (K.letzt || jetzt)) / 1000); K.letzt = jetzt;
    const dt = dt0 * (wenig ? 0.12 : 1);
    K.t += dt;
    const z = K.zustand, k = (v) => Math.min(1, dt0 * v);
    K.sprache += ((z === "sprechen" ? 1 : 0) - K.sprache) * k(4);
    K.denken += ((z === "denken" ? 1 : 0) - K.denken) * k(3);
    K.hoeren += ((z === "hoeren" ? 1 : 0) - K.hoeren) * k(4);
    K.mic += (K.pegel - K.mic) * k(K.pegel > K.mic ? 18 : 6);
    // Die Browser-Stimme meldet keine Lautstärke: beim Sprechen lebendig nachgeahmt. Gemini Live liefert die echte.
    const roh = K.sprache * (K.ausgabe !== null ? 0.15 + Math.min(1, K.ausgabe * 1.6) * 0.85
      : 0.3 + 0.45 * Math.abs(Math.sin(K.t * 7.3) * Math.sin(K.t * 3.1 + 1)) + 0.25 * Math.abs(Math.sin(K.t * 13)));
    K.stimme += (roh - K.stimme) * k(roh > K.stimme ? 20 : 7);
    const stimme = K.stimme;
    K.puls *= Math.exp(-dt0 * 2);

    const { x: cx, y: cy, breite: frei, hoehe: hoch } = window.Jarvis.buehne();     // app/shell.js
    const R = Math.max(30, Math.min(hoch, frei) * 0.235);       // the outer scale (2.13 R) just fits the stage
    const fein = Math.min(1, R / 110);                          // a small orb: thinner rings, smaller effects of the mouse
    window.JarvisOrbit = { x: cx, y: cy, r: R * 1.5 };

    // Maus: weich folgen, Neigung der Kugel
    M.an += (((performance.now() - M.zuletzt) < 2500 ? 1 : 0) - M.an) * k(3);
    M.sx += (M.x - M.sx) * k(10); M.sy += (M.y - M.sy) * k(10);
    const zielRx = M.an * clamp((M.sy - cy) / (K.hoehe * 0.5), -1, 1) * 0.45;
    const zielRy = M.an * clamp((M.sx - cx) / (K.breite * 0.5), -1, 1) * 0.65;
    K.rx += (zielRx - K.rx) * k(2.5); K.ry += (zielRy - K.ry) * k(2.5);
    K.drehung += dt * (0.13 + K.denken * 0.9 + K.sprache * 0.1);

    ctx.setTransform(K.dpr, 0, 0, K.dpr, 0, 0);
    ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, K.breite, K.hoehe);
    ctx.globalCompositeOperation = "lighter";

    const atmen = 1 + Math.sin(K.t * 1.3) * 0.025 + stimme * 0.06 + K.puls * 0.06 + K.mic * 0.08;
    const cyw = Math.cos(K.drehung + K.ry), syw = Math.sin(K.drehung + K.ry), cp = Math.cos(0.3 + K.rx), sp = Math.sin(0.3 + K.rx);
    const dreh = (x, y, zz) => { const x1 = x * cyw - zz * syw, z1 = x * syw + zz * cyw; return [x1, y * cp - z1 * sp, y * sp + z1 * cp]; };
    const proj = (p, rr) => { const f = 3.4 / (3.4 - p[2]); return [cx + p[0] * rr * f, cy + p[1] * rr * f, f]; };

    // 1. Volumen-Licht und Strahlen
    const halo = ctx.createRadialGradient(cx, cy, R * 0.2, cx, cy, R * 4.2 * atmen);
    halo.addColorStop(0, rgba(0.2 + K.denken * 0.08 + stimme * 0.12)); halo.addColorStop(0.28, rgba(0.07)); halo.addColorStop(0.6, rgba(0.018)); halo.addColorStop(1, rgba(0));
    ctx.globalAlpha = 1; ctx.fillStyle = halo; ctx.fillRect(cx - R * 4.3, cy - R * 4.3, R * 8.6, R * 8.6);
    for (const s of STRAHLEN) {
      s.w += dt * (s.v + 0.02 + K.denken * 0.15);
      const l = R * s.l * (1 + stimme * 0.25), a0 = s.w - s.b, a1 = s.w + s.b;
      const g = ctx.createRadialGradient(cx, cy, R * 0.9, cx, cy, l);
      g.addColorStop(0, rgba(0.035 * s.a * (1 + stimme + K.denken * 0.6), 0.3)); g.addColorStop(0.45, rgba(0.012 * s.a)); g.addColorStop(1, rgba(0));
      ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(cx + Math.cos(a0) * R * 0.9, cy + Math.sin(a0) * R * 0.9);
      ctx.lineTo(cx + Math.cos(a0) * l, cy + Math.sin(a0) * l); ctx.lineTo(cx + Math.cos(a1) * l, cy + Math.sin(a1) * l);
      ctx.lineTo(cx + Math.cos(a1) * R * 0.9, cy + Math.sin(a1) * R * 0.9); ctx.fill();
    }
    // feiner Staub im Raum
    for (const d of STAUB) {
      d.w += dt * d.v;
      const p = dreh(Math.cos(d.w) * d.r, d.y, Math.sin(d.w) * d.r), q = proj(p, R);
      leuchten(SPR.hart, q[0], q[1], 3 * d.s * q[2], (0.12 + 0.18 * Math.sin(K.t * 1.4 + d.ph) ** 2) * (p[2] > 0 ? 1 : 0.5));
    }

    // Kugelpunkte berechnen
    const zusammen = 1 - K.hoeren * K.mic * 0.2;
    const vorne = [], hinten = [];
    for (const p of KUGEL) {
      const q3 = dreh(p.x, p.y, p.z);
      const welle = Math.sin(p.y * 8 - K.t * 6.5) * stimme * 0.06 + Math.sin(Math.atan2(p.z, p.x) * 3 + p.y * 4 + K.t * 4) * K.denken * 0.03;
      const rr = R * zusammen * (1 + welle + Math.sin(K.t * 1.7 + p.ph) * 0.01);
      let [sx, sy] = proj(q3, rr);
      if (M.an > 0.02) {
        const dx = sx - M.sx, dy = sy - M.sy, d2 = dx * dx + dy * dy, RM = 130 * fein;
        if (d2 < RM * RM && d2 > 0.1) { const d = Math.sqrt(d2), f = (1 - d / RM) ** 2 * M.an * 30 * fein; sx += dx / d * f; sy += dy / d * f; }
      }
      for (const w of M.wellen) {
        const dx = sx - w.x, dy = sy - w.y, d = Math.hypot(dx, dy) || 1, df = d - w.t * 520;
        if (df > -70 && df < 70) { const f = Math.exp(-df * df / 900) * (1 - w.t / 1.6) * 24; sx += dx / d * f; sy += dy / d * f; }
      }
      (q3[2] >= 0 ? vorne : hinten).push([sx, sy, q3[2], p]);
    }
    const punkt = ([sx, sy, zz, p]) => {
      const tiefe = (zz + 1) / 2, fl = 0.65 + 0.35 * Math.sin(K.t * (1.3 + p.s) + p.ph);
      // Rand (Fresnel) heller als die Mitte: wirkt wie eine echte Kugel
      const rand = 1 - Math.abs(zz);
      const s = (1.6 + tiefe * 3.2 + rand * 1.4) * p.s * (R / 120) * (1 + stimme * 0.25);
      leuchten(p.hell ? SPR.hell : (zz < 0 ? SPR.tief : SPR.hart), sx, sy, p.hell ? s * 2.4 : s, (0.05 + tiefe * 0.5 + rand * 0.22) * fl * (p.hell ? 1.1 : 0.85));
    };

    // Bahnen: Punkte im Raum, getrennt nach vorn/hinten
    const bahnPunkte = BAHNEN.map((b, bi) => {
      const ck = Math.cos(b.kx), sk = Math.sin(b.kx), cz = Math.cos(b.kz), sz = Math.sin(b.kz), out = [];
      const rr = b.r * (1 + K.mic * 0.05) * atmen;
      for (let i = 0; i <= 96; i++) {
        const w = i / 96 * TAU; let x = Math.cos(w) * rr, y = 0, zz = Math.sin(w) * rr;
        let y1 = y * ck - zz * sk, z1 = y * sk + zz * ck; let x2 = x * cz - y1 * sz, y2 = x * sz + y1 * cz;
        out.push(proj(dreh(x2, y2, z1), R).concat([dreh(x2, y2, z1)[2]]));
      }
      return out;
    });
    const bahnZeichnen = (vorn) => {
      ctx.lineWidth = 1;
      bahnPunkte.forEach((pts, bi) => {
        ctx.strokeStyle = rgba((vorn ? 0.5 : 0.14) + K.denken * 0.15, 0.3); ctx.beginPath();
        let auf = false;
        for (let i = 0; i < pts.length; i++) {
          const p = pts[i], ok = vorn ? p[3] >= 0 : p[3] < 0;
          if (ok) { auf ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); auf = true; } else auf = false;
        }
        ctx.stroke();
        // Lichtperlen mit Schweif
        const b = BAHNEN[bi];
        for (let j = 0; j < b.perlen; j++) {
          const pos = ((K.t * b.v * (1 + K.denken * 2) / TAU + j / b.perlen) % 1 + 1) % 1;
          for (let s = 0; s < 10; s++) {
            const idx = Math.round(((pos - s * 0.006 * Math.sign(b.v) + 1) % 1) * 96), p = pts[idx];
            if ((vorn ? p[3] >= 0 : p[3] < 0)) leuchten(s ? SPR.hart : SPR.hell, p[0], p[1], (s ? 9 - s * 0.6 : 16) * p[2] * (R / 140), (vorn ? 0.85 : 0.3) * (1 - s / 10));
          }
        }
      });
    };

    // 2. Rückseite
    for (const q of hinten) punkt(q);
    bahnZeichnen(false);

    // 3. Plasmakern mit Blitzen
    if (Math.random() < dt0 * (5 + K.denken * 22 + stimme * 18) && BLITZE.length < 12) BLITZE.push(blitzNeu());
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    for (let i = BLITZE.length - 1; i >= 0; i--) {
      const b = BLITZE[i]; b.t += dt0;
      if (b.t > b.l) { BLITZE.splice(i, 1); continue; }
      const a = Math.sin(b.t / b.l * Math.PI);
      ctx.beginPath();
      b.pkt.forEach((p, j) => { const q = proj(dreh(p[0], p[1], p[2]), R * zusammen); j ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); });
      ctx.globalAlpha = 1;
      ctx.strokeStyle = rgba(0.12 * a); ctx.lineWidth = 6; ctx.stroke();
      ctx.strokeStyle = rgba(0.75 * a, 0.6); ctx.lineWidth = 1.2; ctx.stroke();
    }
    const kr = R * (0.32 + stimme * 0.1 + K.puls * 0.05 + K.denken * 0.03 * Math.sin(K.t * 8));
    leuchten(SPR.weich, cx, cy, kr * 6.5, 0.5 + stimme * 0.3);
    leuchten(SPR.hart, cx, cy, kr * 3, 0.8);
    leuchten(SPR.weiss, cx, cy, kr * 1.3, 1);

    // 4. Glashülle: Fresnel-Rand und Glanzlicht
    const rh = R * 1.06 * zusammen * (1 + stimme * 0.03);
    const hg = ctx.createRadialGradient(cx, cy, rh * 0.7, cx, cy, rh * 1.04);
    hg.addColorStop(0, rgba(0)); hg.addColorStop(0.8, rgba(0.025 + stimme * 0.04)); hg.addColorStop(0.97, rgba(0.28 + K.denken * 0.1, 0.4)); hg.addColorStop(1, rgba(0));
    ctx.globalAlpha = 1; ctx.fillStyle = hg; ctx.beginPath(); ctx.arc(cx, cy, rh * 1.05, 0, TAU); ctx.fill();
    ctx.strokeStyle = "rgba(255,255,255,0.22)"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(cx, cy, rh * 0.94, Math.PI * 1.08, Math.PI * 1.42); ctx.stroke();
    ctx.strokeStyle = "rgba(255,255,255,0.08)"; ctx.lineWidth = 6;
    ctx.beginPath(); ctx.arc(cx, cy, rh * 0.9, Math.PI * 1.1, Math.PI * 1.36); ctx.stroke();

    // 5. Vorderseite und vordere Bahnen
    ctx.globalAlpha = 1; ctx.lineWidth = 0.5; ctx.strokeStyle = rgba(0.07 + K.denken * 0.06 + stimme * 0.05, 0.3);
    ctx.beginPath();
    for (let i = 0; i < vorne.length - 1; i += 2) { const a = vorne[i], b = vorne[i + 1]; if (Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) < R * 0.22) { ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); } }
    ctx.stroke();
    for (const q of vorne) punkt(q);
    bahnZeichnen(true);

    // 6. HUD
    const ring = (r, breite, a, start, laenge, strich) => {
      ctx.strokeStyle = rgba(a, 0.35); ctx.lineWidth = breite * fein; ctx.setLineDash(strich || []);
      ctx.beginPath(); ctx.arc(cx, cy, r, start, start + laenge); ctx.stroke();
    };
    ctx.globalAlpha = 1;
    const r1 = R * 1.74 * atmen, r2 = R * 1.86, r3 = R * 2.0 * (1 + K.mic * 0.05);
    ring(r1, 1, 0.35, K.t * 0.2, TAU * 0.72);
    ring(r1, 3, 0.8 + stimme * 0.2, K.t * 0.2 + TAU * 0.76, TAU * 0.07);
    ring(r1, 3, 0.55, K.t * 0.2 + TAU * 0.88, TAU * 0.025);
    ring(r2, 1, 0.22, -K.t * 0.12, TAU, [1, 5]);
    // segmentierter Ring
    ctx.lineWidth = 5 * fein; ctx.setLineDash([]);
    for (let i = 0; i < 40; i++) {
      const w = -K.t * (0.1 + K.denken * 0.8) + i / 40 * TAU, an = (Math.sin(i * 1.7 + K.t * (1.2 + K.denken * 4)) + 1) / 2;
      ctx.strokeStyle = rgba(0.06 + an * (0.18 + K.denken * 0.25), 0.3);
      ctx.beginPath(); ctx.arc(cx, cy, r3, w, w + TAU / 40 * 0.62); ctx.stroke();
    }
    // Lauflichter auf dem segmentierten Ring
    for (let i = 0; i < 2; i++) {
      const w = K.t * (0.55 + K.denken * 1.6) + i * Math.PI;
      leuchten(SPR.hell, cx + Math.cos(w) * r3, cy + Math.sin(w) * r3, 14 * fein, 0.9);
      ring(r3, 2, 0.6, w - 0.5, 0.5);
    }
    // Skala
    ctx.strokeStyle = rgba(0.32, 0.4); ctx.lineWidth = 1; ctx.beginPath();
    const vs = K.t * 0.04;
    for (let i = 0; i < 120; i++) {
      const w = vs + (i / 120) * TAU, l = i % 10 ? 3 : 9, rr = R * 2.13;
      ctx.moveTo(cx + Math.cos(w) * rr, cy + Math.sin(w) * rr); ctx.lineTo(cx + Math.cos(w) * (rr + l), cy + Math.sin(w) * (rr + l));
    }
    ctx.stroke();
    // Sprechen: Spektrum-Kranz
    if (K.sprache > 0.02) {
      ctx.lineWidth = 2.2; ctx.strokeStyle = rgba(0.7 * K.sprache, 0.45); ctx.beginPath();
      for (let i = 0; i < 96; i++) {
        const w = i / 96 * TAU - Math.PI / 2, n = Math.abs(Math.sin(i * 0.37 + K.t * 9) * Math.sin(i * 0.13 - K.t * 5));
        const l = R * (0.04 + n * 0.32 * (0.3 + stimme)) * K.sprache, rr = R * 1.62;
        ctx.moveTo(cx + Math.cos(w) * rr, cy + Math.sin(w) * rr); ctx.lineTo(cx + Math.cos(w) * (rr + l), cy + Math.sin(w) * (rr + l));
      }
      ctx.stroke();
    }
    // Zuhören: Pegelring
    if (K.hoeren > 0.02) {
      ctx.strokeStyle = rgba(0.65 * K.hoeren, 0.5); ctx.lineWidth = 2.5;
      ctx.beginPath();
      for (let i = 0; i <= 128; i++) {
        const w = (i / 128) * TAU, aus = Math.sin(w * 9 + K.t * 9) * K.mic * R * 0.1 + K.mic * R * 0.06;
        const rr = R * 1.62 + aus; i ? ctx.lineTo(cx + Math.cos(w) * rr, cy + Math.sin(w) * rr) : ctx.moveTo(cx + Math.cos(w) * rr, cy + Math.sin(w) * rr);
      }
      ctx.closePath(); ctx.stroke();
      const p = (K.t * 0.8) % 1;
      ring(R * (1.1 + p * 0.5), 1.5, 0.5 * (1 - p) * K.hoeren, 0, TAU);
    }

    // Druckwellen vom Klick
    ctx.globalAlpha = 1;
    for (let i = M.wellen.length - 1; i >= 0; i--) {
      const w = M.wellen[i]; w.t += dt0;
      if (w.t > 1.6) { M.wellen.splice(i, 1); continue; }
      const a = 1 - w.t / 1.6;
      ctx.strokeStyle = rgba(0.45 * a, 0.4); ctx.lineWidth = 1 + a * 2.5; ctx.beginPath(); ctx.arc(w.x, w.y, w.t * 520, 0, TAU); ctx.stroke();
    }
    if (M.an > 0.05) leuchten(SPR.weich, M.sx, M.sy, 90, 0.1 * M.an);

    // 7. Bloom
    ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalAlpha = 1;
    bctx.globalCompositeOperation = "copy"; bctx.drawImage(cv, 0, 0, blo.width, blo.height);
    bctx2.globalCompositeOperation = "copy"; bctx2.drawImage(blo, 0, 0, blo2.width, blo2.height);
    ctx.imageSmoothingEnabled = true;
    ctx.globalAlpha = 0.4; ctx.drawImage(blo, 0, 0, cv.width, cv.height);
    ctx.globalAlpha = 0.55; ctx.drawImage(blo2, 0, 0, cv.width, cv.height);

    ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
    if (wenig) setTimeout(() => requestAnimationFrame(bild), 400); else requestAnimationFrame(bild);
  }

  // ------------------------------------------------------------------ Signale
  let aus = false;
  window.addEventListener("jarvis-thema", () => { aus = true; });          // eine andere Oberfläche übernimmt
  window.addEventListener("jarvis-zustand", (e) => {
    const z = (e.detail || {}).zustand || "bereit";
    if (z === "fehler") return;                     // only a flash of colour (app/buehne.js), the state stays
    if (z !== K.zustand) K.puls = 1;
    K.zustand = z;
  });
  window.addEventListener("jarvis-pegel", (e) => {
    const d = e.detail || {};
    K.pegel = Math.max(0, Math.min(1, d.pegel || 0));
    K.ausgabe = typeof d.ausgabe === "number" ? d.ausgabe : null;
  });
  window.addEventListener("jarvis-werkzeug", () => { K.puls = 1; });
  window.addEventListener("jarvis-akzent", farbeLesen);
  window.addEventListener("resize", groesse);
  const BLOCK = "button, a, input, select, textarea, .glas, .kachel, .botkarte";
  addEventListener("pointermove", (e) => {
    if (e.target.closest && e.target.closest(BLOCK)) return;
    M.x = e.clientX; M.y = e.clientY; M.zuletzt = performance.now();
  }, { passive: true });
  addEventListener("pointerdown", (e) => {
    if (aus || e.button || (e.target.closest && e.target.closest(BLOCK))) return;
    M.wellen.push({ x: e.clientX, y: e.clientY, t: 0 }); if (M.wellen.length > 4) M.wellen.shift();
  });
  groesse(); farbeLesen();
  requestAnimationFrame(bild);
})();
