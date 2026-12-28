# Sprachassistent-Prüfstand

Ein Prüfstand am Laptop für einen Sprachassistenten, der später auf einem ESP32-S3 laufen soll. Er spielt die ganze
Kette durch: **Mikrofon → Spracherkennung → Sprachmodell → Sprachausgabe**. Alles läuft über den EU-Endpunkt von
[Eden AI](https://www.edenai.co) (`api.eu.edenai.run`), für jede Stufe stehen Dauer und Kosten da.

- Vollbild-Oberfläche im Terminal (Textual) mit drei Reitern: Durchgang, Modelle, Verlauf
- mehrere Modelle und Stimmen ankreuzen und mit derselben Frage vergleichen
- jede Stufe einzeln zuschaltbar, z. B. nur Sprachausgabe mit einem festen Text
- Zero Data Retention je Modell sichtbar, auf Wunsch nur Sprachmodelle mit ZDR
- Erscheinungsdatum und Intelligence Index der Sprachmodelle (von OpenRouter), Sortieren per Klick
- alle Ausgaben mit Verlauf zum Nachhören, nichts wird überschrieben

Voreingestellt sind:

| Stufe | Modell | Betreiber |
|---|---|---|
| Erkennen | Whisper Large v3 Turbo | OVHcloud |
| Denken | Mistral 5 Nano | Mistral |
| Sprechen | Amazon Polly Neural, Stimme „Daniel“ | Amazon (in der EU) |

Die ausführliche Beschreibung steht in [SPEZIFIKATION.md](SPEZIFIKATION.md).

## Voraussetzungen

- Linux mit ALSA (`arecord` und `aplay` aus dem Paket `alsa-utils`) und `ffmpeg`. Entwickelt unter Fedora.
- Python 3.10 oder neuer (getestet mit 3.14)
- ein Konto bei Eden AI mit API-Schlüssel. Die Modelllisten lädt das Programm auch ohne Schlüssel.

## Installation

```
git clone https://github.com/Tasm-Devil/sprachassistent-pruefstand.git
cd sprachassistent-pruefstand
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Unter Fedora gehen die Pakete auch ohne virtuelle Umgebung:

```
sudo dnf install python3-requests python3-textual alsa-utils ffmpeg-free
```

## Schlüssel setzen

Das Skript liest den Schlüssel aus `testkey.txt` im selben Ordner (nur der Schlüssel, eine Zeile).
Die Datei steht in `.gitignore` und landet nie im Repository. Anlegen, ohne dass der Schlüssel in der
Shell-History landet:

```
read -rs k && printf '%s\n' "$k" > testkey.txt && chmod 600 testkey.txt && unset k
```

## Benutzen

```
python3 sprachtest.py                              # Vollbild-Oberfläche
python3 sprachtest.py --mikrofon                   # ein Durchgang mit dem Mikrofon, ohne Oberfläche
python3 sprachtest.py --text "Wie heiß ist die Sonne?"
python3 sprachtest.py --vorlesen "Das Steak ist fertig."   # nur Stimme testen
python3 sprachtest.py --stimmen --sprache en       # Stimmen eines TTS-Modells auflisten (ohne Schlüssel)
```

In der Oberfläche:

- **F2 Modelle:** Spracherkennung, Sprachmodelle und Stimmen ankreuzen: Klick markiert, die Leertaste kreuzt an.
  Jede Spalte hat ein Suchfeld. Bei den Stimmen filtert ein Auswahlfeld nach Sprache und Dialekt (`de-*`, `de-AT`,
  `de-CH`, …). Die Farbe des Namens zeigt, ob der Anbieter Zero Data Retention zusagt (grün ja, rot nein, gelb keine
  Angabe). Das Häkchen „nur ZDR“ in der Spalte Sprachmodell blendet Sprachmodelle ohne ZDR aus, die anderen Spalten
  bleiben vollständig. Erklärungen erscheinen als Pop-up, wenn die Maus auf dem Häkchen bzw. dem Spaltentitel steht.
  Bei den Sprachmodellen steht
  je Modell nur eine Zeile: Den Anbieter wählt Eden AI bei jeder Anfrage selbst und weicht bei Fehlern auf einen anderen
  aus (bei ZDR-Modellen nur auf Anbieter mit ZDR). Dazu Erscheinungsmonat und Intelligence Index (beides von OpenRouter),
  unter der Liste alle Anbieter mit Preis, Beschreibung und ein
  angekündigtes Abschaltdatum des markierten Modells. Ein Klick auf eine Spaltenüberschrift sortiert danach.
  Bilderzeuger (Nano Banana) und reine Programmiermodelle erscheinen erst mit dem Häkchen „Spezialmodelle“.
  Rabatte stehen grau hinter dem Namen („50 % Rabatt“), der reguläre Preis im Infokasten. Standardmodell ist
  `mistral-5-nano` (derzeit 50 % Rabatt, regulär 0,09 / 0,26 $ je 1 Mio. Token).
- **F1 Durchgang:** Mit den Häkchen Erkennen → Denken → Sprechen wählt man, welche Stufen laufen. Start (Enter oder F5)
  nimmt mit „Erkennen“ über das Mikrofon auf, sonst nimmt er den Text aus dem Feld. Im Feld steht grau der zuletzt verwendete Text: Start schickt ihn
  noch einmal, Klicken oder Tippen ersetzt ihn, Pfeiltasten machen ihn bearbeitbar. Der erkannte Text landet im Feld
  und lässt sich ohne „Erkennen“ erneut schicken, z. B. nur an die Sprachausgabe. Sind mehrere Modelle angekreuzt,
  beantworten alle dieselbe Frage, und jede Antwort wird von jeder angekreuzten Stimme vorgelesen. Enter in der Tabelle
  spielt eine Zeile ab, die Leertaste alle nacheinander. Automatisch abgespielt wird nur mit „automatisch abspielen“, dann alle Töne nacheinander.
  Das Auswahlfeld hinter „Denken“ stellt den Denkaufwand ein (so wenig wie möglich, niedrig, mittel, hoch), für
  Rechenaufgaben lohnt „mittel“. „Einheiten ausschreiben“ lässt das Sprachmodell Einheiten und Hochzahlen in Worten schreiben (Milliampere, zehn
  hoch vierundzwanzig), Zahlen bleiben Ziffern. Die eigene Aufnahme hört man mit
  „▶ Anhören“ oder F6.
- **F3 Verlauf:** alte Ausgaben suchen und anhören, `n` stellt eine alte Frage neu.
- Oben rechts wählt man die Gesprächssprache. Esc stoppt Abspielen, Aufnahme oder Durchgang, Strg+Q beendet.

Die Auswahl bleibt in `auswahl.json` gespeichert, die Modelllisten einen Tag lang in `modelle_cache.json`. Beide
entstehen beim ersten Start und stehen in `.gitignore`.

Ohne Oberfläche wählt man die Modelle mit `--stt`, `--chat`, `--tts`, `--stimme` und `--sprache`, zum Beispiel:

```
python3 sprachtest.py --vorlesen "Hallo!" --tts ovhcloud/nvr-tts-de-de
python3 sprachtest.py --datei ausgabe/aufnahme.wav --stt audio/speech_to_text_async/mistral
```

Fehler 451 heißt: Dieses Modell gibt es nicht in der EU.

## Alte Ausgaben

Jeder Durchgang legt seine Dateien mit Zeitstempel in `ausgabe/` ab, bei einem Vergleich mit Nummer
(`2026-12-28_14-30-05_01_antwort.mp3`), und trägt sich in `ausgabe/verlauf.txt` ein (Tabulator-getrennt, lässt sich
auch in LibreOffice Calc öffnen). Nichts wird überschrieben oder automatisch gelöscht. Einzelheiten stehen in
`SPEZIFIKATION.md`.

Der Ordner enthält deine eigenen Sprachaufnahmen und steht deshalb in `.gitignore`.

## Datenschutz

- Aufnahmen und Fragen gehen an Eden AI und den jeweiligen Anbieter des Modells. Grün markierte Modelle sagen Zero
  Data Retention zu, bei Sprachmodellen schickt das Programm dann `"routing": {"zero_data_retention": true}` mit.
- Zeitversetzte Spracherkennung lädt die Aufnahme hoch, sie liegt einen Tag bei Eden AI.
- Die Modellliste von OpenRouter wird ohne Schlüssel und ohne eigene Daten abgerufen.

## Getestete Stimmen (23.12.2026)

| `--tts` | `--stimme` | Dauer | Preis pro 1000 Zeichen | Eindruck |
|---|---|---|---|---|
| `amazon/neural` | Daniel | 0,8 s | 0,016 $ | sehr gut, wie ein Hörbuch (Standard) |
| `mistral/voxtral-mini-tts-3` | Heidi | – | 0,014 $ | ganz gut |
| `gradium` | Malte | 2,6 s | 0,058 $ | freundlich, klar, laut |
| `microsoft/neural` | de-DE-Klaus:MAI-Voice-2.1 | 1,5 s | 0,016 $ | schauspielerisch, belehrend |
| `ovhcloud/nvr-tts-de-de` | – | 0,7 s | kostenlos | hakelig |

Für lustige Projekte, alle von `gradium`: Krakenbart, Grummbart und Donnerkiel (Schweizer Dialekt),
Knorrgund und Sturmhilde (starker Schweizer Dialekt).

### Schweizer Dialekt ausprobieren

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
python3 sprachtest.py --tts gradium --stimme Krakenbart
```

## Alle deutschen Stimmen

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

## Lizenz

MIT, siehe [LICENSE](LICENSE).
