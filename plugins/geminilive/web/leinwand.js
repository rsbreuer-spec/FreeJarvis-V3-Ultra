/* Gemini Live plugin: what Jarvis shows (text, list, plan, table, diagram). In the Zentrale every call opens or
   updates its own floating window (window.Jarvis.jarvisFenster, web/app/fenster.js); the Live page has one canvas panel.
   Everything is built with textContent, never as HTML. */
"use strict";
(function () {
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = String(text); return e; };
  const liste = (x) => (Array.isArray(x) ? x.slice(0, 200) : []);

  // **bold** inside a line
  function inline(ziel, text) {
    String(text).split(/(\*\*[^*]+\*\*)/).forEach((t) => {
      if (/^\*\*[^*]+\*\*$/.test(t)) ziel.appendChild(el("strong", "", t.slice(2, -2)));
      else if (t) ziel.appendChild(document.createTextNode(t));
    });
  }

  function text(box, roh) {
    let ul = null;
    String(roh || "").split("\n").forEach((z) => {
      const zeile = z.trim();
      if (/^[-*•]\s+/.test(zeile)) {
        if (!ul) { ul = el("ul"); box.appendChild(ul); }
        const li = el("li"); inline(li, zeile.replace(/^[-*•]\s+/, "")); ul.appendChild(li);
        return;
      }
      ul = null;
      if (!zeile) return;
      const h = zeile.match(/^#{1,3}\s+(.*)$/);
      if (h) { box.appendChild(el("h3", "", h[1])); return; }
      const p = el("p"); inline(p, zeile); box.appendChild(p);
    });
  }

  function punkte(box, p, plan) {
    const l = el(plan ? "ol" : "ul", plan ? "plan" : "");
    liste(p).forEach((t) => { const li = el("li"); inline(li, t); l.appendChild(li); });
    box.appendChild(l);
  }

  function tabelle(box, spalten, zeilen) {
    const t = el("table"), kopf = el("tr");
    liste(spalten).forEach((s) => kopf.appendChild(el("th", "", s)));
    t.appendChild(kopf);
    liste(zeilen).forEach((z) => {
      const tr = el("tr");
      liste(z).forEach((c, i) => {
        const td = el("td", "", c);
        td.setAttribute("data-spalte", String((spalten || [])[i] || ""));     // a narrow window shows rows as cards
        tr.appendChild(td);
      });
      t.appendChild(tr);
    });
    box.appendChild(t);
  }

  function diagramm(box, a) {
    const namen = liste(a.beschriftungen).map(String), werte = liste(a.werte).map(Number).filter((v) => isFinite(v));
    const n = Math.min(namen.length || werte.length, werte.length);
    if (!n) { box.appendChild(el("p", "leise", "Keine Zahlen für das Diagramm.")); return; }
    const c = el("canvas"); box.appendChild(c);
    const malen = () => zeichnen(c, a, namen, werte, n);
    malen();
    // a window can be resized: draw again in the new size
    if (window.ResizeObserver) new ResizeObserver(malen).observe(c);
  }

  function zeichnen(c, a, namen, werte, n) {
    const dpr = window.devicePixelRatio || 1, w = c.clientWidth || 600, h = c.clientHeight || 340;
    if (c.width === Math.round(w * dpr) && c.height === Math.round(h * dpr)) return;
    c.width = Math.round(w * dpr); c.height = Math.round(h * dpr);
    const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
    const css = getComputedStyle(document.documentElement);
    const akzent = css.getPropertyValue("--akzent").trim() || "#36d6ff", textf = css.getPropertyValue("--text").trim() || "#fff";
    const gross = Math.round(Math.max(11, Math.min(18, w / 42)));          // larger windows, larger writing
    g.font = gross + "px " + (css.getPropertyValue("--schrift") || "sans-serif"); g.fillStyle = textf;
    const einheit = a.einheit ? " " + a.einheit : "";
    const fmt = (v) => v.toLocaleString("de-DE", { maximumFractionDigits: 2 }) + einheit;
    // shortened with "…" until it fits into the given width
    const kurz = (t, breit) => {
      let s = String(t);
      if (g.measureText(s).width <= breit) return s;
      while (s.length > 1 && g.measureText(s + "…").width > breit) s = s.slice(0, -1);
      return s + "…";
    };
    const typ = a.diagramm_typ || "balken";
    if (typ === "torte") {
      const summe = werte.slice(0, n).reduce((s, v) => s + Math.max(0, v), 0) || 1;
      const unten = w < 440;                              // narrow window: legend below the pie
      const r = Math.max(30, unten ? Math.min(w / 2 - 12, (h - n * 22 - 30) / 2) : Math.min(h / 2 - 12, w / 4));
      const cx = unten ? w / 2 : r + 12, cy = unten ? r + 8 : h / 2, lx = unten ? 8 : cx + r + 24;
      let w0 = -Math.PI / 2, ly = unten ? cy + r + 16 : Math.max(8, cy - n * 12);
      for (let i = 0; i < n; i++) {
        const anteil = Math.max(0, werte[i]) / summe, w1 = w0 + anteil * Math.PI * 2;
        g.fillStyle = `hsl(${(195 + i * 47) % 360} 80% ${55 - (i % 3) * 8}%)`;
        g.beginPath(); g.moveTo(cx, cy); g.arc(cx, cy, r, w0, w1); g.closePath(); g.fill();
        g.fillRect(lx, ly, 14, 14);
        g.fillStyle = textf; g.fillText(kurz(`${namen[i] || i + 1}: ${fmt(werte[i])} (${Math.round(anteil * 100)} %)`, w - lx - 26), lx + 22, ly + 12);
        w0 = w1; ly += unten ? 22 : 24;
      }
      return;
    }
    const max = Math.max(...werte.slice(0, n), 0), min = Math.min(...werte.slice(0, n), 0), spanne = max - min || 1;
    const marken = [0, 1, 2, 3, 4].map((i) => min + (spanne * i) / 4);
    const l = Math.min(w * 0.3, Math.max(...marken.map((v) => g.measureText(fmt(v)).width)) + 12);
    const o = 14, u = 30, b = w - l - 10, hh = h - o - u, y = (v) => o + hh - ((v - min) / spanne) * hh;
    g.strokeStyle = "rgba(128,128,128,.35)";
    for (const v of marken) { g.beginPath(); g.moveTo(l, y(v)); g.lineTo(l + b, y(v)); g.stroke(); g.fillText(fmt(v), 2, y(v) + 4); }
    const sw = b / n;
    g.fillStyle = akzent; g.strokeStyle = akzent; g.lineWidth = 3;
    if (typ === "linie") g.beginPath();
    for (let i = 0; i < n; i++) {
      const x = l + sw * i + sw / 2;
      if (typ === "linie") { i ? g.lineTo(x, y(werte[i])) : g.moveTo(x, y(werte[i])); }
      else g.fillRect(x - sw * 0.32, y(Math.max(0, werte[i])), sw * 0.64, Math.abs(y(werte[i]) - y(0)));
    }
    if (typ === "linie") g.stroke();
    g.fillStyle = textf; g.textAlign = "center";
    const jede = Math.max(1, Math.ceil(34 / sw));          // very narrow bars: label only every second, third …
    for (let i = 0; i < n; i += jede) g.fillText(kurz(namen[i] || i + 1, sw * jede - 6), l + sw * i + sw / 2, h - u + 20);
  }

  function inhalt(box, a) {
    const art = a.art || "text";
    if (art === "liste" || art === "plan") punkte(box, a.punkte, art === "plan");
    else if (art === "tabelle") tabelle(box, a.spalten, a.zeilen);
    else if (art === "diagramm") diagramm(box, a);
    else text(box, a.text);
    if (art !== "text" && a.text) text(box, a.text);
  }

  const raum = () => window.Jarvis && window.Jarvis.jarvisFenster;       // only in the Zentrale
  const offenText = (offen) => offen.length
    ? " Offene Fenster: " + offen.map((f) => "„" + f.titel + "“ (fenster: " + f.id + ")").join(", ") + "."
    : " Es ist kein Fenster mehr offen.";

  /** Draws a leinwand_zeigen call. Returns a short confirmation for Gemini. */
  function zeigen(a) {
    const titel = String(a.titel || a.fenster || a.art || "Leinwand");
    const F = raum();
    if (F) {
      const id = F.zeigen({ id: a.fenster ? String(a.fenster) : "", titel, art: a.art || "text",
        fuellen: (box) => { const l = el("div", "leinwand"); box.appendChild(l); inhalt(l, a); } });
      return "Fenster „" + titel + "“ wird angezeigt (fenster: " + id + ")." + offenText(F.liste());
    }
    const box = document.getElementById("leinwand");
    box.replaceChildren();
    box.appendChild(el("h2", "", a.titel || ""));
    inhalt(box, a);
    return "Auf der Leinwand angezeigt: " + titel;
  }

  function leeren() {
    const box = document.getElementById("leinwand");
    box.replaceChildren(el("div", "leer leise", "Leinwand ist leer."));
    return "Leinwand geleert.";
  }

  /** Draws a leinwand_schliessen call: one window (a.fenster: id or title), all (a.alle) or the one in front. */
  function schliessen(a) {
    const F = raum();
    if (!F) return leeren();
    const r = F.schliessen(a || {});
    const was = r.zu.length ? "Geschlossen: " + r.zu.map((t) => "„" + t + "“").join(", ") + "."
      : a && a.fenster ? "Kein Fenster namens „" + a.fenster + "“ gefunden." : "Es war kein Fenster offen.";
    return was + offenText(r.offen);
  }

  window.Leinwand = { zeigen, schliessen };
})();
