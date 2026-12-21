#!/usr/bin/env python3
"""Mediathek-Abo: lädt neue Folgen abonnierter Sendungen aus legalen Quellen automatisch nach Plex.
Quellen sind Module in quellen/ (eingebaut) und /data/quellen/ (eigene). Weboberfläche auf Port 8097."""
import datetime as dt
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

VERSION = "1.0.0"
MAX_BODY = 512 * 1024          # Wunschlisten-Import kann ein paar hundert Zeilen haben
NAS = os.environ.get("NAS_DIR", "/nas")
DATA = os.environ.get("DATA_DIR", "/data")
STATE = os.path.join(DATA, "stand.json")
PORT = int(os.environ.get("PORT", "8097"))
UA = f"Mediathek-Abo/{VERSION} (privater Gebrauch)"
LOCK = threading.RLock()
RUN = {"busy": None, "msg": ""}


def log(m):
    print(time.strftime("[%d.%m.%Y %H:%M:%S] ") + m, flush=True)


# ---------------------------------------------------------------- HTTP-Hilfen für Quellen
class Http:
    def _req(self, url, data=None, ctype=None, timeout=60):
        h = {"User-Agent": UA}
        if ctype:
            h["Content-Type"] = ctype
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as r:
            return r.read()

    def get_text(self, url):
        return self._req(url).decode("utf-8", "replace")

    def get_json(self, url):
        return json.loads(self._req(url))

    def post_json(self, url, body, content_type="application/json"):
        return json.loads(self._req(url, json.dumps(body).encode(), content_type))


HTTP = Http()


# ---------------------------------------------------------------- Quellen laden
def quellen():
    mods = {}
    for d in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "quellen"), os.path.join(DATA, "quellen")):
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if not f.endswith(".py") or f.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location("quelle_" + f[:-3], os.path.join(d, f))
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                mods[m.NAME] = m
            except Exception as e:  # noqa
                log(f"Quelle {f} konnte nicht geladen werden: {e}")
    return mods


# ---------------------------------------------------------------- Stand
STANDARD = {
    "einstellungen": {"intervall_h": 6, "wunsch_h": 24, "omu_tage": 14, "min_frei_gb": 20, "nacht_von": 1, "nacht_bis": 6, "ordner_serien": "Mediatheken", "ordner_filme": "Filme"},
    "abos": [
        {"id": "maus", "name": "Die Sendung mit der Maus", "quelle": "mediathek", "aktiv": True, "ziel": "ordner", "basis": "Kinder",
         "behalten": 0, "erstlauf": 4,
         "felder": {"thema": "Die Sendung mit der Maus", "sender": "WDR", "titel": "",
                    "ohne": "Gebärdensprache|Audiodeskription|Hörfassung|Trailer|Teaser", "min_min": "10", "qualitaet": "hd"}},
        {"id": "wma", "name": "Wissen macht Ah!", "quelle": "mediathek", "aktiv": True, "ziel": "ordner", "basis": "Kinder",
         "behalten": 0, "erstlauf": 4,
         "felder": {"thema": "Wissen macht Ah!", "sender": "WDR", "titel": "",
                    "ohne": "Gebärdensprache|Audiodeskription|Hörfassung|Trailer|Teaser", "min_min": "10", "qualitaet": "hd"}},
        {"id": "stumm", "name": "Stummfilm-Klassiker", "quelle": "archive", "aktiv": False, "ziel": "film",
         "behalten": 0, "erstlauf": 3,
         "felder": {"suche": 'collection:feature_films AND subject:"silent film"', "lizenz": "1", "max_gb": "4"}},
    ],
    "geladen": {}, "gesehen": {}, "verlauf": [], "zuletzt": {},
    "wuensche": [], "warteschlange": [], "umwandeln": [], "abgelehnt": [],
    "frisch": {"liste": [], "aus": [], "gemeldet": [], "stand": 0, "gemeldet_tag": "", "fehler": ""},
}


def laden():
    try:
        with open(STATE, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = json.loads(json.dumps(STANDARD))
    for k, v in STANDARD.items():
        s.setdefault(k, json.loads(json.dumps(v)))
    for k, v in STANDARD["einstellungen"].items():
        s["einstellungen"].setdefault(k, v)
    return s


def speichern(s):
    os.makedirs(DATA, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def verlauf(s, text, ok=True):
    s["verlauf"] = ([{"zeit": time.strftime("%Y-%m-%d %H:%M"), "text": text, "ok": ok}] + s["verlauf"])[:150]
    log(("✓ " if ok else "✗ ") + text)


# ---------------------------------------------------------------- Dateinamen & Download
FW = {":": "：", "?": "？", "/": "⧸", "\\": "⧹", '"': "＂", "*": "＊", "<": "＜", ">": "＞", "|": "｜"}


def sauber(name, laenge=140):
    name = "".join(FW.get(c, c) for c in str(name)).strip().strip(".")
    name = re.sub(r"\s+", " ", name)
    return name[:laenge].rstrip() or "Ohne Titel"


def zielpfad(s, abo, it):
    e = s["einstellungen"]
    endung = (it.get("endung") or "mp4").lower()
    if abo.get("ziel") == "film":
        jahr = f" ({it['jahr']})" if it.get("jahr") else ""
        name = sauber(it["titel"]) + jahr
        return os.path.join(NAS, sauber(abo.get("basis") or e["ordner_filme"], 60), name, f"{name}.{endung}")
    serie = sauber(abo.get("name") or it.get("serie") or "Einzeln")
    datum = it.get("datum") or time.strftime("%Y-%m-%d")
    return os.path.join(NAS, sauber(abo.get("basis") or e["ordner_serien"], 60), serie, f"{datum} - {sauber(it['titel'])}.{endung}")


class FalscheSprache(RuntimeError):
    pass


DEUTSCH = {"ger", "deu", "de", "german", "deutsch", "eng", "en", "english"}   # erlaubte Tonsprachen
SPRACHEN = {"spa": "Spanisch", "es": "Spanisch", "fre": "Französisch", "fra": "Französisch", "fr": "Französisch",
            "eng": "Englisch", "en": "Englisch", "ita": "Italienisch", "it": "Italienisch", "pol": "Polnisch",
            "pl": "Polnisch"}


def tonsprachen(pfad):
    """Sprach-Kennungen aller Tonspuren (leer, wenn die Datei keine angibt)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream_tags=language",
                        "-of", "json", pfad], capture_output=True, text=True)
    st = json.loads(r.stdout or "{}").get("streams", [])
    return [((x.get("tags") or {}).get("language") or "").lower() for x in st]


def sprache_pruefen(pfad):
    """Verwirft Dateien, deren Tonspuren ausdrücklich eine andere Sprache als Deutsch angeben.
    Spuren ohne Angabe („und“ oder leer) gelten als in Ordnung – das ist bei Mediatheken der Normalfall."""
    try:
        spr = tonsprachen(pfad)
    except Exception:  # noqa
        return
    bekannt = [x for x in spr if x and x not in ("und", "zxx", "mul")]
    if bekannt and not any(x in DEUTSCH for x in bekannt):
        namen = sorted({SPRACHEN.get(x, x) for x in bekannt})
        raise FalscheSprache("Ton nur auf " + ", ".join(namen) + " – verworfen")


def untertitel_laden(url, video):
    """Lädt die Untertitel einer OmU-Fassung als „Film.de.srt“ neben das Video (Plex zeigt SRT ohne Umwandlung)."""
    ziel = os.path.splitext(video)[0] + ".de.srt"
    tmp = os.path.join(os.path.dirname(video), ".untertitel.part.srt")
    ua = ["-user_agent", UA] if url.startswith("http") else []
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *ua, "-i", url, tmp],
                       capture_output=True, text=True)
    if r.returncode or not os.path.exists(tmp) or os.path.getsize(tmp) < 20:
        if os.path.exists(tmp):
            os.remove(tmp)
        return False
    os.replace(tmp, ziel)
    return True


def herunterladen(url, ziel, fremdton_ok=False):
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    tmp = os.path.join(os.path.dirname(ziel), "." + os.path.basename(ziel) + ".part")
    if ".m3u8" in url:
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-user_agent", UA, "-i", url,
                            "-c", "copy", "-bsf:a", "aac_adtstoasc", "-f", "mp4", tmp], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("ffmpeg: " + r.stderr.strip()[-300:])
    else:
        start = os.path.getsize(tmp) if os.path.exists(tmp) else 0
        h = {"User-Agent": UA}
        if start:
            h["Range"] = f"bytes={start}-"
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
            if start and r.status != 206:
                start = 0
            with open(tmp, "ab" if start else "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
    if os.path.getsize(tmp) < 100_000:
        os.remove(tmp)
        raise RuntimeError("Datei zu klein – vermutlich nicht mehr verfügbar")
    try:
        if not fremdton_ok:
            sprache_pruefen(tmp)
    except FalscheSprache:
        os.remove(tmp)      # eigene Teildatei, landet nie im Plex-Ordner
        raise
    os.replace(tmp, ziel)
    return umwandeln_planen(ziel)


def probe(pfad):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,height",
                        "-of", "json", pfad], capture_output=True, text=True)
    st = json.loads(r.stdout or "{}").get("streams", [])
    v = next((x for x in st if x.get("codec_type") == "video"), {})
    a = next((x for x in st if x.get("codec_type") == "audio"), {})
    return v.get("codec_name"), int(v.get("height") or 0), a.get("codec_name")


def optimieren(pfad):
    """Sorgt dafür, dass der Fernseher die Datei direkt abspielen kann (H.264 + AAC in MP4).
    Mediatheken und archive.org liefern das meist schon – dann wird nichts umgewandelt."""
    try:
        v, h, a = probe(pfad)
    except Exception:  # noqa
        return pfad
    if not v:
        return pfad  # reine Audiodatei
    video_ok = v == "h264" and h <= 1080
    audio_ok = a in (None, "aac", "mp3")
    ziel = os.path.splitext(pfad)[0] + ".mp4"
    if video_ok and audio_ok and pfad.lower().endswith(".mp4"):
        return pfad
    tmp = os.path.join(os.path.dirname(pfad), "." + os.path.basename(ziel) + ".umwandeln.part")
    RUN["laden"] = "Wandle für den Fernseher um: " + os.path.basename(ziel)
    vargs = ["-c:v", "copy"] if video_ok else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                                              "-vf", "scale=-2:'min(720,ih)'", "-pix_fmt", "yuv420p"]
    aargs = ["-c:a", "copy"] if audio_ok else ["-c:a", "aac", "-b:a", "160k"]
    cmd = ["nice", "-n", "19", "ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-threads", "2", "-i", pfad,
           "-map", "0:v:0", "-map", "0:a:0?", *vargs, *aargs, "-movflags", "+faststart", "-f", "mp4", tmp]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or not os.path.exists(tmp) or os.path.getsize(tmp) < 50_000:
        if os.path.exists(tmp):
            os.remove(tmp)
        log(f"Umwandeln fehlgeschlagen, Original bleibt: {os.path.basename(pfad)} – {r.stderr.strip()[-200:]}")
        return pfad
    os.replace(tmp, ziel)
    if ziel != pfad:
        os.remove(pfad)
    log(f"Für den Fernseher umgewandelt ({v}/{a} → H.264/AAC): {os.path.basename(ziel)}")
    return ziel


def braucht_umwandlung(pfad):
    try:
        v, h, a = probe(pfad)
    except Exception:  # noqa
        return False
    if not v:
        return False
    return not (v == "h264" and h <= 1080 and a in (None, "aac", "mp3") and pfad.lower().endswith(".mp4"))


def nachts(e, jetzt=None):
    """Liegt die aktuelle Stunde im Zeitfenster für rechenintensive Umwandlungen?"""
    von, bis = int(e.get("nacht_von", 1)) % 24, int(e.get("nacht_bis", 6)) % 24
    h = (jetzt or time.localtime()).tm_hour
    if von == bis:
        return True                      # gleiche Stunde = immer erlaubt
    return von <= h < bis if von < bis else (h >= von or h < bis)


def umwandeln_planen(pfad):
    """Umwandeln sofort, wenn gerade Nachtfenster ist – sonst für die Nacht vormerken."""
    if not braucht_umwandlung(pfad):
        return pfad
    with LOCK:
        s = laden()
        if nachts(s["einstellungen"]):
            pass
        else:
            rel = os.path.relpath(pfad, NAS)
            if rel not in s["umwandeln"]:
                s["umwandeln"].append(rel)
                speichern(s)
            log(f"Umwandeln vorgemerkt für {s['einstellungen']['nacht_von']}–{s['einstellungen']['nacht_bis']} Uhr: {os.path.basename(pfad)}")
            return pfad
    return optimieren(pfad)


def nachtschicht():
    """Arbeitet nachts die vorgemerkten Umwandlungen nacheinander ab."""
    while True:
        time.sleep(60)
        try:
            with LOCK:
                s = laden()
                if not s["umwandeln"] or not nachts(s["einstellungen"]):
                    continue
                rel = s["umwandeln"][0]
            alt = os.path.join(NAS, rel)
            neu = optimieren(alt) if os.path.isfile(alt) else None
            with LOCK:
                s = laden()
                s["umwandeln"] = [x for x in s["umwandeln"] if x != rel]
                if neu and neu != alt:
                    nrel = os.path.relpath(neu, NAS)
                    for liste in s["geladen"].values():
                        for g in liste:
                            if g.get("datei") == rel:
                                g["datei"] = nrel
                speichern(s)
            RUN["laden"] = ""
        except Exception:  # noqa
            traceback.print_exc()
            time.sleep(300)


# ---------------------------------------------------------------- Abo prüfen
def pruefen(abo_id=None, nur_vorschau=False, anzahl=12):
    q = quellen()
    with LOCK:
        s = laden()
        abos = [a for a in s["abos"] if (a["id"] == abo_id if abo_id else a["aktiv"])]
    if nur_vorschau:
        a = abos[0]
        items = q[a["quelle"]].suchen(a["felder"], anzahl, HTTP)
        ges = set(s["gesehen"].get(a["id"], []))
        return [dict(i, neu=i["id"] not in ges, datei=os.path.relpath(zielpfad(s, a, i), NAS)) for i in items]
    for a in abos:
        if a["quelle"] not in q:
            with LOCK:
                s = laden(); verlauf(s, f"{a['name']}: Quelle „{a['quelle']}“ fehlt", False); speichern(s)
            continue
        RUN.update(busy=a["id"], msg=f"Suche neue Folgen: {a['name']}")
        try:
            items = q[a["quelle"]].suchen(a["felder"], 25, HTTP)
        except Exception as e:  # noqa
            with LOCK:
                s = laden(); s["zuletzt"][a["id"]] = {"zeit": time.strftime("%Y-%m-%d %H:%M"), "fehler": str(e)[:200]}
                verlauf(s, f"{a['name']}: Suche fehlgeschlagen – {e}", False); speichern(s)
            continue
        with LOCK:
            s = laden()
            ges = s["gesehen"].setdefault(a["id"], [])
            erstes_mal = not ges
            neu = [i for i in items if i["id"] not in ges]
            if erstes_mal and int(a.get("erstlauf") or 0) > 0:
                lim = int(a["erstlauf"])
                for i in neu[lim:]:
                    ges.append(i["id"])  # ältere beim ersten Mal überspringen
                neu = neu[:lim]
            speichern(s)
        geladen = 0
        for it in reversed(neu):  # älteste zuerst
            frei = shutil.disk_usage(NAS).free / 1e9
            with LOCK:
                s = laden()
            if frei < float(s["einstellungen"]["min_frei_gb"]):
                with LOCK:
                    s = laden(); verlauf(s, f"Pausiert: nur noch {frei:.0f} GB frei auf dem NAS", False); speichern(s)
                RUN.update(busy=None, msg="")
                return
            ziel = zielpfad(s, a, it)
            RUN["msg"] = f"Lade: {a['name']} – {it['titel']}"
            try:
                if os.path.exists(ziel):
                    raise FileExistsError
                ziel = herunterladen(it["url"], ziel)
                with LOCK:
                    s = laden()
                    s["gesehen"].setdefault(a["id"], []).append(it["id"])
                    s["geladen"].setdefault(a["id"], []).append({"datei": os.path.relpath(ziel, NAS), "datum": it.get("datum"),
                                                                 "titel": it["titel"], "zeit": time.strftime("%Y-%m-%d %H:%M")})
                    verlauf(s, f"{a['name']}: {it['titel']}")
                    speichern(s)
                geladen += 1
            except FileExistsError:
                with LOCK:
                    s = laden(); s["gesehen"].setdefault(a["id"], []).append(it["id"]); speichern(s)
            except Exception as e:  # noqa
                with LOCK:
                    s = laden()
                    fv = s.setdefault("fehlversuche", {})
                    fv[it["id"]] = fv.get(it["id"], 0) + 1
                    if fv[it["id"]] >= 3:  # nach drei Versuchen aufgeben
                        s["gesehen"].setdefault(a["id"], []).append(it["id"])
                        verlauf(s, f"{a['name']}: „{it['titel']}“ übersprungen nach 3 Fehlversuchen – {e}", False)
                    else:
                        verlauf(s, f"{a['name']}: „{it['titel']}“ – {e} (neuer Versuch beim nächsten Mal)", False)
                    speichern(s)
        aufraeumen(a["id"])
        with LOCK:
            s = laden()
            s["gesehen"][a["id"]] = s["gesehen"].get(a["id"], [])[-2000:]
            s["zuletzt"][a["id"]] = {"zeit": time.strftime("%Y-%m-%d %H:%M"), "neu": geladen}
            speichern(s)
    RUN.update(busy=None, msg="")


def aufraeumen(abo_id):
    with LOCK:
        s = laden()
        a = next((x for x in s["abos"] if x["id"] == abo_id), None)
        n = int(a.get("behalten") or 0) if a else 0
        liste = sorted(s["geladen"].get(abo_id, []), key=lambda x: (x.get("datum") or "", x["zeit"]))
        if n <= 0 or len(liste) <= n:
            return
        for x in liste[:-n]:
            p = os.path.join(NAS, x["datei"])
            try:
                os.remove(p)
                verlauf(s, f"{a['name']}: alte Folge entfernt – {x['titel']}")
            except FileNotFoundError:
                pass
        s["geladen"][abo_id] = liste[-n:]
        speichern(s)


# ---------------------------------------------------------------- Gemeinsame Suche
TREFFER = {}                   # id -> Eintrag aus der letzten Suche; Downloads nur von hier, nie mit Adressen aus dem Browser


def merken(items):
    for it in items:
        if isinstance(it, dict) and it.get("id") and it.get("url"):
            TREFFER[str(it["id"])] = it
    while len(TREFFER) > 2000:
        TREFFER.pop(next(iter(TREFFER)))


def suche_alle(text, namen=None, anzahl=8, opt=None):
    q = {k: m for k, m in quellen().items() if hasattr(m, "suche_frei") and (not namen or k in namen)}
    erg = {}

    def eine(k, m):
        try:
            items = m.suche_frei(text, anzahl, HTTP, opt or {})
            merken(items)
            erg[k] = {"titel": m.TITEL, "items": items}
        except Exception as e:  # noqa
            erg[k] = {"titel": m.TITEL, "items": [], "fehler": str(e)[:200]}
    th = [threading.Thread(target=eine, args=(k, m)) for k, m in q.items()]
    [t.start() for t in th]
    [t.join(90) for t in th]
    return erg


# ---------------------------------------------------------------- Einzel-Downloads (Warteschlange)
WECKER = threading.Event()


def einreihen(item, ziel, name=None, jahr=None, grund=""):
    with LOCK:
        s = laden()
        if any(j["item"]["id"] == item["id"] for j in s["warteschlange"]):
            return False
        it = dict(item)
        if name:
            it["titel"] = name
        if jahr:
            it["jahr"] = int(jahr)
        s["warteschlange"].append({"item": it, "ziel": ziel, "grund": grund, "zeit": time.strftime("%Y-%m-%d %H:%M")})
        speichern(s)
    WECKER.set()
    return True


def lader():
    while True:
        WECKER.wait(300)
        WECKER.clear()
        while True:
            with LOCK:
                s = laden()
                if not s["warteschlange"]:
                    break
                job = s["warteschlange"][0]
            it, frei = job["item"], shutil.disk_usage(NAS).free / 1e9
            if frei < float(s["einstellungen"]["min_frei_gb"]):
                with LOCK:
                    s = laden(); verlauf(s, f"Warteschlange pausiert: nur noch {frei:.0f} GB frei", False); speichern(s)
                break
            ziel = zielpfad(s, {"ziel": job["ziel"], "name": it.get("serie") or "Einzeln"}, it)
            RUN["laden"] = f"Lade: {it['titel']}"
            try:
                if not os.path.exists(ziel):
                    omu = it.get("fassung") == "omu"
                    ziel = herunterladen(it["url"], ziel, fremdton_ok=omu)
                    if omu and it.get("untertitel"):
                        if not untertitel_laden(it["untertitel"], ziel):
                            log(f"Untertitel für {it['titel']} nicht ladbar – evtl. sind sie ins Bild eingebrannt")
                with LOCK:
                    s = laden(); verlauf(s, f"Geladen{(' (' + job['grund'] + ')') if job.get('grund') else ''}: {it['titel']} → {os.path.relpath(ziel, NAS)}")
                    s["warteschlange"] = [j for j in s["warteschlange"] if j["item"]["id"] != it["id"]]
                    speichern(s)
            except Exception as e:  # noqa
                with LOCK:
                    s = laden(); verlauf(s, f"„{it['titel']}“ konnte nicht geladen werden – {e}", False)
                    s["warteschlange"] = [j for j in s["warteschlange"] if j["item"]["id"] != it["id"]]
                    if isinstance(e, FalscheSprache):
                        # diese Fassung nie wieder nehmen; Wunsch bleibt offen und sucht weiter
                        s["abgelehnt"] = (s["abgelehnt"] + [it["id"]])[-500:]
                        for w in s["wuensche"]:
                            if (w.get("erfuellt") or {}).get("titel") and norm(w["text"]) == norm(it["titel"]):
                                w["erfuellt"] = None
                                verlauf(s, f"Wunsch „{w['text']}“ wieder offen – es wird nach einer deutschen Fassung gesucht")
                    speichern(s)
            finally:
                RUN["laden"] = ""


# ---------------------------------------------------------------- Wunschliste
def norm(t):
    t = (t or "").lower().replace("ß", "ss")
    return re.sub(r"[^0-9a-zäöü]+", " ", t).strip()


def kern(titel):
    return norm(re.split(r" \(| \| | - | – |: ", titel or "")[0])


def passt(w, it):
    namen = {norm(n) for n in [w["text"], *(w.get("alias") or [])] if n}
    if w.get("typ") == "serie":
        return norm(it.get("serie")) in namen and bool(it.get("vorschlag"))
    if it.get("dauer") and it["dauer"] < float(w.get("min_min") or 60) * 60:
        return False
    if not ({norm(it.get("titel")), kern(it.get("titel"))} & namen):
        return False
    if w.get("jahr"):
        j = int(w["jahr"])
        if it.get("jahr") and abs(int(it["jahr"]) - j) > 1:
            return False
        jahre = [int(x) for x in re.findall(r"\b(18[89]\d|19\d\d|20[0-3]\d)\b", it.get("beschreibung") or "")]
        if jahre and not any(abs(x - j) <= 1 for x in jahre):
            return False  # Beschreibung nennt ein anderes Jahr → vermutlich anderer Film gleichen Namens
    return True


def wuensche_importieren(text, typ="film", quelle="Liste"):
    neu = 0
    with LOCK:
        s = laden()
        vorhanden = {norm(w["text"]) for w in s["wuensche"]}
        for zeile in text.splitlines():
            teile = [t.strip() for t in zeile.split("|")]
            if not teile[0] or teile[0].startswith("#") or norm(teile[0]) in vorhanden:
                continue
            alias = [x.strip() for x in (teile[1] if len(teile) > 1 else "").split(";") if x.strip()]
            jahr = teile[2] if len(teile) > 2 and teile[2].isdigit() else None
            s["wuensche"].append({"id": uuid.uuid4().hex[:8], "text": teile[0], "alias": alias, "typ": typ,
                                  "jahr": int(jahr) if jahr else None, "min_min": 60,
                                  "angelegt": time.strftime("%Y-%m-%d %H:%M")})
            vorhanden.add(norm(teile[0]))
            neu += 1
        verlauf(s, f"Wunschliste: {neu} Titel aus {quelle} übernommen")
        speichern(s)
    return neu


def import_ordner():
    """Textdateien in /data/import/ einmalig in die Wunschliste übernehmen."""
    d = os.path.join(DATA, "import")
    if not os.path.isdir(d):
        return
    for f in sorted(os.listdir(d)):
        if f.endswith(".txt"):
            p = os.path.join(d, f)
            with open(p, encoding="utf-8") as fh:
                wuensche_importieren(fh.read(), quelle=f)
            os.replace(p, p + ".importiert")


def wuensche_pruefen(nur_id=None):
    with LOCK:
        s = laden()
        offen = [w for w in s["wuensche"] if not w.get("erfuellt") and (not nur_id or w["id"] == nur_id)]
        abgelehnt = set(s["abgelehnt"])
        omu_tage = float(s["einstellungen"].get("omu_tage", 14))
        for w in offen:
            w.setdefault("angelegt", time.strftime("%Y-%m-%d %H:%M"))
        speichern(s)
    for w in offen:
        treffer, erg, notloesung = None, {}, None
        alt_tage = (time.time() - time.mktime(time.strptime(w["angelegt"], "%Y-%m-%d %H:%M"))) / 86400
        for name in [w["text"], *(w.get("alias") or [])]:
            erg = suche_alle(name, anzahl=15, opt={"deutsch": False, "min_min": 0})
            for k, r in erg.items():
                for it in r["items"]:
                    if it.get("id") in abgelehnt or not passt(w, it):
                        continue
                    if it.get("fassung") == "omu":
                        notloesung = notloesung or (k, it, erg)
                        continue
                    treffer = (k, it)
                    break
                if treffer:
                    break
            if treffer:
                break
            time.sleep(2)  # die Quellen schonen
        if not treffer and notloesung and omu_tage > 0 and alt_tage >= omu_tage:
            k, it, erg = notloesung      # nach X Tagen ohne deutsche/englische Fassung: OmU nehmen
            treffer = (k, it)
        with LOCK:
            s = laden()
            ww = next((x for x in s["wuensche"] if x["id"] == w["id"]), None)
            if not ww:
                continue
            ww["geprueft"] = time.strftime("%Y-%m-%d %H:%M")
            if treffer:
                k, it = treffer
                ww["erfuellt"] = {"zeit": ww["geprueft"], "quelle": erg[k]["titel"], "titel": it["titel"]}
                if w.get("typ") == "serie":
                    v = dict(it["vorschlag"], id=uuid.uuid4().hex[:8], aktiv=True, behalten=0, erstlauf=10)
                    s["abos"].append(v)
                    verlauf(s, f"Wunsch erfüllt: „{w['text']}“ läuft in {erg[k]['titel']} – Abo angelegt")
                else:
                    omu = " (Originalton mit deutschen Untertiteln – keine deutsche/englische Fassung gefunden)" if it.get("fassung") == "omu" else ""
                    verlauf(s, f"Wunsch erfüllt: „{w['text']}“ gefunden in {erg[k]['titel']}{omu} – wird geladen")
            speichern(s)
        if treffer and w.get("typ") != "serie":
            einreihen(treffer[1], "film", name=w["text"], jahr=w.get("jahr"), grund="Wunschliste")
        if treffer and w.get("typ") == "serie":
            threading.Thread(target=lambda: _sicher(pruefen), daemon=True).start()


# ---------------------------------------------------------------- Einsortieren (MeTube-Eingang → Filme/Serien)
EINGANG = {"film": "Eingang/Filme", "serie": "Eingang/Serien"}
VIDEO_EXT = (".mp4", ".mkv", ".webm", ".m4v", ".mov", ".avi")
LAERM = r"\b(official( music)? (trailer|video)|trailer|full ?movie|ganzer film|kompletter film|komplette folge|ganze folge|" \
        r"deutsch|german|hd|4k|1080p|720p|remastered|uncut|stream)\b"


def vorschlag_film(name):
    t = os.path.splitext(name)[0]
    t = re.sub(r"^\d{4}-\d{2}-\d{2} - ", "", t)          # MeTube-Datum vorne
    jahr = None
    m = re.search(r"[\(\[ ]((?:19|20)\d\d)[\)\] ]?", t + " ")
    if m:
        jahr = int(m.group(1))
        t = t[:m.start()] + " " + t[m.end():]
    t = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", t)               # Klammerzusätze
    t = re.sub(LAERM, " ", t, flags=re.I)
    t = re.split(r" ｜ | \| ", t)[0]
    t = re.sub(r"\s*[-–:]\s*$", "", re.sub(r"\s+", " ", t)).strip(" -–")
    return {"titel": t or os.path.splitext(name)[0], "jahr": jahr}


def vorschlag_serie(name):
    t = re.sub(r"^\d{4}-\d{2}-\d{2} - ", "", os.path.splitext(name)[0])
    staffel, folge, serie, ftitel = None, None, None, ""
    m = re.search(r"\bS(\d{1,2})\s*E(\d{1,3})\b", t, re.I) or re.search(r"\b(\d{1,2})x(\d{1,3})\b", t)
    if m:
        staffel, folge = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r"\b(?:Folge|Episode|Ep\.?|Teil)\s*(\d{1,3})\b", t, re.I)
        if m:
            folge = int(m.group(1))
        ms = re.search(r"\b(?:Staffel|Season)\s*(\d{1,2})\b", t, re.I)
        staffel = int(ms.group(1)) if ms else (1 if m else None)
    if m:
        serie = re.split(r"\s*[-–:｜|]\s*", t[:m.start()].strip())[0] or None
        ftitel = re.sub(r"^[\s\-–:｜|]+", "", t[m.end():]).strip()
        ftitel = re.sub(LAERM, " ", re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", ftitel), flags=re.I)
        ftitel = re.sub(r"\s+", " ", ftitel).strip(" -–")
    if not serie:
        serie = re.split(r"\s*[-–:｜|]\s*", t)[0].strip()
    return {"serie": serie, "staffel": staffel or 1, "folge": folge, "folgentitel": ftitel}


def eingang_liste():
    out = []
    for typ, rel in EINGANG.items():
        base = os.path.join(NAS, rel)
        if not os.path.isdir(base):
            continue
        for dp, dn, fn in os.walk(base):
            dn[:] = [d for d in dn if not d.startswith(".")]
            for f in sorted(fn, key=str.casefold):
                if f.startswith(".") or not f.lower().endswith(VIDEO_EXT):
                    continue
                p = os.path.join(dp, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if time.time() - st.st_mtime < 60:
                    continue  # wird vermutlich noch geschrieben
                eintrag = {"datei": os.path.relpath(p, NAS), "name": f, "typ": typ, "mb": round(st.st_size / 1e6),
                           "ordner": os.path.relpath(dp, base) if dp != base else ""}
                eintrag.update(vorschlag_film(f) if typ == "film" else vorschlag_serie(f))
                out.append(eintrag)
    return out


def einsortieren(b):
    rel = b.get("datei") or ""
    quelle = os.path.realpath(os.path.join(NAS, rel))
    eingang = os.path.realpath(os.path.join(NAS, "Eingang"))
    if not quelle.startswith(eingang + os.sep) or not os.path.isfile(quelle):
        raise ValueError("Datei nicht im Eingang gefunden.")
    endung = os.path.splitext(quelle)[1].lower()
    with LOCK:
        e = laden()["einstellungen"]
    if b.get("typ") == "film":
        titel = sauber(b.get("titel") or "", 120)
        if not titel or titel == "Ohne Titel":
            raise ValueError("Bitte einen Filmtitel eintragen.")
        jahr = str(b.get("jahr") or "").strip()
        name = f"{titel} ({jahr})" if jahr.isdigit() else titel
        ziel = os.path.join(NAS, e["ordner_filme"], name, name + endung)
    else:
        serie = sauber(b.get("serie") or "", 100)
        if not serie or serie == "Ohne Titel":
            raise ValueError("Bitte den Namen der Serie eintragen.")
        try:
            staffel, folge = int(b.get("staffel") or 1), int(b.get("folge"))
        except (TypeError, ValueError):
            raise ValueError("Bitte Staffel und Folge als Zahl eintragen.")
        jahr = str(b.get("jahr") or "").strip()
        sname = f"{serie} ({jahr})" if jahr.isdigit() else serie
        ft = sauber(b.get("folgentitel") or "", 100)
        datei = f"{sname} - S{staffel:02d}E{folge:02d}" + (f" - {ft}" if ft and ft != "Ohne Titel" else "") + endung
        ziel = os.path.join(NAS, "Serien", sname, f"Season {staffel:02d}", datei)
    if os.path.exists(ziel):
        raise ValueError("Am Ziel gibt es schon eine Datei: " + os.path.relpath(ziel, NAS))
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    shutil.move(quelle, ziel)
    # leere Kanal-Ordner im Eingang aufräumen
    d = os.path.dirname(quelle)
    while d.startswith(eingang + os.sep) and os.path.realpath(d) not in [os.path.realpath(os.path.join(NAS, x)) for x in EINGANG.values()]:
        try:
            os.rmdir(d)
        except OSError:
            break
        d = os.path.dirname(d)
    with LOCK:
        s = laden(); verlauf(s, f"Einsortiert: {os.path.relpath(ziel, NAS)}"); speichern(s)
    threading.Thread(target=lambda: _sicher(umwandeln_planen, ziel), daemon=True).start()
    return os.path.relpath(ziel, NAS)


# ---------------------------------------------------------------- Neu in den Mediatheken
NTFY = os.environ.get("NTFY_URL", "")
ABO_URL = os.environ.get("ABO_URL", "")


def schon_da(s):
    """Titel, die schon in Plex, auf der Wunschliste oder in der Warteschlange sind."""
    da = set()
    try:
        for d in os.listdir(os.path.join(NAS, s["einstellungen"]["ordner_filme"])):
            da.add(norm(re.sub(r"\s*\(\d{4}\)\s*$", "", d)))
    except OSError:
        pass
    da |= {norm(w["text"]) for w in s["wuensche"]}
    da |= {norm(j["item"].get("titel", "")) for j in s["warteschlange"]}
    return da


def frisch_pruefen():
    m = quellen().get("mediathek")
    if not m or not hasattr(m, "neue_filme"):
        return
    try:
        liste = m.neue_filme(7, HTTP)
        fehler = ""
    except Exception as e:  # noqa
        liste, fehler = None, str(e)[:200]
    with LOCK:
        s = laden()
        f = s["frisch"]
        f["fehler"] = fehler
        if liste is not None:
            aus = set(f["aus"]) | {j["item"]["id"] for j in s["warteschlange"]}
            da = schon_da(s)
            f["liste"] = [it for it in liste if it["id"] not in aus and norm(it["titel"]) not in da][:80]
            f["stand"] = int(time.time())
            log(f"Neu in den Mediatheken: {len(f['liste'])} Spielfilme")
        speichern(s)


ALLE = os.path.join(DATA, "alle_filme.json")


def alle_pruefen():
    """Einmal am Tag: alle gerade verfügbaren Spielfilme (bis zu 20 000 Einträge ab 70 Min. durchsehen)."""
    m = quellen().get("mediathek")
    if not m or not hasattr(m, "neue_filme"):
        return
    RUN.setdefault("alle", "")
    RUN["alle"] = "läuft"
    try:
        liste = m.neue_filme(3650, HTTP, max_seiten=40, pause=1)
        for it in liste:
            it["beschreibung"] = it.get("beschreibung", "")[:300]
        tmp = ALLE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"stand": int(time.time()), "liste": liste}, f, ensure_ascii=False)
        os.replace(tmp, ALLE)
        log(f"Alle verfügbaren Spielfilme: {len(liste)}")
    finally:
        RUN["alle"] = ""


def alle_liste():
    try:
        with open(ALLE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {"stand": 0, "liste": []}
    with LOCK:
        s = laden()
        aus = set(s["frisch"]["aus"]) | {j["item"]["id"] for j in s["warteschlange"]}
        da = schon_da(s)
    d["liste"] = [it for it in d["liste"] if it["id"] not in aus and norm(it["titel"]) not in da]
    d["laeuft"] = bool(RUN.get("alle"))
    return d


def frisch_melden():
    """Einmal am Tag ab 19 Uhr: neue Spielfilme per ntfy (nur wenn etwas Neues dabei ist)."""
    heute = time.strftime("%Y-%m-%d")
    with LOCK:
        s = laden()
        f = s["frisch"]
        if f["gemeldet_tag"] == heute or time.localtime().tm_hour < 19 or not f["stand"]:
            return
        neu = [it for it in f["liste"] if it["id"] not in f["gemeldet"]]
        f["gemeldet"] = (f["gemeldet"] + [it["id"] for it in neu])[-3000:]
        f["gemeldet_tag"] = heute
        speichern(s)
    if not (neu and NTFY):
        return
    zeilen = [f"• {it['titel']}{' (' + str(it['jahr']) + ')' if it.get('jahr') else ''} – {it['sender']}" for it in neu[:15]]
    if len(neu) > 15:
        zeilen.append(f"… und {len(neu) - 15} weitere")
    kopf = {"Title": f"{len(neu)} neue{'r' if len(neu) == 1 else ''} Film{'' if len(neu) == 1 else 'e'} in den Mediatheken",
            "Tags": "clapper", "Priority": "2"}
    if ABO_URL.startswith("http"):
        kopf["Click"] = ABO_URL.rstrip("/") + "/#frisch"
    kopf = {k: v.encode("latin-1", "replace").decode("latin-1") for k, v in kopf.items()}
    try:
        urllib.request.urlopen(urllib.request.Request(NTFY, data="\n".join(zeilen).encode(), headers=kopf,
                                                      method="POST"), timeout=15).read()
    except Exception as e:  # noqa
        log(f"ntfy nicht erreichbar: {e}")


def frisch_eintrag(fid):
    with LOCK:
        for it in laden()["frisch"]["liste"]:
            if it["id"] == fid:
                return dict(it)
    for it in alle_liste()["liste"]:
        if it["id"] == fid:
            return dict(it)
    raise ValueError("Film nicht (mehr) in der Liste.")


def frisch_entfernen(fid, ausblenden):
    with LOCK:
        s = laden()
        f = s["frisch"]
        f["liste"] = [it for it in f["liste"] if it["id"] != fid]
        if ausblenden:
            f["aus"] = (f["aus"] + [fid])[-3000:]
        speichern(s)


def planer():
    log(f"Mediathek-Abo läuft – Weboberfläche auf Port {PORT}.")
    time.sleep(20)
    letzter = 0.0
    letzter_wunsch = 0.0
    letzter_frisch = 0.0
    letzter_alle = os.path.getmtime(ALLE) if os.path.exists(ALLE) else 0.0
    while True:
        try:
            s = laden()
            if time.time() - letzter_alle >= 24 * 3600 and not RUN.get("alle"):
                letzter_alle = time.time()
                threading.Thread(target=lambda: _leise(alle_pruefen), daemon=True).start()
            if time.time() - letzter_frisch >= 6 * 3600:
                letzter_frisch = time.time()
                threading.Thread(target=lambda: _leise(frisch_pruefen), daemon=True).start()
            frisch_melden()
            if time.time() - letzter_wunsch >= float(s["einstellungen"].get("wunsch_h", 24)) * 3600:
                letzter_wunsch = time.time()
                wuensche_pruefen()
            if time.time() - letzter >= float(s["einstellungen"]["intervall_h"]) * 3600 and not RUN["busy"]:
                letzter = time.time()
                pruefen()
        except Exception:  # noqa
            traceback.print_exc()
            RUN.update(busy=None, msg="")
        time.sleep(60)


# ---------------------------------------------------------------- Weboberfläche
def zustand():
    with LOCK:
        s = laden()
    q = quellen()
    try:
        du = shutil.disk_usage(NAS)
        platz = {"frei_gb": round(du.free / 1e9), "gesamt_gb": round(du.total / 1e9)}
    except OSError:
        platz = None
    return {"abos": [dict(a, anzahl=len(s["geladen"].get(a["id"], [])), zuletzt=s["zuletzt"].get(a["id"]),
                          letzte=sorted(s["geladen"].get(a["id"], []), key=lambda x: x["zeit"])[-3:][::-1]) for a in s["abos"]],
            "quellen": {k: {"titel": m.TITEL, "info": getattr(m, "INFO", ""), "felder": m.FELDER, "ziel": getattr(m, "ZIEL", "ordner")}
                        for k, m in q.items()},
            "einstellungen": s["einstellungen"], "verlauf": s["verlauf"][:40], "busy": RUN["busy"], "msg": RUN["msg"],
            "laden": RUN.get("laden", ""), "warteschlange": s["warteschlange"], "wuensche": s["wuensche"], "umwandeln": len(s["umwandeln"]),
            "suchquellen": {k: m.TITEL for k, m in q.items() if hasattr(m, "suche_frei")},
            "platz": platz, "frisch": {k: s["frisch"][k] for k in ("liste", "stand", "fehler")}}


def abo_pruefen(a):
    """Nimmt aus dem Browser nur die bekannten Felder eines Abos, mit geprüften Werten."""
    if not isinstance(a, dict):
        raise ValueError("Ungültiges Abo.")
    name = str(a.get("name") or "").strip()[:120]
    quelle = str(a.get("quelle") or "")
    if not name or not quelle:
        raise ValueError("Name und Quelle sind nötig.")
    if quelle not in quellen():
        raise ValueError("Unbekannte Quelle.")
    felder = a.get("felder") if isinstance(a.get("felder"), dict) else {}

    def zahl(k, std):
        try:
            return max(0, min(10000, int(float(a.get(k) or std))))
        except (TypeError, ValueError):
            return std
    return {
        "id": re.sub(r"[^A-Za-z0-9_-]", "", str(a.get("id") or ""))[:40] or uuid.uuid4().hex[:8],
        "name": name, "quelle": quelle,
        "aktiv": bool(a.get("aktiv", True)),
        "ziel": "film" if a.get("ziel") == "film" else "ordner",
        "basis": sauber(a["basis"], 60) if str(a.get("basis") or "").strip() else "",
        "behalten": zahl("behalten", 0), "erstlauf": zahl("erstlauf", 4),
        "felder": {str(k)[:40]: str(v)[:500] for k, v in list(felder.items())[:30]},
    }


class Web(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p in ("/", "/index.html"):
            return self.send(200, HTML, "text/html; charset=utf-8")
        if p == "/api/zustand":
            return self.send(200, json.dumps(zustand(), ensure_ascii=False))
        if p == "/api/frisch_alle":
            return self.send(200, json.dumps(alle_liste(), ensure_ascii=False))
        if p == "/api/eingang":
            return self.send(200, json.dumps({"dateien": eingang_liste(), "ordner": EINGANG}, ensure_ascii=False))
        self.send(404, "{}")

    def fremd(self):
        """Schutz gegen fremde Webseiten (CSRF): Änderungen nur als JSON und nur von der eigenen Adresse."""
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return True
        origin = self.headers.get("Origin")
        return bool(origin) and urlparse(origin).netloc.lower() != (self.headers.get("Host") or "").lower()

    def do_POST(self):
        if self.fremd():
            return self.send(403, json.dumps({"error": "Anfrage abgelehnt."}, ensure_ascii=False))
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            return self.send(413, json.dumps({"error": "Anfrage zu groß."}, ensure_ascii=False))
        try:
            b = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            b = {}
        p = self.path
        try:
            if p == "/api/abo":  # anlegen oder ändern
                a = abo_pruefen(b.get("abo") or {})
                with LOCK:
                    s = laden()
                    alt = next((i for i, x in enumerate(s["abos"]) if x["id"] == a["id"]), None)
                    if alt is None:
                        s["abos"].append(a)
                    else:
                        s["abos"][alt] = a
                    speichern(s)
            elif p == "/api/loeschen":
                with LOCK:
                    s = laden()
                    s["abos"] = [x for x in s["abos"] if x["id"] != b.get("id")]
                    speichern(s)
            elif p == "/api/vorschau":
                a = b.get("abo") or {}
                with LOCK:
                    s = laden()
                tmp_id = a.get("id") or "_vorschau"
                q = quellen()
                if a.get("quelle") not in q:
                    raise ValueError("Unbekannte Quelle.")
                items = q[a["quelle"]].suchen(abo_pruefen(dict(a, name=a.get("name") or "Vorschau"))["felder"], 10, HTTP)
                ges = set(s["gesehen"].get(tmp_id, []))
                a.setdefault("name", "Vorschau")
                return self.send(200, json.dumps({"items": [dict(i, neu=i["id"] not in ges, datei=os.path.relpath(zielpfad(s, a, i), NAS))
                                                            for i in items]}, ensure_ascii=False))
            elif p == "/api/jetzt":
                if RUN["busy"]:
                    raise ValueError("Es läuft gerade schon eine Prüfung.")
                RUN.update(busy=b.get("id") or "alle", msg="Startet …")
                threading.Thread(target=lambda: _sicher(pruefen, b.get("id")), daemon=True).start()
            elif p == "/api/suche":
                text = (b.get("text") or "").strip()
                if len(text) < 2:
                    raise ValueError("Bitte einen Suchbegriff eingeben.")
                erg = suche_alle(text, b.get("quellen") or None, int(b.get("anzahl") or 10),
                                 {"deutsch": b.get("deutsch", True), "min_min": b.get("min_min") or 0})
                return self.send(200, json.dumps({"ergebnisse": erg}, ensure_ascii=False))
            elif p == "/api/laden":
                tid = str(b.get("id") or (b.get("item") or {}).get("id") or "")
                it = TREFFER.get(tid)        # Adresse kommt vom Server, nie vom Browser
                if not it:
                    raise ValueError("Dieses Suchergebnis ist abgelaufen. Bitte noch einmal suchen.")
                if b.get("ziel") not in (None, "ordner", "film"):
                    raise ValueError("Unbekanntes Ziel.")
                if not einreihen(it, b.get("ziel") or "ordner", b.get("name"), b.get("jahr"), "Suche"):
                    raise ValueError("Ist schon in der Warteschlange.")
            elif p == "/api/abonnieren":
                v = abo_pruefen(dict(b.get("vorschlag") or {}, id="", aktiv=True, behalten=0, erstlauf=4))
                with LOCK:
                    s = laden()
                    if any(a["quelle"] == v.get("quelle") and a.get("felder") == v.get("felder") for a in s["abos"]):
                        raise ValueError("Dieses Abo gibt es schon.")
                    s["abos"].append(v)
                    verlauf(s, f"Abo angelegt: {v.get('name')}")
                    speichern(s)
            elif p == "/api/wunsch":
                text = (b.get("text") or "").strip()
                if len(text) < 2:
                    raise ValueError("Bitte einen Titel eingeben.")
                with LOCK:
                    s = laden()
                    s["wuensche"].append({"id": uuid.uuid4().hex[:8], "text": text, "typ": b.get("typ") or "film",
                                          "jahr": int(b["jahr"]) if str(b.get("jahr") or "").isdigit() else None,
                                          "min_min": float(b.get("min_min") or 60), "angelegt": time.strftime("%Y-%m-%d %H:%M")})
                    speichern(s)
                    wid = s["wuensche"][-1]["id"]
                threading.Thread(target=lambda: _sicher(wuensche_pruefen, wid), daemon=True).start()
            elif p == "/api/wuensche_import":
                wuensche_importieren(b.get("zeilen") or "", b.get("typ") or "film")
            elif p == "/api/wunsch_loeschen":
                with LOCK:
                    s = laden(); s["wuensche"] = [w for w in s["wuensche"] if w["id"] != b.get("id")]; speichern(s)
            elif p == "/api/frisch_laden":
                it = frisch_eintrag(str(b.get("id") or ""))      # Adresse kommt vom Server, nie vom Browser
                if not einreihen(it, "film", it["titel"], it.get("jahr"), "Neu in den Mediatheken"):
                    raise ValueError("Ist schon in der Warteschlange.")
                frisch_entfernen(it["id"], ausblenden=True)
            elif p == "/api/frisch_aus":
                frisch_entfernen(frisch_eintrag(str(b.get("id") or ""))["id"], ausblenden=True)
            elif p == "/api/alle_jetzt":
                if not RUN.get("alle"):
                    threading.Thread(target=lambda: _leise(alle_pruefen), daemon=True).start()
            elif p == "/api/frisch_jetzt":
                threading.Thread(target=lambda: _leise(frisch_pruefen), daemon=True).start()
            elif p == "/api/wuensche_jetzt":
                threading.Thread(target=lambda: _sicher(wuensche_pruefen), daemon=True).start()
            elif p == "/api/warteschlange_entfernen":
                with LOCK:
                    s = laden(); s["warteschlange"] = [j for j in s["warteschlange"] if j["item"]["id"] != b.get("id")]; speichern(s)
            elif p == "/api/einsortieren":
                ziel = einsortieren(b)
                return self.send(200, json.dumps({"ziel": ziel, "dateien": eingang_liste()}, ensure_ascii=False))
            elif p == "/api/eingang_loeschen":
                rel = b.get("datei") or ""
                q = os.path.realpath(os.path.join(NAS, rel))
                if not q.startswith(os.path.realpath(os.path.join(NAS, "Eingang")) + os.sep) or not os.path.isfile(q):
                    raise ValueError("Datei nicht im Eingang gefunden.")
                os.remove(q)
                with LOCK:
                    s = laden(); verlauf(s, f"Aus dem Eingang gelöscht: {os.path.basename(q)}"); speichern(s)
                return self.send(200, json.dumps({"dateien": eingang_liste()}, ensure_ascii=False))
            elif p == "/api/einstellungen":
                with LOCK:
                    s = laden()
                    for k in ("intervall_h", "min_frei_gb", "wunsch_h"):
                        if k in b:
                            s["einstellungen"][k] = max(0.5, float(b[k]))
                    if "omu_tage" in b and str(b["omu_tage"]).strip() != "":
                        s["einstellungen"]["omu_tage"] = min(365, max(0, int(float(b["omu_tage"]))))
                    for k in ("nacht_von", "nacht_bis"):
                        if k in b and str(b[k]).strip() != "":
                            s["einstellungen"][k] = int(float(b[k])) % 24
                    for k in ("ordner_serien", "ordner_filme"):
                        if b.get(k):
                            s["einstellungen"][k] = sauber(b[k], 60)
                    speichern(s)
            else:
                return self.send(404, "{}")
        except Exception as e:  # noqa
            return self.send(400, json.dumps({"error": str(e)}, ensure_ascii=False))
        self.send(200, json.dumps(zustand(), ensure_ascii=False))


def _leise(fn, *a):
    """Hintergrundjob ohne die Statusanzeige der Abo-Prüfung anzufassen."""
    try:
        fn(*a)
    except Exception:  # noqa
        traceback.print_exc()


def _sicher(fn, *a):
    try:
        fn(*a)
    except Exception:  # noqa
        traceback.print_exc()
    finally:
        RUN.update(busy=None, msg="")


HTML = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"), encoding="utf-8").read()

def vorlage_anlegen():
    ziel = os.path.join(DATA, "quellen", "_vorlage.py")
    quelle = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vorlage_quelle.py")
    if not os.path.exists(ziel) and os.path.exists(quelle):
        os.makedirs(os.path.dirname(ziel), exist_ok=True)
        shutil.copy(quelle, ziel)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--version":
        print(VERSION)
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--jetzt":
        pruefen(sys.argv[2] if len(sys.argv) > 2 else None)
        sys.exit(0)
    log(f"Mediathek-Abo {VERSION}")
    try:
        vorlage_anlegen()
    except OSError:
        pass
    try:
        import_ordner()
    except Exception:  # noqa
        traceback.print_exc()
    threading.Thread(target=planer, daemon=True).start()
    threading.Thread(target=lader, daemon=True).start()
    threading.Thread(target=nachtschicht, daemon=True).start()
    WECKER.set()
    ThreadingHTTPServer(("0.0.0.0", PORT), Web).serve_forever()
