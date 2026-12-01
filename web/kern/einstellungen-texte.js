/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Plain words for the settings page: one line per section, clearer texts for options whose
   module does not bring good ones, what goes under "Erweitert", and the Gmail shortcut. Display only: keys, values
   and checks stay with the server. Pure data and functions, so tests/einstellungen.js can run them with node. */
"use strict";
(function (w) {
  // One plain sentence at the top of every section
  const BEREICHE = {
    allgemein: "Wie dein Assistent heißt, wie er dich anspricht und von welchem Ort er das Wetter zeigt.",
    ki: "Welche künstliche Intelligenz antwortet: die lokale auf diesem PC (kostenlos) oder eine aus dem Internet.",
    lokalki: "Start und Stopp der lokalen KI (Bonsai) auf deiner Grafikkarte. Läuft sie, musst du hier nichts ändern.",
    persona: "Der Charakter von Jarvis: wie er spricht und welche Rolle er spielt.",
    aussehen: "Farben, Hintergrund und Fenster der Startseite (Zentrale). Ändert nichts an den Antworten.",
    stimme: "Wie Jarvis dich hört und mit welcher Stimme er vorliest.",
    geminilive: "Das freie Sprechen mit Gemini: Weckwort, Stimme und was dabei an Google gehen darf.",
    gedaechtnis: "Ob Jarvis sich Dinge über dich merkt. Die Notizen selbst stehen unter „Notizen verwalten“.",
    befehle: "Eigene Kurzbefehle: Du sagst einen Satz, Jarvis öffnet eine Seite oder tut etwas, ganz ohne KI.",
    bots: "Dein Team aus Spezialisten, die du mit @Name ansprichst.",
    agenten: "Grenzen für große Aufträge, die Jarvis allein in mehreren Schritten erledigt.",
    zeitplaene: "Aufgaben, die Jarvis zu einer festen Uhrzeit von selbst erledigt.",
    claudecode: "Damit Jarvis den Stand deiner Programmier-Projekte lesen und Claude Code dazu befragen kann.",
    websuche: "Ob und womit Jarvis im Internet nach aktuellen Informationen sucht.",
    welt: "Die Seite mit Nachrichten, Videos und Live-Daten.",
    homeassistant: "Lampen und andere Geräte über Home Assistant schalten. Nur nötig, wenn du das benutzt.",
    pc: "Was Jarvis auf diesem PC darf: welche Ordner er sehen und welche Programme er starten darf.",
    mail: "Jarvis liest deine Mails und schreibt Entwürfe. Verschicken kann er nie.",
    mailbot: "Der Mail-Bot räumt dein Gmail-Postfach auf und kreist auf der Startseite als Bot um die Mitte; ein Klick "
      + "öffnet sein Fenster mit Vorschau und Bericht. Er sendet nie und löscht nie endgültig.",
    kalender: "Jarvis liest deine Termine über die iCal-Adresse deines Kalenders (z. B. kalender.digital), zeigt sie im "
      + "Widget „Kalender“ und beantwortet Fragen wie „Was hab ich morgen?“. Er liest nur, eintragen kann er nichts.",
    sehen: "Damit Jarvis Fotos von Kamera oder Bildschirm versteht („Was siehst du?“) und dich oder deine Hand erkennt. "
      + "Im Gespräch mit Gemini Live reicht der Kamera-Knopf: Dort sieht Gemini selbst.",
    anwesenheit: "Der Raumwächter merkt über die Webcam, ob jemand da ist, und begrüßt bekannte Gesichter.",
    videoanruf: "„Ruf Daniel per Video an“: Jarvis fragt nach und ruft erst auf dein Ja über die WhatsApp-App an. Nur "
      + "Personen aus deiner Anrufliste (Widget „Anrufliste“), nur an diesem PC.",
    systemwaechter: "Der Wächter beobachtet den PC im Hintergrund und kreist auf der Startseite als Bot um die Mitte; "
      + "ein Klick auf ihn öffnet sein Fenster. Fremdes tut er nur nach deinem Klick auf „Ja, machen“.",
    leitstand: "Deine Coding-Werkzeuge melden hier, woran sie arbeiten, was sie geprüft haben und wo du entscheiden musst. "
      + "Jarvis zeigt das nur an (Dock → Leitstand) und schickt den Werkzeugen nie etwas.",
    twitch: "Jarvis antwortet im Chat deines Twitch-Streams. Nur nötig, wenn du streamst.",
    kosten: "Wie viel die KI aus dem Internet im Monat kosten darf. Die lokale KI kostet nichts.",
    datenschutz: "Was deinen PC verlassen darf. Unten siehst du, wie es gerade ist.",
    netz: "Ob nur dieser PC Jarvis öffnen darf oder auch dein Handy im WLAN.",
    _gedaechtnis: "Was Jarvis über dich weiß. Thema und Text kannst du ändern, Löschen wirkt sofort.",
    _gesichter: "Angelernte Personen. Gespeichert sind nur Zahlenwerte (keine Fotos), nur auf diesem PC. Die Erkennung "
      + "schaltet nichts frei.",
    _geraete: "Handy oder anderen PC einmalig freischalten, damit er Jarvis im WLAN benutzen darf.",
    _tempo: "Was dein PC leisten kann. Die Tempo-Messung funktioniert nur mit dem Programm Ollama.",
    _plugins: "Zusatzfunktionen ein- und ausschalten und Updates einspielen.",
    _ueber: "Version, Urheber und Lizenz.",
  };

  // Better texts for options of modules that keep their own wording (titel, hilfe, namen replace the server's)
  const TEXTE = {
    anbieter: { titel: "Welche KI antwortet im Chat?", hilfe: "Auf diesem PC und kostenlos: Bonsai (Eintrag „ChatGPT oder lokale KI“) "
      + "oder das Programm Ollama. Gemini, Claude, OpenRouter und ChatGPT laufen im Internet, brauchen einen Schlüssel und "
      + "können Geld kosten.", namen: { openai: "ChatGPT oder lokale KI (z. B. Bonsai)" } },
    modell: { hilfe: "Der genaue Name des Modells. Am einfachsten wählst du es oben in der Zentrale aus. Leer = Jarvis "
      + "nimmt das erste passende." },
    openai_url: { titel: "Adresse (lokale KI oder ChatGPT)", hilfe: "Bei einer lokalen KI die Adresse ihres Programms auf "
      + "diesem PC, bei Bonsai http://127.0.0.1:8080/v1. Für das echte ChatGPT https://api.openai.com/v1. Eine "
      + "funktionierende Adresse nicht ändern." },
    openai_key: { titel: "ChatGPT: Zugangsschlüssel", hilfe: "Nur für ChatGPT oder ähnliche Internet-Dienste (von "
      + "platform.openai.com). Eine lokale KI braucht keinen. Bleibt auf diesem PC." },
    claude_key: { titel: "Claude: Zugangsschlüssel", hilfe: "Nur nötig, wenn Claude antworten soll. Gibt es auf "
      + "console.anthropic.com (kostet Geld). Bleibt auf diesem PC." },
    gemini_key: { titel: "Gemini: Zugangsschlüssel", hilfe: "Für Gemini im Chat, für Gemini Live und für Fotos. Du erstellst "
      + "ihn auf aistudio.google.com. Bleibt auf diesem PC." },
    openrouter_key: { titel: "OpenRouter: Zugangsschlüssel" },
    antwortlaenge: { hilfe: "Wie ausführlich Jarvis antwortet." },
    denken_budget: { titel: "Nachdenken im Chat begrenzen", hilfe: "So viel darf die lokale KI höchstens still nachdenken, "
      + "bevor sie antwortet, gezählt in Wortstücken (Token). Mehr = gründlicher, aber langsamer. Gilt nicht für "
      + "Missionen. 0 = ohne Grenze." },
    sparmodus: { hilfe: "An: Jarvis schickt weniger vom bisherigen Gespräch und vom Gedächtnis mit. Das ist schneller und "
      + "billiger, dafür weiß er in der Antwort weniger. Ein lokaler llama.cpp-Server (z. B. Bonsai) bekommt das Gedächtnis "
      + "trotzdem ganz." },
    prompt_cache: { titel: "Kosten sparen bei Claude", hilfe: "Feste Anweisungen werden bei Claude zwischengespeichert, so "
      + "kostet jede weitere Frage weniger." },
    persona: { hilfe: "Beschreibe in eigenen Worten, wie Jarvis sein soll, z. B. „locker, kurz, mit Humor“." },
    persona_aktiv: { hilfe: "Name des Profils aus der Liste darüber, das gerade gilt. Leer = nur dein Text unter "
      + "„Persönlichkeit“." },
    ollama_url: { titel: "Ollama: Adresse", hilfe: "Nur wenn du das Programm Ollama benutzt: unter welcher Adresse es "
      + "läuft." },
    ollama_halten: { titel: "Ollama: Modell geladen halten" },
    vorwaermen: { titel: "Ollama: Modell vorab laden" },
    lokal_modell: { titel: "Ollama-Modell für Privates", hilfe: "Nur mit dem Programm Ollama: welches Modell private "
      + "Nachrichten beantwortet. Leer = das erste vorhandene." },
    chat_wissen_cloud: { titel: "Gedächtnis an Cloud-Modelle im Chat geben", hilfe: "Dann kennen dich auch Gemini, "
      + "OpenRouter und Claude: Kurzprofil, passende Notizen und deine Projekte gehen dafür ins Internet. Als privat "
      + "markierte Notizen bleiben auf diesem PC." },
    gemini_rueckfall: { titel: "Bei vollem Gemini lokal antworten", hilfe: "Ist Gemini ausgelastet oder dein Limit "
      + "erreicht, antwortet die KI auf diesem PC, wenn sie läuft. Jarvis sagt das dazu." },
    fragerunde: { hilfe: "Jarvis fragt dich ein paar Dinge, damit er dich besser kennt, und liest am Ende vor, was er sich "
      + "merken will. Gespeichert wird erst nach deinem „Ja“. Sag „Fragerunde“ oder „Quiz“. Bei „selten“ bietet er höchstens "
      + "einmal am Tag eine Runde an, nach einem „Nein“ drei Tage nicht." },
    lern_modus: { hilfe: "Mit Rückfrage: Jarvis fragt, bevor er etwas behält. Automatisch: Er speichert sofort. Aus: nur "
      + "wenn du „Merk dir …“ sagst.", namen: { vorschlag: "mit Rückfrage" } },
    ha_url: { hilfe: "Adresse deines Home Assistant, z. B. http://homeassistant.local:8123" },
    ha_bereiche: { hilfe: "Welche Arten von Geräten Jarvis schalten darf, in den Bezeichnungen von Home Assistant, z. B. "
      + "light (Lampen) oder switch (Steckdosen). Schlösser und Alarmanlagen stehen absichtlich nicht drin." },
    suche_url: { titel: "Eigene Suchmaschine (SearXNG): Adresse", hilfe: "Nur wenn du selbst eine SearXNG-Suchmaschine "
      + "betreibst, z. B. http://192.168.1.20:8080" },
    youtube_key: { hilfe: "Kann leer bleiben. Mit eigenem Schlüssel fragt Jarvis YouTube auf dem offiziellen Weg." },
    tempo: { hilfe: "Wie schnell Jarvis vorliest. 1 = normal." },
    tonhoehe: { hilfe: "Höher oder tiefer. 1 = normal." },
    lautstaerke: { hilfe: "Wie laut Jarvis vorliest." },
    browser_stimme: { hilfe: "Name einer Stimme deines Browsers. Leer = Standardstimme." },
    weckwort: { hilfe: "Bei diesem Wort hört das klassische Mikrofon hin. Gemini Live hat sein eigenes Weckwort „Hey "
      + "Jarvis“." },
    piper_pfad: { hilfe: "Wo piper.exe liegt (kompletter Pfad). Piper ist ein Zusatzprogramm, das auf diesem PC vorliest. "
      + "Download: github.com/rhasspy/piper (Releases)." },
    piper_stimme: { hilfe: "Wo die Stimmdatei (*.onnx) liegt, z. B. de_DE-thorsten-medium.onnx. Die gleichnamige "
      + "*.onnx.json muss daneben liegen." },
    eleven_key: { hilfe: "Nur für die Internet-Stimme ElevenLabs (kostet Geld). Bleibt auf diesem PC." },
    eleven_voice: { hilfe: "Kennung der Stimme aus deinem ElevenLabs-Konto." },
    eleven_modell: { hilfe: "Welche Sprachtechnik ElevenLabs benutzt. Normalerweise so lassen." },
    stimme_cache: { hilfe: "Gleiche Sätze werden nur einmal erzeugt und dann wiederverwendet (Ordner "
      + "daten/stimme_cache)." },
    hoeren_programm: { hilfe: "Wo whisper-server.exe liegt (kompletter Pfad). Whisper erkennt deine Sprache auf diesem "
      + "PC." },
    hoeren_gpu_programm: { hilfe: "Leer lassen: Whisper läuft auf dem Prozessor. Pfad zu whisper-server.exe der "
      + "CUDA-Fassung: viel schneller auf der Grafikkarte. Ist zu wenig Grafikspeicher frei oder klappt der Start "
      + "nicht, nimmt Jarvis das Programm für den Prozessor." },
    hoeren_modell: { hilfe: "Wo die Modelldatei ggml-*.bin liegt. „small“ ist ein guter Kompromiss aus Tempo und "
      + "Genauigkeit." },
    hoeren_ruhe: { hilfe: "Nach so vielen Minuten ohne Sprache beendet sich die Spracherkennung und gibt "
      + "Arbeitsspeicher frei." },
    twitch_pause: { hilfe: "Mindestabstand zwischen zwei Antworten in Sekunden." },
    twitch_pause_zuschauer: { hilfe: "So viele Sekunden muss derselbe Zuschauer warten, bis Jarvis ihm wieder antwortet." },
    twitch_persona: { hilfe: "Wie Jarvis im Stream klingen soll." },
    gesicht_an: { hilfe: "An: Jarvis erkennt angelernte Personen und begrüßt sie. Die Erkennung schaltet nichts frei. "
      + "Gespeichert werden nur Zahlenwerte, keine Fotos, nur auf diesem PC." },
    gesten_an: { hilfe: "Mit einer Hand vor der Kamera steuern: Faust = Stopp, Wischen = Blättern, Zeigefinger antippen = "
      + "Klick. Das passiert nur im Browser auf diesem PC." },
    lokalki_cloud_anbieter: { hilfe: "Gibst du die Grafikkarte frei (Bonsai stoppen), antwortet solange diese KI aus dem "
      + "Internet." },
    lokalki_programm: { titel: "Programm der lokalen KI", hilfe: "Wo llama-server.exe liegt. Dieses Programm führt Bonsai "
      + "aus." },
    lokalki_modell: { titel: "Modell-Datei der lokalen KI", hilfe: "Wo die Datei mit dem KI-Modell liegt (Endung .gguf)." },
    lokalki_name: { hilfe: "Unter diesem Namen taucht das Modell in Jarvis auf." },
    lokalki_port: { titel: "Anschlussnummer (Port)", hilfe: "Darüber erreicht Jarvis die lokale KI. Bei Bonsai 8080." },
    lokalki_argumente: { titel: "Start-Zusätze für Fachleute", hilfe: "Technische Angaben für den Start der lokalen KI. Nur "
      + "ändern, wenn du weißt, was du tust." },
    geminilive_modell: { hilfe: "Welches Google-Modell das Live-Gespräch führt. Normalerweise so lassen." },
    geminilive_stimme: { hilfe: "Mit dieser Stimme spricht Gemini im Live-Gespräch." },
    claudecode_pfad: { hilfe: "Wo claude.exe liegt. Leer = Jarvis sucht selbst." },
    claudecode_minuten: { hilfe: "Dauert eine Frage an Claude Code länger, bricht Jarvis sie ab." },
    anwesenheit_pause_stunden: { hilfe: "Wer innerhalb dieser Zeit wiederkommt, wird nicht noch einmal begrüßt." },
    anwesenheit_weg_minuten: { hilfe: "Ist so lange niemand zu sehen, gilt der Raum als leer." },
  };

  // Which providers are in use at all (chat, favourites, cloud thinking)
  function nutzt(werte, anbieter) {
    return werte.anbieter === anbieter || (werte.modell_favoriten || []).some((f) => f.anbieter === anbieter)
      || (!!werte.denken_cloud && werte.denken_cloud_anbieter === anbieter);
  }
  const lokaleAdresse = (url) => /^https?:\/\/(localhost|127\.|\[::1\]|192\.168\.|10\.)/i.test(url || "");

  // Under "Erweitert": always (true) or only while irrelevant for the saved values
  const immer = () => true;
  const ohneOllama = (v) => !nutzt(v, "ollama");
  const ohneEleven = (v) => v.stimme !== "elevenlabs";
  const ohneFlash = (v) => v.stimme !== "gemini";
  const ERWEITERT = {
    ollama_url: ohneOllama, ollama_halten: ohneOllama, vorwaermen: ohneOllama, lokal_modell: ohneOllama,
    claude_key: (v) => !v.claude_key && !nutzt(v, "claude"), prompt_cache: (v) => !nutzt(v, "claude"),
    openai_key: (v) => !v.openai_key && lokaleAdresse(v.openai_url),
    denken_budget: immer, denken_cloud_anbieter: (v) => !v.denken_cloud, denken_cloud_modell: (v) => !v.denken_cloud,
    verlauf_zusammenfassen: immer,
    gemini_tts_stimme: ohneFlash, gemini_tts_stil: ohneFlash, gemini_tts_limit: immer,
    stimme_lokal_cloud: ohneEleven, eleven_key: (v) => ohneEleven(v) && !v.eleven_key, eleven_voice: ohneEleven,
    eleven_modell: ohneEleven,
    piper_pfad: (v) => !(v.stimme === "piper" && !v.piper_pfad),
    piper_stimme: (v) => !(v.stimme === "piper" && !v.piper_stimme),
    browser_stimme: immer, tonhoehe: immer, satzweise: immer, fuellsaetze: immer, stimme_cache: immer,
    ersatz_stimme_lokal: immer, ersatz_testen: immer, ersatz_erkennung: immer, hoeren_programm: immer, hoeren_gpu_programm: immer, hoeren_modell: immer, hoeren_ruhe: immer,
    suche_openrouter_modell: immer, suche_url: (v) => v.suche_dienst !== "searxng",
    netz_port: immer, netz_namen: immer,
    kosten_guthaben: immer, kosten_preise: immer, euro_kurs: immer,
    agent_modus: immer, sehen_modell: immer, sehen_aufbewahren: immer, ha_bereiche: immer, youtube_key: immer,
    twitch_pause: immer, twitch_pause_zuschauer: immer, twitch_sperrwoerter: immer,
    zustand_farbe_ruhe: immer, zustand_farbe_hoeren: immer, zustand_farbe_denken: immer, zustand_sprechen: immer,
    zustand_farbe_sprechen: immer, zustand_farbe_fehler: immer,
    lokalki_programm: (v) => !!v.lokalki_programm, lokalki_modell: (v) => !!v.lokalki_modell, lokalki_name: immer,
    lokalki_port: immer, lokalki_argumente: immer,
    geminilive_modell: immer, geminilive_abschied: immer,
    claudecode_pfad: immer, claudecode_minuten: immer, anwesenheit_sekunden: immer,
    videoanruf_knopf_video: immer, videoanruf_knopf_sprache: immer, videoanruf_knopf_menue: immer,
    videoanruf_knopf_auflegen: immer,
  };

  // Settings of another group that are also shown here, right after the named option (saved like all others)
  const NEBEN = {
    sehen: [{ schluessel: "sehen_cloud", nach: "sehen_anbieter" }],
    pc: [{ schluessel: "pc_cloud", nach: "pc_schreiben" }],
    mail: [{ schluessel: "mail_cloud", nach: "mail_passwort" }],
    // a core option of the same section: only moved next to the wake word it belongs to
    geminilive: [{ schluessel: "weckwort_nur_meine_stimme", nach: "geminilive_weckwort" }],
  };

  // Tables whose path column gets a "Durchsuchen…" button (kind of the Windows dialog)
  const AUSWAHL = { pc_ordner: "ordner", pc_programme: "programm" };

  // Last part of a path without ".exe": the suggested name of a hand-typed entry
  function nameAusPfad(pfad) {
    const teile = String(pfad || "").split(/[\\/]+/).filter(Boolean);
    return (teile.pop() || "").replace(/\.exe$/i, "").slice(0, 40).trim();
  }
  // Rows of such a table as they are saved: empty rows dropped, missing names taken from the path
  function pfadZeilen(zeilen) {
    return zeilen.filter((z) => (z.name || "").trim() || (z.pfad || "").trim())
      .map((z) => ((z.name || "").trim() ? z : Object.assign({}, z, { name: nameAusPfad(z.pfad) })));
  }

  // Option as shown on the page
  function anzeigen(o) {
    const t = TEXTE[o.schluessel];
    if (!t) return o;
    return Object.assign({}, o, t, t.namen ? { namen: Object.assign({}, o.namen, t.namen) } : {});
  }

  // The options of one section, split into the visible ones and those under "Erweitert"
  function aufteilen(gruppe, schema, werte) {
    const liste = schema.filter((o) => o.gruppe === gruppe);
    for (const n of NEBEN[gruppe] || []) {
      const o = schema.find((x) => x.schluessel === n.schluessel);
      if (!o) continue;
      if (liste.includes(o)) liste.splice(liste.indexOf(o), 1);
      const i = liste.findIndex((x) => x.schluessel === n.nach);
      liste.splice(i < 0 ? liste.length : i + 1, 0, o);
    }
    const mehr = (o) => !!(ERWEITERT[o.schluessel] && ERWEITERT[o.schluessel](werte || {}));
    return { basis: liste.filter((o) => !mehr(o)), mehr: liste.filter(mehr) };
  }

  // Which choices of the vision AI are offered: "wie die Chat-KI" only while it is the saved value
  function bildWahl(o, wert) {
    return Object.assign({}, o, { wahl: o.wahl.filter((x) => x !== "wie_ki" || wert === "wie_ki") });
  }

  const GMAIL = {
    server: "imap.gmail.com", port: 993,
    seite: "https://myaccount.google.com/apppasswords",
    schritte: [
      "Dein Google-Konto braucht die „Bestätigung in zwei Schritten“ (Google-Konto → Sicherheit). Ist sie aus, schalte "
        + "sie zuerst ein.",
      "Öffne mit dem Knopf unten die Google-Seite für App-Passwörter, gib als Namen „Jarvis“ ein und klicke auf "
        + "„Erstellen“.",
      "Google zeigt 16 Buchstaben. Kopiere sie in das Feld „App-Passwort“. Leerzeichen sind egal.",
      "Trag deine Gmail-Adresse ein, schalte „Mail“ an und klicke auf „Speichern und Verbindung testen“.",
    ],
    hinweis: "Meldet Google, dass App-Passwörter nicht verfügbar sind: Das ist so bei Firmen- und Schulkonten, beim "
      + "„Erweiterten Sicherheitsprogramm“ oder wenn die zweite Bestätigung nur über einen Sicherheitsschlüssel läuft. "
      + "Ein App-Passwort öffnet technisch dein ganzes Postfach. Jarvis liest damit nur und legt Entwürfe an. Du kannst "
      + "es auf derselben Google-Seite jederzeit löschen.",
  };
  const istGmail = (werte) => !werte.mail_server || werte.mail_server.trim().toLowerCase() === GMAIL.server;

  // What gets saved from the mail section: the Gmail path sets server, port and encryption itself
  function mailWerte(art, neu) {
    if (art !== "gmail") return neu;
    const r = Object.assign({}, neu, { mail_server: GMAIL.server, mail_port: GMAIL.port, mail_ssl: true });
    if (r.mail_benutzer) r.mail_benutzer = r.mail_benutzer.trim();
    // Google shows the app password in blocks of four; a stored (masked) value stays untouched
    if (r.mail_passwort && !r.mail_passwort.startsWith("••••")) r.mail_passwort = r.mail_passwort.replace(/\s+/g, "");
    return r;
  }

  const texte = { BEREICHE, TEXTE, ERWEITERT, NEBEN, AUSWAHL, GMAIL, nutzt, nameAusPfad, pfadZeilen, anzeigen, aufteilen,
    bildWahl, istGmail, mailWerte };
  w.JarvisEinstTexte = texte;
})(window);
