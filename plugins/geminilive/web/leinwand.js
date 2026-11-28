/* Gemini Live plugin: the canvas panel. Everything is built with textContent, never as HTML. */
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
    liste(zeilen).forEach((z) => { const tr = el("tr"); liste(z).forEach((c) => tr.appendChild(el("td", "", c))); t.appendChild(tr); });
    box.appendChild(t);
  }

  function diagramm(box, a) {
    const namen = liste(a.beschriftungen).map(String), werte = liste(a.werte).map(Number).filter((v) => isFinite(v));
    const n = Math.min(namen.length || werte.length, werte.length);
    if (!n) { box.appendChild(el("p", "leise", "Keine Zahlen für das Diagramm.")); return; }
    const c = el("canvas"); box.appendChild(c);
    const dpr = window.devicePixelRatio || 1, w = c.clientWidth || 600, h = 340;
    c.width = w * dpr; c.height = h * dpr;
    const g = c.getContext("2d"); g.scale(dpr, dpr);
    const css = getComputedStyle(document.documentElement);
    const akzent = css.getPropertyValue("--akzent").trim() || "#36d6ff", textf = css.getPropertyValue("--text").trim() || "#fff";
    g.font = "13px " + (css.getPropertyValue("--schrift") || "sans-serif"); g.fillStyle = textf;
    const einheit = a.einheit ? " " + a.einheit : "";
    const fmt = (v) => v.toLocaleString("de-DE", { maximumFractionDigits: 2 }) + einheit;
    const typ = a.diagramm_typ || "balken";
    if (typ === "torte") {
      const summe = werte.slice(0, n).reduce((s, v) => s + Math.max(0, v), 0) || 1;
      let w0 = -Math.PI / 2; const r = Math.min(h / 2 - 20, w / 4), cx = r + 20, cy = h / 2;
      for (let i = 0; i < n; i++) {
        const anteil = Math.max(0, werte[i]) / summe, w1 = w0 + anteil * Math.PI * 2;
        g.fillStyle = `hsl(${(195 + i * 47) % 360} 80% ${55 - (i % 3) * 8}%)`;
        g.beginPath(); g.moveTo(cx, cy); g.arc(cx, cy, r, w0, w1); g.closePath(); g.fill();
        g.fillRect(cx + r + 30, 30 + i * 24, 14, 14);
        g.fillStyle = textf; g.fillText(`${namen[i] || i + 1}: ${fmt(werte[i])} (${Math.round(anteil * 100)} %)`, cx + r + 52, 42 + i * 24);
        w0 = w1;
      }
      return;
    }
    const max = Math.max(...werte.slice(0, n), 0), min = Math.min(...werte.slice(0, n), 0), spanne = max - min || 1;
    const l = 70, o = 20, u = 50, b = w - l - 20, hh = h - o - u, y = (v) => o + hh - ((v - min) / spanne) * hh;
    g.strokeStyle = "rgba(128,128,128,.35)"; g.fillStyle = textf;
    for (let i = 0; i <= 4; i++) { const v = min + (spanne * i) / 4; g.beginPath(); g.moveTo(l, y(v)); g.lineTo(l + b, y(v)); g.stroke(); g.fillText(fmt(v), 4, y(v) + 4); }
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
    for (let i = 0; i < n; i++) g.fillText(String(namen[i] || i + 1).slice(0, 18), l + sw * i + sw / 2, h - u + 20);
  }

  /** Draws a leinwand_zeigen call. Returns a short confirmation for Gemini. */
  function zeigen(a) {
    const box = document.getElementById("leinwand");
    box.replaceChildren();
    box.appendChild(el("h2", "", a.titel || ""));
    const art = a.art || "text";
    if (art === "liste" || art === "plan") punkte(box, a.punkte, art === "plan");
    else if (art === "tabelle") tabelle(box, a.spalten, a.zeilen);
    else if (art === "diagramm") diagramm(box, a);
    else text(box, a.text);
    if (art !== "text" && a.text) text(box, a.text);
    return "Auf der Leinwand angezeigt: " + (a.titel || art);
  }

  function leeren() {
    const box = document.getElementById("leinwand");
    box.replaceChildren(el("div", "leer leise", "Leinwand ist leer."));
    return "Leinwand geleert.";
  }

  window.Leinwand = { zeigen, leeren };
})();
