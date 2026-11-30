/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Weather pictures, drawn as SVG (no images or fonts from anywhere); colours and movement come
   from app/zentrale.css. J.wetterBild(symbol, hell, text): symbol from /api/wetter (sonne, mond, wolkig, bedeckt,
   nebel, regen, schnee, gewitter), hell = daytime (false: night), text for screen readers. */
"use strict";
(function () {
  const J = window.Jarvis;
  const NS = "http://www.w3.org/2000/svg";
  const WOLKE = "M18 46a11 11 0 0 1-1.4-21.9 15 15 0 0 1 28.9-2.3A12.2 12.2 0 0 1 46 46z";

  // The layers of a picture, back to front (pure, tested in tests/raum.js)
  J.wetterTeile = function (symbol, hell) {
    const nacht = hell === false;
    switch (symbol) {
      case "sonne": return [nacht ? "mond" : "sonne"];
      case "mond": return ["mond"];
      case "wolkig": return [nacht ? "mond-hinten" : "sonne-hinten", "wolke"];
      case "bedeckt": return ["wolke-hinten", "wolke"];
      case "nebel": return ["wolke-hoch", "nebel"];
      case "regen": return ["wolke-hoch", "regen"];
      case "schnee": return ["wolke-hoch", "schnee"];
      case "gewitter": return ["wolke-hoch", "blitz", "schauer"];
      default: return ["wolke"];
    }
  };

  function el(tag, attrs, in_) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, String(v));
    if (in_) in_.appendChild(e);
    return e;
  }
  const striche = (g, linien) => linien.forEach(([x1, y1, x2, y2], i) =>
    el("line", { x1, y1, x2, y2, class: "wb-teil", style: "--n:" + i }, g));

  function sonne(g, x, y, r) {
    const strahlen = el("g", { class: "wb-strahlen", style: "transform-origin:" + x + "px " + y + "px" }, g);
    for (let i = 0; i < 8; i++) {
      const w = i * Math.PI / 4, p = (d) => [(x + Math.cos(w) * d).toFixed(1), (y + Math.sin(w) * d).toFixed(1)];
      const [x1, y1] = p(r + 5), [x2, y2] = p(r + 11);
      el("line", { x1, y1, x2, y2 }, strahlen);
    }
    el("circle", { cx: x, cy: y, r }, g);
  }
  const mond = (g, x, y, r) => el("path", { d: "M" + (x + r * 0.35) + " " + (y - r) + "a" + r + " " + r + " 0 1 0 " + (r * 0.65) + " " + (r * 1.5) +
    "a" + (r * 0.85) + " " + (r * 0.85) + " 0 0 1 " + (-r * 0.65) + " " + (-r * 1.5) + "z" }, g);

  const TEILE = {
    sonne: (g) => sonne(g, 32, 32, 13),
    mond: (g) => mond(g, 31, 32, 18),
    "sonne-hinten": (g) => sonne(g, 42, 21, 9),
    "mond-hinten": (g) => mond(g, 42, 21, 12),
    wolke: (g) => el("path", { d: WOLKE, transform: "translate(0 4)" }, g),
    "wolke-hoch": (g) => el("path", { d: WOLKE, transform: "translate(0 -5)" }, g),
    "wolke-hinten": (g) => el("path", { d: WOLKE, transform: "translate(17 -3) scale(.72)" }, g),
    regen: (g) => striche(g, [[22, 47, 19, 56], [33, 47, 30, 56], [44, 47, 41, 56]]),
    schauer: (g) => striche(g, [[19, 47, 16, 56], [47, 47, 44, 56]]),
    schnee: (g) => [[21, 49], [32, 54], [43, 49]].forEach(([cx, cy], i) => el("circle", { cx, cy, r: 2.8, class: "wb-teil", style: "--n:" + i }, g)),
    nebel: (g) => striche(g, [[14, 46, 46, 46], [20, 52, 52, 52], [16, 58, 40, 58]]),
    blitz: (g) => el("path", { d: "M35 35l-9 14h6l-3 12 12-17h-7l5-9z" }, g),
  };

  J.wetterBild = function (symbol, hell, text) {
    const svg = el("svg", { viewBox: "0 0 64 64", class: "wb", role: "img", "aria-label": text || symbol || "Wetter", focusable: "false" });
    for (const name of J.wetterTeile(symbol, hell)) TEILE[name](el("g", { class: "wb-" + name }, svg));
    return svg;
  };
})();
