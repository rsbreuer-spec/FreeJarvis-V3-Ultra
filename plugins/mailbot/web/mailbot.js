/* Mail-Bot plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The mail bot in the Zentrale: a bot that circles the orb (app/bots-umlauf.js). A click on it opens the window „Mail“
   (app/widgets.js): the preview with „Ja, machen“ / „Nein“ and a tick per advertising sender, today's report, „Rückgängig“
   for the last run, and the rules. Only the clicks here change the mailbox. „Räum mein Postfach auf“ (chat or voice)
   opens the window. All text per textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J || !J.widgetAnmelden || !J.botAnmelden) return;     // only the Zentrale has widgets and bots
  const ID = "mailbot", BOT = "plugin:" + ID, BASE = "/api/plugin/mailbot/";
  const SEEN = "mailbot-gesehen";
  const views = new Set();
  let latest = null, loading = false, timer = 0, bot = null, working = false, stopped = false;

  const count = (n, one, many) => n.toLocaleString("de-DE") + " " + (n === 1 ? one : many);
  const AUTOMATIC = { 60: "stündlich", 180: "alle 3 Stunden", 720: "alle 12 Stunden", 1440: "täglich" };

  // ------------------------------------------------------------------ the bot and its dot
  const lookedAt = () => !!document.querySelector("#w-" + ID + ":not(.zu)");
  function seen() { try { return localStorage.getItem(SEEN) || ""; } catch (e) { return ""; } }
  function line(r) {
    if (r.blocked) return r.blocked;
    if (r.progress) return "Arbeitet: " + r.progress.step + (r.progress.total ? " (" + r.progress.done + " von " + r.progress.total + ")" : "");
    if (r.plan) return r.plan.kind === "proposal" ? "Neue Werbe-Absender warten auf dich" : "Die Vorschau wartet auf dich";
    const t = r.today;
    return t.runs ? "Heute: " + t.sorted + " einsortiert, " + t.trashed + " in den Papierkorb" : "Alles ruhig.";
  }
  function mark(r) {
    if (!bot) {
      bot = J.botAnmelden({ id: BOT, name: "Mail", abzeichen: "Gmail", farbe: "#ff7d8f", form: "diamant",
        rolle: "Sortiert dein Postfach und entfernt offensichtliche Werbung.",
        klick: (near) => open(near) });
    }
    if (!r.ok) return;
    if (r.plan && lookedAt()) { try { localStorage.setItem(SEEN, r.plan.id); } catch (e) { /* private window */ } }
    bot.setzen({ punkt: r.plan && r.plan.id !== seen() ? "#ffc65d" : "", zeile: line(r) });
    if (!!r.progress !== working) {                           // the line to the orb glows while it works
      working = !!r.progress;
      window.dispatchEvent(new CustomEvent("jarvis-bot", { detail: { id: BOT, phase: working ? "start" : "ende" } }));
    }
  }

  function open(near) {
    // beside the bot and high up: the window is wide and can be tall, it should stay on the screen and above the dock
    const at = near && { x: Math.min(near.x, innerWidth - 360 - (near.r || 0)), y: 140, r: near.r };
    J.widgetZeigen(ID, at);
    if (latest) mark(latest);
    load();
  }

  async function load() {
    if (loading || stopped) return;
    loading = true;
    const r = await J.api(BASE + "status");
    loading = false;
    latest = r;
    if (r._status === 403) { stopped = true; clearTimeout(timer); return; }     // a paired device: no mail bot
    mark(r);
    for (const view of views) view(r);
  }
  function loop() {
    clearTimeout(timer);
    if (stopped) return;
    const wait = latest && latest.progress ? 1200 : 5000;
    timer = setTimeout(async () => { if (!document.hidden) await load(); loop(); }, wait);
  }

  // ------------------------------------------------------------------ widget
  function widget(box, f) {
    const top = J.el("div", { class: "mb-stand" }), main = J.el("div", { class: "mb-inhalt" });
    box.append(top, main);
    let shown = "";
    const unticked = new Map();                 // plan id -> senders the user keeps
    const opened = new Set();                   // which folded parts are open

    function button(text, klasse, run) {
      const b = J.el("button", { type: "button", class: "knopf klein" + (klasse ? " " + klasse : "") }, text);
      b.addEventListener("click", async () => {
        const all = box.querySelectorAll("button");
        all.forEach((x) => { x.disabled = true; });
        try { await run(b); } finally {
          all.forEach((x) => { x.disabled = false; });
          shown = "";
          await load();
          loop();
        }
      });
      return b;
    }
    async function send(route, data, quiet) {
      const r = await J.api(BASE + route, data || {});
      if (!r.ok) J.toast(r.fehler || "Das hat nicht geklappt.", true, 8000);
      else if (r.text && !quiet) J.toast(r.text, false, 8000);
      return r;
    }
    function folded(key, title) {
      const d = J.el("details", { class: "mb-mehr" });
      d.open = opened.has(key);
      d.addEventListener("toggle", () => { if (d.open) opened.add(key); else opened.delete(key); });
      d.appendChild(J.el("summary", {}, title));
      return d;
    }
    function mailRows(list) {
      const ul = J.el("ul", { class: "mb-mails" });
      for (const m of list) {
        const li = J.el("li");
        li.append(J.el("b", {}, m.from), J.el("span", {}, m.subject || "(Betreff nicht gespeichert)"),
          J.el("small", { class: m.trash || m.target === "Papierkorb" ? "weg" : "" }, "→ " + m.target + (m.reason ? " · " + m.reason : "")));
        ul.appendChild(li);
      }
      return ul;
    }

    function planCard(r) {
      const p = r.plan, proposal = p.kind === "proposal", nothing = !p.sort && !p.trash && !p.rules;
      const card = J.el("article", { class: "mb-plan" });
      card.appendChild(J.el("strong", {}, proposal ? "Neue Werbe-Absender (" + p.time + ")" : "Vorschau – noch nichts geändert"));
      card.appendChild(J.el("p", {}, nothing ? "Nichts zu tun. " + count(p.checked, "Mail", "Mails") + " angesehen."
        : "Ich würde " + (p.sort ? count(p.sort, "Mail", "Mails") + " in Ordner sortieren, " : "")
          + count(p.trash, "Werbemail", "Werbemails") + " in den Papierkorb legen und "
          + count(p.rules, "Regel", "Regeln") + " für Werbe-Absender anlegen."));
      if (p.labels.length) {
        const ul = J.el("ul", { class: "mb-ordner" });
        for (const l of p.labels) {
          const li = J.el("li");
          li.append(J.el("span", {}, l.name), J.el("b", {}, String(l.count)));
          ul.appendChild(li);
        }
        card.append(ul, J.el("small", {}, r.archive
          ? "Alle einsortierten Mails verlassen dabei den Posteingang, auch Privates, Geschäftliches und „Prüfen“."
          : "Sortierte Mails bleiben auch im Posteingang."));
      }
      if (p.remaining) {
        card.appendChild(J.el("small", { class: "mb-rest" }, "Das ist ein Durchgang mit den neuesten Mails. Danach warten noch "
          + count(p.remaining, "Mail", "Mails") + (r.automatic ? " – die mache ich danach von selbst im Hintergrund."
            : " – dafür klickst du danach wieder auf „Postfach prüfen“.")));
      }
      if (!unticked.has(p.id)) unticked.set(p.id, new Set());
      const keep = unticked.get(p.id);
      if (p.senders.length) {
        const list = J.el("div", { class: "mb-absender" });
        list.appendChild(J.el("small", {}, "Werbe-Absender – Häkchen weg heißt: behalten"));
        for (const s of p.senders) {
          const row = J.el("label"), tick = J.el("input", { type: "checkbox", value: s.address });
          tick.checked = !keep.has(s.address);
          tick.addEventListener("change", () => { if (tick.checked) keep.delete(s.address); else keep.add(s.address); });
          const text = J.el("span");
          text.append(J.el("b", {}, s.name || s.address), J.el("small", {}, s.address + " · " + count(s.count, "Mail", "Mails")
            + (s.new_rule ? " · neue Regel" : s.old_rule ? " · hat schon eine Regel" : " · ohne Regel")
            + (s.repeat ? " · schickt immer wieder Werbung" : "")),
          J.el("small", { class: "mb-betreff" }, s.subjects.join(" · ")));
          row.append(tick, text);
          list.appendChild(row);
        }
        card.appendChild(list);
      }
      if (p.mails.length) {
        const d = folded("plan", "Alle " + count(p.mails.length + p.more, "Mail", "Mails") + " ansehen");
        d.appendChild(mailRows(p.mails));
        if (p.more) d.appendChild(J.el("small", {}, "… und " + p.more + " weitere."));
        card.appendChild(d);
      }
      const choice = J.el("div", { class: "mb-wahl" });
      if (nothing) choice.appendChild(button("OK", "leer", () => send("verwerfen", { id: p.id }, true)));
      else {
        choice.appendChild(button("Ja, machen", "", (b) => { b.textContent = "Läuft …"; return send("anwenden", { id: p.id, ohne: [...keep] }); }));
        choice.appendChild(button(proposal ? "Nein, behalten" : "Nein", "leer", () => send("verwerfen", { id: p.id })));
      }
      card.appendChild(choice);
      return card;
    }

    function report(r) {
      const parts = [], t = r.today;
      if (t.runs) {
        const d = folded("heute", "Heute: " + count(t.runs, "Lauf", "Läufe") + " · " + t.sorted + " einsortiert · "
          + t.trashed + " in den Papierkorb · " + count(t.rules, "neue Regel", "neue Regeln"));
        d.appendChild(mailRows(t.mails));
        parts.push(d);
      }
      if (r.last) {
        const row = J.el("div", { class: "mb-letzter" }), l = r.last, done = [];
        if (l.sorted || (!l.trashed && !l.archived && !l.kept)) done.push(l.sorted + " einsortiert");
        if (l.trashed) done.push(l.trashed + " in den Papierkorb");
        if (l.archived) done.push(l.archived + " aus dem Posteingang");
        if (l.kept) done.push(l.kept + " behalten");
        done.push(count(l.rules, "Regel", "Regeln"));
        row.append(J.el("small", {}, "Letzter Lauf (" + l.time + ", " + l.kind + "): " + done.join(", ") + "."),
        button("Rückgängig", "leer", (b) => { b.textContent = "Läuft …"; return send("rueckgaengig", { id: r.last.id }); }));
        parts.push(row);
      }
      return parts;
    }
    function list(key, title, entries, label, route) {
      const d = folded(key, title + " (" + entries.length + ")"), ul = J.el("ul", { class: "mb-liste" });
      for (const address of entries) {
        const li = J.el("li");
        li.append(J.el("span", {}, address), button(label, "leer", () => send(route, { adresse: address })));
        ul.appendChild(li);
      }
      d.appendChild(ul);
      return d;
    }
    function rules(r) {
      const parts = [];
      if (r.rules.length) {
        const d = list("regeln", "Regeln von Jarvis", r.rules, "Löschen", "regel");
        d.append(J.el("small", {}, "Diese Absender räumt Jarvis bei jedem Lauf weg. Soll Gmail das auch ohne Jarvis tun: "
          + "Datei speichern, dann in Gmail → Einstellungen → Filter und blockierte Adressen → Filter importieren."),
        button("Filterdatei für Gmail speichern", "leer", async () => {
          const x = await send("filterdatei");
          if (!x.ok) return;
          const link = J.el("a", { href: URL.createObjectURL(new Blob([x.xml], { type: "application/xml" })), download: "jarvis-gmail-filter.xml" });
          document.body.appendChild(link); link.click(); link.remove();
          setTimeout(() => URL.revokeObjectURL(link.href), 5000);
          J.toast("jarvis-gmail-filter.xml mit " + count(x.anzahl, "Filter", "Filtern") + " liegt bei deinen Downloads.", false, 9000);
        }));
        parts.push(d);
      }
      if (r.kept.length) parts.push(list("behalten", "Nie als Werbung behandeln", r.kept, "Entfernen", "behalten"));
      return parts;
    }

    // The folder „Prüfen“ by sender: one decision per sender instead of one per mail.
    let reviewAsked = false;
    function reviewCard(r) {
      const v = r.review, card = J.el("article", { class: "mb-plan mb-pruefen" });
      if (!v) {
        card.append(J.el("strong", {}, "Zu prüfen"),
          J.el("p", {}, "Ich sehe mir die Mails in „Jarvis/Prüfen“ an und zeige sie dir nach Absender. Dabei ändere ich nichts."),
          button("„Prüfen“ ansehen", "", () => send("pruefliste", {}, true)));
        return card;
      }
      card.appendChild(J.el("strong", {}, "Zu prüfen: " + count(v.total, "Mail", "Mails") + " von "
        + count(v.count, "Absender", "Absendern") + " (Stand " + v.time + ")"));
      if (!v.senders.length) {
        card.appendChild(J.el("p", {}, "In „Prüfen“ liegt nichts mehr." + (v.unknown ? " " + count(v.unknown, "Mail", "Mails")
          + " ohne lesbare Absender-Adresse – die siehst du dir in Gmail an." : "")));
      } else {
        card.appendChild(J.el("small", {}, "Werbung: alle Mails des Absenders aus „Prüfen“ in den Papierkorb, dazu eine Regel. "
          + "Behalten: raus aus „Prüfen“, nie wieder Werbung. Beides lässt sich unter „Letzter Lauf“ zurücknehmen."));
        const list = J.el("div", { class: "mb-absender mb-pz-liste" });
        for (const s of v.senders) {
          const row = J.el("div", { class: "mb-pz" }), text = J.el("span");
          text.append(J.el("b", {}, s.name || s.address), J.el("small", {}, s.address + " · " + count(s.count, "Mail", "Mails")),
            J.el("small", { class: "mb-betreff" }, s.subjects.join(" · ")),
            J.el("small", { class: "mb-grund" }, "Grund: " + s.reason
              + (s.guarded ? " · " + count(s.guarded, "Mail bleibt", "Mails bleiben") + " auch bei „Werbung“ (Rechnung, Konto, markiert …)" : "")));
          const pick = J.el("select", { class: "mb-pz-ordner", "aria-label": "In Ordner legen" });
          pick.appendChild(J.el("option", { value: "" }, "In Ordner …"));
          for (const f of r.folders) pick.appendChild(J.el("option", { value: f }, f.replace(/^Jarvis\//, "")));
          pick.addEventListener("change", async () => {
            if (!pick.value) return;
            box.querySelectorAll("button, select").forEach((x) => { x.disabled = true; });
            try { await send("pruefliste/entscheiden", { adresse: s.address, wahl: "folder", ordner: pick.value }); } finally {
              box.querySelectorAll("button, select").forEach((x) => { x.disabled = false; });
              shown = "";
              await load();
              loop();
            }
          });
          const keys = J.el("div", { class: "mb-pz-knoepfe" });
          keys.append(button("Werbung", "", (b) => { b.textContent = "Läuft …"; return send("pruefliste/entscheiden", { adresse: s.address, wahl: "ads" }); }),
            button("Behalten", "leer", () => send("pruefliste/entscheiden", { adresse: s.address, wahl: "keep" })), pick);
          row.append(text, keys);
          list.appendChild(row);
        }
        card.appendChild(list);
        if (v.more) card.appendChild(J.el("small", {}, "… und " + count(v.more, "weiterer Absender", "weitere Absender") + " nach dieser Liste."));
        if (v.unknown) card.appendChild(J.el("small", {}, count(v.unknown, "Mail", "Mails") + " ohne lesbare Absender-Adresse fehlen hier."));
      }
      card.appendChild(button("Neu laden", "leer", () => send("pruefliste", {}, true)));
      return card;
    }

    // Once: mails sorted before the switch was on leave the inbox too.
    function backfillCard() {
      const card = J.el("article", { class: "mb-plan" });
      card.append(J.el("strong", {}, "Posteingang nachträglich leeren"),
        J.el("p", {}, "Mails, die ich schon früher in einen Ordner „Jarvis/…“ sortiert habe, liegen noch im Posteingang. "
          + "Ich nehme sie heraus, sie bleiben in ihren Ordnern. Mails ohne Ordner arbeite ich mit „Postfach prüfen“ ab. "
          + "Lässt sich zurücknehmen."),
        button("Bereits sortierte Mails aus dem Posteingang nehmen", "", (b) => { b.textContent = "Läuft …"; return send("aus_posteingang"); }));
      return card;
    }

    // How the bot is set up right now, with a way to change it.
    function setup(r) {
      const d = folded("einstellung", "So ist er eingestellt"), ul = J.el("ul", { class: "mb-einstellung" });
      const row = (name, value) => { const li = J.el("li"); li.append(J.el("span", {}, name), J.el("b", {}, value)); ul.appendChild(li); };
      row("Von selbst aufräumen", !r.automatic ? "nie, nur auf Zuruf"
        : (AUTOMATIC[r.automatic] || "regelmäßig") + (r.confirmed ? "" : " (erst nach einem „Ja, machen“)"));
      row("Mails ansehen", "ganzer Posteingang, je Durchgang " + r.count);
      row("Werbung neuer Absender", r.auto_new ? "ohne Frage entfernen" : "erst vorschlagen");
      row("Posteingang", r.archive ? "leer halten: alles wird wegsortiert" : "sortierte Mails bleiben darin");
      row("Geschäftlich erkannt an", r.business || "–");
      d.append(ul, J.el("small", {}, "Er sendet nie, löscht nie endgültig und gibt deine Mails keiner Cloud-KI. "),
        J.el("a", { class: "knopf klein leer", href: "/einstellungen.html#mailbot" }, "Einstellungen ändern"));
      return d;
    }

    function view(r) {
      if (!r.ok) {
        top.replaceChildren(J.el("small", {}, r._status === 403 ? "Nur am PC." : (r.fehler || "Gerade keine Antwort.")));
        return;
      }
      top.replaceChildren();
      if (r.progress) {
        const p = r.progress, bar = J.el("div", { class: "balken" }), fill = J.el("i");
        fill.style.width = p.total ? Math.round((100 * p.done) / p.total) + "%" : "5%";
        bar.appendChild(fill);
        top.append(J.el("small", {}, p.step + (p.total ? " – " + p.done + " von " + p.total : " …")), bar);
        if (p.cancel) top.appendChild(button("Abbrechen", "leer", () => send("abbrechen", {}, true)));
      }
      const now = JSON.stringify([r.blocked, !!r.progress, r.plan, r.today, r.last, r.rules, r.kept, r.note, r.archive, r.confirmed, r.automatic,
        r.count, r.auto_new, r.business, r.review, r.backfill]);
      if (now === shown) return;                              // unchanged: ticks, scrolling and focus stay
      shown = now;
      const parts = [];
      if (r.blocked) parts.push(J.el("p", { class: "warnzeile" }, r.blocked));
      if (r.note) parts.push(J.el("p", { class: "mb-hinweis" }, r.note));
      if (r.plan && !r.progress) parts.push(planCard(r));
      if (!r.progress && !r.plan && !r.blocked) parts.push(button("Postfach prüfen", "", () => send("pruefen", {}, true)));
      if (!r.progress && !r.blocked) {
        if (r.backfill) parts.push(backfillCard());
        parts.push(reviewCard(r));
        if (!r.review && !reviewAsked && !r.plan) {           // read „Prüfen“ once when the window opens; changes nothing
          reviewAsked = true;
          J.api(BASE + "pruefliste", {}).then(() => { load(); loop(); });
        }
      }
      parts.push(...report(r), ...rules(r), setup(r));
      main.replaceChildren(...parts);
    }

    views.add(view);
    f.signal.addEventListener("abort", () => views.delete(view));
    top.appendChild(J.el("small", {}, "Einen Moment …"));
    if (latest) view(latest);
  }

  document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/mailbot/web/mailbot.css" }));
  J.widgetAnmelden(ID, "Mail", widget, { aufKlick: true });
  // "Räum mein Postfach auf": the chat sends the action mailbot_zeigen, a Live call uses the tool postfach_aufraeumen
  window.addEventListener("jarvis-werkzeug", (e) => {
    const name = (e.detail || {}).name;
    if (name !== "mailbot_zeigen" && name !== "postfach_aufraeumen") return;
    open(null);
    setTimeout(async () => { await load(); loop(); }, 1500);     // the server starts looking a moment after the event
  });
  load().then(loop);
})();
