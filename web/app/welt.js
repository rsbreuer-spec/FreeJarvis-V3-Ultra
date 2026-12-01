/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · World map as a 3D globe (MapLibre GL JS) with live data, news and video search.
   Data comes from the Jarvis server (guarded by kern.netz); the browser itself only loads map tiles, fonts, night
   lights and radar pictures (the page's connect-src names exactly those hosts).
   Popups and lists get text only (DOM elements), never HTML from data feeds. */
import * as maplibregl from "/vendor/maplibre/maplibre-gl.mjs";
import { HOEHEN, sonne, daemmerungslinie, entrollen, hoehenband, spurenFortschreiben, imGebiet, gebietRand, abschnitte } from "/app/welt-himmel.js";
import { LEER, stil, nachtKacheln, nachtAdresse, flugBilder, radarKacheln, radarQuelle } from "/app/welt-karte.js";

const J = window.Jarvis;
const $ = (id) => document.getElementById(id);
const SPEICHER = "jv3-welt";
let karte = null, werte = {}, offline = false, bereit = false;
const lauf = {};                    // number of the newest request per layer, older answers are dropped
const spuren = new Map();
let flugzeuge = [], runde = 0, wahl = "", fenster = null, flugUhr = 0, flugTakt = 0;
let satelliten = [], satWahl = 0, satUhr = 0, zielNr = 0;
const merk = { an: {}, look: "jarvis", spar: false };
let gebiet = { gebiet: [27, -32, 72, 45], name: "Europa & Mittelmeer" };      // where there are live data (server setting)

function lesen() { try { Object.assign(merk, JSON.parse(localStorage.getItem(SPEICHER) || "{}")); } catch (e) { /* private window */ } }
function schreiben() { try { localStorage.setItem(SPEICHER, JSON.stringify(merk)); } catch (e) { /* private window */ } }

const feature = (geometry, properties) => ({ type: "Feature", geometry, properties: properties || {} });
const sammlung = (features) => ({ type: "FeatureCollection", features });
const punkt = (lon, lat, p) => feature({ type: "Point", coordinates: [lon, lat] }, p);
const linie = (coordinates, p) => feature({ type: "LineString", coordinates }, p);
function daten(quelle, d) { const s = bereit && karte.getSource(quelle); if (s) s.setData(d); }
const an = (name) => $("e-" + name).checked;
const live = () => !offline && werte.welt_an !== false;

function popupText(titel, zeilen) {
  const box = J.el("div");
  box.appendChild(J.el("strong", {}, titel));
  for (const z of zeilen.filter(Boolean)) box.appendChild(J.el("div", {}, z));
  return box;
}
function popupZeigen(lonlat, inhalt, zu) {
  if (fenster) fenster.remove();
  fenster = new maplibregl.Popup({ closeOnClick: false, maxWidth: "280px" }).setLngLat(lonlat).setDOMContent(inhalt).addTo(karte);
  const dieses = fenster;
  dieses.on("close", () => { if (fenster !== dieses) return; fenster = null; if (zu) zu(); });
}

/* ------------------------------------------------------------------ earthquakes and fires */
async function ebeneLaden(typ) {
  const quelle = typ === "erdbeben" ? "beben" : typ;
  const nr = lauf[typ] = (lauf[typ] || 0) + 1;
  if (!an(typ)) { daten(quelle, LEER); return; }
  const r = await J.api("/api/welt/ebene?typ=" + typ);
  if (nr !== lauf[typ] || !an(typ)) return;
  if (!r.ok) { $("satz").textContent = r.fehler || "Fehler"; return; }
  daten(quelle, sammlung(r.punkte.filter((p) => typeof p.lat === "number" && typeof p.lon === "number")
    .map((p) => punkt(p.lon, p.lat, { name: p.name || typ, info: p.info || "", art: p.art || "", wert: p.wert || 2 }))));
  $("satz").textContent = r.satz + " (" + r.quelle + ")";
}

/* ------------------------------------------------------------------ planes */
function ausschnitt() {
  const b = karte.getBounds();
  const west = b.getWest();
  let ost = b.getEast();
  if (ost <= west) ost += 360;      // across the date line
  return "&sued=" + b.getSouth().toFixed(3) + "&west=" + west.toFixed(3) + "&nord=" + b.getNorth().toFixed(3) + "&ost=" + ost.toFixed(3);
}

function flugZeichnen() {
  daten("flug", sammlung(flugzeuge.map((f) => {
    const band = hoehenband(f.hoehe), kurs = typeof f.kurs === "number";
    return punkt(f.lon, f.lat, { id: f.id, name: f.name, kurs: kurs ? f.kurs : 0, bild: (kurs ? "pfeil-" : "punkt-") + band });
  })));
  const wege = [];
  for (const [id, s] of spuren) {
    if (s.punkte.length > 1 && (!merk.spar || id === wahl)) wege.push(linie(s.punkte, { id, farbe: HOEHEN[s.band].farbe }));
  }
  daten("spur", sammlung(wege));
}

function flugKarte(f) {
  return popupText(f.name || f.id || "Flugzeug", [
    f.muster ? "Typ " + f.muster : "",
    typeof f.hoehe === "number" ? "Höhe " + Math.round(f.hoehe * 0.3048).toLocaleString("de-DE") + " m" : "Höhe unbekannt",
    typeof f.tempo === "number" ? "Tempo " + f.tempo + " km/h" : "",
    typeof f.kurs === "number" ? "Kurs " + Math.round(f.kurs) + "°" : "",
  ]);
}

function flugWaehlen(id) {
  wahl = id;
  if (bereit) karte.setFilter("spur-wahl", ["==", ["get", "id"], id]);
  flugZeichnen();
}

function flugPlanen() {
  clearTimeout(flugUhr);
  if (!an("flugzeuge") || !flugTakt) return;
  flugUhr = setTimeout(() => { if (document.hidden) flugPlanen(); else flugLaden(); }, flugTakt * (merk.spar ? 2 : 1) * 1000);
}

async function flugLaden() {
  const nr = lauf.flugzeuge = (lauf.flugzeuge || 0) + 1;
  clearTimeout(flugUhr);
  if (!an("flugzeuge")) { flugzeuge = []; spuren.clear(); flugWaehlen(""); if (fenster) fenster.remove(); $("legende").hidden = true; return; }
  $("legende").hidden = false;
  const r = await J.api("/api/welt/ebene?typ=flugzeuge" + ausschnitt());
  if (nr !== lauf.flugzeuge || !an("flugzeuge")) return;
  if (!r.ok) { $("satz").textContent = r.fehler || "Fehler"; flugTakt = 120; flugPlanen(); return; }
  flugzeuge = r.punkte.filter((p) => typeof p.lat === "number" && typeof p.lon === "number");
  spurenFortschreiben(spuren, flugzeuge, ++runde);
  flugZeichnen();
  if (wahl && fenster) {                 // the clicked plane moved on, or is no longer in view: follow or close
    const f = flugzeuge.find((x) => x.id === wahl);
    if (f) fenster.setLngLat([entrollen(fenster.getLngLat().lng, f.lon), f.lat]).setDOMContent(flugKarte(f));
    else fenster.remove();
  }
  $("satz").textContent = r.satz;
  flugTakt = r.takt;                 // 0: the view is outside the data area, nothing to repeat
  $("stand").textContent = r.takt ? "Flugdaten von " + new Date().toLocaleTimeString("de-DE") + ", nächste in " + r.takt * (merk.spar ? 2 : 1) + " s." : "";
  flugPlanen();
}

/* ------------------------------------------------------------------ satellites */
function satOrt(s, zeit) {
  const lage = window.satellite.propagate(s.satrec, zeit);
  if (!lage || !lage.position) return null;
  const g = window.satellite.eciToGeodetic(lage.position, window.satellite.gstime(zeit));
  const lon = window.satellite.degreesLong(g.longitude), lat = window.satellite.degreesLat(g.latitude);
  return Number.isFinite(lon) && Number.isFinite(lat) ? { lon, lat, km: g.height } : null;
}

// ground track of the ISS and of the clicked satellite: 10 minutes back, 90 ahead
function bahnenZeichnen() {
  const jetzt = Date.now(), wege = [];
  for (const s of satelliten) {
    if (s.nr !== 25544 && s.nr !== satWahl) continue;
    const punkte = [];
    for (let min = -10; min <= 90; min++) {
      const o = satOrt(s, new Date(jetzt + min * 60000));
      if (o) punkte.push([o.lon, o.lat]);
    }
    for (const stueck of abschnitte(punkte, gebiet.gebiet)) wege.push(linie(stueck));
  }
  daten("bahnen", sammlung(wege));
}

function satZeichnen() {
  const jetzt = new Date(), orte = [];
  for (const s of satelliten) {
    const o = satOrt(s, jetzt);
    if (o && imGebiet(o.lon, o.lat, gebiet.gebiet)) orte.push(punkt(o.lon, o.lat, { nr: s.nr, name: s.name, station: s.station }));
  }
  daten("sat", sammlung(orte));
  if (satelliten.length) {
    $("satzahl").textContent = "Gerade über " + gebiet.name + ": " + orte.length + " von " + satelliten.length + " Satelliten, ISS "
      + (orte.some((f) => f.properties.nr === 25544) ? "dabei." : "nicht dabei.");
  }
}

function satTakt() {
  clearInterval(satUhr);
  let n = 0;
  if (an("satelliten")) satUhr = setInterval(() => {
    if (document.hidden) return;
    satZeichnen();
    if (++n % (merk.spar ? 6 : 60) === 0) bahnenZeichnen();
  }, merk.spar ? 10000 : 1000);
}

async function satLaden() {
  const nr = lauf.satelliten = (lauf.satelliten || 0) + 1;
  if (!an("satelliten")) { satelliten = []; satTakt(); daten("sat", LEER); daten("bahnen", LEER); $("satzahl").textContent = ""; return; }
  const r = await J.api("/api/welt/satelliten");
  if (nr !== lauf.satelliten || !an("satelliten")) return;
  if (!r.ok) { $("satz").textContent = r.fehler || "Fehler"; return; }
  satelliten = [];
  for (const o of r.satelliten) {
    try { satelliten.push({ nr: o.NORAD_CAT_ID, name: o.NORAD_CAT_ID === 25544 ? "ISS" : o.OBJECT_NAME, station: o.station, satrec: window.satellite.json2satrec(o) }); }
    catch (e) { /* one broken orbit must not hide the others */ }
  }
  satZeichnen(); bahnenZeichnen(); satTakt();
  $("satz").textContent = "Satelliten als Position über Grund, Bahndaten von " + new Date(r.stand * 1000).toLocaleString("de-DE") + " (CelesTrak).";
}

/* ------------------------------------------------------------------ rain radar, day and night */
async function radarLaden() {
  const nr = lauf.radar = (lauf.radar || 0) + 1;
  const weg = () => { if (bereit && karte.getLayer("radar")) { karte.removeLayer("radar"); karte.removeSource("radar"); } };
  if (!an("radar")) { weg(); return; }
  const r = await J.api("/api/welt/radar");
  if (nr !== lauf.radar || !an("radar") || !bereit) return;
  if (!r.ok) { $("satz").textContent = r.fehler || "Fehler"; return; }
  weg();
  karte.addSource("radar", radarQuelle(r.kacheln, gebiet.gebiet, r.zeit));
  karte.addLayer({ id: "radar", type: "raster", source: "radar", paint: { "raster-opacity": 0.65 } }, "daemmerung");
  $("stand").textContent = "Regenradar von " + new Date(r.zeit * 1000).toLocaleTimeString("de-DE") + " Uhr.";
}

function gebietZeigen() {
  const [, w, n, o] = gebiet.gebiet;
  $("gebiet").textContent = "Live-Daten: " + gebiet.name + (live() ? "" : " (aus)");
  daten("gebiet", sammlung([linie(gebietRand(gebiet.gebiet)), punkt((w + o) / 2, n, { name: "Live-Daten: " + gebiet.name })]));
}

function nachtZeigen() {
  if (!bereit) return;
  const zeigen = { nacht: an("nacht"), daemmerung: an("nacht"), licht: an("lichter") };
  for (const [id, ja] of Object.entries(zeigen)) if (karte.getLayer(id)) karte.setLayoutProperty(id, "visibility", ja ? "visible" : "none");
  daten("linie", an("nacht") ? linie(daemmerungslinie(sonne(new Date()))) : LEER);
}
function nachtWeiter() {                       // the night moves: new tiles every five minutes
  if (document.hidden || !bereit) return;
  for (const art of ["nacht", "licht"]) { const s = karte.getSource(art); if (s) s.setTiles([nachtAdresse(art)]); }
  nachtZeigen();
}

/* ------------------------------------------------------------------ looks and economy mode */
function ansicht() {
  $("karte").dataset.look = merk.spar ? "jarvis" : merk.look;
  $("scanlinien").hidden = merk.spar || merk.look !== "roehre";
  for (const b of $("looks").querySelectorAll("button")) { b.setAttribute("aria-pressed", String(b.dataset.look === merk.look)); b.disabled = merk.spar; }
  if (!bereit) return;
  karte.setProjection({ type: merk.spar ? "mercator" : "globe" });
  karte.setPixelRatio(merk.spar ? 1 : window.devicePixelRatio);
}

/* ------------------------------------------------------------------ "Flieg zu <Ort>" */
async function zielHolen() {
  if (document.hidden || !live()) return;
  const r = await J.api("/api/welt/ziel");
  const z = r.ok && r.ziel;
  if (!z || z.nr <= zielNr || !bereit) return;
  zielNr = z.nr;
  const wohin = { center: [z.lon, z.lat], zoom: 10 };
  if (merk.spar) karte.jumpTo(wohin); else karte.flyTo(Object.assign(wohin, { duration: 5000 }));
  popupZeigen([z.lon, z.lat], popupText(z.name, []));
}

/* ------------------------------------------------------------------ news and videos */
async function nachrichten(thema) {
  const r = await J.api("/api/welt/nachrichten" + (thema ? "?thema=" + encodeURIComponent(thema) : ""));
  const ul = $("news"); ul.replaceChildren();
  if (!r.ok) { ul.appendChild(J.el("li", {}, r.fehler || "Fehler")); return; }
  for (const a of (r.artikel || []).slice(0, 12)) {
    const li = J.el("li");
    if (/^https?:\/\//i.test(a.link)) li.appendChild(J.el("a", { href: a.link, target: "_blank", rel: "noopener noreferrer" }, a.titel));
    else li.appendChild(J.el("span", {}, a.titel));
    li.appendChild(J.el("small", {}, " · " + a.quelle));
    ul.appendChild(li);
  }
}

async function videos(q) {
  const r = await J.api("/api/welt/videos?q=" + encodeURIComponent(q));
  const ul = $("videos"); ul.replaceChildren();
  for (const v of r.videos || []) {
    if (!/^[\w-]{11}$/.test(v.id)) continue;
    const li = J.el("li");
    li.append(J.el("a", { href: "https://www.youtube-nocookie.com/watch?v=" + v.id, target: "_blank", rel: "noopener noreferrer" }, v.titel), J.el("small", {}, " · " + v.kanal));
    ul.appendChild(li);
  }
  if (!ul.children.length) ul.appendChild(J.el("li", {}, r.fehler || "Keine Treffer."));
}

/* ------------------------------------------------------------------ start */
const LADEN = { erdbeben: () => ebeneLaden("erdbeben"), feuer: () => ebeneLaden("feuer"), flugzeuge: flugLaden, satelliten: satLaden, radar: radarLaden, nacht: nachtZeigen, lichter: nachtZeigen };

function klicks() {
  karte.on("click", (e) => {
    const r = 5, treffer = karte.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]],
      { layers: ["flug", "sat", "feuer", "beben"] })[0];
    if (!treffer) { if (fenster) fenster.remove(); return; }
    const p = treffer.properties, ort = treffer.geometry.coordinates.slice();
    ort[0] = entrollen(e.lngLat.lng, ort[0]);
    if (treffer.layer.id === "flug") {
      const f = flugzeuge.find((x) => x.id === p.id);
      if (!f) return;
      popupZeigen(ort, flugKarte(f), () => flugWaehlen(""));
      flugWaehlen(f.id);
    } else if (treffer.layer.id === "sat") {
      const s = satelliten.find((x) => x.nr === p.nr), o = s && satOrt(s, new Date());
      if (!o) return;
      satWahl = s.nr; bahnenZeichnen();
      popupZeigen(ort, popupText(s.name, ["Höhe " + Math.round(o.km) + " km", "Gestrichelt: Bahn über Grund, nächste 90 Minuten"]),
        () => { satWahl = 0; bahnenZeichnen(); });
    } else popupZeigen(ort, popupText(p.name, [p.info, p.art === "vulkan" ? "Vulkan" : ""]));
  });
  for (const id of ["flug", "sat", "feuer", "beben"]) {
    karte.on("mouseenter", id, () => { karte.getCanvas().style.cursor = "pointer"; });
    karte.on("mouseleave", id, () => { karte.getCanvas().style.cursor = ""; });
  }
}

async function start() {
  const ws = await J.api("/api/einstellungen");
  werte = ws.werte || {};
  J.aussehen(werte);
  offline = !!werte.strikt_lokal;
  lesen();
  for (const name of Object.keys(LADEN)) {
    if (typeof merk.an[name] === "boolean") $("e-" + name).checked = merk.an[name];
    $("e-" + name).addEventListener("change", () => { merk.an[name] = an(name); schreiben(); LADEN[name](); });
  }
  HOEHEN.forEach((h) => { const li = J.el("li"); li.append(J.el("i"), J.el("span", {}, h.name)); li.firstChild.style.background = h.farbe; $("legende").appendChild(li); });
  $("e-spar").checked = merk.spar;
  $("e-spar").addEventListener("change", () => { merk.spar = $("e-spar").checked; schreiben(); ansicht(); flugZeichnen(); flugPlanen(); satTakt(); });
  for (const b of $("looks").querySelectorAll("button")) b.addEventListener("click", () => { merk.look = b.dataset.look; schreiben(); ansicht(); });
  $("news-form").addEventListener("submit", (e) => { e.preventDefault(); nachrichten($("news-thema").value.trim()); });
  $("video-form").addEventListener("submit", (e) => { e.preventDefault(); const q = $("video-q").value.trim(); if (q) videos(q); });
  if (!live()) for (const name of ["erdbeben", "feuer", "flugzeuge", "satelliten", "radar"]) $("e-" + name).disabled = true;
  if (offline) { $("e-lichter").disabled = true; $("hinweis").textContent = "Strikt lokal: keine Landkarte und keine Live-Daten, nur Tag und Nacht."; }
  else if (live()) nachrichten("");
  ansicht();
  const g = await J.api("/api/welt/gebiet");
  if (g.ok) gebiet = g;

  nachtKacheln(maplibregl);
  radarKacheln(maplibregl);
  try {
    karte = new maplibregl.Map({
      container: "karte", style: stil(offline, getComputedStyle(document.documentElement).getPropertyValue("--akzent").trim() || "#36d6ff"),
      center: [8, 45], zoom: 2.6, maxZoom: 18, attributionControl: false, pixelRatio: merk.spar ? 1 : undefined,
    });
  } catch (e) {
    $("hinweis").textContent = "Die Karte braucht WebGL 2. Bitte die Hardwarebeschleunigung im Browser einschalten.";
    return;
  }
  karte.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-left");
  karte.addControl(new maplibregl.AttributionControl({ compact: false }), "bottom-left");
  karte.once("load", () => {
    bereit = true;
    flugBilder(karte);
    ansicht();
    gebietZeigen();
    klicks();
    for (const name of Object.keys(LADEN)) if (name === "nacht" || name === "lichter" || live()) LADEN[name]();
    let warte = 0;                  // wait until the map rests: every flight request counts against the daily limit
    karte.on("moveend", () => { clearTimeout(warte); warte = setTimeout(() => { if (an("flugzeuge") && live()) flugLaden(); }, 700); });
    setInterval(zielHolen, 2000);
    zielHolen();
    setInterval(nachtWeiter, 5 * 60000);
    setInterval(() => { if (!document.hidden && live() && an("radar")) radarLaden(); }, 5 * 60000);
    setInterval(() => { if (!document.hidden && live() && an("satelliten")) satLaden(); }, 30 * 60000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { nachtWeiter(); zielHolen(); } });
  });
  window.jarvisKarte = karte;       // for looking at the map in the developer tools
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
