/* Gemini Live plugin for Project FreeJarvis: the Live page. The call itself lives in live-kern.js; this file only shows
   it: buttons, status, captions, approval cards and the orb. */
"use strict";
(function () {
  const L = window.JarvisLive;
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = String(text); return e; };
  const STATUS = { verbinden: "verbindet …", hoeren: "hört zu", denken: "denkt …", sprechen: "spricht", aus: "aus" };
  const BILDKNOEPFE = { bildschirm: { aus: "Bildschirm teilen", an: "Teilen beenden" }, kamera: { aus: "Kamera", an: "Kamera aus" } };

  let zustand = "aus", pegelEin = 0, pegelAus = 0;
  const zeilen = {};                    // current caption line per speaker
  const karten = new Map();             // tool call id -> approval cards

  function status(text, art) { const s = $("status"); s.textContent = text; s.className = "status" + (art ? " " + art : ""); }
  function zeile(cls, text) { const e = el("div", "zeile " + cls, text); $("verlauf").appendChild(e); e.scrollIntoView({ block: "end" }); return e; }

  function freigabeKarte(ev) {
    const k = el("div", "freigabe");
    k.appendChild(el("strong", "", "Freigabe nötig: " + (ev.text || "")));
    if (ev.grund) k.appendChild(el("div", "leise", ev.grund));
    if (ev.vorschau) k.appendChild(el("pre", "", ev.vorschau));
    const ja = el("button", "knopf gross", "Erlauben"), nein = el("button", "knopf", "Ablehnen");
    const antwort = async (ok) => { k.remove(); await window.Jarvis.api("/api/freigabe", { id: ev.id, ok }); };
    ja.onclick = () => antwort(true); nein.onclick = () => antwort(false);
    k.append(el("div"), ja, nein);
    $("freigaben").appendChild(k);
    return k;
  }

  function verdrahten() {
    L.on("zustand", (x) => {
      zustand = x;
      status(STATUS[x] || x, x === "aus" ? "" : "an");
      const an = x !== "aus";
      $("anruf").textContent = an ? "Auflegen" : "Gespräch starten";
      $("bildschirm").disabled = $("kamera").disabled = $("stumm").disabled = !an;
    });
    L.on("ende", (e) => { if (e.text) { status(e.fehler ? "Fehler" : "aus", e.fehler ? "fehler" : ""); zeile("werkzeug", e.text); } });
    L.on("stumm", (an) => { $("stumm").classList.toggle("aktiv", an); $("stumm").textContent = an ? "Mikro an" : "Mikro stumm"; });
    L.on("bild", (art) => {
      for (const [id, t] of Object.entries(BILDKNOEPFE)) { $(id).classList.toggle("aktiv", id === art); $(id).textContent = id === art ? t.an : t.aus; }
    });
    L.on("transkript", (t) => {
      if (t.neu || !zeilen[t.wer]) zeilen[t.wer] = zeile(t.wer, "");
      zeilen[t.wer].textContent += t.teil;
    });
    L.on("werkzeug", (w) => zeile("werkzeug", "Werkzeug: " + w.name));
    L.on("ereignis", (e) => {
      if (e.ereignis.t === "aktion" && e.ereignis.typ === "freigabe") karten.set(e.id, (karten.get(e.id) || []).concat(freigabeKarte(e.ereignis)));
    });
    L.on("werkzeug-ende", (w) => { (karten.get(w.id) || []).forEach((k) => k.remove()); karten.delete(w.id); });
    L.on("hinweis", (text) => zeile("werkzeug", text));
    L.on("kosten", (text) => { $("kosten").textContent = text; });
    L.on("pegel", (p) => { pegelEin = p.ein; pegelAus = p.aus; });
  }

  // ------------------------------------------------------------------ orb
  function orb() {
    const c = $("orb"), g = c.getContext("2d"), dpr = window.devicePixelRatio || 1;
    c.width = 280 * dpr; c.height = 280 * dpr; g.scale(dpr, dpr);
    let ein = 0, aus = 0, t = 0;
    const farbe = getComputedStyle(document.documentElement).getPropertyValue("--akzent").trim() || "#36d6ff";
    (function bild() {
      t += 0.016;
      ein += (pegelEin - ein) * 0.25; aus += (pegelAus - aus) * 0.25;
      g.clearRect(0, 0, 280, 280);
      const an = zustand !== "aus", basis = an ? 62 : 52, puls = Math.sin(t * (zustand === "denken" ? 6 : 1.6)) * 3;
      const r = basis + puls + aus * 55 + ein * 20;
      const v = g.createRadialGradient(140, 140, 4, 140, 140, r * 1.9);
      v.addColorStop(0, "rgba(255,255,255,.95)"); v.addColorStop(0.18, farbe); v.addColorStop(1, "rgba(0,0,0,0)");
      g.globalAlpha = an ? 1 : 0.35; g.fillStyle = v; g.beginPath(); g.arc(140, 140, r * 1.9, 0, Math.PI * 2); g.fill();
      g.strokeStyle = farbe; g.lineWidth = 1.5;
      for (let k = 0; k < 3; k++) {
        g.globalAlpha = (an ? 0.5 : 0.2) - k * 0.12; g.beginPath();
        for (let w = 0; w <= 64; w++) {
          const a = (w / 64) * Math.PI * 2, wel = Math.sin(a * (3 + k) + t * (1.5 + k)) * (4 + aus * 30 + ein * 14);
          const rr = r + 18 + k * 14 + wel, x = 140 + Math.cos(a) * rr, y = 140 + Math.sin(a) * rr;
          w ? g.lineTo(x, y) : g.moveTo(x, y);
        }
        g.closePath(); g.stroke();
      }
      g.globalAlpha = 1;
      requestAnimationFrame(bild);
    })();
  }

  document.addEventListener("DOMContentLoaded", () => {
    verdrahten();
    orb();
    $("anruf").onclick = () => (L.aktiv() ? L.stop("Aufgelegt.") : L.start());
    $("bildschirm").onclick = () => L.bildUmschalten("bildschirm");
    $("kamera").onclick = () => L.bildUmschalten("kamera");
    $("stumm").onclick = () => L.stummSchalten(!L.stumm());
  });
})();
