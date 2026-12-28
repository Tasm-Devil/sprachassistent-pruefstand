# Sprachassistent-Prüfstand

Ein Werkzeug fürs Terminal, um Sprachassistenten auszuprobieren und zu vergleichen. Es spielt die ganze Kette durch:
**Mikrofon → Spracherkennung → Sprachmodell → Sprachausgabe**. Die Modelle kommen über
[Eden AI](https://www.edenai.co) (EU-Endpunkt), und für jeden Schritt zeigt das Programm Dauer und Kosten an.

- Modelle und Stimmen aus Listen ankreuzen und mit derselben Frage vergleichen
- jeden Schritt einzeln zuschalten, z. B. nur einen Text vorlesen lassen
- sehen, welche Anbieter nichts speichern (Zero Data Retention)
- alle Ergebnisse später nachhören

## Voraussetzungen

- Linux mit `arecord` und `aplay` (Paket `alsa-utils`) und `ffmpeg`
- Python 3.10 oder neuer
- ein API-Schlüssel von Eden AI

## Installation

```
git clone https://github.com/Tasm-Devil/sprachassistent-pruefstand.git
cd sprachassistent-pruefstand
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Den Schlüssel legt man in die Datei `testkey.txt` im Programmordner. Ohne dass er in der Shell-History landet, geht das so:

```
read -rs k && printf '%s\n' "$k" > testkey.txt && chmod 600 testkey.txt && unset k
```

## Benutzen

```
python3 sprachtest.py                                   # Oberfläche
python3 sprachtest.py --text "Wie heiß ist die Sonne?"  # ein Durchgang ohne Oberfläche
python3 sprachtest.py --help                            # alle Möglichkeiten
```

Die Oberfläche hat drei Reiter:

- **F1 Durchgang:** Frage tippen oder einsprechen, Start mit Enter oder F5. Die Antworten stehen in einer Tabelle,
  Enter spielt eine ab.
- **F2 Modelle:** Modelle und Stimmen auswählen. Klick markiert, die Leertaste kreuzt an.
- **F3 Verlauf:** frühere Durchgänge suchen und nachhören.

Esc stoppt, Strg+Q beendet.

## Daten und Datenschutz

Fragen und Aufnahmen gehen an Eden AI und an den Anbieter des gewählten Modells. Grün markierte Modelle speichern laut
Eden AI nichts. Alle Ergebnisse legt das Programm in `ausgabe/` ab, die Auswahl in `auswahl.json`. Beide stehen wie
der Schlüssel in `.gitignore` und bleiben auf dem eigenen Rechner.

Alle Einzelheiten zu Bedienung, Modellen und Stimmen stehen in [SPEZIFIKATION.md](SPEZIFIKATION.md).

## Lizenz

MIT, siehe [LICENSE](LICENSE).
