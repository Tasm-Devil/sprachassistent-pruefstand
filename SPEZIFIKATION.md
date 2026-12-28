# Spezifikation: sprachtest.py, Version 2

Stand: 28.12.2026, umgesetzt. Version 2 ersetzt das Textmenü aus Version 1 durch eine Vollbild-Oberfläche im Terminal.

Dateien: `sprachtest.py` (Start, Aufrufe ohne Oberfläche), `kern.py` (Eden AI, Modelllisten, Verlauf, Durchgang),
`oberflaeche.py` (textual). Neben dem Skript entstehen `modelle_cache.json` und `auswahl.json`.

## Ziel

1. Modelle und Stimmen bequem auswählen: scrollbare Listen mit Checkboxen und Suchfeld, gefüllt mit allem, was Eden AI
   in der EU anbietet, mit Anbieter und Preis.
2. Vergleichen: Sind mehrere Modelle angekreuzt, geht dieselbe Frage an alle. Am Ende steht eine Tabelle mit Dauer,
   Kosten und Text, jede Antwort lässt sich einzeln anhören.
3. Sprachen: eine Gesprächssprache (Erkennung und Antwort) und ein Filter für die Stimmen nach Sprache und Dialekt.
4. Wie bisher: Jeder Durchgang landet in `ausgabe/` und im Verlauf, alte Ausgaben lassen sich wieder anhören.

## Voraussetzung

Python-Pakete laut `requirements.txt` (`requests`, `textual`, `rich`), installiert mit `pip install -r requirements.txt`
oder unter Fedora mit `sudo dnf install python3-requests python3-textual`. Dazu `arecord` und `aplay` (`alsa-utils`)
und `ffmpeg`.
Fehlt es, nennt das Programm diesen Befehl und beendet sich. Die Aufrufe ohne Oberfläche (siehe unten) laufen auch ohne.

## Start

| Aufruf | Verhalten |
|---|---|
| `python3 sprachtest.py` | Vollbild-Oberfläche (ersetzt das Textmenü aus Version 1) |
| `--mikrofon`, `--datei …`, `--text …`, `--vorlesen …`, `--stimmen` | wie bisher: ein Durchgang ohne Oberfläche, mit je einem Modell |
| `--sprache en` | Gesprächssprache, Standard `de`; gilt auch für die Aufrufe ohne Oberfläche |

`--stt`, `--chat`, `--tts`, `--stimme`, `--stumm`, `--denken` und `--einheiten-als-zeichen` gelten nur für die Aufrufe
ohne Oberfläche. Die Oberfläche merkt
sich ihre eigene Auswahl (siehe „Gespeicherte Auswahl“).

## Aufbau der Oberfläche

Drei Reiter, umschaltbar mit der Maus oder mit F1 bis F3. Oben steht immer eine Kopfzeile, unten die Tastenbelegung.

```
 Sprachtest · Eden AI (EU) · Sprache: [Deutsch ▾] · Schlüssel: vorhanden
 ─ F1 Durchgang ─┬─ F2 Modelle ─┬─ F3 Verlauf ─────────────────────────────────
 …
 Strg+Q Beenden  F1 Durchgang  F2 Modelle  F3 Verlauf  F5 Start  F6 Aufnahme anhören  Esc Stopp  Strg+R Listen neu laden
```

Die Kopfzeile zeigt, ob `schluessel.txt` einen Schlüssel enthält („Schlüssel: vorhanden“ bzw. „fehlt (Strg+K)“).
Den Schlüssel selbst zeigt sie nie.

**Schlüssel eingeben:** Fehlt die Datei oder ist sie leer, öffnet sich beim Start ein Dialog, ebenso beim Start eines
Durchgangs ohne Schlüssel (nach dem Speichern läuft der Durchgang dann los) und jederzeit mit Strg+K.

- Das Feld zeigt nur Punkte. Strg+V und Rechtsklick holen die System-Zwischenablage (`wl-paste`, sonst `xsel` oder
  `xclip`), Strg+Umschalt+V (Einfügen des Terminals) geht auch. Leerzeichen und Zeilenumbrüche am Rand fallen weg.
- Enter oder „Speichern“ schreibt den Schlüssel nach `schluessel.txt` neben dem Programm, mit den Rechten 600 (nur der
  eigene Benutzer darf lesen). Kürzer als 20 Zeichen oder mit Leerzeichen darin lehnt der Dialog ab.
- Esc oder „Später“ schließt ohne Änderung. Die Modelllisten laden auch ohne Schlüssel.
- Ohne Oberfläche legt man die Datei selbst an, z. B. ohne Spur in der Shell-History:
  `read -rs k && printf '%s\n' "$k" > schluessel.txt && chmod 600 schluessel.txt && unset k`

### Reiter „Modelle“ (F2)

Drei Spalten nebeneinander. Jede Spalte hat oben ein Suchfeld. Getippter Text filtert die Liste sofort, angekreuzte
Einträge bleiben dabei angekreuzt, auch wenn sie gerade ausgeblendet sind. Über jeder Liste steht „3 von 224 angekreuzt“.

```
┌ Spracherkennung  Preis in ct je Minute ┐┌ Sprachmodell  Preis in $ je 1 Mio. Token, Eingabe / Ausgabe ┐┌ Sprachausgabe … ┐
│ Suche: ________                        ││ Suche: mistral_____             ☐ Spezialmodelle  ☐ nur ZDR ││ …               │
│   Modell                         Preis ││   Modell                ▼Datum  Index           Preis       ││                 │
│ ☑ whisper-large-v3-turbo          0,09 ││ ☑ mistral-large-4       10.2026  24       0,75 /  2,30      ││                 │
│ ☐ whisper-large-v3                0,28 ││ ☐ claude-sonnet-5-6     12.2026  59       2,20 / 11,00      ││                 │
│ ☐ mistral  zeitversetzt           0,33 ││ ☐ …                                                         ││                 │
│                                        ││─────────────────────────────────────────────────────────────││                 │
│                                        ││ mistral-large-4  ·  Zero Data Retention: ja, …              ││                 │
│                                        ││ Anbieter (Eden AI wählt): mistral 0,75 / 2,30 · …           ││                 │
│                                        ││ erschienen 06.10.2026 · Intelligence Index 24 · …           ││                 │
│                                        ││ (fest 6 Zeilen hoch)                                        ││                 │
└────────────────────────────────────────┘└─────────────────────────────────────────────────────────────┘└─────────────────┘
```

- **Bedienung:** Ein Klick markiert einen Eintrag, nur die **Leertaste** kreuzt ihn an oder ab (Enter auch nicht).
  Erklärungen stehen nicht als Text auf der Seite, sondern als Pop-up (Tooltip): am Häkchen „nur ZDR“ die Bedeutung der
  Farben und die Bedienung, am Titel „Spracherkennung“, welches Modell weiterrechnet und dass zeitversetzte Modelle die
  Aufnahme einen Tag bei Eden AI ablegen, an „Spezialmodelle“, was dazu zählt.
- **Spalten:** Der Name steht links, die Zahlen rechtsbündig, der Preis ganz rechts. Die Überschriften sind kurz
  („Datum“, „Index“, „Preis“), die Einheit des Preises steht einmal in der Titelzeile der Spalte. Überschriften stehen
  zeichengenau über ihren Werten. Ausnahme „Index“: Überschrift linksbündig, die (meist zweistelligen) Zahlen direkt
  darunter. Beim Preis der Sprachmodelle hat jede Zahl Platz für zwei Stellen vor dem Komma (` 0,75 /  2,30`), damit
  die Schrägstriche untereinander stehen; im Infokasten stehen die Preise ohne Auffüllung. Die **Farbe des Namens**
  zeigt die Zero Data Retention (siehe unten).
- **Sortieren:** Ein Klick auf eine Spaltenüberschrift sortiert die Liste danach, ein zweiter Klick dreht die Richtung
  um. ▲ oder ▼ an der Überschrift zeigt die Sortierung. Beim ersten Klick stehen bei Datum und Index die neuesten bzw.
  besten oben, beim Preis die billigsten, beim Namen A vor Z. Einträge ohne Wert stehen immer unten. Das gilt in allen
  vier Listen. Bei der Spracherkennung geht es mit dem obersten angekreuzten Modell weiter, also auch nach dem Sortieren
  mit dem, das oben steht.

- **Spracherkennung:** die Modelle von `/v3/audio/transcriptions/models` (derzeit zwei Whisper-Modelle bei OVHcloud)
  und die zeitversetzten Modelle `speech_to_text_async` aus `/v3/info` (derzeit 13: Mistral Voxtral, Gladia, Amazon,
  Microsoft, GreenPT, Gradium), mit Preis pro Minute. Zeitversetzte Modelle laufen in drei Schritten: Aufnahme
  hochladen (`/v3/upload`, Ablauf nach einem Tag), Auftrag anlegen (`/v3/universal-ai/async`), Ergebnis abfragen
  (jede Sekunde, höchstens 180 s). Sie stehen unter den Whisper-Modellen und sind mit „(zeitversetzt)“ markiert.
- **Sprachmodell:** alle Chat-Modelle von `/v3/models` (derzeit 224), **je Modell eine Zeile**, ohne Anbieter
  (z. B. `deepseek-v4.1-flash-1214`, nicht `tensorx/deepseek/deepseek-v4.1-flash-1214`). Aliasse wie
  `~claude-sonnet-latest` werden ausgeblendet. Pro Zeile: Name, Erscheinungsmonat, Intelligence Index, Preis für Eingabe
  und Ausgabe je 1 Mio. Token beim günstigsten erlaubten Anbieter. Unter der Liste stehen zum markierten Modell ZDR,
  alle Anbieter mit ihren Preisen, Erscheinungsdatum, Index, Denkstufen, ein angekündigtes Abschaltdatum
  (`retirement_date`, erst wenn alle Anbieter abschalten) und die Beschreibung von Eden AI. Der Kasten ist fest 6 Zeilen
  hoch, damit die Liste beim Blättern nicht springt. Die Suche findet auch Anbieternamen.
- **Anbieterwahl durch Eden AI:** Das Programm schickt den Modellnamen ohne Anbieter. Eden AI wählt bei jeder Anfrage
  einen Anbieter aus (bevorzugt günstige, gesunde und schnelle) und weicht bei einem Fehler von selbst auf den nächsten
  Anbieter desselben Modells aus. Abgerechnet wird zum Preis des Anbieters, der geantwortet hat. Mit dem Kopf
  `x-edenai-metadata: enabled` meldet Eden AI in `edenai_metadata.summary` („served=…“), wer geantwortet hat. Das steht
  in der Ergebnistabelle grau hinter dem Modell, im Verlauf (Spalte `anbieter`) und in dessen Einzelheiten
  („über tensorx“). Ohne Oberfläche: „Antwort: … (über …)“.
- **ZDR bei Sprachmodellen:** Ein Modell gilt als ZDR (grün), wenn mindestens ein Anbieter ZDR zusagt. Dann schickt das
  Programm immer `"routing": {"zero_data_retention": true}` mit, Eden AI nimmt also nur diese Anbieter, und speichert
  laut Eden AI auch selbst nichts. Anbieter ohne ZDR stehen im Infokasten durchgestrichen mit „(ohne ZDR, gesperrt)“.
  Rot heißt: kein Anbieter mit ZDR; gelb: keine Angabe.
- **Alte Auswahl:** Gespeicherte Namen mit Anbieter (z. B. `mistral/mistral-small-2603` aus `auswahl.json` oder bei
  `--chat`) werden dem Modell zugeordnet.
- **Standardmodell** (ohne `auswahl.json` und bei `--chat`): `mistral-5-nano`. Es hat in beiden Testaufgaben
  (Volumenintegral zur Masse einer Kugel, Abbildung mit zwei Sammellinsen) jedes Mal richtig gerechnet, antwortet in
  2 bis 3 s und kostet etwa 0,01 ct je Antwort. Es denkt immer (Stufen niedrig, hoch, höchste).
- **Rabatte:** Gibt Eden AI einen Rabatt an (`discount`, regulärer Preis in `list_pricing`, Ende in `discount_ends_at`),
  ist der Preis in der Liste der Rabattpreis. Grau hinter dem Namen steht „50 % Rabatt“, im Infokasten der reguläre
  Preis und das Ende des Rabatts, sofern bekannt. Stand 28.12.2026 (ohne Enddatum): Mistral 5 Nano und Flash sowie
  Gemini 3.6 bis 3.8 Flash, jeweils 50 %. Mistral 5 Nano kostet regulär 0,09 / 0,26 $ statt 0,05 / 0,13 $.
- **Spezialmodelle** sind ausgeblendet, bis das Häkchen „Spezialmodelle“ gesetzt ist: Modelle, die laut Eden AI Bilder
  ausgeben (`output_modalities` nicht nur `text`, z. B. „Nano Banana“ und die `…-image`-Modelle von Gemini), und reine
  Programmiermodelle (Name mit `codestral`, `devstral`, `coder`, `code`, `vibe-cli`, `fim`). Derzeit 6 und 18 Stück.
  Angekreuzte Spezialmodelle bleiben sichtbar. In der Liste steht „Bilder“ oder „Programmieren“ grau hinter dem Namen.
- **Erscheinungsdatum und Index** kommen nicht von Eden AI (dessen `created` ist der Tag der Aufnahme bei Eden AI, nicht
  das Erscheinungsdatum), sondern aus der frei abrufbaren Modellliste von OpenRouter (`openrouter.ai/api/v1/models`,
  ohne Schlüssel, einmal am Tag mit den übrigen Listen geladen). Der Index ist der „Intelligence Index“ von Artificial
  Analysis, ein Gesamtwert aus vielen Tests; es gibt ihn nur für einen Teil der Modelle. Zugeordnet wird über die
  Hugging-Face-ID oder den Modellnamen. Fehlt ein Modell bei OpenRouter, gilt ein Datum im Namen (`mistral-large-2402`
  = 02.2024). Ist OpenRouter nicht erreichbar, bleiben die Spalten leer.
- **Sprachausgabe:** oben die TTS-Modelle von `/v3/info` (derzeit zehn), darunter die Stimmen aller angekreuzten Modelle
  von `/v3/info/audio/tts/voices`. Angekreuzt werden **Stimmen**, nicht Modelle. Ein Modell ohne Stimmenliste (z. B.
  `ovhcloud/nvr-tts-de-de`) erscheint dort als eine Zeile „(Standardstimme)“.
- **Stimmenfilter:** Auswahlfeld mit den Sprachen, die in den Stimmen vorkommen, z. B. `de-*` (alle deutschen),
  `de-DE`, `de-AT`, `de-CH`, `en-*`, `en-GB`, … und „alle“. Voreingestellt ist die Gesprächssprache mit allen
  Dialekten (`de-*`). Pro Stimme: Name, Modell, Sprache, m/w.
- **Mehrsprachige Stimmen** (vor allem Microsofts „Multilingual“ und „Dragon“, rund 390 Stücke) geben fast jede Sprache
  an und würden jeden Filter überschwemmen. Sie sind ausgeblendet, bis das Häkchen „mehrsprachige“ gesetzt ist. Im
  Sprachfilter zählen sie nur mit ihrer ersten Sprache.
- **Zero Data Retention (ZDR):** In allen vier Listen ist der Name grün (ZDR), rot (keine ZDR) oder gelb (Eden AI macht
  keine Angabe). Die Angabe kommt aus dem Feld `zero_data_retention` von Eden AI: bei Sprachmodellen
  und Whisper je Anbieter, bei zeitversetzter Erkennung und Sprachausgabe aus `/v3/info`. Eine Stimme hat die ZDR ihres
  TTS-Modells. Das Häkchen „nur ZDR“ steht in der Spalte Sprachmodell und gilt **nur für die Sprachmodelle**: Es blendet
  Sprachmodelle ohne bestätigte ZDR aus. Spracherkennung, Sprachausgabe und Stimmen bleiben vollständig, dort zeigt nur
  die Farbe die ZDR. Schon angekreuzte Sprachmodelle ohne ZDR bleiben sichtbar, damit man sie abwählen kann. Der Reiter
  „Durchgang“ nennt alles ohne ZDR, was im Einsatz ist („Ohne bestätigte Zero Data Retention: gradium“), rot, wenn das
  Häkchen gesetzt ist und ein Sprachmodell darunter ist, sonst gelb.
- Zeitversetzte Erkennung lädt die Aufnahme bei Eden AI hoch. Sie liegt dort einen Tag (`expires_in_days` = 1, der
  kleinste Wert) und lässt sich nicht vorher löschen (`DELETE /v3/upload/…` gibt 405). Das gilt auch bei Modellen mit ZDR.
  Lehnt Eden AI die Frist ab, wird gar nicht hochgeladen (kein zweiter Versuch ohne Frist, sonst läge die Aufnahme
  30 Tage dort); die Zeile dieses Modells zeigt dann den Fehler.
- Ohne Häkchen in einer Spalte lässt sich kein Durchgang starten, der diese Stufe braucht. Der Reiter „Durchgang“ sagt
  dann, was fehlt.
- Die Listen kommen ohne Schlüssel und ohne Kosten von Eden AI. Das Programm speichert sie in `modelle_cache.json` neben
  dem Skript. Beim Start wird der Speicher benutzt, wenn er jünger als ein Tag ist und zur Programmversion passt, sonst
  neu geladen. Strg+R lädt sofort
  neu. Ist Eden AI nicht erreichbar, wird der alte Speicher benutzt und die Kopfzeile sagt „Modelllisten vom …“.

### Gesprächssprache

Auswahlfeld in der Kopfzeile, derzeit mit: Deutsch, Englisch, Französisch, Spanisch, Italienisch, Niederländisch,
Polnisch, Türkisch. Die Sprache wirkt an drei Stellen:

- Spracherkennung: Parameter `language` (z. B. `de`, `en`).
- Sprachmodell: Die Systemanweisung verlangt Antworten in dieser Sprache.
- Stimmen: Der Stimmenfilter springt auf diese Sprache (`en-*` usw.). Angekreuzte Stimmen anderer Sprachen bleiben
  angekreuzt, der Reiter „Durchgang“ weist aber darauf hin („Daniel spricht de-DE, Gesprächssprache ist Englisch“).

### Reiter „Durchgang“ (F1)

```
 [Wie spät ist es in Tokio?_____________________________________________]  [● Aufnahme]  [▶ Anhören]
 ☑ Erkennen → ☑ Denken [mittel ▾] → ☑ Sprechen           ☑ Einheiten ausschreiben  ☐ automatisch abspielen
 Erkennen mit 1 Modell → Denken mit 3 Sprachmodellen → Sprechen mit 2 Stimmen = 6 Tondateien

 ✓ whisper-large-v3-turbo  0,8 s  0,0012 ct  Wie spät ist es in Tokio?
 Erkannt (whisper-large-v3-turbo): Wie spät ist es in Tokio?
 ┌──────────────────────────────┬──────────┬───────┬────────────┬──────────────────────────────────────┐
 │ Sprachmodell                 │ Stimme   │ Dauer │ Kosten     │ Antwort                              │
 ├──────────────────────────────┼──────────┼───────┼────────────┼──────────────────────────────────────┤
 │ mistral-small-2603  mistral  │ Daniel   │ 1,9 s │ 0,0213 ct  │ In Tokio ist es gerade …             │
 │ …                            │          │       │            │                                      │
 └──────────────────────────────┴──────────┴───────┴────────────┴──────────────────────────────────────┘
```

Unter der Tabelle steht die vollständige Antwort der markierten Zeile. Die Spalte „Eingabe“ zeigt den getippten oder
erkannten Text. Ein Klick auf „Eingabe“, „Antwort“ oder die Antwort unter der Tabelle holt den Text ins Textfeld, ein
Klick auf die übrigen Spalten (oder Enter) spielt den Ton ab.

**Stufen.** Drei Häkchen legen fest, welche Stufen laufen. Sie werden gespeichert.

| Erkennen | Denken | Sprechen | Ablauf |
|---|---|---|---|
| ☑ | ☑ | ☑ | Aufnahme → Text → Antwort → Ton |
| ☑ | ☐ | ☐ | nur Spracherkennung, z. B. um mehrere STT-Modelle zu vergleichen |
| ☑ | ☑ | ☐ | Antwort als Text, ohne Ton |
| ☑ | ☐ | ☑ | der erkannte Text wird vorgelesen |
| ☐ | ☑ | ☑ | Text aus dem Feld → Antwort → Ton |
| ☐ | ☑ | ☐ | Text aus dem Feld → Antwort als Text |
| ☐ | ☐ | ☑ | Text aus dem Feld wird vorgelesen (gleicher Satz an mehrere Stimmen) |

- **Start** (Knopf, Enter im Textfeld oder F5): Mit „Erkennen“ startet und beendet er die Aufnahme über das Mikrofon
  (der Knopf wird rot und zeigt die Sekunden), danach läuft der Durchgang von selbst los. Ohne „Erkennen“ nimmt er den
  Text aus dem Feld.
- **▶ Anhören** (oder F6, auch beim Tippen) spielt die eigene Aufnahme des Durchgangs ab, der auf der
  ersten Seite steht. Ältere Aufnahmen hört man im Verlauf. Im Reiter Verlauf spielt F6 die Aufnahme des markierten Eintrags.
- **Beispieltext:** Im Textfeld steht grau der zuletzt verwendete Text (beim Start der jüngste aus dem Verlauf, sonst
  „Wie heiß ist die Sonne?“). Start schickt ihn unverändert. Ein Klick ins Feld oder Lostippen ersetzt ihn,
  Pfeiltasten, Pos1, Ende oder Rücktaste machen ihn zu normalem Text, der sich bearbeiten lässt.
- **Der erkannte Text landet im Textfeld.** Dort lässt er sich bearbeiten und ohne „Erkennen“ beliebig oft weiterschicken,
  z. B. nur an die Sprachausgabe.
- Während ein Durchgang läuft, bleibt die Oberfläche bedienbar. Jede Zeile der Tabelle erscheint, sobald ihr Ergebnis da
  ist; noch offene Zeilen zeigen „läuft …“. Esc verwirft eine laufende Aufnahme, stoppt das Abspielen oder bricht den
  Durchgang nach dem laufenden Aufruf ab.
- **Einheiten ausschreiben** (voreingestellt an, nur mit „Denken“): Das Sprachmodell schreibt Einheiten, Hochzahlen,
  Formelzeichen und griechische Buchstaben in Worten („5 Milliampere“, „1,49 mal zehn hoch vierundzwanzig
  Kilogramm“). Zahlen bleiben immer Ziffern: Die lesen die Stimmen richtig, und es spart Zeichen und damit Kosten.
  Ohne Haken bleibt die übliche Schreibweise („5 mA“, „1,49 · 10²⁴ kg“). Ohne Oberfläche: `--einheiten-als-zeichen`.
- **automatisch abspielen** (voreingestellt aus): spielt nach dem Durchgang alle Tondateien nacheinander ab. Sonst spielt man mit
  Enter (eine Zeile) oder der Leertaste (alle nacheinander) in der Tabelle.
- **Wiederholungsschleifen:** Whisper (vor allem `whisper-large-v3-turbo`) verhakt sich manchmal, z. B. bei
  Zungenbrechern („frisch frisch frisch …“). Das Programm kürzt die Schleife auf „frisch …“ und markiert das Ergebnis
  mit ⚠. Weiter geht es dann mit dem ersten angekreuzten Modell, das sich nicht verhakt hat.
- Die Ergebnistabelle erscheint erst, wenn ein Durchgang Zeilen hat (also nicht bei „nur Erkennen“).
- Fehler (Fehler 451, keine Verbindung, nichts verstanden) betreffen nur die eine Zeile. Sie zeigt dann die Meldung in
  Rot, die übrigen Zeilen laufen weiter. Scheitert eine Stimme, lesen die anderen Stimmen dieselbe Antwort trotzdem
  vor. Scheitert die Antwort des Sprachmodells, sind alle Zeilen dieses Modells betroffen.

### Vergleichsregeln

| Stufe | Bei mehreren Häkchen |
|---|---|
| Spracherkennung | Alle erkennen dieselbe Aufnahme. Die Ergebnisse stehen untereinander über der Tabelle, mit Dauer und Kosten. Weiter geht es mit dem Text des **ersten** angekreuzten Modells. |
| Sprachmodell | Alle beantworten dieselbe Frage. |
| Sprachausgabe | Jede Antwort wird von jeder angekreuzten Stimme vorgelesen (Sprachmodelle × Stimmen). |

Ab mehr als 12 Zeilen fragt das Programm vor dem Start nach („20 Tondateien erzeugen?“).

**Denkaufwand.** Das Auswahlfeld hinter „Denken“ hat vier Stufen: „so wenig wie möglich“ (voreingestellt), „niedrig“,
„mittel“ und „hoch“. Es wird gespeichert und ist ohne „Denken“ ausgegraut.

- Jedes angekreuzte Modell bekommt die nächstliegende Stufe, die es laut Modellliste kann (`reasoning.supported_efforts`,
  z. B. `none`, `low`, `medium`, `high`). „So wenig wie möglich“ ist die kleinste angebotene Stufe, oft `none`.
  Beispiel: Mistral Large 4 kann `low`, `medium` und `high`, bei „so wenig wie möglich“ bekommt es also `low`.
- Modelle ohne einstellbares Denken (z. B. `mistral-small-latest`) bekommen kein `reasoning_effort`.
- Die Grenze „höchstens zwei kurze Sätze“ gilt nur für die sichtbare Antwort. Gedacht wird davor, intern, und das wird
  nicht vorgelesen. Denk-Token kosten aber wie Ausgabe-Token.
- `max_tokens` wächst mit der Stufe, damit nach dem Denken Platz für die Antwort bleibt: 400 ohne Denken, 2000 bei
  `minimal`/`low`, 4000 bei `medium`, 8000 bei `high`.
- Die tatsächlich benutzte Stufe steht im Verlauf (Spalte `denken`) und in dessen Einzelheiten.
- Ohne Oberfläche: `--denken low|medium|high`.

### Reiter „Verlauf“ (F3)

```
 Suche: ______________
 Zeit          Stufen  Erkennung        Sprachmodell                Sprachausgabe           Dauer  Kosten     Frage bzw. Text
 28.12. 14:30  E D S   whisper-large-v3 mistral-small-2603  mistral   Daniel  amazon/neural   1,9 s  0,0213 ct  Wie heiß ist …
      〃       E D S   whisper-large-v3 claude-sonnet-5-6  vertex     Daniel  amazon/neural   3,4 s  0,1840 ct  Wie heiß ist …
 28.12. 14:12  – – S   –                –                           Malte  gradium          0,9 s  0,0500 ct  Das Steak ist …
 Frage:   Wie heiß ist die Sonne?
 Antwort: Die Oberfläche der Sonne ist etwa fünftausendfünfhundert Grad heiß.
 Modelle: whisper-large-v3-turbo · mistral-small-2603 über mistral · amazon/neural (Daniel) · 1,9 s · 0,0213 ct
```

- Ältestes oben, Neuestes unten (dort steht beim Öffnen der Cursor). Zeilen aus demselben Vergleich stehen zusammen, die Zeit nur in der ersten.
- Das Suchfeld filtert über alle Spalten (Frage, Antwort, Modell, Stimme).
- Unter der Tabelle steht der vollständige Eintrag der markierten Zeile.
- Ein Klick auf „Frage:“ oder „Antwort:“ in den Einzelheiten holt den Text ins Textfeld auf F1 (wie `n`).
- Enter spielt die Antwort, F6 die eigene Aufnahme. Das kostet nichts. Fehlt eine Datei, steht das in der Statuszeile.
- `n` übernimmt die Frage des Eintrags ins Feld auf dem Reiter „Durchgang“, um sie mit anderen Modellen neu zu stellen.

## Gespeicherte Auswahl

Die Häkchen, die Gesprächssprache, der Stimmenfilter, „mehrsprachige“, „nur ZDR“, „Spezialmodelle“,
die drei Stufen, der Denkaufwand, „Einheiten ausschreiben“ und „automatisch abspielen“ stehen
in `auswahl.json` neben dem Skript. Sie werden
bei jeder Änderung gespeichert und beim nächsten Start wiederhergestellt. Fehlt die Datei, gilt die Auswahl von
Version 1: whisper-large-v3-turbo, mistral-5-nano (früher mistral-small-2603), amazon/neural mit Daniel, Deutsch.

## Dateien in `ausgabe/`

Jeder Durchgang erhält einen Zeitstempel, z. B. `2026-12-28_14-30-05`. Gibt es ihn schon, wird `-2`, `-3` usw. angehängt.

- `2026-12-28_14-30-05_aufnahme.wav`: bei Aufnahmen. Bei `--datei` wird die Datei hierher kopiert.
- `2026-12-28_14-30-05_antwort.mp3`: bei nur einer Tondatei, wie in Version 1.
- `2026-12-28_14-30-05_01_antwort.mp3`, `…_02_antwort.mp3`, …: bei einem Vergleich, eine Nummer pro Tabellenzeile.

Endung je nach TTS-Modell. Vorhandene Dateien werden nie überschrieben oder gelöscht. Die drei alten Dateien aus der
Zeit vor Version 1 bleiben liegen, tauchen aber nicht im Verlauf auf.

## Verlauf `ausgabe/verlauf.txt`

Eine Zeile pro **Tondatei**, Spalten durch Tabulator getrennt, UTF-8, erste Zeile mit den Spaltennamen. Neu gegenüber
Version 1 sind die Spalten `gruppe` und `sprache`. Das Programm liest die Spalten über ihre Namen, deshalb bleiben
Einträge aus Version 1 lesbar (dort sind die neuen Spalten leer). Kommt eine neue Spalte hinzu, schreibt das Programm die
Kopfzeile neu und ergänzt die alten Zeilen um leere Felder.

| Spalte | Inhalt | Beispiel |
|---|---|---|
| `zeit` | Zeitstempel mit Nummer = Namensanfang der Tondatei | `2026-12-28_14-30-05_01` |
| `gruppe` | Zeitstempel des Durchgangs, gleich für alle Zeilen eines Vergleichs | `2026-12-28_14-30-05` |
| `art` | Eingabe: `mikrofon`, `datei` oder `text` (ältere Einträge auch `vorlesen`) | `text` |
| `stufen` | gelaufene Stufen, z. B. `erkennen,denken,sprechen` (fehlt bei älteren Einträgen, wird dann erschlossen) | `sprechen` |
| `sprache` | Gesprächssprache | `de` |
| `frage` | erkannter oder getippter Text | `Wie heiß ist die Sonne?` |
| `antwort` | vorgelesener Text | `Die Oberfläche hat etwa …` |
| `aufnahme` | Dateiname der Aufnahme oder leer | `2026-12-28_14-30-05_aufnahme.wav` |
| `ton` | Dateiname der Antwort, leer ohne Sprechen | `2026-12-28_14-30-05_01_antwort.mp3` |
| `stt`, `chat`, `tts`, `stimme` | verwendete Modelle, nicht benutzte leer | `amazon/neural` |
| `denken` | benutzter Denkaufwand (`reasoning_effort`), leer ohne | `medium` |
| `anbieter` | wer laut Eden AI geantwortet hat; `chat` ist seit Version 5 der Modellname ohne Anbieter (ältere Einträge mit) | `tensorx/deepseek/deepseek-v4.1-flash-1214` |
| `dauer` | Dauer dieser Zeile in Sekunden (Erkennung + Antwort + Sprechen) | `3,4` |
| `kosten` | Kosten dieser Zeile in Cent oder leer, wenn unbekannt | `0,0213` |

- Bei einem Vergleich zählen Erkennung und Antwort in jeder Zeile mit, die sie benutzt. Die Summe aller Zeilen ist
  deshalb größer als die echten Kosten. Die echten Gesamtkosten stehen im Reiter „Durchgang“ unter der Tabelle.
- Ergebnisse der weiteren Spracherkennungs-Modelle (nicht das erste) kommen als Zeilen ohne Ton in den Verlauf, damit der
  Vergleich der Erkennung erhalten bleibt. Im Reiter „Verlauf“ zeigen sie „kein Ton“.
- Zeilen mit Fehler werden nicht eingetragen. Tabulatoren und Zeilenumbrüche im Text werden zu Leerzeichen.

## Nicht vorgesehen

- Löschen von Einträgen aus dem Verlauf
- Das Textmenü aus Version 1 (fällt weg)

## README

Das README ist bewusst kurz und allgemein gehalten: was das Programm macht, Installation, Schlüssel, Start, die drei
Reiter in je einem Satz, Datenschutz und Lizenz. Alle Einzelheiten (Modelle, Stimmen, Regeln) stehen hier.
Das Bild `Grafiken/oberflaeche.png` zeigt den Reiter „Modelle“. `python3 Grafiken/bildschirmfoto.py` erzeugt es neu,
mit echten Modelllisten, aber ohne Schlüssel und ohne eigene Auswahl oder Verlauf.

## Anhang: Stimmen

Fehler 451 heißt: Dieses Modell gibt es nicht in der EU.

### Getestete Stimmen (23.12.2026)

| `--tts` | `--stimme` | Dauer | Preis pro 1000 Zeichen | Eindruck |
|---|---|---|---|---|
| `amazon/neural` | Daniel | 0,8 s | 0,016 $ | sehr gut, wie ein Hörbuch (Standard) |
| `mistral/voxtral-mini-tts-3` | Heidi | – | 0,014 $ | ganz gut |
| `gradium` | Malte | 2,6 s | 0,058 $ | freundlich, klar, laut |
| `microsoft/neural` | de-DE-Klaus:MAI-Voice-2.1 | 1,5 s | 0,016 $ | schauspielerisch, belehrend |
| `ovhcloud/nvr-tts-de-de` | – | 0,7 s | kostenlos | hakelig |

Für lustige Projekte, alle von `gradium`: Krakenbart, Grummbart und Donnerkiel (Schweizer Dialekt),
Knorrgund und Sturmhilde (starker Schweizer Dialekt).

#### Schweizer Dialekt ausprobieren

Zuerst die Schlüsseldatei anlegen (siehe oben). Eine einzelne Stimme:

```
python3 sprachtest.py --vorlesen "Das Steak ist fertig!" --tts gradium --stimme Knorrgund
```

Alle fünf nacheinander, zusammen etwa 2 ct:

```
T="Das Steak ist fertig! Hol es vom Feuer, bevor es zu Kohle wird."
for S in Krakenbart Grummbart Donnerkiel Knorrgund Sturmhilde; do
  echo "=== $S"
  python3 sprachtest.py --vorlesen "$T" --tts gradium --stimme "$S"
done
```

Als Gesprächspartner mit Mikrofon:

```
python3 sprachtest.py --mikrofon --tts gradium --stimme Krakenbart
```

### Alle deutschen Stimmen

Stand 23.12.2026, EU-Endpunkt. Den Namen bei `--stimme` angeben, den Anbieter bei `--tts`.

| `--tts` | männlich | weiblich |
|---|---|---|
| `gradium` | Brummgrod, Donnerkiel, Enterhaken, Fafnir, Faustus, Grimmwurm, Grummbart, Grumpold, Henrik, Jörmungand, Klingsor, Krakenbart, Malagis, Malte, Nebelhart, Nidhögg, Poltrum, Sturmbart | Alruna, Aschengrimm, Brummhild, Fafnira, Grobhilde, Imke, Knorrgund, Merle, Morgause, Nebelzahn, Polterhild, Runhilde, Salzbart, Sturmgret, Sturmhilde, Sturmkrähe, Tarasca, Valerie, Veleda |
| `amazon/neural` | Daniel | Hannah, Sabrina, Vicki |
| `amazon/standard` | Hans | Marlene, Vicki |
| `mistral/voxtral-mini-tts-3` | – | Heidi |
| `ovhcloud/nvr-tts-de-de` | German-DE-Male-1 | – |

Bei Microsoft gibt man am besten die vollständige Kennung an (`de-AT` Österreich, `de-CH` Schweiz):

`microsoft/neural`:

```
de-AT-Ingrid:DragonLatestNeural
de-AT-IngridNeural
de-AT-JonasNeural
de-CH-JanNeural
de-CH-Leni:DragonLatestNeural
de-CH-LeniNeural
de-DE-AmalaNeural
de-DE-BerndNeural
de-DE-ChristophNeural
de-DE-ConradNeural
de-DE-ElkeNeural
de-DE-FlorianMultilingualNeural
de-DE-GiselaNeural
de-DE-Grant:MAI-Voice-2.1
de-DE-Grant:MAI-Voice-2.1-Flash
de-DE-Harper:MAI-Voice-2.1
de-DE-Harper:MAI-Voice-2.1-Flash
de-DE-KasperNeural
de-DE-KatjaNeural
de-DE-KillianNeural
de-DE-KlarissaNeural
de-DE-Klaus:MAI-Voice-2
de-DE-Klaus:MAI-Voice-2-Flash
de-DE-Klaus:MAI-Voice-2.1
de-DE-Klaus:MAI-Voice-2.1-Flash
de-DE-KlausNeural
de-DE-LouisaNeural
de-DE-MajaNeural
de-DE-Mia:MAI-Voice-2
de-DE-Mia:MAI-Voice-2-Flash
de-DE-Mia:MAI-Voice-2.1
de-DE-Mia:MAI-Voice-2.1-Flash
de-DE-RalfNeural
de-DE-Seraphina:DragonLatestNeural
de-DE-SeraphinaMultilingualNeural
de-DE-TanjaNeural
```

`microsoft/neural-hd`:

```
de-DE-Florian:DragonHDLatestNeural
de-DE-Seraphina:DragonHDLatestNeural
```

Weitere mehrsprachige Stimmen, die auch Deutsch können, und den aktuellen Stand zeigt:

```
python3 sprachtest.py --stimmen --tts microsoft/neural
```

