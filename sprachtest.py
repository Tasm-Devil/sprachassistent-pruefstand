#!/usr/bin/env python3
"""Sprachassistent am Laptop: Mikrofon -> Text -> Antwort -> Sprache, alles über Eden AI (EU).

Zeigt für jeden Schritt Dauer und Kosten, damit man Modelle vergleichen kann,
bevor das Ganze auf den ESP32-S3 kommt. Der Schlüssel steht in schluessel.txt neben dem Skript.

Ohne Optionen startet die Vollbild-Oberfläche (oberflaeche.py, braucht textual). Mit Optionen läuft
ein einzelner Durchgang ohne Oberfläche. Alles landet in ausgabe/ und in ausgabe/verlauf.txt.

Der EU-Endpunkt lehnt Modelle ohne Standort in der EU mit Fehler 451 ab.
"""

import argparse
import sys
import tempfile
from pathlib import Path

import kern
from kern import Abbruch, Auftrag, ChatModell, Durchgang, Stimme


def chat_modell(modell_id):
    """Das Modell aus den Modelllisten, damit der Denkaufwand stimmt. Ohne Listen eine einfache Annahme."""
    try:
        listen, _ = kern.modelllisten()
        if modell := listen.chat_modell(modell_id):
            return modell
    except Abbruch:
        pass
    return ChatModell(modell_id, denkaufwand="low" if modell_id == kern.CHAT_MODELL else None)


def stimmen_zeigen(tts, sprache):
    """Listet die Stimmen des TTS-Modells in der Gesprächssprache."""
    daten = kern.anfrage("GET", "/info/audio/tts/voices", mit_schluessel=False,
                         params={"model": f"audio/tts/{tts}"}).json()
    stimmen = [Stimme(tts, s["id"], s.get("name") or s["id"], s.get("languages") or [], s.get("gender") or "")
               for s in daten.get("data", [])]
    for s in stimmen:
        if s.passt_zu(f"{sprache}-*"):
            print(f"{s.name}  ({s.geschlecht}, {', '.join(s.sprachen)}, --stimme {s.id})")


def ausgabe(art, daten, denken=True):
    """Fortschritt eines Durchgangs im Terminal."""
    if art == "stt" and daten.fehler:
        print(f"Spracherkennung {daten.modell}: {daten.fehler}")
    elif art == "stt" and daten.schleife:
        print(f"Achtung: {daten.modell} hat sich verhakt ({daten.schleife} wiederholt), Text gekürzt.")
    elif art == "frage" and daten:
        print(f"\n{'Frage:  ' if denken else 'Text:   '} {daten}")
    elif art == "zeile" and daten.status == "fertig" and denken:
        print(f"Antwort: {daten.antwort}" + (f"  (über {daten.anbieter})" if daten.anbieter else ""))
    elif art == "zeile" and daten.status == "fehler":
        print(f"Fehler:  {daten.fehler}")


def einzeln(a):
    sprache = a.sprache
    stimme = Stimme(a.tts, a.stimme, a.stimme)
    if a.vorlesen or a.text:
        art, frage = "text", a.vorlesen or a.text
    else:
        art, frage = ("datei" if a.datei else "mikrofon"), ""
    denken = not a.vorlesen
    auftrag = Auftrag(art=art, sprache=sprache, stt=[a.stt], chat=[chat_modell(a.chat)] if denken else [],
                      stimmen=[stimme], denken=denken, frage=frage, einheiten_ausschreiben=not a.einheiten_als_zeichen, denkaufwand=a.denken)
    with tempfile.TemporaryDirectory() as ordner:
        if art == "mikrofon":
            if not kern.schluessel_laden():
                raise Abbruch(f"Kein Schlüssel in {kern.SCHLUESSELDATEI} (siehe README.md).")
            input("Enter drücken und sprechen … ")
            aufnahme = kern.Aufnahme()
            try:
                input("Aufnahme läuft, Enter beendet sie. ")
            except BaseException:
                aufnahme.verwerfen()
                raise
            ziel = Path(ordner) / "aufnahme.wav"
            print(f"{kern.komma(aufnahme.beenden(ziel), 1)} s aufgenommen.")
            auftrag.aufnahme = ziel
        elif art == "datei":
            auftrag.aufnahme = a.datei
        d = Durchgang(auftrag, lambda art, daten: ausgabe(art, daten, denken))
        d.ausfuehren()

    z = d.zeilen[0]
    if z.status != "fertig" or z.ton is None:
        raise Abbruch("Kein Ton erzeugt.")
    print(f"\n  Dauer {kern.komma(z.dauer, 1)} s, Kosten {kern.cent(z.kosten)}")
    print(f"\nTon: {z.ton}")
    if not a.stumm:
        kern.Wiedergabe().spielen(z.ton)


def main():
    p = argparse.ArgumentParser(description="Sprachkette über Eden AI (EU) testen. "
                                            "Ohne Optionen startet die Vollbild-Oberfläche.")
    modus = p.add_mutually_exclusive_group()
    modus.add_argument("--mikrofon", action="store_true", help="ein Durchgang mit dem Mikrofon, ohne Oberfläche")
    modus.add_argument("--datei", type=Path, help="vorhandene Aufnahme statt Mikrofon")
    modus.add_argument("--text", help="Frage als Text, ohne Spracherkennung")
    modus.add_argument("--vorlesen", help="nur diesen Text vorlesen, um Stimmen zu vergleichen")
    modus.add_argument("--stimmen", action="store_true", help="Stimmen des TTS-Modells in der Sprache auflisten")
    p.add_argument("--sprache", default="de", choices=sorted(kern.SPRACHEN), help="Gesprächssprache (Standard de)")
    p.add_argument("--stt", default=kern.STT_MODELL,
                   help=f"Spracherkennung, auch zeitversetzt wie {kern.ASYNC}gladia")
    p.add_argument("--chat", default=kern.CHAT_MODELL, help="Sprachmodell")
    p.add_argument("--tts", default=kern.TTS_MODELL, help="Modell für die Sprachausgabe")
    p.add_argument("--stimme", help=f"Stimme, bei {kern.TTS_MODELL} sonst {kern.STIMME}")
    p.add_argument("--stumm", action="store_true", help="Antwort nicht abspielen")
    p.add_argument("--denken", choices=["low", "medium", "high"],
                   help="Denkaufwand des Sprachmodells (sonst so wenig wie möglich)")
    p.add_argument("--einheiten-als-zeichen", action="store_true",
                   help="Einheiten und Hochzahlen in der Antwort als Zeichen (mA, 10²⁴) statt in Worten")
    a = p.parse_args()
    if a.stimme is None:
        a.stimme = kern.STIMME if a.tts == kern.TTS_MODELL else ""

    try:
        if a.stimmen:
            stimmen_zeigen(a.tts, a.sprache)
        elif a.mikrofon or a.datei or a.text or a.vorlesen:
            einzeln(a)
        else:
            try:
                import oberflaeche
            except ModuleNotFoundError as fehler:
                if fehler.name != "textual":
                    raise
                sys.exit("Für die Oberfläche fehlt textual: sudo dnf install python3-textual\n"
                         "Ohne Oberfläche geht es mit --text, --vorlesen, --mikrofon oder --datei.")
            oberflaeche.starten()
    except Abbruch as fehler:
        sys.exit(str(fehler))
    except KeyboardInterrupt:
        sys.exit("\nAbgebrochen.")


if __name__ == "__main__":
    main()
