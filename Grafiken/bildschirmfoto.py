#!/usr/bin/env python3
"""Erzeugt Grafiken/oberflaeche.png für das README: den Reiter „Modelle“ mit echten Modelllisten.

Läuft ohne Schlüssel und ohne eigene Daten: Auswahl und Verlauf liegen in einem leeren Ordner, es gilt die
Standardauswahl. Braucht ImageMagick (magick) zum Umwandeln von SVG in PNG.

    python3 Grafiken/bildschirmfoto.py
"""
import asyncio
import subprocess
import sys
import tempfile
from pathlib import Path

GRAFIKEN = Path(__file__).resolve().parent
sys.path.insert(0, str(GRAFIKEN.parent))

import kern  # noqa: E402
import oberflaeche  # noqa: E402


async def aufnehmen(ziel_svg: Path):
    app = oberflaeche.SprachtestApp()
    async with app.run_test(size=(176, 44)) as pilot:
        while app.listen is None:
            await pilot.pause(0.05)
        await pilot.press("f2")
        await pilot.pause(0.4)
        liste = app.query_one("#liste_chat", oberflaeche.Auswahlliste)
        liste.sortieren_nach(2)  # nach Index, die besten oben
        await pilot.pause(0.2)
        werte = [liste.get_option_at_index(i).value for i in range(liste.option_count)]
        liste.highlighted = werte.index(kern.CHAT_MODELL)
        liste.focus()
        await pilot.pause(0.3)
        liste.scroll_to(y=0, animate=False)
        await pilot.pause(0.2)
        app.save_screenshot(str(ziel_svg))


def main():
    with tempfile.TemporaryDirectory() as ordner:
        tmp = Path(ordner)
        kern.ABLAGE = tmp / "ausgabe"
        oberflaeche.AUSWAHL = tmp / "auswahl.json"
        kern.schluessel_laden = lambda: "erfunden"  # sonst öffnet sich der Dialog für den Schlüssel
        svg = tmp / "oberflaeche.svg"
        asyncio.run(aufnehmen(svg))
        ziel = GRAFIKEN / "oberflaeche.png"
        subprocess.run(["magick", "-density", "96", str(svg), "-resize", "1600x", str(ziel)], check=True)
        print(ziel)


if __name__ == "__main__":
    main()
