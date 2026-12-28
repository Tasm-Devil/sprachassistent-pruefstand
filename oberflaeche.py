"""Vollbild-Oberfläche für sprachtest (textual).

Reiter Durchgang (F1), Modelle (F2) und Verlauf (F3). Die Arbeit macht kern.py.
"""

import json
from dataclasses import dataclass
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, cast

from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import (Button, Checkbox, DataTable, Footer, Input, Select, SelectionList, Static,
                             TabbedContent, TabPane)
from textual.widgets.selection_list import Selection

from rich.cells import cell_len

import kern
from kern import Abbruch, Auftrag, Durchgang, Modelllisten, Stimme, Wiedergabe, Zeile, komma

AUSWAHL = kern.ORDNER / "auswahl.json"
STANDARD = {
    "stt": [kern.STT_MODELL], "chat": [kern.CHAT_MODELL], "tts": [kern.TTS_MODELL],
    "stimmen": [f"{kern.TTS_MODELL}|{kern.STIMME}"], "sprache": "de", "stimmenfilter": "de-*",
    "mehrsprachige": False, "nur_zdr": False, "spezialmodelle": False,
    "erkennen": False, "denken": True, "sprechen": True, "abspielen": False, "einheiten_ausschreiben": True,
    "denkaufwand": "wenig",
}
BESTAETIGEN_AB = 13


def preis_stt(m):
    if m.preis_minute is None:
        return "?"
    return "kostenlos" if m.preis_minute == 0 else komma(m.preis_minute * 100, 2)


def preis_chat(m):
    if m.preis_ein is None or m.preis_aus is None:
        return "?"
    return f"{komma(m.preis_ein, 2)} / {komma(m.preis_aus, 2)}"


def preis_chat_spalte(m):
    """Wie preis_chat, aber jede Zahl mit Platz für zwei Stellen vor dem Komma: Die Schrägstriche stehen untereinander."""
    if m.preis_ein is None or m.preis_aus is None:
        return "?"
    return f"{komma(m.preis_ein, 2):>5} / {komma(m.preis_aus, 2):>5}"


def rabatt_text(e):
    """„50 % Rabatt“ für einen Anbieter im Sonderangebot, sonst leer."""
    if not e or not e.rabatt:
        return ""
    return f"{komma(e.rabatt * 100, 0)} % Rabatt"


def preis_tts(m):
    if m.preis_1000 is None:
        return "?"
    return "kostenlos" if m.preis_1000 == 0 else komma(m.preis_1000, 3)


def index_text(wert):
    return "" if wert is None else komma(wert, 0) if float(wert).is_integer() else komma(wert, 1)


def datum_kurz(iso):
    """'2026-10-06' → '10.2026'"""
    return f"{iso[5:7]}.{iso[:4]}" if iso else ""


def datum_lang(iso):
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso else ""


def kurz(text, laenge):
    text = kern.einzeilig(text)
    return text if len(text) <= laenge else text[:laenge - 1] + "…"


ZDR_FARBE = {True: "$success", False: "$error", None: "$warning"}
ZDR_ERKLAERUNG = (
    "Nur Sprachmodelle mit Zero Data Retention zeigen (der Anbieter speichert nichts). Angekreuzte bleiben sichtbar.\n\n"
    "Farbe des Namens, in allen Spalten:\n[$success]grün[/] Zero Data Retention\n[$error]rot[/] keine ZDR\n"
    "[$warning]gelb[/] keine Angabe von Eden AI\n\nIn den Listen: Klick markiert, Leertaste kreuzt an.")
DENKAUFWAND = [("so wenig wie möglich", "wenig"), ("niedrig", "low"), ("mittel", "medium"), ("hoch", "high")]
DENKSTUFE_DEUTSCH = {"none": "keine", "minimal": "minimal", "low": "niedrig", "medium": "mittel", "high": "hoch",
                     "xhigh": "sehr hoch", "max": "höchste"}
ZDR_WORT = {True: "ja", False: "nein", None: "keine Angabe"}


@dataclass
class Listenzeile:
    """Eintrag einer Auswahlliste: Name links (Farbe = ZDR), Zusatz grau dahinter, Spalten rechtsbündig."""
    name: str
    zdr: bool | None = None
    rechts: tuple[str, ...] = ()
    zusatz: str = ""
    sortwerte: tuple = ()  # Werte zum Sortieren der rechten Spalten, sonst deren Text


VERLAUF_SPALTEN = ("Zeit", "Stufen", "Erkennung", "Sprachmodell", "Sprachausgabe", "Dauer", "Kosten",
                   "Frage bzw. Text")


def stufen_kurz(stufen):
    """'E D S' für Erkennen, Denken, Sprechen, ausgelassene Stufen als '–'."""
    return " ".join(n[0].upper() if n in stufen else "–" for n in kern.STUFEN)


class Auswahlliste(SelectionList[str]):
    """SelectionList mit Suchfilter. Angekreuzte Einträge bleiben angekreuzt, auch wenn sie ausgeblendet sind.

    Ein Klick markiert nur, angekreuzt wird mit der Leertaste.
    """

    BINDINGS = [Binding("enter", "nichts", show=False)]  # Enter kreuzt nicht an, nur die Leertaste

    def __init__(self, spalten: tuple[str, ...] = (), kopf_name: str = "",
                 absteigend_zuerst: tuple[bool, ...] = (), linksbuendig: tuple[bool, ...] = (), **kwargs):
        super().__init__(**kwargs)
        # Sortierung per Klick auf den Spaltenkopf: 0 = Name, 1 … = rechte Spalten, None = Reihenfolge der Daten
        self.sortspalte: int | None = None
        self.absteigend = False
        self.absteigend_zuerst = absteigend_zuerst  # z. B. neueste und beste zuerst, billigste zuerst
        # Linksbündige Spalte: Überschrift links, die Werte untereinander rechtsbündig direkt darunter
        self.linksbuendig = linksbuendig
        self._kopf_bereiche: list[tuple[int, int, int]] = []
        self.eintraege: list[tuple[str, Listenzeile, str]] = []  # Wert, Anzeige, Suchtext
        self.gewaehlt: set[str] = set()
        self.suche = ""
        self.nur_zdr = False
        self.zdr: Callable[[str], bool | None] = lambda wert: None
        self.spalten, self.kopf_name = spalten, kopf_name
        self.kopf: Spaltenkopf | None = None  # Spaltenköpfe über der Liste
        self._breite = 0

    def action_nichts(self):
        pass

    async def _on_click(self, event: events.Click) -> None:
        # Nur markieren. prevent_default verhindert, dass OptionList den Eintrag danach umschaltet.
        geklickt = event.style.meta.get("option")
        if geklickt is not None:
            self.highlighted = geklickt
        event.prevent_default()

    def on_resize(self):
        if self.size.width != self._breite:
            self.anzeigen()

    def _platz(self):
        breite = self.scrollable_content_region.width
        return (breite if breite > 20 else 70) - 5  # Kästchen „▐X▌ “ und Rand

    def _wertbreiten(self):
        breiten = [0] * len(self.spalten)
        for _, z, _ in self.eintraege:
            for i, wert in enumerate(z.rechts[:len(breiten)]):
                breiten[i] = max(breiten[i], cell_len(wert))
        return breiten

    def _breiten(self, werte=None):
        werte = self._wertbreiten() if werte is None else werte
        return [max(len(n) + 1, w) for n, w in zip(self.spalten, werte)]  # +1 für ▲ oder ▼

    def _links(self, i):
        return i < len(self.linksbuendig) and self.linksbuendig[i]

    def _zeile(self, z: Listenzeile, platz: int, breiten: list[int], werte: list[int]) -> Content:
        rechts = "".join("  " + (w.rjust(werte[i]).ljust(b) if self._links(i) else w.rjust(b))
                         for i, (w, b) in enumerate(zip(z.rechts, breiten)))
        links_platz = max(8, platz - cell_len(rechts))
        name = kurz(z.name, links_platz)
        zusatz = "  " + kurz(z.zusatz, links_platz - cell_len(name) - 2) if z.zusatz and \
            links_platz - cell_len(name) > 6 else ""
        fuell = " " * max(0, links_platz - cell_len(name) - cell_len(zusatz))
        return Content.assemble((name, ZDR_FARBE[z.zdr]), (zusatz, "dim"), fuell, rechts)

    def kopf_zeigen(self):
        if self.kopf is None:
            return
        platz, breiten = self._platz(), self._breiten()
        pfeil = "▼" if self.absteigend else "▲"
        namen = []
        for i, n in enumerate(self.spalten):
            p = pfeil if self.sortspalte == i + 1 else ""
            namen.append((n + p).ljust(breiten[i]) if self._links(i) else (p + n).rjust(breiten[i]))
        rechts = "".join("  " + n for n in namen)
        # Die Liste beginnt mit Rand und Kästchen „▊▐X▌ “, deshalb 6 Zeichen vor dem Namen.
        breite = max(8, platz - cell_len(rechts))
        name = self.kopf_name + (" " + pfeil if self.sortspalte == 0 else "")
        # Klickbereiche merken: Name, dann jede rechte Spalte samt ihrem Abstand
        x = 6 + breite
        self._kopf_bereiche = [(0, x, 0)]
        for i, b in enumerate(breiten):
            self._kopf_bereiche.append((x, x + 2 + b, i + 1))
            x += 2 + b
        teile = [("      ", ""), (kurz(name, breite).ljust(breite), "bold" if self.sortspalte == 0 else "dim")]
        for i, (n, b) in enumerate(zip(namen, breiten)):
            teile.append(("  " + n, "bold" if self.sortspalte == i + 1 else "dim"))
        self.kopf.update(Content.assemble(*teile))

    def setzen(self, eintraege, gewaehlt=None):
        self.eintraege = eintraege
        if gewaehlt is not None:
            self.gewaehlt = set(gewaehlt)
        self.anzeigen()

    def filtern(self, suche):
        self.suche = suche.casefold().strip()
        self.anzeigen()

    def anzeigen(self):
        teile = self.suche.split()
        # Ohne ZDR ausgeblendet wird nur, was nicht angekreuzt ist. Sonst könnte man es nicht mehr abwählen.
        sichtbar = [(w, a) for w, a, s in self._geordnet() if all(t in s.casefold() for t in teile)
                    and (not self.nur_zdr or self.zdr(w) is True or w in self.gewaehlt)]
        # Die markierte Zeile soll beim Neuaufbau nicht verloren gehen, sonst geht die Leertaste ins Leere.
        markiert = None
        if self.highlighted is not None and self.highlighted < self.option_count:
            markiert = self.get_option_at_index(self.highlighted).value
        self._breite = self.size.width
        # Breiten einmal je Aufbau berechnen, nicht für jede Zeile neu über die ganze Liste
        werte = self._wertbreiten()
        platz, breiten = self._platz(), self._breiten(werte)
        self.clear_options()
        self.add_options([Selection(self._zeile(a, platz, breiten, werte), w, w in self.gewaehlt)
                          for w, a in sichtbar])
        self.kopf_zeigen()
        if sichtbar:
            werte = [w for w, _ in sichtbar]
            self.highlighted = werte.index(markiert) if markiert in werte else 0

    def reihenfolge(self):
        """Angekreuzte Werte in der Reihenfolge der Liste."""
        return [w for w, _, _ in self._geordnet() if w in self.gewaehlt]

    def _geordnet(self):
        if self.sortspalte is None:
            return list(self.eintraege)
        i = self.sortspalte

        def wert(eintrag):
            z = eintrag[1]
            if i == 0:
                return z.name.casefold()
            if i - 1 < len(z.sortwerte):
                return z.sortwerte[i - 1]
            text = z.rechts[i - 1] if i - 1 < len(z.rechts) else ""
            return text.casefold() or None

        mit = [e for e in self.eintraege if wert(e) is not None]
        ohne = [e for e in self.eintraege if wert(e) is None]  # ohne Wert immer unten
        return sorted(mit, key=lambda e: cast(Any, wert(e)), reverse=self.absteigend) + ohne

    def sortieren_nach(self, spalte: int):
        if spalte == self.sortspalte:
            self.absteigend = not self.absteigend
        else:
            self.sortspalte = spalte
            self.absteigend = spalte > 0 and spalte - 1 < len(self.absteigend_zuerst) and \
                self.absteigend_zuerst[spalte - 1]
        self.anzeigen()

    def kopf_geklickt(self, x: int):
        for anfang, ende, spalte in self._kopf_bereiche:
            if anfang <= x < ende:
                self.sortieren_nach(spalte)
                return

    def _on_selection_list_selection_toggled(self, event: SelectionList.SelectionToggled):
        wert = event.selection.value
        if wert in self.selected:
            self.gewaehlt.add(wert)
        else:
            self.gewaehlt.discard(wert)


STANDARDTEXT = "Wie heiß ist die Sonne?"


class Textzeile(Static):
    """Anzeigezeile, deren Text ein Klick ins Eingabefeld auf F1 holt."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.text = ""

    def zeigen(self, kopf: str, text: str):
        self.text = text
        self.display = bool(text)
        self.update(Content.assemble((kopf, "bold"), text))

    def on_click(self):
        app = self.app
        if self.text and isinstance(app, SprachtestApp):
            app.text_ins_feld(self.text)


class Eingabe(Input):
    """Textfeld mit Beispieltext (grau): Klick oder Lostippen ersetzt ihn, Start schickt ihn unverändert.

    Pfeiltasten, Pos1, Ende und Rücktaste machen ihn zu normalem Text, der sich bearbeiten lässt.
    """

    BEARBEITEN = {"left", "right", "home", "end", "backspace", "delete", "ctrl+left", "ctrl+right"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.beispiel = False

    def beispiel_setzen(self, text):
        self.value = text
        self.cursor_position = len(text)
        self.beispiel = bool(text)
        self.set_class(self.beispiel, "beispiel")

    def text_setzen(self, text):
        self.beispiel_beenden()
        self.value = text
        self.cursor_position = len(text)

    def beispiel_beenden(self, leeren=False):
        if self.beispiel:
            self.beispiel = False
            self.remove_class("beispiel")
            if leeren:
                self.value = ""

    # Kein super() in den drei Methoden: textual ruft die gleichnamigen Methoden von Input danach selbst auf.
    async def _on_key(self, event: events.Key) -> None:
        if self.beispiel:
            if event.is_printable:
                self.beispiel_beenden(leeren=True)
            elif event.key in self.BEARBEITEN:
                self.beispiel_beenden()

    async def _on_mouse_down(self, event: events.MouseDown) -> None:
        self.beispiel_beenden(leeren=True)

    def _on_paste(self, event: events.Paste) -> None:
        self.beispiel_beenden(leeren=True)


class Spaltenkopf(Static):
    """Kopfzeile einer Auswahlliste. Ein Klick auf eine Überschrift sortiert danach, ein zweiter dreht um."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.liste: Auswahlliste | None = None

    def on_click(self, event: events.Click):
        if self.liste is not None:
            self.liste.kopf_geklickt(event.x)


ERGEBNIS_SPALTEN = ("Nr", "Eingabe", "Sprachmodell", "Stimme", "Dauer", "Kosten", "Antwort")


class ErgebnisTabelle(DataTable):
    BINDINGS = [Binding("space", "alle", "Alle anhören")]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.klick_spalte: str | None = None  # angeklickte Spalte, None bei Enter

    async def _on_click(self, event: events.Click) -> None:
        meta = event.style.meta
        self.klick_spalte = None
        if meta.get("row", -1) >= 0 and meta.get("column", -1) >= 0:
            self.klick_spalte = str(self.ordered_columns[meta["column"]].key.value)
        # Kein super(): textual ruft _on_click der DataTable danach selbst auf.

    def action_alle(self):
        app = self.app
        if isinstance(app, SprachtestApp):
            app.alle_hoeren()


class VerlaufTabelle(DataTable):
    BINDINGS = [Binding("n", "neu_fragen", "Neu fragen")]

    def action_neu_fragen(self):
        app = self.app
        if isinstance(app, SprachtestApp):
            app.verlauf_neu_fragen()


class Bestaetigung(ModalScreen[bool]):
    DEFAULT_CSS = """
    Bestaetigung { align: center middle; }
    #rahmen { width: 60; height: auto; border: thick $warning; background: $surface; padding: 1 2; }
    #knoepfe { height: auto; margin-top: 1; }
    #knoepfe Button { margin-right: 2; }
    """

    def __init__(self, frage):
        super().__init__()
        self.frage = frage

    def compose(self) -> ComposeResult:
        with Vertical(id="rahmen"):
            yield Static(self.frage)
            with Horizontal(id="knoepfe"):
                yield Button("Ja", id="ja", variant="warning")
                yield Button("Nein", id="nein")

    @on(Button.Pressed)
    def gedrueckt(self, event: Button.Pressed):
        self.dismiss(event.button.id == "ja")


def zwischenablage():
    """Text der System-Zwischenablage (Wayland oder X11), None, wenn kein Werkzeug da ist."""
    for befehl in (["wl-paste", "--no-newline"], ["xsel", "--clipboard", "--output"],
                   ["xclip", "-selection", "clipboard", "-o"]):
        if shutil.which(befehl[0]):
            try:
                lauf = subprocess.run(befehl, capture_output=True, text=True, timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if lauf.returncode == 0:
                return lauf.stdout
    return None


class SchluesselFeld(Input):
    """Eingabefeld für den Schlüssel. Strg+V und Rechtsklick holen die System-Zwischenablage, Strg+Umschalt+V
    (Einfügen des Terminals) klappt ohnehin."""

    def action_paste(self) -> None:
        text = zwischenablage()
        if text is None:
            super().action_paste()  # nur die Zwischenablage von textual
            return
        start, end = self.selection
        self.replace(text.strip(), start, end)

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button == 3:
            event.stop()
            self.action_paste()


class SchluesselDialog(ModalScreen[bool]):
    """Fragt nach dem Schlüssel und schreibt ihn nach schluessel.txt. True, wenn gespeichert."""
    DEFAULT_CSS = """
    SchluesselDialog { align: center middle; }
    #s_rahmen { width: 72; height: auto; border: thick $primary; background: $surface; padding: 1 2; }
    #s_titel { text-style: bold; margin-bottom: 1; }
    #s_fehler { color: $error; height: auto; }
    #s_knoepfe { height: auto; margin-top: 1; }
    #s_knoepfe Button { margin-right: 2; }
    """
    BINDINGS = [Binding("escape", "spaeter", "Später")]

    def compose(self) -> ComposeResult:
        with Vertical(id="s_rahmen"):
            yield Static("Schlüssel für Eden AI", id="s_titel")
            yield Static("Den API-Schlüssel gibt es in deinem Konto bei Eden AI unter „API Keys“. Einfügen mit Strg+V, "
                         "Rechtsklick oder Strg+Umschalt+V, dann Enter. Gespeichert wird er in "
                         f"{kern.SCHLUESSELDATEI.name} neben dem Programm, nur für dich lesbar. Angezeigt wird er nie.")
            yield SchluesselFeld(password=True, placeholder="Schlüssel einfügen", id="s_feld")
            yield Static("", id="s_fehler")
            with Horizontal(id="s_knoepfe"):
                yield Button("Speichern", id="s_speichern", variant="primary")
                yield Button("Später", id="s_spaeter")

    @on(Input.Submitted, "#s_feld")
    @on(Button.Pressed, "#s_speichern")
    def speichern(self):
        schluessel = self.query_one("#s_feld", Input).value.strip()
        if len(schluessel) < 20 or any(z.isspace() for z in schluessel):
            self.query_one("#s_fehler", Static).update(
                "Das sieht nicht nach einem Schlüssel aus (zu kurz oder mit Leerzeichen).")
            return
        try:
            kern.schluessel_speichern(schluessel)
        except OSError as fehler:
            self.query_one("#s_fehler", Static).update(f"Konnte {kern.SCHLUESSELDATEI} nicht schreiben: {fehler}")
            return
        self.dismiss(True)

    @on(Input.Changed, "#s_feld")
    def geaendert(self):
        self.query_one("#s_fehler", Static).update("")

    @on(Button.Pressed, "#s_spaeter")
    def action_spaeter(self):
        self.dismiss(False)


class SprachtestApp(App):
    TITLE = "Sprachtest"
    CSS = """
    Screen { overflow: hidden; }
    /* Angekreuzt grün, leer ohne Kreuz: Die Standardfarben von textual sind kaum zu unterscheiden. */
    ToggleButton > .toggle--button { color: $panel-lighten-2; background: $panel-lighten-2; }
    ToggleButton.-on > .toggle--button { color: $success; background: $panel-lighten-2; text-style: bold; }
    SelectionList > .selection-list--button { color: $panel-lighten-2; background: $panel-lighten-2; }
    SelectionList > .selection-list--button-selected { color: $success; background: $panel-lighten-2;
                                                       text-style: bold; }
    SelectionList > .selection-list--button-highlighted { color: $panel-lighten-2; background: $panel-lighten-2; }
    SelectionList > .selection-list--button-selected-highlighted { color: $success;
                                                                   background: $panel-lighten-2; text-style: bold; }
    #reiter { height: 1fr; }
    #reiter > ContentSwitcher { height: 1fr; }
    TabPane { height: 1fr; padding: 0; }
    #spalten { height: 1fr; }
    #kopf { height: 3; padding: 0 1; background: $panel; }
    #kopf > .beschriftung { width: auto; padding: 1 1 0 0; }
    #kopf Select { width: 24; margin-top: 1; }
    #status { color: $text-muted; }
    #eingabe { height: 3; }
    #frage { width: 1fr; }
    #eingabe Button { margin-left: 1; min-width: 16; }
    Eingabe.beispiel { color: $text-muted; }
    #stufen { height: 1; padding: 0 1; margin-top: 1; }
    #stufen Checkbox { width: auto; }
    .pfeil { width: auto; padding: 0 1; color: $text-muted; }
    .luecke { width: 1fr; }
    .abstand { width: 3; }
    #auswahl_info { height: auto; padding: 0 1; margin-bottom: 1; }
    #stt_ergebnis, #summe, #verlauf_detail, #antwort_detail { height: auto; padding: 0 1; }
    #verlauf_detail { padding: 0; }
    #verlauf_detail > * { padding: 0 1; }
    Textzeile:hover { background: $boost; }
    #summe { text-style: bold; }
    #ergebnisse, #verlauf, #fueller { height: 1fr; }
    #stt_ergebnis { max-height: 12; }
    .hinweis { color: $text-muted; padding: 0 1; height: auto; }
    .spalte { width: 1fr; height: 1fr; border: round $primary; padding: 0 1; }
    #spalte_chat { width: 1.4fr; }
    .spalte Auswahlliste { height: 1fr; }
    .titel { text-style: bold; }
    .zahl { color: $text-muted; height: 1; }
    .kopf { height: 1; }
    #chat_detail { height: 7; padding: 0 1; border-top: solid $panel-lighten-2; }  /* 6 Zeilen Text */
    #denkaufwand { width: 28; margin-left: 1; }
    #liste_tts { height: 12; }
    #filterzeile, #sortzeile { height: 3; }
    #filterzeile > .beschriftung { width: auto; padding: 1 1 0 0; }
    #stimmfilter { width: 1fr; margin-top: 1; }
    #mehrsprachige { margin-top: 1; }
    #nur_zdr { width: auto; margin: 1 0 0 1; }
    #kopf > #status { padding: 1 1 0 1; }
    #suche_chat { width: 1fr; }
    #spezialmodelle { width: auto; margin: 1 0 0 1; }
    Spaltenkopf:hover { background: $boost; }
    """
    BINDINGS = [
        # priority: Die F-Tasten sollen immer wirken, auch wenn eine Liste den Fokus hat.
        Binding("f1", "reiter('durchgang')", "Durchgang", priority=True),
        Binding("f2", "reiter('modelle')", "Modelle", priority=True),
        Binding("f3", "reiter('verlauf')", "Verlauf", priority=True),
        Binding("f5", "start", "Start", priority=True),
        Binding("f6", "aufnahme_hoeren", "Aufnahme anhören", priority=True),
        Binding("escape", "stopp", "Stopp"),
        Binding("ctrl+r", "neu_laden", "Listen neu laden", priority=True),
        Binding("ctrl+k", "schluessel", "Schlüssel", priority=True),
        Binding("ctrl+q", "quit", "Beenden", priority=True),
    ]

    def __init__(self):
        super().__init__()
        self.listen: Modelllisten | None = None
        self.listen_hinweis = ""
        self.auswahl = self._auswahl_laden()
        self.wiedergabe = Wiedergabe()
        self._spiel_nr = 0
        self.aufnahme: kern.Aufnahme | None = None
        self._tmp = tempfile.TemporaryDirectory(prefix="sprachtest-")
        self.durchgang: Durchgang | None = None
        self._laeuft = False
        self._abbruch: threading.Event | None = None
        self._uhr = None
        self._filterwerte: list[str] = ["alle"]
        self._verlauf: list[dict] = []

    # ------------------------------------------------------------ Aufbau

    def compose(self) -> ComposeResult:
        with Horizontal(id="kopf"):
            yield Static("Sprachtest · Eden AI (EU) · Sprache:", classes="beschriftung")
            yield Select([(name, code) for code, name in kern.SPRACHEN.items()], value=self.auswahl["sprache"],
                         allow_blank=False, id="sprache", compact=True)
            yield Static("", id="status", classes="beschriftung")
        with TabbedContent(initial="durchgang", id="reiter"):
            with TabPane("F1 Durchgang", id="durchgang"):
                with Horizontal(id="eingabe"):
                    yield Eingabe(id="frage", select_on_focus=False)
                    yield Button("Start", id="start", variant="primary")
                    yield Button("▶ Anhören", id="anhoeren")
                with Horizontal(id="stufen"):
                    yield Checkbox("Erkennen", self.auswahl["erkennen"], id="erkennen", compact=True)
                    yield Static("→", classes="pfeil")
                    yield Checkbox("Denken", self.auswahl["denken"], id="denken", compact=True)
                    yield Select(DENKAUFWAND, value=self.auswahl["denkaufwand"], allow_blank=False, id="denkaufwand",
                                 compact=True, disabled=not self.auswahl["denken"],
                                 tooltip="Jedes Modell bekommt die nächstliegende Stufe, die es kann. Mehr Denken "
                                         "rechnet genauer, dauert aber länger und kostet mehr.")
                    yield Static("→", classes="pfeil")
                    yield Checkbox("Sprechen", self.auswahl["sprechen"], id="sprechen", compact=True)
                    yield Static("", classes="luecke")
                    yield Checkbox("Einheiten ausschreiben", self.auswahl["einheiten_ausschreiben"],
                                   id="einheiten_ausschreiben", compact=True, disabled=not self.auswahl["denken"],
                                   tooltip="Gilt für die Antwort des Sprachmodells: Einheiten, Hochzahlen und "
                                           "Formelzeichen in Worten (Milliampere, zehn hoch vierundzwanzig). "
                                           "Zahlen bleiben Ziffern.")
                    yield Static("", classes="abstand")
                    yield Checkbox("automatisch abspielen", self.auswahl["abspielen"], id="abspielen", compact=True)
                yield Static("", id="auswahl_info")
                yield Static("", id="stt_ergebnis")
                tabelle = ErgebnisTabelle(id="ergebnisse", cursor_type="row", zebra_stripes=True)
                tabelle.display = False  # erst sichtbar, wenn ein Durchgang Zeilen hat
                yield tabelle
                yield Static("", id="fueller")
                yield Textzeile("", id="antwort_detail")
                yield Static("", id="summe")
                yield Static("Start: Enter im Textfeld oder F5 · F6: eigene Aufnahme anhören · In der Tabelle: Enter anhören, "
                             "Leertaste alle nacheinander, Klick auf Eingabe oder Antwort holt den Text ins Textfeld · "
                             "Esc: stoppen",
                             classes="hinweis")
            with TabPane("F2 Modelle", id="modelle"):
                with Horizontal(id="spalten"):
                    with Vertical(classes="spalte"):
                        titel = Static(Content.assemble(("Spracherkennung", "bold"), ("  Preis in ct je Minute", "dim")))
                        titel.tooltip = ("Weiter geht es mit dem Text des obersten angekreuzten Modells. Zeitversetzte "
                                         "Modelle laden die Aufnahme hoch, sie liegt dann einen Tag bei Eden AI "
                                         "(löschen lässt sie sich dort nicht).")
                        yield titel
                        yield Input(placeholder="Suche", id="suche_stt")
                        yield Static("", id="zahl_stt", classes="zahl")
                        yield Spaltenkopf("", id="kopf_stt", classes="kopf")
                        yield Auswahlliste(id="liste_stt", spalten=("Preis",), kopf_name="Modell")
                    with Vertical(classes="spalte", id="spalte_chat"):
                        yield Static(Content.assemble(("Sprachmodell", "bold"),
                                                      ("  Preis in $ je 1 Mio. Token, Eingabe / Ausgabe", "dim")))
                        with Horizontal(id="sortzeile"):
                            yield Input(placeholder="Suche", id="suche_chat")
                            yield Checkbox("Spezialmodelle", self.auswahl["spezialmodelle"], id="spezialmodelle",
                                           compact=True, tooltip="Bilderzeuger (z. B. Nano Banana) und reine "
                                                                 "Programmiermodelle (Codestral, Devstral …)")
                            yield Checkbox("nur ZDR", self.auswahl["nur_zdr"], id="nur_zdr", compact=True,
                                           tooltip=ZDR_ERKLAERUNG)
                        yield Static("", id="zahl_chat", classes="zahl")
                        yield Spaltenkopf("", id="kopf_chat", classes="kopf")
                        yield Auswahlliste(id="liste_chat", kopf_name="Modell", spalten=("Datum", "Index", "Preis"),
                                           absteigend_zuerst=(True, True, False), linksbuendig=(False, True, False))
                        yield Static("", id="chat_detail")
                    with Vertical(classes="spalte"):
                        yield Static(Content.assemble(("Sprachausgabe", "bold"), ("  Preis in $ je 1000 Zeichen", "dim")))
                        yield Static("", id="zahl_tts", classes="zahl")
                        yield Spaltenkopf("", id="kopf_tts", classes="kopf")
                        yield Auswahlliste(id="liste_tts", spalten=("Preis",), kopf_name="Modell")
                        with Horizontal(id="filterzeile"):
                            yield Static("Stimmen:", classes="beschriftung")
                            yield Select([("alle", "alle")], value="alle", allow_blank=False, id="stimmfilter",
                                         compact=True)
                            yield Checkbox("mehrsprachige", self.auswahl["mehrsprachige"], id="mehrsprachige",
                                           compact=True)
                        yield Input(placeholder="Suche nach Stimme", id="suche_stimmen")
                        yield Static("", id="zahl_stimmen", classes="zahl")
                        yield Spaltenkopf("", id="kopf_stimmen", classes="kopf")
                        yield Auswahlliste(id="liste_stimmen", spalten=("Sprache", ""), kopf_name="Stimme")
            with TabPane("F3 Verlauf", id="verlauf_reiter"):
                yield Input(placeholder="Suche in Frage, Antwort, Modell, Stimme", id="verlauf_suche")
                yield VerlaufTabelle(id="verlauf", cursor_type="row", zebra_stripes=True)
                with Vertical(id="verlauf_detail"):
                    yield Static("", id="vd_kopf")
                    yield Textzeile("", id="vd_frage")
                    yield Textzeile("", id="vd_antwort")
                    yield Static("", id="vd_modelle")
                yield Static("Enter: Antwort anhören · F6: Aufnahme anhören · n oder Klick auf Frage bzw. Antwort: Text ins "
                             "Eingabefeld · Esc: stoppen",
                             classes="hinweis")
        yield Footer()

    def on_mount(self):
        tabelle = self.query_one("#ergebnisse", ErgebnisTabelle)
        for name in ERGEBNIS_SPALTEN:
            tabelle.add_column(name, key=name)
        verlauf = self.query_one("#verlauf", VerlaufTabelle)
        for name in VERLAUF_SPALTEN:
            verlauf.add_column(name, key=name)
        for teil in ("stt", "chat", "tts", "stimmen"):
            liste, kopf = self.query_one(f"#liste_{teil}", Auswahlliste), self.query_one(f"#kopf_{teil}", Spaltenkopf)
            liste.kopf, kopf.liste = kopf, liste
        self.verlauf_zeigen()
        self.knopf_beschriften()
        # Beispieltext: der zuletzt verwendete Text, sonst ein Standardsatz
        juengster = max(kern.verlauf_lesen(), key=lambda e: e["zeit"], default=None)
        self.query_one("#frage", Eingabe).beispiel_setzen(
            (juengster["frage"] or juengster["antwort"]) if juengster else STANDARDTEXT)
        self.status_zeigen("Lade Modelllisten …")
        self.listen_laden(False)
        if not kern.schluessel_laden():
            self.action_schluessel()

    def action_schluessel(self, danach: Callable[[], None] | None = None):
        """Dialog für den Schlüssel. danach läuft, wenn er gespeichert wurde (z. B. der Start eines Durchgangs)."""
        if isinstance(self.screen, SchluesselDialog):
            return

        def fertig(gespeichert: bool | None):
            self.status_zeigen()
            if gespeichert and danach is not None:
                danach()

        self.push_screen(SchluesselDialog(), fertig)

    # ------------------------------------------------------------ Auswahl speichern

    def _auswahl_laden(self):
        auswahl = dict(STANDARD)
        try:
            gespeichert = json.loads(AUSWAHL.read_text(encoding="utf-8"))
            auswahl.update({k: v for k, v in gespeichert.items() if k in STANDARD})
        except (FileNotFoundError, ValueError):
            pass
        if auswahl["sprache"] not in kern.SPRACHEN:
            auswahl["sprache"] = "de"
        return auswahl

    def auswahl_speichern(self):
        if self.listen is not None:
            self.auswahl.update(
                stt=self.query_one("#liste_stt", Auswahlliste).reihenfolge(),
                chat=self.query_one("#liste_chat", Auswahlliste).reihenfolge(),
                tts=self.query_one("#liste_tts", Auswahlliste).reihenfolge(),
                stimmen=self.query_one("#liste_stimmen", Auswahlliste).reihenfolge(),
            )
        AUSWAHL.write_text(json.dumps(self.auswahl, ensure_ascii=False, indent=1), encoding="utf-8")
        self.auswahl_info_zeigen()

    # ------------------------------------------------------------ Modelllisten

    def status_zeigen(self, text=""):
        schluessel = "vorhanden" if kern.schluessel_laden() else "fehlt (Strg+K)"
        teile = [f"Schlüssel: {schluessel}"]
        if text or self.listen_hinweis:
            teile.append(text or self.listen_hinweis)
        self.query_one("#status", Static).update(" · ".join(teile))

    @work(thread=True, exclusive=True, group="listen")
    def listen_laden(self, neu: bool):
        try:
            listen, hinweis = kern.modelllisten(neu)
        except Abbruch as fehler:
            self.call_from_thread(self.notify, str(fehler), severity="error", timeout=10)
            self.call_from_thread(self.status_zeigen, "keine Modelllisten")
            return
        self.call_from_thread(self.listen_da, listen, hinweis)

    def listen_da(self, listen: Modelllisten, hinweis):
        self.listen, self.listen_hinweis = listen, hinweis
        self.status_zeigen()
        for liste in self.query(Auswahlliste):
            liste.zdr = listen.zdr
        self.query_one("#liste_chat", Auswahlliste).nur_zdr = self.auswahl["nur_zdr"]
        stt = sorted(listen.stt, key=lambda m: (m.zeitversetzt, m.name))
        # Was es nicht mehr gibt, fällt aus der gespeicherten Auswahl.
        bekannt = {m.id for m in listen.stt} | {m.id for m in listen.chat} | {m.id for m in listen.tts}
        bekannt |= {s.schluessel for s in listen.stimmen}
        # Alte Auswahl mit Anbieter (z. B. mistral/mistral-small-2603) wird zum Modell ohne Anbieter.
        self.auswahl["chat"] = list(dict.fromkeys(m.id for w in self.auswahl["chat"] if (m := listen.chat_modell(w))))
        for teil in ("stt", "chat", "tts", "stimmen"):
            self.auswahl[teil] = [w for w in self.auswahl[teil] if w in bekannt]
        self.query_one("#liste_stt", Auswahlliste).setzen(
            [(m.id, Listenzeile(m.name, m.zdr, (preis_stt(m),), "zeitversetzt" if m.zeitversetzt else "",
                                (m.preis_minute,)), m.id)
             for m in stt], self.auswahl["stt"])
        self.query_one("#liste_chat", Auswahlliste).gewaehlt = set(self.auswahl["chat"])
        self.chat_liste_fuellen()
        self.query_one("#liste_tts", Auswahlliste).setzen(
            [(m.id, Listenzeile(m.id, m.zdr, (preis_tts(m),), sortwerte=(m.preis_1000,)), m.id)
             for m in listen.tts], self.auswahl["tts"])
        self.query_one("#liste_stimmen", Auswahlliste).gewaehlt = set(self.auswahl["stimmen"])
        self.stimmfilter_fuellen()
        self.stimmen_fuellen()
        self.zahlen_zeigen()
        self.auswahl_info_zeigen()

    def chat_liste_fuellen(self):
        if self.listen is None:
            return
        liste = self.query_one("#liste_chat", Auswahlliste)
        # Bilderzeuger und Programmiermodelle nur auf Wunsch; angekreuzte bleiben sichtbar, damit man sie abwählen kann
        modelle = [m for m in self.listen.chat
                   if not m.spezial or self.auswahl["spezialmodelle"] or m.id in liste.gewaehlt]
        # Je Modell eine Zeile, den Anbieter sucht Eden AI bei jeder Anfrage selbst aus.
        liste.setzen(
            [(m.id, Listenzeile(m.name, m.zdr, (datum_kurz(m.erschienen), index_text(m.index), preis_chat_spalte(m)),
                                " · ".join(t for t in (m.spezial, rabatt_text(m.guenstigster)) if t),
                                (m.erschienen, m.index,
                                            None if m.preis_aus is None else (m.preis_aus, m.preis_ein or 0))),
              f"{m.id} {' '.join(e.anbieter for e in m.endpunkte)} {m.beschreibung}") for m in modelle])
        self.chat_detail_zeigen()

    def stimmfilter_fuellen(self):
        assert self.listen is not None
        # Mehrsprachige Stimmen zählen nur mit ihrer eigenen Sprache, sonst stünde hier fast jede Sprache.
        codes = sorted({c for s in self.listen.stimmen for c in (s.sprachen[:1] if s.mehrsprachig else s.sprachen)})
        basen = sorted({c.split("-")[0].lower() for c in codes})
        optionen = [("alle", "alle")]
        for b in basen:
            name = kern.SPRACHEN.get(b)
            optionen.append((f"{b}-* ({name})" if name else f"{b}-*", f"{b}-*"))
            optionen += [(f"   {c}", c) for c in codes if c.split("-")[0].lower() == b and c.lower() != b]
        filter_ = self.query_one("#stimmfilter", Select)
        self._filterwerte = [w for _, w in optionen]
        if self.auswahl["stimmenfilter"] not in self._filterwerte:
            self.auswahl["stimmenfilter"] = "alle"
        with filter_.prevent(Select.Changed):
            filter_.set_options(optionen)
            filter_.value = self.auswahl["stimmenfilter"]

    def stimmen_fuellen(self):
        if self.listen is None:
            return
        modelle = set(self.query_one("#liste_tts", Auswahlliste).gewaehlt)
        filter_ = self.auswahl["stimmenfilter"]
        eintraege = []
        for s in self.listen.stimmen:
            if s.tts not in modelle:
                continue
            gewaehlt = s.schluessel in self.query_one("#liste_stimmen", Auswahlliste).gewaehlt
            if not s.passt_zu(filter_, self.auswahl["mehrsprachige"]) and not gewaehlt:
                continue
            geschlecht = {"m": "m", "f": "w", "w": "w"}.get(s.geschlecht[:1].lower(), s.geschlecht[:1])
            eintraege.append((s.schluessel, Listenzeile(s.anzeige, self.listen.zdr(s.tts),
                                                        (s.sprachen_text, geschlecht), s.tts),
                              f"{s.anzeige} {s.tts} {s.sprachen_text} {s.geschlecht}"))
        self.query_one("#liste_stimmen", Auswahlliste).setzen(eintraege)
        self.zahlen_zeigen()  # sonst stimmt der Zähler erst nach dem nächsten Häkchen

    def zahlen_zeigen(self):
        for teil in ("stt", "chat", "tts", "stimmen"):
            liste = self.query_one(f"#liste_{teil}", Auswahlliste)
            mit_zdr = sum(1 for w, _, _ in liste.eintraege if liste.zdr(w) is True)
            self.query_one(f"#zahl_{teil}", Static).update(
                f"{len(liste.gewaehlt)} von {len(liste.eintraege)} angekreuzt · {mit_zdr} mit ZDR")

    # ------------------------------------------------------------ Ereignisse im Reiter Modelle

    @on(Input.Changed, "#suche_stt")
    def suche_stt(self, event: Input.Changed):
        self.query_one("#liste_stt", Auswahlliste).filtern(event.value)

    @on(Input.Changed, "#suche_chat")
    def suche_chat(self, event: Input.Changed):
        self.query_one("#liste_chat", Auswahlliste).filtern(event.value)

    @on(Input.Changed, "#suche_stimmen")
    def suche_stimmen(self, event: Input.Changed):
        self.query_one("#liste_stimmen", Auswahlliste).filtern(event.value)

    @on(Checkbox.Changed, "#spezialmodelle")
    def spezialmodelle_geaendert(self, event: Checkbox.Changed):
        self.auswahl["spezialmodelle"] = event.value
        self.chat_liste_fuellen()
        self.zahlen_zeigen()
        self.auswahl_speichern()

    @on(SelectionList.SelectionHighlighted, "#liste_chat")
    def chat_detail_zeigen(self):
        detail = self.query_one("#chat_detail", Static)
        liste = self.query_one("#liste_chat", Auswahlliste)
        m = None
        if self.listen is not None and liste.highlighted is not None and liste.highlighted < liste.option_count:
            m = self.listen.chat_modell(liste.get_option_at_index(liste.highlighted).value)
        if m is None:
            detail.update("")
            return
        zdr = {True: "ja, Anfragen gehen nur an Anbieter ohne Speicherung", False: "nein",
               None: "keine Angabe"}[m.zdr]
        zeilen = [Content.assemble((m.name, f"bold {ZDR_FARBE[m.zdr]}"), ("  ·  Zero Data Retention: ", "dim"), zdr)]
        anbieter = []
        for e in m.endpunkte:
            preis = "?" if e.preis_ein is None or e.preis_aus is None else \
                f"{komma(e.preis_ein, 2)} / {komma(e.preis_aus, 2)}"
            gesperrt = bool(m.zdr) and e.zdr is not True
            if e.rabatt:
                preis += f" (−{komma(e.rabatt * 100, 0)} %)"
            eintrag = (f"{e.anbieter} {preis}" + (" (ohne ZDR, gesperrt)" if gesperrt else ""),
                       "dim strike" if gesperrt else "")
            if eintrag not in anbieter:  # derselbe Anbieter unter zwei Namen, z. B. mistral-5-nano und mistral-5-0-nano
                anbieter.append(eintrag)
        teile = [("Anbieter (Eden AI wählt): " if len(anbieter) > 1 else "Anbieter: ", "dim")]
        for i, a in enumerate(anbieter):
            teile += ([(" · ", "dim")] if i else []) + [a]
        zeilen.append(Content.assemble(*teile))
        angaben = []
        if m.erschienen:
            angaben.append(f"erschienen {datum_lang(m.erschienen)}")
        if m.index is not None:
            angaben.append(f"Intelligence Index {index_text(m.index)}")
        preise = {(e.preis_ein, e.preis_aus) for e in m.erlaubte_endpunkte()}
        angaben.append(f"Preis {'ab ' if len(preise) > 1 else ''}{preis_chat(m)} $ "
                       "je 1 Mio. Token (Eingabe / Ausgabe)")
        g = m.guenstigster
        if g and g.rabatt and g.regulaer_ein is not None and g.regulaer_aus is not None:
            ende = f"bis {datum_lang(g.rabatt_bis[:10])}" if g.rabatt_bis else "Ende unbekannt"
            angaben.append(f"{rabatt_text(g)}, regulär {komma(g.regulaer_ein, 2)} / {komma(g.regulaer_aus, 2)} $ "
                           f"({ende})")
        if m.spezial:
            angaben.append("Spezialmodell: " + ("erzeugt Bilder" if m.spezial == "Bilder" else "fürs Programmieren"))
        angaben.append(f"Denkstufen: {', '.join(DENKSTUFE_DEUTSCH.get(x, x) for x in m.denkstufen)}"
                       + (" (denkt immer)" if m.denken_pflicht else "")
                       if m.denkstufen else "ohne einstellbares Denken")
        zeilen.append(Content(" · ".join(angaben)))
        if m.auslauf:
            zeilen.append(Content.styled(f"Wird bei Eden AI am {datum_lang(m.auslauf)} abgeschaltet.", "$warning"))
        if m.beschreibung:
            zeilen.append(Content.styled(m.beschreibung, "dim"))
        detail.update(Content("\n").join(zeilen))

    @on(SelectionList.SelectionToggled)
    def angekreuzt(self, event: SelectionList.SelectionToggled):
        liste = event.selection_list
        if liste.id == "liste_tts" and self.listen is not None:
            stimmen = self.query_one("#liste_stimmen", Auswahlliste)
            modell = event.selection.value
            if modell in liste.selected:
                eigene = self.listen.stimmen_von(modell)
                if len(eigene) == 1:
                    stimmen.gewaehlt.add(eigene[0].schluessel)
            else:
                stimmen.gewaehlt = {k for k in stimmen.gewaehlt if not k.startswith(modell + "|")}
            self.stimmen_fuellen()
        self.zahlen_zeigen()
        self.auswahl_speichern()

    @on(Select.Changed, "#stimmfilter")
    def stimmfilter_geaendert(self, event: Select.Changed):
        if self.listen is None or event.value not in self._filterwerte:
            return  # Meldung beim Aufbau, bevor die Sprachen da sind
        self.auswahl["stimmenfilter"] = str(event.value)
        self.stimmen_fuellen()
        self.auswahl_speichern()

    @on(Select.Changed, "#sprache")
    def sprache_geaendert(self, event: Select.Changed):
        sprache = str(event.value)
        if sprache == self.auswahl["sprache"]:
            return
        self.auswahl["sprache"] = sprache  # gilt sofort, auch wenn die Modelllisten noch laden
        if self.listen is None:
            self.auswahl["stimmenfilter"] = f"{sprache}-*"  # stimmfilter_fuellen übernimmt ihn nach dem Laden
        else:
            filter_ = self.query_one("#stimmfilter", Select)
            if f"{sprache}-*" in self._filterwerte:
                filter_.value = f"{sprache}-*"  # löst stimmfilter_geaendert aus
        self.auswahl_speichern()

    @on(Checkbox.Changed, "#nur_zdr")
    def nur_zdr_geaendert(self, event: Checkbox.Changed):
        self.auswahl["nur_zdr"] = event.value
        liste = self.query_one("#liste_chat", Auswahlliste)
        liste.nur_zdr = event.value
        liste.anzeigen()
        self.auswahl_speichern()

    @on(Checkbox.Changed, "#mehrsprachige")
    def mehrsprachige_geaendert(self, event: Checkbox.Changed):
        self.auswahl["mehrsprachige"] = event.value
        self.stimmen_fuellen()
        self.zahlen_zeigen()
        self.auswahl_speichern()

    @on(Select.Changed, "#denkaufwand")
    def denkaufwand_geaendert(self, event: Select.Changed):
        self.auswahl["denkaufwand"] = str(event.value)
        self.auswahl_speichern()

    @on(Checkbox.Changed, "#erkennen, #denken, #sprechen, #abspielen, #einheiten_ausschreiben")
    def stufe_geaendert(self, event: Checkbox.Changed):
        self.auswahl[str(event.checkbox.id)] = event.value
        self.query_one("#einheiten_ausschreiben", Checkbox).disabled = not self.auswahl["denken"]
        self.query_one("#denkaufwand", Select).disabled = not self.auswahl["denken"]
        self.knopf_beschriften()
        self.auswahl_speichern()

    def knopf_beschriften(self):
        knopf, feld = self.query_one("#start", Button), self.query_one("#frage", Input)
        if self.aufnahme is not None:
            knopf.variant, knopf.label = "error", f"■ Stopp {komma(self.aufnahme.sekunden(), 1)} s"
        elif self.auswahl["erkennen"]:
            knopf.variant, knopf.label = "primary", "● Aufnahme"
            feld.placeholder = "Start nimmt über das Mikrofon auf, der erkannte Text erscheint hier"
        else:
            knopf.variant, knopf.label = "primary", "Start"
            ziel = "das Sprachmodell" if self.auswahl["denken"] else "die Sprachausgabe"
            feld.placeholder = f"Text für {ziel}"

    # ------------------------------------------------------------ Durchgang

    def gewaehlte_stimmen(self) -> list[Stimme]:
        if self.listen is None:
            return []
        nach_schluessel = {s.schluessel: s for s in self.listen.stimmen}
        modelle = set(self.query_one("#liste_tts", Auswahlliste).gewaehlt)
        return [nach_schluessel[k] for k in self.query_one("#liste_stimmen", Auswahlliste).reihenfolge()
                if k in nach_schluessel and nach_schluessel[k].tts in modelle]

    def auftrag(self, art, **kwargs):
        stt = self.query_one("#liste_stt", Auswahlliste).reihenfolge() if self.listen else []
        chat = []
        if self.listen is not None:
            chat = [m for k in self.query_one("#liste_chat", Auswahlliste).reihenfolge()
                    if (m := self.listen.chat_modell(k))]
        return Auftrag(art=art, sprache=self.auswahl["sprache"], stt=stt, chat=chat,
                       stimmen=self.gewaehlte_stimmen(), denken=self.auswahl["denken"],
                       sprechen=self.auswahl["sprechen"], einheiten_ausschreiben=self.auswahl["einheiten_ausschreiben"],
                       denkaufwand=None if self.auswahl["denkaufwand"] == "wenig" else self.auswahl["denkaufwand"],
                       **kwargs)

    def auswahl_info_zeigen(self):
        if self.listen is None:
            return
        a = self.auftrag("mikrofon" if self.auswahl["erkennen"] else "text")
        schritte = []
        if a.erkennen:
            schritte.append(f"Erkennen mit {len(a.stt)} Modell{'' if len(a.stt) == 1 else 'en'}")
        if a.denken:
            schritte.append(f"Denken mit {len(a.chat)} Sprachmodell{'' if len(a.chat) == 1 else 'en'}")
        if a.sprechen:
            schritte.append(f"Sprechen mit {len(a.stimmen)} Stimme{'' if len(a.stimmen) == 1 else 'n'}")
        if not schritte:
            teile = [Content.styled("Keine Stufe angekreuzt.", "$warning")]
        else:
            if a.sprechen:
                n = a.anzahl_toene()
                ergebnis = f"{n} Tondatei{'' if n == 1 else 'en'}"
            elif a.denken:
                n = a.anzahl_zeilen()
                ergebnis = f"{n} Antwort{'' if n == 1 else 'en'} ohne Ton"
            else:
                ergebnis = "nur der erkannte Text"
            teile = [Content(" → ".join(schritte) + f" = {ergebnis}")]
        im_einsatz = (a.stt if a.erkennen else []) + ([c.id for c in a.chat] if a.denken else []) \
            + ([s.tts for s in a.stimmen] if a.sprechen else [])
        ohne_zdr = [w for w in im_einsatz if self.listen.zdr(w) is not True]
        if ohne_zdr:
            chat_ohne = any(c.id in ohne_zdr for c in a.chat) if a.denken else False
            stil = "bold $error" if self.auswahl["nur_zdr"] and chat_ohne else "$warning"
            namen = ", ".join(dict.fromkeys(w.removeprefix(kern.ASYNC) for w in ohne_zdr))
            teile.append(Content.styled(f"Ohne bestätigte Zero Data Retention: {namen}", stil))
        sprache = self.auswahl["sprache"]
        fremd = [s for s in a.stimmen if a.sprechen and s.sprachen and not s.passt_zu(f"{sprache}-*")]
        if fremd:
            s, name = fremd[0], kern.SPRACHEN[sprache]
            if len(fremd) == 1:
                hinweis = f"Hinweis: Stimme {s.anzeige} spricht {s.sprachen_text}, Gesprächssprache ist {name}."
            else:
                hinweis = (f"Hinweis: {len(fremd)} Stimmen sprechen kein {name} "
                           f"(z. B. {s.anzeige}: {s.sprachen_text}).")
            teile.append(Content.styled(hinweis, "$warning"))
        self.query_one("#auswahl_info", Static).update(Content("\n").join(teile))

    @on(Input.Submitted, "#frage")
    @on(Button.Pressed, "#start")
    def start_gedrueckt(self):
        self.action_start()

    def action_start(self):
        if self.aufnahme is not None or self.auswahl["erkennen"]:
            self.aufnahme_umschalten()
        else:
            self.starten(self.auftrag("text", frage=self.query_one("#frage", Input).value))

    def aufnahme_umschalten(self):
        if self.aufnahme is None:
            if self._laeuft:
                self.notify("Ein Durchgang läuft noch.", severity="warning")
                return
            if fehlt := self.auftrag("mikrofon").fehlt():
                self.notify(fehlt, severity="warning")
                return
            self.wiedergabe.stoppen()
            try:
                self.aufnahme = kern.Aufnahme()
            except Abbruch as fehler:
                self.notify(str(fehler), severity="error")
                return
            self._uhr = self.set_interval(0.2, self.knopf_beschriften)
            self.knopf_beschriften()
            return
        aufnahme, self.aufnahme = self.aufnahme, None
        if self._uhr is not None:
            self._uhr.stop()
        self.knopf_beschriften()
        ziel = Path(self._tmp.name) / "aufnahme.wav"
        try:
            sekunden = aufnahme.beenden(ziel)
        except Abbruch as fehler:
            self.notify(str(fehler), severity="error")
            return
        self.notify(f"{komma(sekunden, 1)} s aufgenommen.")
        self.starten(self.auftrag("mikrofon", aufnahme=ziel))

    def starten(self, auftrag: Auftrag):
        if self._laeuft:
            self.notify("Ein Durchgang läuft noch. Esc bricht ihn ab.", severity="warning")
            return
        if fehlt := auftrag.fehlt():
            self.notify(fehlt + (" (Reiter F2)" if "angekreuzt" in fehlt else ""), severity="warning")
            return
        if not kern.schluessel_laden():
            self.action_schluessel(lambda: self.starten(auftrag))
            return
        n = auftrag.anzahl_zeilen()
        if n >= BESTAETIGEN_AB:
            def antwort(ja: bool | None):
                if ja:
                    self._los(auftrag)
            teile = ([f"{len(auftrag.chat)} Sprachmodelle"] if auftrag.denken else []) + \
                ([f"{len(auftrag.stimmen)} Stimmen"] if auftrag.sprechen else [])
            was = "Tondateien" if auftrag.sprechen else "Antworten"
            self.push_screen(Bestaetigung(f"{n} {was} erzeugen?\n\n" + " × ".join(teile)), antwort)
            return
        self._los(auftrag)

    def _los(self, auftrag: Auftrag):
        self.wiedergabe.stoppen()
        self.query_one("#anhoeren", Button).display = False
        self._laeuft = True
        self._abbruch = threading.Event()
        self.query_one("#stt_ergebnis", Static).update("Läuft …")
        self.query_one("#summe", Static).update("")
        self.query_one("#antwort_detail", Textzeile).zeigen("", "")
        self.tabelle_zeigen(False)
        self.query_one("#ergebnisse", ErgebnisTabelle).clear()
        self.action_reiter("durchgang")
        self.durchgang_laufen(auftrag, self._abbruch)

    @work(thread=True, group="durchgang")
    def durchgang_laufen(self, auftrag: Auftrag, abbruch):
        d = Durchgang(auftrag, lambda art, daten: self.call_from_thread(self.gemeldet, art, daten), abbruch)
        self.durchgang = d
        try:
            d.ausfuehren()
        except Abbruch as fehler:
            self.call_from_thread(self.durchgang_gescheitert, str(fehler))
        except Exception as fehler:  # damit die Oberfläche nicht hängen bleibt
            self.call_from_thread(self.durchgang_gescheitert, f"Unerwarteter Fehler: {fehler!r}")

    def durchgang_gescheitert(self, meldung):
        self._laeuft = False
        self.query_one("#summe", Static).update(Content.styled(meldung, "bold $error"))
        self.notify(meldung, severity="error", timeout=8)
        self.verlauf_zeigen()

    def gemeldet(self, art, daten):
        tabelle = self.query_one("#ergebnisse", ErgebnisTabelle)
        if art == "zeilen":
            self.tabelle_zeigen(bool(daten))
            for z in daten:
                tabelle.add_row(*self._zellen(z), key=str(z.nr))
        elif art == "zeile":
            for spalte, wert in zip(ERGEBNIS_SPALTEN,
                                    self._zellen(daten)):
                tabelle.update_cell(str(daten.nr), spalte, wert, update_width=True)
            self.ergebnis_markiert()
        elif art == "stt":
            self._stt_zeigen()
        elif art == "frage":
            self._stt_zeigen()
            lauf = self.durchgang
            if lauf is not None:  # Die Zeilen stehen schon da, bevor der Text erkannt ist.
                for z in lauf.zeilen:
                    tabelle.update_cell(str(z.nr), "Eingabe", kurz(lauf.frage, 40), update_width=True)
            if lauf is not None and lauf.auftrag.erkennen and lauf.frage:
                # Der erkannte Text landet im Eingabefeld, um ihn bearbeiten oder erneut schicken zu können.
                self.query_one("#frage", Eingabe).beispiel_setzen(lauf.frage)
        elif art == "fertig":
            self._laeuft = False
            d: Durchgang = daten
            # Der verwendete Text bleibt als Beispiel stehen: Start schickt ihn noch einmal, Tippen ersetzt ihn.
            feld = self.query_one("#frage", Eingabe)
            if d.frage and feld.value.strip() == d.frage.strip():
                feld.beispiel_setzen(feld.value)
            fertig = [z for z in d.zeilen if z.status == "fertig"]
            fehler = len(d.zeilen) - len(fertig)
            text = f"Gesamtkosten des Durchgangs: {kern.cent(d.gesamtkosten)}"
            if fehler:
                text += f" · {fehler} Zeile(n) mit Fehler"
            self.query_one("#summe", Static).update(text)
            self.verlauf_zeigen()
            if d.zeilen:
                tabelle.focus()
            else:
                self.query_one("#frage", Input).focus()
            if self.auswahl["abspielen"]:
                self.alle_hoeren()  # alle Tondateien nacheinander, in der Reihenfolge der Tabelle

    def tabelle_zeigen(self, sichtbar: bool):
        self.query_one("#ergebnisse", ErgebnisTabelle).display = sichtbar
        self.query_one("#fueller", Static).display = not sichtbar

    def _stt_zeigen(self):
        d = self.durchgang
        if d is None:
            return
        zeilen = []
        mehrere = len(d.stt) > 1
        for e in d.stt:
            if e.fehler:
                zeilen.append(Content.assemble(("✗ ", "$error"), e.modell.removeprefix(kern.ASYNC),
                                               (f": {e.fehler}", "$error")))
            elif e.text:
                teile = [("⚠ ", "$warning") if e.schleife else ("✓ ", "$success"), e.modell.removeprefix(kern.ASYNC),
                         (f"  {komma(e.dauer, 1)} s  {kern.cent(e.kosten)}  ", "dim")]
                if e.schleife:
                    teile.append((f"hat sich verhakt ({e.schleife} wiederholt, gekürzt)  ", "$warning"))
                if mehrere:  # bei einem Modell steht der Text nur einmal da, unter „Erkannt“
                    teile.append(kurz(e.text, 110))
                zeilen.append(Content.assemble(*teile))
            else:
                zeilen.append(Content.assemble("… ", e.modell.removeprefix(kern.ASYNC), (" läuft", "dim")))
        if d.frage:
            if d.auftrag.erkennen:
                kopf = f"Erkannt ({d.stt_modell.removeprefix(kern.ASYNC)}): "
            else:
                kopf = "Eingabe: "
            zeilen.append(Content.assemble((kopf, "bold"), d.frage))
        self.query_one("#stt_ergebnis", Static).update(Content("\n").join(zeilen))

    def _zellen(self, z: Zeile):
        stimme = Content.assemble(z.stimme.anzeige, (f"  {z.stimme.tts}", "dim")) if z.stimme else Content("–")
        if z.status == "fertig":
            dauer, kosten = f"{komma(z.dauer, 1)} s", kern.cent(z.kosten)
            antwort = Content(kurz(z.antwort, 90))
        elif z.status == "fehler":
            dauer, kosten = "Fehler", ""
            antwort = Content.styled(z.fehler, "$error")
        else:
            dauer, kosten, antwort = ("läuft …" if z.status == "läuft" else "wartet"), "", Content("")
        eingabe = kurz(self.durchgang.frage, 40) if self.durchgang else ""
        modell = Content.assemble(z.chat.id, (f"  {z.anbieter.split('/')[0]}", "dim")) if z.chat else Content("–")
        return str(z.nr), eingabe, modell, stimme, dauer, kosten, antwort

    @on(DataTable.RowHighlighted, "#ergebnisse")
    def ergebnis_markiert(self):
        tabelle = self.query_one("#ergebnisse", ErgebnisTabelle)
        z = None
        if tabelle.row_count:
            try:
                z = self._ergebniszeile(tabelle.coordinate_to_cell_key(tabelle.cursor_coordinate).row_key.value)
            except Exception:
                z = None
        detail = self.query_one("#antwort_detail", Textzeile)
        if z is None or not (z.antwort or z.fehler):
            detail.zeigen("", "")
        elif z.status == "fehler":
            detail.text, detail.display = "", True  # Fehlermeldungen kommen nicht ins Textfeld
            detail.update(Content.assemble((f"Zeile {z.nr}: ", "bold"), (z.fehler, "$error")))
        else:
            detail.zeigen(f"{'Antwort' if z.chat else 'Text'} {z.nr}: ", z.antwort)

    @on(DataTable.RowSelected, "#ergebnisse")
    def ergebnis_gewaehlt(self, event: DataTable.RowSelected):
        z = self._ergebniszeile(event.row_key.value)
        tabelle = self.query_one("#ergebnisse", ErgebnisTabelle)
        spalte, tabelle.klick_spalte = tabelle.klick_spalte, None
        # Klick auf Eingabe oder Antwort holt den Text ins Textfeld, sonst wird abgespielt.
        if z is not None and self.durchgang is not None and spalte in ("Eingabe", "Antwort"):
            text = self.durchgang.frage if spalte == "Eingabe" else z.antwort
            if text:
                self.query_one("#frage", Eingabe).beispiel_setzen(text)
            return
        if z is None or z.ton is None:
            return
        self.spielen([z.ton])

    def _ergebniszeile(self, schluessel):
        if self.durchgang is None or schluessel is None:
            return None
        for z in self.durchgang.zeilen:
            if str(z.nr) == schluessel:
                return z
        return None

    def letzte_aufnahme(self) -> Path | None:
        """Aufnahme des Durchgangs, der auf der ersten Seite steht. Ältere Aufnahmen stehen im Verlauf (F3)."""
        if self.durchgang is not None and self.durchgang.aufnahme is not None:
            return self.durchgang.aufnahme
        return None

    def anhoeren_zeigen(self):
        self.query_one("#anhoeren", Button).display = self.letzte_aufnahme() is not None

    @on(Button.Pressed, "#anhoeren")
    def aufnahme_des_durchgangs_hoeren(self):
        datei = self.letzte_aufnahme()
        if datei is None:
            return
        self.spielen([datei])

    def action_aufnahme_hoeren(self):
        if self.query_one("#reiter", TabbedContent).active == "verlauf_reiter":
            self.verlauf_aufnahme_hoeren()
        else:
            self.aufnahme_des_durchgangs_hoeren()

    def alle_hoeren(self):
        if self.durchgang is None:
            return
        toene = [z.ton for z in self.durchgang.zeilen if z.ton is not None]
        if toene:
            self.spielen(toene)

    # ------------------------------------------------------------ Abspielen

    def spielen(self, dateien: list[Path]):
        self.wiedergabe.stoppen()
        self._spiel_nr += 1
        self._abspielen(dateien, self._spiel_nr)

    @work(thread=True, group="spielen")
    def _abspielen(self, dateien: list[Path], nr: int):
        for datei in dateien:
            if nr != self._spiel_nr:
                return
            try:
                self.wiedergabe.spielen(datei)
            except Abbruch as fehler:
                self.call_from_thread(self.notify, str(fehler), severity="error")
                return

    def action_stopp(self):
        if self.aufnahme is not None:
            self.aufnahme.verwerfen()
            self.aufnahme = None
            if self._uhr is not None:
                self._uhr.stop()
            self.knopf_beschriften()
            self.notify("Aufnahme verworfen.")
        self._spiel_nr += 1
        self.wiedergabe.stoppen()
        if self._laeuft and self._abbruch is not None and not self._abbruch.is_set():
            self._abbruch.set()
            self.notify("Durchgang wird nach dem laufenden Aufruf abgebrochen.")

    # ------------------------------------------------------------ Verlauf

    def verlauf_zeigen(self):
        self.anhoeren_zeigen()
        # Ältestes oben; Zeilen eines Durchgangs bleiben zusammen.
        eintraege = sorted(kern.verlauf_lesen(), key=lambda e: (e["gruppe"], e["zeit"]))
        suche = self.query_one("#verlauf_suche", Input).value.casefold().split()
        if suche:
            felder = ("frage", "antwort", "chat", "stimme", "tts", "stt", "art")
            eintraege = [e for e in eintraege
                         if all(any(t in e[f].casefold() for f in felder) for t in suche)]
        self._verlauf = eintraege
        tabelle = self.query_one("#verlauf", VerlaufTabelle)
        markiert = tabelle.cursor_row
        tabelle.clear()
        zeilen, vorige = [], None
        for e in eintraege:
            zeit = kern.anzeige_zeit(e["zeit"]) if e["gruppe"] != vorige else "   〃"
            vorige = e["gruppe"]
            stufen = kern.stufen_von(e)
            # Jede Stufe hat ihre eigene Spalte, „–“ heißt: Stufe lief nicht.
            stt = e["stt"].removeprefix(kern.ASYNC) if "erkennen" in stufen and e["stt"] else "–"
            if "denken" in stufen and e["chat"]:
                chat = Content.assemble(e["chat"], (f"  {e['anbieter'].split('/')[0]}", "dim")) if e["anbieter"] \
                    else Content(e["chat"])
            else:
                chat = Content("–")
            if "sprechen" in stufen and e["tts"]:
                ausgabe = Content.assemble(e["stimme"] or "?", (f"  {e['tts']}", "dim"))
            else:
                ausgabe = Content("–")
            dauer = f"{e['dauer']} s" if e["dauer"] else ""
            kosten = f"{e['kosten']} ct" if e["kosten"] else ""
            zeilen.append([zeit, stufen_kurz(stufen), stt, chat, ausgabe, dauer, kosten, e["frage"] or e["antwort"]])
        # Der Text bekommt den Platz, den die übrigen Spalten übrig lassen.
        breiten = [max([len(n)] + [cell_len(str(z[i])) for z in zeilen]) + 2
                   for i, n in enumerate(VERLAUF_SPALTEN[:-1])]
        # Rand: Polster der Textspalte, senkrechter Rollbalken und Rahmen
        platz = max(40, self.size.width - sum(breiten) - 8)
        for i, z in enumerate(zeilen):
            tabelle.add_row(*z[:-1], kurz(z[-1], platz), key=str(i))
        if zeilen:
            # Beim ersten Aufbau und wenn neue Einträge dazukommen, steht der Cursor auf dem neuesten (unten).
            if len(zeilen) != getattr(self, "_verlauf_anzahl", None):
                markiert = len(zeilen) - 1
            tabelle.move_cursor(row=min(markiert, len(zeilen) - 1))
        self._verlauf_anzahl = len(zeilen)
        if not eintraege:
            self.query_one("#vd_kopf", Static).update("Keine Einträge." if suche else
                                                      f"Noch keine Einträge in {kern.verlauf_datei()}.")
            for name in ("#vd_frage", "#vd_antwort"):
                self.query_one(name, Textzeile).zeigen("", "")
            self.query_one("#vd_modelle", Static).update("")

    def on_resize(self):
        if self.is_mounted:
            self.call_after_refresh(self.verlauf_zeigen)

    @on(Input.Changed, "#verlauf_suche")
    def verlauf_suche(self):
        self.verlauf_zeigen()

    def _verlaufseintrag(self):
        tabelle = self.query_one("#verlauf", VerlaufTabelle)
        if not self._verlauf or tabelle.row_count == 0:
            return None
        try:
            schluessel = tabelle.coordinate_to_cell_key(tabelle.cursor_coordinate).row_key.value
        except Exception:
            return None
        return self._verlauf[int(schluessel)] if schluessel is not None else None

    @on(DataTable.RowHighlighted, "#verlauf")
    def verlauf_markiert(self):
        e = self._verlaufseintrag()
        if e is None:
            return
        self.query_one("#vd_kopf", Static).update(Content.assemble(
            ("Zeit:    ", "bold"), kern.anzeige_zeit(e["zeit"]),
            f"  ({e['art']}: {', '.join(kern.stufen_von(e)) or '?'}, "
            f"{kern.SPRACHEN.get(e['sprache'], e['sprache'] or 'Deutsch')})"))
        self.query_one("#vd_frage", Textzeile).zeigen("Frage:   ", e["frage"])
        self.query_one("#vd_antwort", Textzeile).zeigen("Antwort: ", e["antwort"])
        modelle = [e[s].removeprefix(kern.ASYNC) for s in ("stt", "chat") if e[s]]
        if e["chat"] and e["anbieter"]:
            modelle[-1] += f" über {e['anbieter'].split('/')[0]}"
        if e["chat"] and e["denken"]:
            modelle[-1] += f" (Denkaufwand {DENKSTUFE_DEUTSCH.get(e['denken'], e['denken'])})"
        if e["tts"]:
            modelle.append(e["tts"] + (f" ({e['stimme']})" if e["stimme"] else ""))
        kosten = f"{e['kosten']} ct" if e["kosten"] else "unbekannt"
        self.query_one("#vd_modelle", Static).update(Content.assemble(
            ("Modelle: ", "bold"), " · ".join(modelle), f" · {e['dauer'] or '?'} s · {kosten}"))

    @on(DataTable.RowSelected, "#verlauf")
    def verlauf_gewaehlt(self):
        e = self._verlaufseintrag()
        if e is None:
            return
        if not e["ton"]:
            return
        self.spielen([kern.ABLAGE / e["ton"]])

    def verlauf_aufnahme_hoeren(self):
        e = self._verlaufseintrag()
        if e is None:
            return
        if not e["aufnahme"]:
            return
        self.spielen([kern.ABLAGE / e["aufnahme"]])

    def text_ins_feld(self, text: str):
        """Text als Beispiel ins Eingabefeld auf F1 holen (Start schickt ihn, Tippen ersetzt ihn)."""
        self.query_one("#frage", Eingabe).beispiel_setzen(text)
        if self.query_one("#reiter", TabbedContent).active != "durchgang":
            self.action_reiter("durchgang")

    def verlauf_neu_fragen(self):
        e = self._verlaufseintrag()
        if e is None:
            return
        feld = self.query_one("#frage", Eingabe)
        feld.text_setzen(e["frage"] or e["antwort"])
        self.action_reiter("durchgang")
        feld.focus()

    # ------------------------------------------------------------ Allgemein

    def action_reiter(self, reiter: str):
        # Der Fokus muss mitwandern. Sonst holt textual den Reiter mit dem fokussierten Element zurück.
        ziel = {"durchgang": "#frage", "modelle": "#liste_chat", "verlauf": "#verlauf"}[reiter]
        self.set_focus(None)
        self.query_one("#reiter", TabbedContent).active = "verlauf_reiter" if reiter == "verlauf" else reiter
        self.call_after_refresh(self.query_one(ziel).focus)

    def action_neu_laden(self):
        self.status_zeigen("Lade Modelllisten …")
        self.listen_laden(True)

    async def action_quit(self):
        self.wiedergabe.stoppen()
        if self.aufnahme is not None:
            self.aufnahme.verwerfen()
        if self._abbruch is not None:
            self._abbruch.set()
        self._tmp.cleanup()
        self.exit()


def starten():
    SprachtestApp().run()
