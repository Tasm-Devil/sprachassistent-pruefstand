"""Kern von sprachtest: Eden AI (EU), Modelllisten, Aufnahme, Wiedergabe, Verlauf und Durchgänge.

Braucht nur requests. Die Oberfläche (oberflaeche.py) und die Aufrufe ohne Oberfläche (sprachtest.py)
bauen darauf auf.
"""

import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import requests

ORDNER = Path(__file__).parent
BASIS = "https://api.eu.edenai.run/v3"
SCHLUESSELDATEI = ORDNER / "schluessel.txt"
ABLAGE = ORDNER / "ausgabe"
VERLAUF_NAME = "verlauf.txt"
CACHE = ORDNER / "modelle_cache.json"
CACHE_ALTER = 24 * 3600
CACHE_VERSION = 6  # 6: Rabatte; 5: ein Eintrag je Modell, Eden AI wählt den Anbieter; 2: Zero Data Retention, 3: Erscheinungsdatum und Index von OpenRouter, 4: Spezialmodelle
OPENROUTER = "https://openrouter.ai/api/v1/models"  # frei abrufbar, ohne Schlüssel

STT_MODELL = "ovhcloud/whisper-large-v3-turbo"
CHAT_MODELL = "mistral-5-nano"  # in beiden Testaufgaben richtig, schnell und billig
TTS_MODELL = "amazon/neural"
STIMME = "Daniel"
ASYNC = "audio/speech_to_text_async/"

SPRACHEN = {
    "de": "Deutsch", "en": "Englisch", "fr": "Französisch", "es": "Spanisch",
    "it": "Italienisch", "nl": "Niederländisch", "pl": "Polnisch", "tr": "Türkisch",
}

SYSTEM = (
    "Du bist ein Sprachassistent. Antworte immer auf {sprache}, in höchstens zwei kurzen Sätzen. "
    "Deine Antwort wird vorgelesen: keine Listen, kein Markdown, keine Emojis. {zahlen}"
)
# Zahlen bleiben Ziffern: Das lesen die Stimmen richtig, und es spart Zeichen und damit Kosten.
# Einheiten, Hochzahlen und Formelzeichen dagegen lesen viele Stimmen falsch vor („mA“, „10²⁴“, „ρ₀“).
EINHEITEN = {
    True: "Zahlen als Ziffern schreiben (z. B. 1,49 oder 2027), aber Einheiten, Hochzahlen, Formelzeichen und "
          "griechische Buchstaben in Worten ausschreiben, z. B. Milliampere statt mA, Meter pro Sekunde statt m/s, "
          "zehn hoch vierundzwanzig statt 10²⁴, rho null statt ρ₀.",
    False: "Zahlen, Einheiten und Formeln in üblicher Schreibweise, z. B. 5 mA oder 1,49 · 10²⁴ kg.",
}

# Vom geringsten zum höchsten Denkaufwand, wie ihn /v3/models angibt.
DENKSTUFEN = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
WARTEZEIT_ASYNC = 180


class Abbruch(Exception):
    """Ein Schritt ist gescheitert. Die Meldung ist für den Nutzer gedacht."""


def komma(zahl, stellen):
    return f"{zahl:.{stellen}f}".replace(".", ",")


def cent(dollar):
    """Kosten in Cent als Text, z. B. '0,0213 ct'."""
    return "unbekannt" if dollar is None else f"{komma(dollar * 100, 4)} ct"


def _geld(wert):
    """Kosten kommen je nach Schnittstelle als Zahl oder als Text."""
    if wert is None or wert == "":
        return None
    try:
        return float(wert)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- Eden AI

def schluessel_laden():
    """Liest den Schlüssel aus schluessel.txt, None, wenn die Datei fehlt oder leer ist."""
    try:
        return SCHLUESSELDATEI.read_text(encoding="utf-8").strip() or None
    except FileNotFoundError:
        return None


def schluessel_speichern(schluessel):
    """Schreibt den Schlüssel nach schluessel.txt, nur für den eigenen Benutzer lesbar (600)."""
    schluessel = schluessel.strip()
    if not schluessel:
        raise ValueError("leerer Schlüssel")
    # Erst in eine neue Datei mit 600 schreiben (mkstemp legt sie so an), dann ersetzen: Der Schlüssel liegt nie in
    # einer Datei mit offeneren Rechten, auch wenn die alte schluessel.txt welche hatte.
    nummer, name = tempfile.mkstemp(dir=SCHLUESSELDATEI.parent, prefix=".schluessel-")
    try:
        with os.fdopen(nummer, "w", encoding="utf-8") as f:
            f.write(schluessel + "\n")
        os.replace(name, SCHLUESSELDATEI)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _bedient(ergebnis):
    """Wer geantwortet hat, laut Eden AI, z. B. tensorx/deepseek/deepseek-v4.1-flash-1214."""
    zusammenfassung = (ergebnis.get("edenai_metadata") or {}).get("summary") or ""
    treffer = re.search(r"served=(\S+)", zusammenfassung)
    return treffer.group(1).rstrip(",") if treffer else (ergebnis.get("provider") or "")


def anfrage(methode, pfad, mit_schluessel=True, headers=None, timeout=90, **kwargs):
    kopf = dict(headers or {})
    if mit_schluessel and (schluessel := schluessel_laden()):
        kopf["Authorization"] = f"Bearer {schluessel}"
    try:
        antwort = requests.request(methode, BASIS + pfad, headers=kopf, timeout=timeout, **kwargs)
    except requests.RequestException as fehler:
        raise Abbruch(f"Keine Verbindung zu Eden AI: {fehler}") from None
    if not antwort.ok:
        raise Abbruch(f"Fehler {antwort.status_code} bei {pfad}: {antwort.text[:300]}")
    return antwort


# ---------------------------------------------------------------- Modelllisten

@dataclass
class SttModell:
    id: str
    preis_minute: float | None = None  # Dollar
    zdr: bool | None = None  # Zero Data Retention laut Eden AI, None = keine Angabe

    @property
    def zeitversetzt(self):
        return self.id.startswith(ASYNC)

    @property
    def name(self):
        return self.id.removeprefix(ASYNC)


@dataclass
class Endpunkt:
    """Ein Anbieter, der ein Modell bereitstellt, z. B. tensorx/deepseek/deepseek-v4.1-flash-1214."""
    id: str
    preis_ein: float | None = None  # Dollar je 1 Mio. Token
    preis_aus: float | None = None
    zdr: bool | None = None
    rabatt: float | None = None  # z. B. 0.5 = 50 % billiger als der reguläre Preis
    rabatt_bis: str | None = None  # Ende des Rabatts laut Eden AI, oft unbekannt
    regulaer_ein: float | None = None  # regulärer Preis, nur bei Rabatt
    regulaer_aus: float | None = None

    @property
    def anbieter(self):
        return self.id.split("/", 1)[0]


@dataclass
class ChatModell:
    """Ein Modell, egal bei welchem Anbieter. Eden AI sucht bei jeder Anfrage selbst einen Anbieter aus und weicht
    bei einem Fehler auf den nächsten aus."""
    id: str  # ohne Anbieter, z. B. deepseek-v4.1-flash-1214
    preis_ein: float | None = None  # Dollar je 1 Mio. Token, beim günstigsten erlaubten Anbieter
    preis_aus: float | None = None
    denkaufwand: str | None = None  # wird als reasoning_effort geschickt
    denken_pflicht: bool = False
    zdr: bool | None = None  # True: mindestens ein Anbieter mit ZDR, dann gehen Anfragen nur an solche
    denkstufen: list[str] = field(default_factory=list)
    erschienen: str | None = None  # JJJJ-MM-TT laut OpenRouter
    index: float | None = None  # Intelligence Index von Artificial Analysis, über OpenRouter
    auslauf: str | None = None  # Abschaltdatum laut Eden AI
    beschreibung: str = ""
    spezial: str = ""  # "Bilder" (erzeugt Bilder, z. B. Nano Banana) oder "Programmieren", sonst leer
    endpunkte: list[Endpunkt] = field(default_factory=list)

    @property
    def guenstigster(self):
        """Der Anbieter, dessen Preis in der Liste steht."""
        mit_preis = [e for e in self.erlaubte_endpunkte() if e.preis_aus is not None]
        return min(mit_preis, key=lambda e: (e.preis_aus or 0, e.preis_ein or 0)) if mit_preis else None

    def __post_init__(self):
        self.endpunkte = [Endpunkt(**e) if isinstance(e, dict) else e for e in self.endpunkte]

    @property
    def name(self):
        return self.id

    def erlaubte_endpunkte(self):
        """Die Anbieter, an die Anfragen gehen dürfen: bei ZDR nur die mit ZDR."""
        return [e for e in self.endpunkte if e.zdr is True] if self.zdr else list(self.endpunkte)

    def denkstufe(self, wunsch=None):
        """Stufe für reasoning_effort: die niedrigste (wunsch None) oder die zum Wunsch nächstliegende, die das
        Modell kann. None, wenn das Modell keinen Denkaufwand annimmt."""
        stufen = self.denkstufen or ([self.denkaufwand] if self.denkaufwand else [])
        if not stufen:
            return None
        if wunsch is None or wunsch not in DENKSTUFEN:
            return stufen[0]
        ziel = DENKSTUFEN.index(wunsch)
        return min(stufen, key=lambda st: (abs(DENKSTUFEN.index(st) - ziel), DENKSTUFEN.index(st)))

    def max_tokens(self, stufe=None):
        # Denken verbraucht Token. Ohne Spielraum bliebe nach dem Denken keine Antwort übrig.
        if stufe in (None, "none") and not self.denken_pflicht:
            return 400
        return {"medium": 4000, "high": 8000, "xhigh": 16000, "max": 16000}.get(stufe or "", 2000)


@dataclass
class TtsModell:
    id: str
    preis_1000: float | None = None  # Dollar je 1000 Zeichen
    zdr: bool | None = None


@dataclass
class Stimme:
    tts: str
    id: str  # wird als voice geschickt, leer = Standardstimme des Modells
    name: str
    sprachen: list[str] = field(default_factory=list)
    geschlecht: str = ""

    @property
    def schluessel(self):
        return f"{self.tts}|{self.id}"

    @property
    def anzeige(self):
        return self.name or "(Standardstimme)"

    @property
    def mehrsprachig(self):
        """Stimmen wie Microsofts Multilingual nennen fast jede Sprache, die erste ist ihre eigene."""
        return len(self.sprachen) > 2

    @property
    def sprachen_text(self):
        if self.mehrsprachig:
            return f"{self.sprachen[0]} + {len(self.sprachen) - 1} weitere"
        return ", ".join(dict.fromkeys(self.sprachen)) or "?"

    def passt_zu(self, filter_, mehrsprachige=True):
        """filter_: 'alle', 'de-*' (alle Varianten) oder ein Code wie 'de-AT'."""
        if self.mehrsprachig and not mehrsprachige:
            return False
        if filter_ == "alle":
            return True
        if filter_.endswith("-*"):
            basis = filter_[:-2]
            return any(s.split("-")[0].lower() == basis for s in self.sprachen)
        return filter_ in self.sprachen


@dataclass
class Modelllisten:
    stt: list[SttModell]
    chat: list[ChatModell]
    tts: list[TtsModell]
    stimmen: list[Stimme]
    stand: str  # ISO-Zeit des Abrufs

    def chat_modell(self, modell_id):
        """Das Modell zu seiner ID. Eine alte ID mit Anbieter (z. B. mistral/mistral-small-2603) führt auch hin."""
        for c in self.chat:
            if c.id == modell_id:
                return c
        for c in self.chat:
            if any(e.id == modell_id for e in c.endpunkte):
                return c
        return None

    def zdr(self, wert):
        """ZDR eines Listeneintrags: Modell-ID oder Stimmen-Schlüssel 'tts|id' (zählt das TTS-Modell)."""
        wert = wert.split("|")[0] if "|" in wert else wert
        for m in itertools.chain(self.stt, self.chat, self.tts):
            if m.id == wert:
                return m.zdr
        return None

    def stimmen_von(self, tts):
        return [s for s in self.stimmen if s.tts == tts]

    def speichern(self, datei=None):
        datei = datei or CACHE
        datei.write_text(json.dumps({"version": CACHE_VERSION, **asdict(self)}, ensure_ascii=False),
                         encoding="utf-8")

    @classmethod
    def laden(cls, datei=None):
        d = json.loads((datei or CACHE).read_text(encoding="utf-8"))
        if d.get("version") != CACHE_VERSION:
            raise ValueError("Speicher aus einer älteren Version")
        return cls(stt=[SttModell(**x) for x in d["stt"]], chat=[ChatModell(**x) for x in d["chat"]],
                   tts=[TtsModell(**x) for x in d["tts"]], stimmen=[Stimme(**x) for x in d["stimmen"]],
                   stand=d["stand"])

    def alter(self):
        return (datetime.now() - datetime.fromisoformat(self.stand)).total_seconds()


def _denkaufwand(reasoning):
    stufen = (reasoning or {}).get("supported_efforts") or []
    bekannt = [s for s in DENKSTUFEN if s in stufen]
    return bekannt[0] if bekannt else None


def _preis_pro(modell, einheiten):
    """Preis aus /v3/info umgerechnet auf die gewünschte Menge (z. B. 1000 Zeichen, 60 Sekunden)."""
    p = modell.get("pricing") or {}
    if p.get("price_unit_type") == "free":
        return 0.0
    try:
        return float(p["price"]) / float(p["price_unit_quantity"]) * einheiten
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


def _info_modelle(info, unterfunktion):
    for f in info.get("features", []):
        for s in f.get("subfeatures", []):
            if f.get("name") == "audio" and s.get("name") == unterfunktion:
                yield from s.get("models", [])


def kern_text(text):
    return " ".join(str(text).split())


def _name_norm(name):
    """Modellname ohne Anbieter und Schreibvarianten, damit Eden AI und OpenRouter zusammenpassen.

    „-latest“ bleibt stehen: Sonst landete mistral-small-latest bei einem alten mistral-small.
    """
    n = name.lower().split("/")[-1].split(":")[0]
    n = re.sub(r"^(anthropic|mistral|meta|amazon|qwen|google|openai|deepseek)\.", "", n)
    n = n.replace("databricks-", "").replace(".", "-")
    n = re.sub(r"-v\d+(-\d+)?$", "", n)
    n = re.sub(r"-instruct$", "", n)
    return n


def datum_aus_name(name):
    """Viele Modelle tragen ihr Datum im Namen: mistral-large-2402 (JJMM), claude-…-20250929 (JJJJMMTT)."""
    if t := re.search(r"(?<!\d)(20[2-3]\d)-?([01]\d)-?([0-3]\d)(?!\d)", name):
        if 1 <= int(t[2]) <= 12:
            return f"{t[1]}-{t[2]}-{t[3]}"
    if t := re.search(r"(?<![\d.])(2[3-9])(0[1-9]|1[0-2])(?![\d.])", name):
        return f"20{t[1]}-{t[2]}-01"
    return None


PROGRAMMIERMODELL = re.compile(r"codestral|devstral|coder|vibe-cli|(^|[-./])code([-./]|$)|(^|-)fim(-|$)")


def _spezial(endpunkt, modell):
    """Modelle, die für einen Sprachassistenten nicht gedacht sind: Bilderzeuger und reine Programmiermodelle."""
    faehig = endpunkt.get("capabilities") or modell.get("capabilities") or {}
    if any(a != "text" for a in faehig.get("output_modalities") or ["text"]):
        return "Bilder"
    if PROGRAMMIERMODELL.search(modell["id"].lower()):
        return "Programmieren"
    return ""


def openrouter_ergaenzen(chat):
    """Erscheinungsdatum und Intelligence Index von OpenRouter dazuholen.

    Fehlt das Modell dort (oder OpenRouter ganz), gilt ersatzweise ein Datum im Namen.
    """
    for c in chat:
        c.erschienen = datum_aus_name(c.name)
    try:
        antwort = requests.get(OPENROUTER, timeout=30)
        antwort.raise_for_status()
        daten = antwort.json()["data"]
    except (requests.RequestException, ValueError, KeyError):
        return
    nach_name, nach_hf = {}, {}
    for m in daten:
        nach_name.setdefault(_name_norm(m["id"]), m)
        if m.get("hugging_face_id"):
            nach_hf.setdefault(m["hugging_face_id"].lower(), m)
    for c in chat:
        # Erst über die Hugging-Face-ID, dann über den Namen; jeweils auch so, wie ihn die einzelnen Anbieter schreiben.
        kandidaten = [nach_hf.get(h.lower()) for h in getattr(c, "hf", []) if h]
        kandidaten += [nach_name.get(_name_norm(n)) for n in [c.id] + [e.id for e in c.endpunkte]]
        treffer = [m for m in kandidaten if m is not None]
        if not treffer:
            continue
        if treffer[0].get("created"):
            c.erschienen = datetime.fromtimestamp(treffer[0]["created"]).strftime("%Y-%m-%d")
        for m in treffer:
            index = ((m.get("benchmarks") or {}).get("artificial_analysis") or {}).get("intelligence_index")
            if isinstance(index, (int, float)):
                c.index = index
                break


def modelllisten_holen():
    """Lädt alle Listen von Eden AI. Kostenlos, ohne Schlüssel."""
    stt = []
    for m in anfrage("GET", "/audio/transcriptions/models", mit_schluessel=False).json()["data"]:
        for e in m.get("endpoints") or []:
            sekunde = (e.get("pricing") or m.get("pricing") or {}).get("input_cost_per_second")
            stt.append(SttModell(e["id"], None if sekunde is None else sekunde * 60, e.get("zero_data_retention")))
    info = anfrage("GET", "/info", mit_schluessel=False).json()
    for m in _info_modelle(info, "speech_to_text_async"):
        stt.append(SttModell(m["model"], _preis_pro(m, 60), m.get("zero_data_retention")))

    chat = []
    for m in anfrage("GET", "/models", mit_schluessel=False).json()["data"]:
        if m.get("alias_of") or m["id"].startswith("~") or m.get("mode") != "chat":
            continue
        endpunkte = []
        for e in m.get("endpoints") or []:
            preis = e.get("pricing") or m.get("pricing") or {}
            ein, aus = preis.get("input_cost_per_token"), preis.get("output_cost_per_token")
            endpunkt = Endpunkt(e["id"], None if ein is None else ein * 1e6, None if aus is None else aus * 1e6,
                                e.get("zero_data_retention"))
            if e.get("discount"):
                regulaer = e.get("list_pricing") or {}
                endpunkt.rabatt, endpunkt.rabatt_bis = e["discount"], e.get("discount_ends_at")
                r_ein, r_aus = regulaer.get("input_cost_per_token"), regulaer.get("output_cost_per_token")
                endpunkt.regulaer_ein = None if r_ein is None else r_ein * 1e6
                endpunkt.regulaer_aus = None if r_aus is None else r_aus * 1e6
            endpunkte.append(endpunkt)
        if not endpunkte:
            continue
        zdr = True if any(e.zdr is True for e in endpunkte) else (False if all(e.zdr is False for e in endpunkte)
                                                                    else None)
        erlaubt = [e for e in endpunkte if e.zdr is True] if zdr else endpunkte
        mit_preis = [e for e in erlaubt if e.preis_aus is not None]
        billigster = min(mit_preis, key=lambda e: (e.preis_aus or 0, e.preis_ein or 0)) if mit_preis else None
        reasoning = m.get("reasoning")
        auslaeufe = [e.get("retirement_date") for e in m.get("endpoints") or []]
        beschreibung = m.get("description") or next((e.get("description") for e in m.get("endpoints") or []
                                                     if e.get("description")), "")
        chat.append(ChatModell(
            id=m["id"],
            preis_ein=billigster.preis_ein if billigster else None,
            preis_aus=billigster.preis_aus if billigster else None,
            denkaufwand=_denkaufwand(reasoning),
            denken_pflicht=bool((reasoning or {}).get("mandatory")),
            zdr=zdr,
            denkstufen=[x for x in DENKSTUFEN if x in ((reasoning or {}).get("supported_efforts") or [])],
            # abgeschaltet erst, wenn der letzte Anbieter abschaltet
            auslauf=max(auslaeufe) if auslaeufe and all(auslaeufe) else None,
            beschreibung=kern_text(beschreibung or ""),
            spezial=_spezial(m, m),
            endpunkte=sorted(endpunkte, key=lambda e: (e.preis_aus is None, e.preis_aus or 0, e.id)),
        ))
        chat[-1].hf = list(dict.fromkeys([m.get("hugging_face_id")] + [e.get("hugging_face_id")
                                                                       for e in m.get("endpoints") or []]))
    chat.sort(key=lambda c: c.id.lower())
    openrouter_ergaenzen(chat)

    tts, stimmen = [], []
    for m in _info_modelle(info, "tts"):
        modell = m["model"].removeprefix("audio/tts/")
        tts.append(TtsModell(modell, _preis_pro(m, 1000), m.get("zero_data_retention")))
        try:
            daten = anfrage("GET", "/info/audio/tts/voices", mit_schluessel=False,
                            params={"model": m["model"]}).json().get("data", [])
        except Abbruch:
            daten = []
        if not daten:
            stimmen.append(Stimme(modell, "", ""))
        for s in daten:
            stimmen.append(Stimme(modell, s["id"], s.get("name") or s["id"],
                                  list(s.get("languages") or []), s.get("gender") or ""))
    stimmen.sort(key=lambda s: (s.tts, s.name.lower()))
    return Modelllisten(stt, chat, tts, stimmen, datetime.now().isoformat(timespec="seconds"))


def modelllisten(neu=False):
    """Listen aus dem Speicher, wenn jünger als ein Tag, sonst frisch von Eden AI.

    Gibt (listen, hinweis) zurück. hinweis ist leer oder sagt, dass der alte Speicher benutzt wird.
    """
    alt = None
    try:
        alt = Modelllisten.laden()
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        pass  # fehlt, kaputt oder aus einer älteren Version: neu laden
    if alt and not neu and alt.alter() < CACHE_ALTER:
        return alt, ""
    try:
        listen = modelllisten_holen()
    except (Abbruch, KeyError, TypeError, ValueError) as fehler:
        if alt:
            stand = datetime.fromisoformat(alt.stand).strftime("%d.%m.%Y %H:%M")
            return alt, f"Modelllisten vom {stand} (Eden AI nicht erreichbar)"
        raise Abbruch(f"Modelllisten nicht ladbar: {fehler}") from None
    listen.speichern()
    return listen, ""


# ---------------------------------------------------------------- Schritte

def verstehen(datei, modell, sprache="de", abbruch=None):
    if modell.startswith(ASYNC):
        return _verstehen_zeitversetzt(datei, modell, sprache, abbruch)
    with datei.open("rb") as ton:
        ergebnis = anfrage("POST", "/audio/transcriptions",
                           data={"model": modell, "language": sprache},
                           files={"file": (datei.name, ton)}).json()
    return (ergebnis.get("text") or "").strip(), ergebnis.get("cost")


def _hochladen(datei):
    def senden(daten):
        with datei.open("rb") as ton:
            return anfrage("POST", "/upload", data=daten, files={"file": (datei.name, ton, "audio/wav")})
    # Die Aufnahme soll bei Eden AI nicht 30 Tage liegen bleiben. Ohne diese Frist wird nicht hochgeladen.
    try:
        antwort = senden({"purpose": "speech", "expires_in_days": "1"})
    except Abbruch as fehler:
        if "Fehler 422" in str(fehler):
            raise Abbruch("Eden AI hat das Hochladen mit einem Tag Frist abgelehnt. Ohne Frist bliebe die Aufnahme "
                          "30 Tage liegen, deshalb wurde sie nicht hochgeladen.") from None
        raise
    return antwort.json()["file_id"]


def _verstehen_zeitversetzt(datei, modell, sprache, abbruch):
    """Hochladen, Auftrag anlegen, auf das Ergebnis warten."""
    datei_id = _hochladen(datei)
    ergebnis = anfrage("POST", "/universal-ai/async",
                       json={"model": modell, "input": {"file": datei_id, "language": sprache}}).json()
    auftrag = ergebnis.get("public_id")
    if not auftrag:
        raise Abbruch(f"Eden AI hat keinen Auftrag angelegt: {str(ergebnis)[:300]}")
    ende = time.monotonic() + WARTEZEIT_ASYNC
    while ergebnis.get("status") != "success":
        if ergebnis.get("status") == "fail":
            raise Abbruch(f"Spracherkennung fehlgeschlagen: {str(ergebnis.get('error'))[:300]}")
        if abbruch is not None and abbruch.is_set():
            raise Abbruch("Abgebrochen.")
        if time.monotonic() > ende:
            raise Abbruch(f"Keine Antwort nach {WARTEZEIT_ASYNC} s.")
        time.sleep(1)
        ergebnis = anfrage("GET", f"/universal-ai/async/{auftrag}").json()
    text = (ergebnis.get("output") or {}).get("text") or ""
    return text.strip(), ergebnis.get("cost")


def antworten(frage, modell, sprache="de", einheiten_ausschreiben=True, denkaufwand=None, info=None):
    """denkaufwand: None = so wenig wie möglich, sonst low, medium oder high (nächstliegende Stufe des Modells).
    In info (falls übergeben) steht danach unter "anbieter", welcher Anbieter geantwortet hat."""
    stufe = modell.denkstufe(denkaufwand)
    daten = {
        "model": modell.id,
        "max_tokens": modell.max_tokens(stufe),
        "messages": [
            {"role": "system", "content": SYSTEM.format(sprache=SPRACHEN.get(sprache, sprache),
                                                        zahlen=EINHEITEN[einheiten_ausschreiben])},
            {"role": "user", "content": frage},
        ],
    }
    if stufe:
        daten["reasoning_effort"] = stufe
    if modell.zdr:
        daten["routing"] = {"zero_data_retention": True}  # nur Anbieter, die nichts speichern
    ergebnis = anfrage("POST", "/chat/completions", json=daten, headers={"x-edenai-metadata": "enabled"}).json()
    if info is not None:
        info["anbieter"] = _bedient(ergebnis)
    text = ergebnis["choices"][0]["message"].get("content") or ""
    return text.strip(), ergebnis.get("cost")


def sprechen(text, tts, stimme, ziel):
    """ziel ohne Endung, die Endung kommt vom TTS-Modell."""
    eingabe = {"text": text}
    if stimme:
        eingabe["voice"] = stimme
    ergebnis = anfrage("POST", "/universal-ai",
                       json={"model": f"audio/tts/{tts}", "input": eingabe}).json()
    if ergebnis.get("status") != "success":
        raise Abbruch(f"Sprachausgabe fehlgeschlagen: {str(ergebnis)[:300]}")
    url = ergebnis["output"]["audio_resource_url"]
    # Die Datei liegt auf einem anderen Server, der Schlüssel darf dort nicht mitgehen.
    try:
        ton = requests.get(url, timeout=60)
        ton.raise_for_status()
    except requests.RequestException as fehler:
        raise Abbruch(f"Ton konnte nicht geladen werden: {fehler}") from None
    datei = ziel.with_suffix(Path(urlparse(url).path).suffix or ".mp3")
    datei.write_bytes(ton.content)
    return datei, ergebnis.get("cost")


# ---------------------------------------------------------------- Aufnahme und Wiedergabe

class Aufnahme:
    """Nimmt so auf wie später der ESP32: 16 kHz, 16 Bit, mono.

    arecord liefert nur Rohdaten. Seinen eigenen WAV-Kopf schließt es beim Abbruch nicht immer ab,
    dann steht darin eine Länge von vielen Stunden.
    """

    def __init__(self):
        self._roh = tempfile.TemporaryFile()
        try:
            self._prozess = subprocess.Popen(
                ["arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", "16000", "-c", "1"],
                stdin=subprocess.DEVNULL, stdout=self._roh, stderr=subprocess.PIPE,
            )
        except FileNotFoundError:
            self._roh.close()
            raise Abbruch("arecord fehlt (Paket alsa-utils).") from None
        self._start = time.monotonic()

    def sekunden(self):
        return time.monotonic() - self._start

    def _stoppen(self):
        if self._prozess.poll() is None:
            self._prozess.send_signal(signal.SIGINT)
        return self._prozess.communicate()[1].decode(errors="replace").strip()

    def beenden(self, ziel):
        """Schreibt die WAV-Datei und gibt die Länge in Sekunden zurück."""
        meldung = self._stoppen()
        self._roh.seek(0)
        daten = self._roh.read()
        self._roh.close()
        daten = daten[:len(daten) // 2 * 2]
        if not daten:
            raise Abbruch(f"Keine Aufnahme vom Mikrofon: {meldung}")
        with wave.open(str(ziel), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(daten)
        return len(daten) / 32000

    def verwerfen(self):
        self._stoppen()
        self._roh.close()


class Wiedergabe:
    """Spielt eine Tondatei ab (blockierend). stoppen() bricht von einem anderen Thread aus ab.

    Jeder Aufruf von spielen() hat einen eigenen Halt-Merker. So meldet ein abgebrochener Ton keinen Fehler, auch
    wenn gleich danach schon der nächste läuft (aplay meldet beim Beenden „Unterbrechung während des
    Betriebssystemaufrufs“).
    """

    def __init__(self):
        self._prozess = None
        self._halt = threading.Event()
        self._sperre = threading.Lock()

    def spielen(self, datei):
        if not datei.is_file():
            raise Abbruch(f"{datei.name} fehlt in {datei.parent}.")
        halt = threading.Event()
        with self._sperre:
            self._halt = halt
        with tempfile.TemporaryDirectory() as ordner:
            wav = Path(ordner) / "ton.wav"
            # -nostdin: ffmpeg liest sonst Tasten von der Oberfläche mit.
            self._lauf(["ffmpeg", "-nostdin", "-v", "error", "-i", str(datei), str(wav)], halt)
            if not halt.is_set():
                self._lauf(["aplay", "-q", str(wav)], halt)

    def _lauf(self, befehl, halt):
        try:
            prozess = subprocess.Popen(befehl, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except FileNotFoundError:
            raise Abbruch(f"Zum Abspielen fehlt {befehl[0]}.") from None
        with self._sperre:
            if halt.is_set():  # in der Zwischenzeit gestoppt
                prozess.terminate()
            self._prozess = prozess
        fehler = prozess.communicate()[1].decode(errors="replace").strip()
        with self._sperre:
            if self._prozess is prozess:
                self._prozess = None
        if prozess.returncode and not halt.is_set():
            raise Abbruch(f"{befehl[0]}: {fehler[:200] or 'Fehler beim Abspielen'}")

    def stoppen(self):
        with self._sperre:
            self._halt.set()
            if self._prozess is not None:
                self._prozess.terminate()


# ---------------------------------------------------------------- Verlauf

SPALTEN = ["zeit", "gruppe", "art", "stufen", "sprache", "frage", "antwort", "aufnahme", "ton",
           "stt", "chat", "denken", "anbieter", "tts", "stimme", "dauer", "kosten"]
_verlauf_sperre = threading.Lock()


def verlauf_datei():
    return ABLAGE / VERLAUF_NAME


def einzeilig(text):
    return " ".join(str(text).split())


def schleife_kuerzen(text):
    """Kürzt eine Wiederholungsschleife, in die Whisper gern gerät („frisch frisch frisch …“).

    Gibt (gekürzter Text, wiederholte Wörter, Anzahl) zurück, ohne Schleife (text, "", 0).
    """
    w = str(text).split()
    norm = [re.sub(r"\W", "", x.casefold()) for x in w]
    for k in (1, 2, 3, 4):
        mindestens = 6 if k == 1 else 4
        for i in range(len(w) - k * mindestens + 1):
            muster = norm[i:i + k]
            if not any(muster):
                continue
            n = 1
            while norm[i + n * k:i + (n + 1) * k] == muster:
                n += 1
            if n < mindestens:
                continue
            rest = w[i + n * k:]
            # Ein abgeschnittener Rest der Schleife („fris“) fällt mit weg.
            rest_norm = norm[i + n * k:]
            if rest and all(any(m.startswith(r) for m in muster) for r in rest_norm):
                rest = []
            return " ".join(w[:i + k] + ["…"] + rest), " ".join(w[i:i + k]).strip(".,;:!?"), n
    return text, "", 0


def _verlauf_roh():
    """Kopfzeile und Zeilen als Listen von Dicts. Beschädigte Zeilen werden übersprungen."""
    try:
        zeilen = verlauf_datei().read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return None, []
    if not zeilen:
        return None, []
    kopf = zeilen[0].split("\t")
    eintraege = []
    for z in zeilen[1:]:
        felder = z.split("\t")
        if len(felder) != len(kopf):
            continue
        eintrag = dict.fromkeys(SPALTEN, "")
        eintrag.update(zip(kopf, felder))
        eintraege.append(eintrag)
    return kopf, eintraege


def _zeile(eintrag):
    return "\t".join(einzeilig(eintrag.get(s) or "") for s in SPALTEN) + "\n"


def verlauf_eintragen(eintrag):
    with _verlauf_sperre:
        ABLAGE.mkdir(parents=True, exist_ok=True)
        kopf, alte = _verlauf_roh()
        datei = verlauf_datei()
        if kopf != SPALTEN and kopf is not None:
            # Ältere Version: Kopfzeile neu schreiben, alte Zeilen um leere Felder ergänzen.
            neu = datei.with_suffix(".neu")
            neu.write_text("\t".join(SPALTEN) + "\n" + "".join(_zeile(e) for e in alte), encoding="utf-8")
            neu.replace(datei)
        elif kopf is None:
            datei.write_text("\t".join(SPALTEN) + "\n", encoding="utf-8")
        with datei.open("a", encoding="utf-8") as f:
            f.write(_zeile(eintrag))


def verlauf_lesen():
    """Alle gültigen Einträge, älteste zuerst. Einträge aus Version 1 bekommen gruppe = zeit."""
    eintraege = [e for e in _verlauf_roh()[1] if e["zeit"] and e["art"]]
    for e in eintraege:
        e["gruppe"] = e["gruppe"] or e["zeit"]
    return eintraege


_vergeben: set[str] = set()


def neuer_stempel():
    """Zeitstempel für die Dateinamen, eindeutig auch bei zwei Durchgängen in derselben Sekunde.

    Durchgänge ohne Ton legen keine Datei an, deshalb zählen auch der Verlauf und schon vergebene Stempel.
    """
    basis = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    with _verlauf_sperre:
        belegt = {e["gruppe"] or e["zeit"] for e in _verlauf_roh()[1]} | _vergeben
        stempel, n = basis, 2
        while stempel in belegt or any(ABLAGE.glob(f"{stempel}_*")):
            stempel, n = f"{basis}-{n}", n + 1
        _vergeben.add(stempel)
    return stempel


def anzeige_zeit(stempel):
    try:
        return datetime.strptime(stempel[:19], "%Y-%m-%d_%H-%M-%S").strftime("%d.%m. %H:%M")
    except ValueError:
        return stempel[:12]


# ---------------------------------------------------------------- Durchgang

STUFEN = ("erkennen", "denken", "sprechen")


def stufen_von(eintrag):
    """Welche Stufen ein Verlaufseintrag durchlaufen hat. Einträge vor der Spalte 'stufen' werden erschlossen."""
    if eintrag.get("stufen"):
        return eintrag["stufen"].split(",")
    stufen = []
    if eintrag.get("stt"):
        stufen.append("erkennen")
    if eintrag.get("chat"):
        stufen.append("denken")
    if eintrag.get("ton"):
        stufen.append("sprechen")
    return stufen


@dataclass
class Auftrag:
    """art ist die Eingabe: mikrofon oder datei (dann wird erkannt) oder text (das Feld bzw. --text)."""
    art: str
    sprache: str
    stt: list[str]
    chat: list[ChatModell]
    stimmen: list[Stimme]
    denken: bool = True
    sprechen: bool = True
    frage: str = ""  # bei art = text
    aufnahme: Path | None = None  # Quelle, wird nach ausgabe/ kopiert
    einheiten_ausschreiben: bool = True  # Anweisung an das Sprachmodell
    denkaufwand: str | None = None  # None = so wenig wie möglich, sonst low, medium oder high

    @property
    def erkennen(self):
        return self.art in ("mikrofon", "datei")

    @property
    def stufen(self):
        return [n for n, an in zip(STUFEN, (self.erkennen, self.denken, self.sprechen)) if an]

    def anzahl_zeilen(self):
        """Zeilen der Ergebnistabelle: Sprachmodelle × Stimmen, jeweils nur, wenn die Stufe läuft."""
        if not self.denken and not self.sprechen:
            return 0
        return (len(self.chat) if self.denken else 1) * (len(self.stimmen) if self.sprechen else 1)

    def anzahl_toene(self):
        return self.anzahl_zeilen() if self.sprechen else 0

    def fehlt(self):
        """Was für diesen Auftrag noch nicht ausgewählt ist, sonst ''."""
        if not self.stufen:
            return "Mindestens eine Stufe ankreuzen: Erkennen, Denken oder Sprechen."
        if self.erkennen and not self.stt:
            return "Keine Spracherkennung angekreuzt."
        if self.denken and not self.chat:
            return "Kein Sprachmodell angekreuzt."
        if self.sprechen and not self.stimmen:
            return "Keine Stimme angekreuzt."
        if not self.erkennen and not self.frage.strip():
            return "Erst einen Text eintippen."
        return ""


@dataclass
class SttErgebnis:
    modell: str
    text: str = ""
    dauer: float = 0.0
    kosten: float | None = None
    fehler: str = ""
    schleife: str = ""  # z. B. „frisch“ 63×, wenn sich das Modell verhakt hat und der Text gekürzt wurde


@dataclass
class Zeile:
    nr: int
    chat: ChatModell | None  # None: ohne Denken, der Text geht unverändert weiter
    stimme: Stimme | None  # None: ohne Sprechen
    status: str = "wartet"  # wartet, läuft, fertig, fehler
    antwort: str = ""  # Antwort des Sprachmodells bzw. der vorgelesene Text
    dauer: float = 0.0
    kosten: float | None = None
    ton: Path | None = None
    fehler: str = ""
    anbieter: str = ""  # wer laut Eden AI geantwortet hat, z. B. sference/deepseek-ai/DeepSeek-V4.1-Flash-1214


def _summe(teile):
    return None if any(k is None for k in teile) else sum(k for k in teile if k)


def _cent_text(dollar):
    return "" if dollar is None else komma(dollar * 100, 4)


class Durchgang:
    """Ein Durchgang mit allen angekreuzten Stufen und Modellen.

    melden(art, daten) wird aus Hintergrund-Threads aufgerufen, mit art = 'zeilen', 'stt', 'frage',
    'zeile' oder 'fertig'.
    """

    def __init__(self, auftrag: Auftrag, melden: Callable[[str, object], None] = lambda art, daten: None,
                 abbruch: threading.Event | None = None):
        self.auftrag = auftrag
        self.melden = melden
        self.abbruch = abbruch or threading.Event()
        self.stempel = ""
        self.aufnahme: Path | None = None
        self.frage = ""  # erkannter oder eingetippter Text
        self.stt_modell = ""  # das Modell, dessen Text weitergeht
        self.stt: list[SttErgebnis] = []
        self.zeilen: list[Zeile] = []
        self._kosten: list[float | None] = []
        self._sperre = threading.Lock()

    @property
    def gesamtkosten(self):
        """Echte Kosten des Durchgangs, None, wenn ein Teil unbekannt ist."""
        return _summe(self._kosten)

    def _kosten_merken(self, kosten):
        with self._sperre:
            self._kosten.append(kosten)

    def _basis(self):
        a = self.auftrag
        return {"gruppe": self.stempel, "art": a.art, "sprache": a.sprache, "stufen": ",".join(a.stufen),
                "aufnahme": self.aufnahme.name if self.aufnahme else ""}

    def ausfuehren(self):
        a = self.auftrag
        if not schluessel_laden():
            raise Abbruch(f"Kein Schlüssel in {SCHLUESSELDATEI} (siehe README.md).")
        if fehlt := a.fehlt():
            raise Abbruch(fehlt)
        ABLAGE.mkdir(parents=True, exist_ok=True)
        self.stempel = neuer_stempel()
        chats: list[ChatModell | None] = list(a.chat) if a.denken else [None]
        stimmen: list[Stimme | None] = list(a.stimmen) if a.sprechen else [None]
        if a.anzahl_zeilen():
            self.zeilen = [Zeile(i, c, s) for i, (c, s) in enumerate(itertools.product(chats, stimmen), 1)]
        self.melden("zeilen", self.zeilen)

        stt_dauer, stt_kosten = 0.0, 0.0
        if a.erkennen:
            if a.aufnahme is None or not a.aufnahme.is_file():
                raise Abbruch(f"Datei nicht gefunden: {a.aufnahme}")
            self.aufnahme = ABLAGE / f"{self.stempel}_aufnahme{a.aufnahme.suffix or '.wav'}"
            shutil.copy2(a.aufnahme, self.aufnahme)
            haupt = self._erkennen()
            self.frage, self.stt_modell = haupt.text, haupt.modell
            stt_dauer, stt_kosten = haupt.dauer, haupt.kosten
        else:
            self.frage = a.frage.strip()
        self.melden("frage", self.frage)

        if self.zeilen:
            with ThreadPoolExecutor(max_workers=4) as pool:
                for chat in chats:
                    pool.submit(self._kette, chat, [z for z in self.zeilen if z.chat is chat],
                                stt_dauer, stt_kosten)
        self.melden("fertig", self)

    def _erkennen(self):
        a = self.auftrag
        assert self.aufnahme is not None
        aufnahme = self.aufnahme
        self.stt = [SttErgebnis(m) for m in a.stt]

        def eins(ergebnis):
            start = time.monotonic()
            try:
                text, kosten = verstehen(aufnahme, ergebnis.modell, a.sprache, self.abbruch)
                ergebnis.kosten = _geld(kosten)
                ergebnis.text, wort, anzahl = schleife_kuerzen(text)
                if anzahl:
                    ergebnis.schleife = f"„{wort}“ {anzahl}×"
                if not text:
                    ergebnis.fehler = "Nichts verstanden."
            except Abbruch as fehler:
                ergebnis.fehler = str(fehler)
            except Exception as fehler:  # unerwartete Antwort von Eden AI
                ergebnis.fehler = f"Unerwartete Antwort: {fehler!r}"
            ergebnis.dauer = time.monotonic() - start
            return ergebnis

        with ThreadPoolExecutor(max_workers=4) as pool:
            for erledigt in as_completed([pool.submit(eins, e) for e in self.stt]):
                e = erledigt.result()
                if not e.fehler:
                    self._kosten_merken(e.kosten)
                self.melden("stt", e)

        erfolgreich = [e for e in self.stt if not e.fehler]
        # Weiter geht es mit dem ersten Modell, das sich nicht verhakt hat (sortiert ist stabil).
        erfolgreich.sort(key=lambda e: bool(e.schleife))
        if not erfolgreich:
            raise Abbruch(f"Nichts verstanden. {self.stt[0].fehler} Ist das richtige Mikrofon eingestellt?")
        # Ergebnisse, die nicht weitergehen, kommen als eigene Zeilen in den Verlauf. Läuft nach dem Erkennen
        # nichts mehr, gilt das auch für das erste.
        nur_erkennen = not a.denken and not a.sprechen
        for e in erfolgreich if nur_erkennen else erfolgreich[1:]:
            verlauf_eintragen({**self._basis(), "zeit": f"{self.stempel}_s{a.stt.index(e.modell) + 1}",
                               "stufen": "erkennen", "frage": e.text, "stt": e.modell,
                               "dauer": komma(e.dauer, 1), "kosten": _cent_text(e.kosten)})
        return erfolgreich[0]

    def _kette(self, chat, zeilen, stt_dauer, stt_kosten):
        """Antwort eines Sprachmodells holen (oder den Text unverändert nehmen) und von allen Stimmen vorlesen."""
        a = self.auftrag

        def fehler_melden(betroffen, fehler):
            text = str(fehler) if isinstance(fehler, Abbruch) else f"Unerwartete Antwort: {fehler!r}"
            for z in betroffen:
                if z.status != "fertig":
                    z.status, z.fehler = "fehler", text
                    self.melden("zeile", z)

        # Schritt 1, gemeinsam für alle Stimmen: die Antwort. Scheitert sie, betrifft das alle Zeilen.
        try:
            if self.abbruch.is_set():
                raise Abbruch("Abgebrochen.")
            if chat is None:
                antwort, chat_dauer, chat_kosten = self.frage, 0.0, 0.0
            else:
                for z in zeilen:
                    z.status = "läuft"
                    self.melden("zeile", z)
                start = time.monotonic()
                info = {}
                antwort, kosten = antworten(self.frage, chat, a.sprache, a.einheiten_ausschreiben,
                                            denkaufwand=a.denkaufwand, info=info)
                for z in zeilen:
                    z.anbieter = info.get("anbieter", "")
                chat_dauer, chat_kosten = time.monotonic() - start, _geld(kosten)
                self._kosten_merken(chat_kosten)
                if not antwort:
                    raise Abbruch("Das Sprachmodell hat keine Antwort geliefert.")
        except Exception as fehler:
            fehler_melden(zeilen, fehler)
            return
        # Schritt 2, je Stimme: vorlesen und eintragen. Ein Fehler betrifft nur diese eine Zeile.
        for i, zeile in enumerate(zeilen):
            if self.abbruch.is_set():
                fehler_melden(zeilen[i:], Abbruch("Abgebrochen."))
                return
            try:
                zeit = self.stempel if len(self.zeilen) == 1 else f"{self.stempel}_{zeile.nr:02d}"
                zeile.antwort, tts_kosten, tts_dauer, ton = antwort, 0.0, 0.0, None
                if zeile.stimme is not None:
                    zeile.status = "läuft"
                    self.melden("zeile", zeile)
                    start = time.monotonic()
                    ton, kosten = sprechen(antwort, zeile.stimme.tts, zeile.stimme.id, ABLAGE / f"{zeit}_antwort")
                    tts_dauer, tts_kosten = time.monotonic() - start, _geld(kosten)
                    self._kosten_merken(tts_kosten)
                zeile.ton = ton
                zeile.dauer = stt_dauer + chat_dauer + tts_dauer
                zeile.kosten = _summe([stt_kosten, chat_kosten, tts_kosten])
                verlauf_eintragen({
                    **self._basis(), "zeit": zeit, "frage": self.frage, "antwort": antwort,
                    "ton": ton.name if ton else "", "stt": self.stt_modell, "chat": chat.id if chat else "",
                    "denken": (chat.denkstufe(a.denkaufwand) or "") if chat else "", "anbieter": zeile.anbieter,
                    "tts": zeile.stimme.tts if zeile.stimme else "", "stimme": zeile.stimme.name if zeile.stimme else "",
                    "dauer": komma(zeile.dauer, 1), "kosten": _cent_text(zeile.kosten),
                })
                zeile.status = "fertig"  # erst nach dem Eintrag, sonst ginge ein Schreibfehler verloren
                self.melden("zeile", zeile)
            except Exception as fehler:
                fehler_melden([zeile], fehler)
