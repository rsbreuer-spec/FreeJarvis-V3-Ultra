/* Systemwächter plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The widget „Systemwächter“ of the Zentrale: current values, messages with „Ja, machen“ / „Nein, lassen“ and what was
   done. A new problem or question is also announced when the widget is closed. Only the click here answers a question.
   All text per textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J || !J.widgetAnmelden) return;                       // only the Zentrale has widgets
  const ID = "systemwaechter", STATUS = "/api/plugin/systemwaechter/status", ANSWER = "/api/plugin/systemwaechter/antwort";
  const views = new Set();
  let latest = null, loading = false, timer = 0;

  const zahl = (n) => n.toLocaleString("de-DE", { maximumFractionDigits: 1 });
  const gb = (mb) => zahl(mb / 1024) + " GB";

  // ------------------------------------------------------------------ announce what is new (once per browser tab)
  function seen() { try { return JSON.parse(sessionStorage.getItem("systemwaechter-gesehen")) || []; } catch (e) { return []; } }
  function announce(messages) {
    const old = seen(), fresh = messages.filter((m) => (m.question || m.kind === "problem") && !old.includes(m.id));
    if (fresh.length) {
      const where = document.getElementById("w-" + ID) ? "" : " Unter „Widgets“ einblenden.";
      J.toast("Systemwächter: " + fresh[0].title + (fresh.length > 1 ? " (und " + (fresh.length - 1) + " weitere)" : "") +
        "." + where, false, 6000);
      try { sessionStorage.setItem("systemwaechter-gesehen", JSON.stringify(old.concat(fresh.map((m) => m.id)).slice(-50))); }
      catch (e) { /* private window */ }
    }
    const title = document.querySelector("#w-" + ID + " .fenster-kopf h3");
    if (title) title.textContent = "Systemwächter" + (messages.length ? " (" + messages.length + ")" : "");
  }

  async function load() {
    if (loading) return;
    loading = true;
    const r = await J.api(STATUS);
    loading = false;
    latest = r;
    if (r.ok) announce(r.messages);
    if (r._status === 403) clearInterval(timer);             // a paired device without the PC right
    for (const view of views) view(r);
  }

  // ------------------------------------------------------------------ widget
  function widget(box, f) {
    const values = J.el("div", { class: "sw-werte" }), messages = J.el("div", { class: "sw-meldungen" });
    const quiet = J.el("small", { class: "sw-ruhe" }), done = J.el("div", { class: "sw-erledigt" });
    const top = J.el("div", { class: "sw-top" });
    box.append(values, messages, quiet, done, top);
    let shown = "";

    function button(text, klasse, message, yes) {
      const b = J.el("button", { type: "button", class: "knopf klein" + (klasse ? " " + klasse : "") }, text);
      b.addEventListener("click", async () => {
        const all = b.parentElement.querySelectorAll("button");
        all.forEach((x) => { x.disabled = true; });
        if (yes && message.question) b.textContent = "Läuft …";
        const r = await J.api(ANSWER, { id: message.id, ja: yes });
        J.toast(r.ok ? r.text : (r.fehler || "Das hat nicht geklappt."), !r.ok, 6000);
        shown = "";
        load();
      });
      return b;
    }
    function card(m) {
      const c = J.el("article", { class: "sw-meldung " + (m.kind === "problem" ? "problem" : "tipp") });
      const head = J.el("div", { class: "sw-kopf" }), choice = J.el("div", { class: "sw-wahl" });
      head.append(J.el("strong", {}, (m.kind === "tipp" ? "Tipp: " : "") + m.title), J.el("small", {}, m.time));
      if (m.question) choice.append(button("Ja, machen", "", m, true), button("Nein, lassen", "leer", m, false));
      else choice.append(button("Verstanden", "leer", m, false));
      c.append(head, J.el("p", {}, m.text), choice);
      return c;
    }
    function part(element, title, rows) {
      element.replaceChildren();
      if (!rows.length) return;
      const list = J.el("ul");
      for (const [left, right] of rows) {
        const li = J.el("li");
        li.append(J.el("span", {}, left), J.el("b", {}, right));
        list.appendChild(li);
      }
      element.append(J.el("small", {}, title), list);
    }

    function view(r) {
      if (!r.ok) {
        quiet.hidden = false;
        quiet.textContent = r._status === 403 ? "Nur auf Geräten mit PC-Recht." : "Gerade keine neuen Werte.";
        return;
      }
      const v = r.values, g = v.gpu;
      const stat = (name, text) => { const s = J.el("span"); s.append(J.el("small", {}, name), J.el("b", {}, text)); return s; };
      values.replaceChildren(
        stat("CPU", v.cpu == null ? "–" : v.cpu + " %"),
        stat("RAM frei", v.ram_free == null ? "–" : zahl(v.ram_free) + " GB"),
        stat("Grafik frei", g ? gb(g.total_mb - g.used_mb) : "–"));
      const now = JSON.stringify(r.messages);
      if (now !== shown) {                                     // unchanged cards stay, and with them the focus
        shown = now;
        messages.replaceChildren(...r.messages.map(card));
      }
      quiet.hidden = !!r.messages.length;
      quiet.textContent = !r.active ? "Ausgeschaltet (Einstellungen → Systemwächter)."
        : !r.measuring ? "Misst gleich …" : "Alles ruhig. Ich melde mich, wenn etwas ist.";
      done.replaceChildren();
      if (r.done.length) {
        const list = J.el("ul");
        for (const d of r.done.slice(0, 4)) {
          const li = J.el("li");
          li.append(J.el("small", {}, d.time), J.el("span", {}, d.text));
          list.appendChild(li);
        }
        done.append(J.el("small", {}, "Erledigt"), list);
      }
      part(top, "Größte Verbraucher", r.top.ram.slice(0, 4).map((a) => [a.name, zahl(a.ram_gb) + " GB · " + a.cpu + " %"]));
    }

    views.add(view);
    f.signal.addEventListener("abort", () => views.delete(view));
    quiet.textContent = "Misst gleich …";
    if (latest) view(latest);
    load();
  }

  document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/systemwaechter/web/systemwaechter.css" }));
  J.widgetAnmelden(ID, "Systemwächter", widget);
  timer = setInterval(() => { if (!document.hidden) load(); }, 5000);
  load();
})();
