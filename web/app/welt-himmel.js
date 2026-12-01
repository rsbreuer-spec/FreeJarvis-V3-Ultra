/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* World map: pure helpers without page or map (sun, day and night, tile positions, flight tracks).
   Tested with node (tests/welt_himmel.mjs). */
const RAD = Math.PI / 180;

// Point on Earth the sun stands over (low-precision formulas of the Astronomical Almanac, good to a few tenths of a degree).
export function sonne(datum) {
  const n = datum.getTime() / 86400000 - 10957.5;                       // days since 2000-01-01 12:00 UTC
  const g = (357.528 + 0.9856003 * n) * RAD;
  const l = (280.46 + 0.9856474 * n + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * RAD;
  const e = (23.439 - 0.0000004 * n) * RAD;
  const aufstieg = Math.atan2(Math.cos(e) * Math.sin(l), Math.cos(l)) / RAD;
  const sternzeit = 280.46061837 + 360.98564736629 * n;
  return { lat: Math.asin(Math.sin(e) * Math.sin(l)) / RAD, lon: ((((aufstieg - sternzeit) % 360) + 540) % 360) - 180 };
}

export function sonnenhoehe(lat, lon, s) {
  const sinus = Math.sin(lat * RAD) * Math.sin(s.lat * RAD) + Math.cos(lat * RAD) * Math.cos(s.lat * RAD) * Math.cos((lon - s.lon) * RAD);
  return Math.asin(Math.max(-1, Math.min(1, sinus))) / RAD;
}

// 0 = day, 1 = night; the twilight between sunset and 12 degrees below the horizon fades in softly
export function nachtanteil(hoehe) {
  const t = Math.max(0, Math.min(1, -hoehe / 12));
  return t * t * (3 - 2 * t);
}

// The line where the sun is on the horizon, as [lon, lat] pairs
export function daemmerungslinie(s) {
  const punkte = [];
  for (let lon = -180; lon <= 180; lon += 2) punkte.push([lon, Math.atan(-Math.cos((lon - s.lon) * RAD) / Math.tan(s.lat * RAD)) / RAD]);
  return punkte;
}

// Longitude and latitude of a point inside a Web Mercator tile; u and v run from 0 to 1
export function kachelPunkt(z, x, y, u, v) {
  const n = 2 ** z;
  return { lon: ((x + u) / n) * 360 - 180, lat: Math.atan(Math.sinh(Math.PI * (1 - (2 * (y + v)) / n))) / RAD };
}

// Position of a place inside a Web Mercator tile (the reverse of kachelPunkt); outside 0..1 means outside the tile
export function kachelAnteil(z, x, y, lon, lat) {
  const n = 2 ** z;
  return { u: ((lon + 180) / 360) * n - x, v: ((1 - Math.asinh(Math.tan(lat * RAD)) / Math.PI) / 2) * n - y };
}

// gebiet = [south, west, north, east], the part of the world with live data
export function imGebiet(lon, lat, g) {
  const l = ((((lon + 180) % 360) + 360) % 360) - 180;
  return lat >= g[0] && lat <= g[2] && l >= g[1] && l <= g[3];
}
export function gebietRand([s, w, n, o], schritt = 2) {
  const punkte = [];
  const kante = (ax, ay, bx, by) => {
    const teile = Math.max(1, Math.ceil(Math.max(Math.abs(bx - ax), Math.abs(by - ay)) / schritt));
    for (let i = 0; i < teile; i++) punkte.push([ax + ((bx - ax) * i) / teile, ay + ((by - ay) * i) / teile]);
  };
  kante(w, s, o, s); kante(o, s, o, n); kante(o, n, w, n); kante(w, n, w, s);
  punkte.push([w, s]);
  return punkte;
}

// A track cut into the pieces that run over the area
export function abschnitte(punkte, g) {
  const stuecke = [];
  let stueck = [];
  for (const p of punkte) {
    if (imGebiet(p[0], p[1], g)) stueck.push(p);
    else { if (stueck.length > 1) stuecke.push(stueck); stueck = []; }
  }
  if (stueck.length > 1) stuecke.push(stueck);
  return stuecke;
}

// Same place, counted so that a line from vorher does not jump across the date line
export function entrollen(vorher, lon) { return lon + 360 * Math.round((vorher - lon) / 360); }

// Altitude bands of planes (metres): colour and legend
export const HOEHEN = [
  { bis: 1000, farbe: "#ff5d5d", name: "unter 1 km" },
  { bis: 3000, farbe: "#ff9f40", name: "1–3 km" },
  { bis: 6000, farbe: "#ffe14d", name: "3–6 km" },
  { bis: 9000, farbe: "#6be675", name: "6–9 km" },
  { bis: Infinity, farbe: "#46c8ff", name: "über 9 km" },
  { bis: null, farbe: "#c9d3dc", name: "unbekannt" },
];
export function hoehenband(fuss) {
  return typeof fuss === "number" ? HOEHEN.findIndex((h) => fuss * 0.3048 < h.bis) : HOEHEN.length - 1;
}

// Tracks from the positions seen so far. spuren: Map id -> {punkte, band, runde}. A plane missing for three updates is dropped.
export function spurenFortschreiben(spuren, flugzeuge, runde, laenge = 40) {
  for (const f of flugzeuge) {
    if (!f.id) continue;
    const s = spuren.get(f.id) || { punkte: [], band: 0, runde };
    const letzter = s.punkte[s.punkte.length - 1];
    const lon = letzter ? entrollen(letzter[0], f.lon) : f.lon;
    if (!letzter || letzter[0] !== lon || letzter[1] !== f.lat) s.punkte.push([lon, f.lat]);
    if (s.punkte.length > laenge) s.punkte.shift();
    s.band = hoehenband(f.hoehe);
    s.runde = runde;
    spuren.set(f.id, s);
  }
  for (const [id, s] of spuren) if (runde - s.runde >= 3) spuren.delete(id);
  return spuren;
}
