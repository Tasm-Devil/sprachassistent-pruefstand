# Sprachassistent-Prüfstand

Ein Werkzeug fürs Terminal, um Sprachassistenten auszuprobieren und zu vergleichen. Es spielt die ganze Kette durch:
**Mikrofon → Spracherkennung → Sprachmodell → Sprachausgabe**. Die Modelle kommen über
[Eden AI](https://www.edenai.co) (EU-Endpunkt), und für jeden Schritt zeigt das Programm Dauer und Kosten an.

- Modelle und Stimmen aus Listen ankreuzen und mit derselben Frage vergleichen
- jeden Schritt einzeln zuschalten, z. B. nur einen Text vorlesen lassen
- sehen, welche Anbieter nichts speichern (Zero Data Retention)
- alle Ergebnisse später nachhören

![Die Modellauswahl: Spracherkennung, Sprachmodelle nach Intelligence Index sortiert, Sprachausgabe und Stimmen](Grafiken/oberflaeche.png)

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

Beim ersten Start fragt die Oberfläche nach dem Schlüssel. Einfügen geht mit Strg+V oder Rechtsklick, das Programm
speichert ihn in `schluessel.txt` (nur für dich lesbar). Später ändern lässt er sich mit Strg+K.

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

Esc stoppt, Strg+K ändert den Schlüssel, Strg+Q beendet.

## Daten und Datenschutz

Fragen und Aufnahmen gehen an Eden AI und an den Anbieter des gewählten Modells. Grün markierte Modelle speichern laut
Eden AI nichts. Alle Ergebnisse legt das Programm in `ausgabe/` ab, die Auswahl in `auswahl.json`. Beide stehen wie
der Schlüssel in `.gitignore` und bleiben auf dem eigenen Rechner.

Alle Einzelheiten zu Bedienung, Modellen und Stimmen stehen in [SPEZIFIKATION.md](SPEZIFIKATION.md).

## Lizenz

MIT, siehe [LICENSE](LICENSE).
