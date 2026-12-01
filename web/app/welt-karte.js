/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* World map: the dark map style, the layers on top of it and the self-drawn night tiles. */
import { HOEHEN, sonne, sonnenhoehe, nachtanteil, kachelPunkt, kachelAnteil } from "/app/welt-himmel.js";

const NASA = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/2016-01-01/GoogleMapsCompatible_Level8/";
const SCHRIFT = ["Noto Sans Regular"];
export const LEER = { type: "FeatureCollection", features: [] };

// Night layers come as tiles that are computed here: "nacht" is the shade, "licht" the NASA city lights masked to the night side.
const lichterRoh = new Map();      // the NASA picture stays the same, only the mask moves
async function licht(z, x, y, signal) {
  const weg = z + "/" + y + "/" + x;
  let bild = lichterRoh.get(weg);
  if (!bild) {
    const r = await fetch(NASA + weg + ".png", { signal });
    if (!r.ok) throw new Error("NASA " + r.status);
    bild = await createImageBitmap(await r.blob());
    lichterRoh.set(weg, bild);
    if (lichterRoh.size > 80) lichterRoh.delete(lichterRoh.keys().next().value);
  }
  return bild;
}

export function nachtKacheln(maplibregl) {
  for (const art of ["nacht", "licht"]) {
    maplibregl.addProtocol(art, async (anfrage, abbruch) => {
      const m = /^\w+:\/\/(\d+)\/(\d+)\/(\d+)/.exec(anfrage.url);
      const z = +m[1], x = +m[2], y = +m[3], seite = art === "nacht" ? 64 : 256;
      const flaeche = new OffscreenCanvas(seite, seite), stift = flaeche.getContext("2d", { willReadFrequently: true });
      if (art === "licht") stift.drawImage(await licht(z, x, y, abbruch.signal), 0, 0, seite, seite);
      const daten = stift.getImageData(0, 0, seite, seite), p = daten.data, s = sonne(new Date());
      for (let zeile = 0; zeile < seite; zeile++) {
        const lat = kachelPunkt(z, x, y, 0, (zeile + 0.5) / seite).lat;
        for (let spalte = 0; spalte < seite; spalte++) {
          const i = (zeile * seite + spalte) * 4;
          const dunkel = nachtanteil(sonnenhoehe(lat, kachelPunkt(z, x, y, (spalte + 0.5) / seite, 0).lon, s));
          if (art === "nacht") { p[i] = 1; p[i + 1] = 4; p[i + 2] = 12; p[i + 3] = 150 * dunkel; continue; }
          // only what glows: the dark blue land and sea of the picture become transparent
          const hell = Math.max(0, Math.min(1, ((p[i] + p[i + 1]) / 2 - 45) / 140));
          p[i] = 255; p[i + 1] = 206; p[i + 2] = 128; p[i + 3] = 255 * hell * dunkel;
        }
      }
      stift.putImageData(daten, 0, 0);
      return { data: await (await flaeche.convertToBlob()).arrayBuffer() };
    });
  }
}

// Rain radar, cut to the data area: tiles outside are not even asked for, tiles on the edge keep only the inside.
const radar = { adresse: "", gebiet: null };
export function radarKacheln(maplibregl) {
  maplibregl.addProtocol("radar", async (anfrage, abbruch) => {
    const m = /^\w+:\/\/(\d+)\/(\d+)\/(\d+)/.exec(anfrage.url);
    const z = +m[1], x = +m[2], y = +m[3], [s, w, n, o] = radar.gebiet;
    const flaeche = new OffscreenCanvas(256, 256), stift = flaeche.getContext("2d");
    const a = kachelAnteil(z, x, y, w, Math.min(n, 85)), b = kachelAnteil(z, x, y, o, Math.max(s, -85));
    const links = Math.max(0, a.u) * 256, oben = Math.max(0, a.v) * 256, rechts = Math.min(1, b.u) * 256, unten = Math.min(1, b.v) * 256;
    if (rechts > links && unten > oben) {
      const r = await fetch(radar.adresse.replace("{z}", z).replace("{x}", x).replace("{y}", y), { signal: abbruch.signal });
      if (!r.ok) throw new Error("Radar " + r.status);
      stift.beginPath(); stift.rect(links, oben, rechts - links, unten - oben); stift.clip();
      stift.drawImage(await createImageBitmap(await r.blob()), 0, 0, 256, 256);
    }
    return { data: await (await flaeche.convertToBlob()).arrayBuffer() };
  });
}
export function radarQuelle(adresse, gebiet, zeit) {
  radar.adresse = adresse;
  radar.gebiet = gebiet;
  const [s, w, n, o] = gebiet;
  return { type: "raster", tiles: ["radar://{z}/{x}/{y}?t=" + zeit], tileSize: 256, maxzoom: 7, bounds: [w, s, o, n], attribution: "Regenradar: RainViewer" };
}

export function nachtAdresse(art, minuten = 5) { return art + "://{z}/{x}/{y}?t=" + Math.floor(Date.now() / (minuten * 60000)); }

const NAME = ["coalesce", ["get", "name:de"], ["get", "name:latin"], ["get", "name"]];
function ort(id, filter, minzoom, groesse, farbe, mehr) {
  return {
    id, type: "symbol", source: "karte", "source-layer": "place", filter, minzoom,
    layout: Object.assign({ "text-field": NAME, "text-font": SCHRIFT, "text-size": groesse, "text-max-width": 8 }, mehr || {}),
    paint: { "text-color": farbe, "text-halo-color": "#05090f", "text-halo-width": 1.2 },
  };
}
function strasse(id, klassen, farbe, minzoom, breite) {
  return {
    id, type: "line", source: "karte", "source-layer": "transportation", minzoom,
    filter: ["match", ["get", "class"], klassen, true, false],
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": farbe, "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 6, breite * 0.3, 12, breite, 18, breite * 8] },
  };
}

function grundkarte() {
  return [
    { id: "gruen", type: "fill", source: "karte", "source-layer": "landcover", filter: ["match", ["get", "class"], ["wood", "grass"], true, false], paint: { "fill-color": "#1d2f2c", "fill-opacity": 0.6 } },
    { id: "wasser", type: "fill", source: "karte", "source-layer": "water", paint: { "fill-color": "#0a1726" } },
    { id: "fluss", type: "line", source: "karte", "source-layer": "waterway", minzoom: 8, paint: { "line-color": "#0f2438", "line-width": 1.2 } },
    strasse("weg", ["minor", "service"], "#2b3440", 12, 1),
    strasse("strasse", ["secondary", "tertiary"], "#394554", 9, 1.4),
    strasse("haupt", ["primary", "trunk"], "#55606f", 6, 1.8),
    strasse("autobahn", ["motorway"], "#8a7344", 5, 2.2),
    { id: "bahn", type: "line", source: "karte", "source-layer": "transportation", filter: ["==", ["get", "class"], "rail"], minzoom: 10, paint: { "line-color": "#46505c", "line-dasharray": [3, 3] } },
    { id: "gebaeude", type: "fill", source: "karte", "source-layer": "building", minzoom: 13, paint: { "fill-color": "#222c37", "fill-outline-color": "#33404e" } },
  ];
}

function beschriftung() {
  return [
    { id: "grenze-land", type: "line", source: "karte", "source-layer": "boundary", filter: ["all", ["==", ["get", "admin_level"], 2], ["!=", ["get", "maritime"], 1]], paint: { "line-color": "#6c8197", "line-width": 1 } },
    { id: "grenze-region", type: "line", source: "karte", "source-layer": "boundary", minzoom: 4, filter: ["all", ["==", ["get", "admin_level"], 4], ["!=", ["get", "maritime"], 1]], paint: { "line-color": "#46586b", "line-dasharray": [4, 3] } },
    { id: "strassenname", type: "symbol", source: "karte", "source-layer": "transportation_name", minzoom: 13, layout: { "symbol-placement": "line", "text-field": NAME, "text-font": SCHRIFT, "text-size": 11 }, paint: { "text-color": "#9aa8b6", "text-halo-color": "#05090f", "text-halo-width": 1.2 } },
    { id: "gewaesser", type: "symbol", source: "karte", "source-layer": "water_name", filter: ["==", ["geometry-type"], "Point"], layout: { "text-field": NAME, "text-font": SCHRIFT, "text-size": 12, "text-max-width": 7 }, paint: { "text-color": "#5d86a8", "text-halo-color": "#05090f", "text-halo-width": 1 } },
    ort("dorf", ["match", ["get", "class"], ["village", "suburb"], true, false], 11, 11, "#a9b6c4"),
    ort("stadt-klein", ["==", ["get", "class"], "town"], 8, 12, "#bcc8d4"),
    ort("stadt", ["==", ["get", "class"], "city"], 4, ["interpolate", ["linear"], ["zoom"], 4, 11, 12, 18], "#e3ebf3"),
    ort("land", ["==", ["get", "class"], "country"], 2, ["interpolate", ["linear"], ["zoom"], 2, 10, 6, 17], "#8fb7d6", { "text-transform": "uppercase", "text-letter-spacing": 0.1 }),
  ];
}

// offline ("Strikt lokal"): no source from outside, only what is computed here
export function stil(offline, akzent) {
  const sources = {
    nacht: { type: "raster", tiles: [nachtAdresse("nacht")], tileSize: 256, maxzoom: 5 },
    linie: { type: "geojson", data: LEER }, spur: { type: "geojson", data: LEER }, bahnen: { type: "geojson", data: LEER },
    beben: { type: "geojson", data: LEER }, feuer: { type: "geojson", data: LEER }, flug: { type: "geojson", data: LEER },
    sat: { type: "geojson", data: LEER }, gebiet: { type: "geojson", data: LEER },
  };
  if (!offline) {
    sources.karte = { type: "vector", url: "https://tiles.openfreemap.org/planet" };
    sources.licht = { type: "raster", tiles: [nachtAdresse("licht")], tileSize: 256, maxzoom: 6, attribution: "Nachtlichter: NASA GIBS" };
  }
  const layers = [
    { id: "boden", type: "background", paint: { "background-color": "#1a2430" } },
    ...(offline ? [] : grundkarte()),
    { id: "nacht", type: "raster", source: "nacht", paint: { "raster-fade-duration": 0 } },
    ...(offline ? [] : [{ id: "licht", type: "raster", source: "licht", paint: { "raster-fade-duration": 0, "raster-opacity": ["interpolate", ["linear"], ["zoom"], 5, 1, 10, 0.25] } }]),
    // the area with live data, outlined softly while the view is wide
    { id: "gebiet", type: "line", source: "gebiet", filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": akzent, "line-width": 1, "line-dasharray": [4, 4], "line-opacity": ["interpolate", ["linear"], ["zoom"], 1, 0.6, 4, 0.4, 6, 0] } },
    { id: "daemmerung", type: "line", source: "linie", paint: { "line-color": "#ffc65d", "line-width": 1.4, "line-opacity": 0.7 } },
    ...(offline ? [] : beschriftung()),
    { id: "bahnen", type: "line", source: "bahnen", paint: { "line-color": "#d9c8ff", "line-width": 1.2, "line-opacity": 0.65, "line-dasharray": [2, 2] } },
    { id: "spur", type: "line", source: "spur", layout: { "line-cap": "round" }, paint: { "line-color": ["get", "farbe"], "line-width": 1.2, "line-opacity": 0.55 } },
    { id: "spur-wahl", type: "line", source: "spur", filter: ["==", ["get", "id"], ""], layout: { "line-cap": "round" }, paint: { "line-color": ["get", "farbe"], "line-width": 3.5 } },
    { id: "beben", type: "circle", source: "beben", paint: { "circle-radius": ["+", 2, ["*", 2, ["get", "wert"]]], "circle-color": "#ff5d6c", "circle-opacity": 0.45, "circle-stroke-color": "#ff5d6c", "circle-stroke-width": 1 } },
    { id: "feuer", type: "circle", source: "feuer", paint: { "circle-radius": 6, "circle-color": ["match", ["get", "art"], "vulkan", "#ffc65d", "#ff7a2f"], "circle-opacity": 0.7 } },
    { id: "sat", type: "circle", source: "sat", paint: { "circle-radius": ["case", ["get", "station"], 5, 2.5], "circle-color": ["case", ["get", "station"], akzent, "#d9c8ff"], "circle-stroke-color": "#05090f", "circle-stroke-width": 1 } },
    { id: "flug", type: "symbol", source: "flug", layout: {
      "icon-image": ["get", "bild"], "icon-rotate": ["get", "kurs"], "icon-rotation-alignment": "map",
      "icon-size": ["interpolate", ["linear"], ["zoom"], 1, 0.45, 5, 0.7, 10, 1.1], "icon-allow-overlap": true, "icon-ignore-placement": true } },
  ];
  if (!offline) layers.push(
    { id: "gebiet-name", type: "symbol", source: "gebiet", filter: ["==", ["geometry-type"], "Point"], maxzoom: 4.5, layout: { "text-field": ["get", "name"], "text-font": SCHRIFT, "text-size": 11, "text-offset": [0, -0.9] }, paint: { "text-color": akzent, "text-opacity": 0.8, "text-halo-color": "#05090f", "text-halo-width": 1.2 } },
    { id: "sat-name", type: "symbol", source: "sat", filter: ["get", "station"], layout: { "text-field": ["get", "name"], "text-font": SCHRIFT, "text-size": 11, "text-offset": [0, 1.1] }, paint: { "text-color": "#e9e0ff", "text-halo-color": "#05090f", "text-halo-width": 1.2 } },
    { id: "flug-name", type: "symbol", source: "flug", minzoom: 7, layout: { "text-field": ["get", "name"], "text-font": SCHRIFT, "text-size": 10, "text-offset": [0, 1.4], "text-optional": true }, paint: { "text-color": "#e3ebf3", "text-halo-color": "#05090f", "text-halo-width": 1.2 } },
  );
  const out = {
    version: 8, projection: { type: "globe" }, sources, layers,
    sky: { "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 0.8, 5, 0.5, 7, 0] },
  };
  if (!offline) out.glyphs = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
  return out;
}

// Plane icons, one per altitude band: an arrow pointing north, and a dot for planes without a heading
export function flugBilder(karte) {
  HOEHEN.forEach((h, band) => {
    for (const form of ["pfeil", "punkt"]) {
      const flaeche = new OffscreenCanvas(32, 32), c = flaeche.getContext("2d");
      c.fillStyle = h.farbe; c.strokeStyle = "#05090f"; c.lineWidth = 2; c.beginPath();
      if (form === "pfeil") { c.moveTo(16, 2); c.lineTo(26, 28); c.lineTo(16, 22); c.lineTo(6, 28); c.closePath(); }
      else c.arc(16, 16, 7, 0, 2 * Math.PI);
      c.stroke(); c.fill();
      karte.addImage(form + "-" + band, c.getImageData(0, 0, 32, 32), { pixelRatio: 1.6 });
    }
  });
}
