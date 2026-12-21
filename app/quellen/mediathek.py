"""Quelle: Mediatheken von ARD, ZDF, arte, 3sat, KiKA … über die Suche von MediathekViewWeb.
Private Kopien frei abrufbarer Sendungen der öffentlich-rechtlichen Sender sind erlaubt (§ 53 UrhG) –
nicht weitergeben oder veröffentlichen."""
import json
import datetime as dt
import time
import re

NAME = "mediathek"
TITEL = "Mediatheken (ARD, ZDF, arte, KiKA …)"
INFO = "Sucht in MediathekViewWeb.de. „Sendung“ muss genau so heißen wie in der Mediathek."
ZIEL = "ordner"
FELDER = [
    {"key": "thema", "label": "Sendung", "hilfe": "z. B. Die Sendung mit der Maus", "pflicht": True},
    {"key": "sender", "label": "Sender", "hilfe": "z. B. WDR – verhindert doppelte Folgen von KiKA/ARD"},
    {"key": "titel", "label": "Titel enthält", "hilfe": "optional, z. B. Sachgeschichte"},
    {"key": "ohne", "label": "Ausschließen (mit | trennen)", "standard": "Gebärdensprache|Audiodeskription|Hörfassung|Trailer|Teaser"},
    {"key": "min_min", "label": "Mindestlänge (Minuten)", "typ": "zahl", "standard": "5"},
    {"key": "qualitaet", "label": "Qualität", "typ": "auswahl", "optionen": ["hd", "standard", "niedrig"], "standard": "hd"},
]


# Sprachfassungen: arte sendet auch auf Französisch, Spanisch, Italienisch und Polnisch (ohne deutsche Untertitel).
# Deutsch und Englisch sind erwünscht, OmU (Originalton mit deutschen Untertiteln) nur als Notlösung.
FREMD_SENDER = re.compile(r"^ARTE\.(?!(DE|EN)$)", re.I)
OMU = re.compile(r"\bOmd?U\b|\bOmeU\b|Original mit (deutschen )?Untertiteln|\(UT\)", re.I)
OV = re.compile(r"\bOV\b|Original(version|fassung)|version originale|\(VOST", re.I)


def fassung(r, erlaubter_sender=""):
    """→ "de", "en", "omu" oder None (unerwünscht)."""
    sender = (r.get("channel") or "").strip()
    text = (r.get("title") or "") + " " + (r.get("topic") or "")
    if sender.lower() == (erlaubter_sender or "").strip().lower() and erlaubter_sender:
        return "de"          # im Abo ausdrücklich so eingetragen
    if FREMD_SENDER.search(sender):
        return None
    if OMU.search(text):
        return "omu"
    if OV.search(text):
        return None
    return "en" if sender.upper() == "ARTE.EN" else "de"


def fremdsprachig(r, erlaubter_sender=""):
    return fassung(r, erlaubter_sender) not in ("de", "en")


def suchen(f, anzahl, http):
    queries = [{"fields": ["topic"], "query": f["thema"]}]
    if f.get("sender"):
        queries.append({"fields": ["channel"], "query": f["sender"]})
    if f.get("titel"):
        queries.append({"fields": ["title"], "query": f["titel"]})
    body = {"queries": queries, "sortBy": "timestamp", "sortOrder": "desc", "future": False,
            "offset": 0, "size": max(anzahl * 4, 40)}
    try:
        body["duration_min"] = int(float(f.get("min_min") or 0) * 60)
    except ValueError:
        pass
    res = http.post_json("https://mediathekviewweb.de/api/query", body, content_type="text/plain")
    if res.get("err"):
        raise RuntimeError("MediathekViewWeb: " + "; ".join(map(str, res["err"])))
    ohne = [w.strip().lower() for w in (f.get("ohne") or "").split("|") if w.strip()]
    thema = f["thema"].strip().lower()
    out, gesehen = [], set()
    for r in res.get("result", {}).get("results", []):
        if (r.get("topic") or "").strip().lower() != thema:
            continue  # nur exakt diese Sendung
        if fremdsprachig(r, f.get("sender")):
            continue  # z. B. ARTE.ES – außer der Sender ist im Abo ausdrücklich so eingetragen
        titel = (r.get("title") or "").strip()
        if any(w in titel.lower() for w in ohne):
            continue
        datum = dt.datetime.fromtimestamp(int(r.get("timestamp") or 0)).date()
        schluessel = (datum, round(int(r.get("duration") or 0) / 20))  # gleiche Folge auf zwei Sendern
        if schluessel in gesehen:
            continue
        gesehen.add(schluessel)
        q = f.get("qualitaet", "hd")
        url = (r.get("url_video_hd") if q == "hd" else r.get("url_video_low") if q == "niedrig" else None) \
            or r.get("url_video") or r.get("url_video_hd") or r.get("url_video_low")
        if not url:
            continue
        endung = "mp4" if ".m3u8" in url else (re.search(r"\.(\w{3,4})(?:\?|$)", url) or [None, "mp4"])[1]
        out.append({"id": "mvw:" + str(r.get("id") or url), "serie": r.get("topic"), "titel": titel,
                    "datum": datum.isoformat(), "jahr": datum.year, "url": url, "endung": endung,
                    "dauer": int(r.get("duration") or 0), "info": r.get("channel", "")})
        if len(out) >= anzahl:
            break
    return out


def suche_frei(text, anzahl, http, opt=None):
    """Freie Suche in Titel und Sendung – für die gemeinsame Suche und die Wunschliste."""
    opt = opt or {}
    body = {"queries": [{"fields": ["title", "topic"], "query": text}], "sortBy": "timestamp", "sortOrder": "desc",
            "future": False, "offset": 0, "size": 60}
    if opt.get("min_min"):
        body["duration_min"] = int(float(opt["min_min"]) * 60)
    res = http.post_json("https://mediathekviewweb.de/api/query", body, content_type="text/plain")
    ohne = [w.lower() for w in FELDER[3]["standard"].split("|")]
    out, gesehen = [], set()
    for r in res.get("result", {}).get("results", []):
        titel = (r.get("title") or "").strip()
        fs = fassung(r)
        if any(w in titel.lower() for w in ohne) or not fs:
            continue
        datum = dt.datetime.fromtimestamp(int(r.get("timestamp") or 0)).date()
        key = ((r.get("topic") or "").lower(), titel.lower())
        if key in gesehen:
            continue
        gesehen.add(key)
        url = r.get("url_video_hd") or r.get("url_video") or r.get("url_video_low")
        if not url:
            continue
        out.append({"id": "mvw:" + str(r.get("id") or url), "serie": r.get("topic"), "titel": titel,
                    "datum": datum.isoformat(), "jahr": None, "url": url, "endung": "mp4",
                    "dauer": int(r.get("duration") or 0), "info": r.get("channel", ""),
                    "beschreibung": (r.get("description") or "")[:600], "fassung": fs,
                    "untertitel": r.get("url_subtitle") or "",
                    "vorschlag": {"name": r.get("topic"), "quelle": NAME, "ziel": "ordner",
                                  "felder": {"thema": r.get("topic"), "sender": r.get("channel", ""), "titel": "",
                                             "ohne": FELDER[3]["standard"], "min_min": "5", "qualitaet": "hd"}}})
        if len(out) >= anzahl:
            break
    return out


# ---------------------------------------------------------------- Neu in den Mediatheken (nur Spielfilme)
FILM_THEMA = re.compile(r"spielfilm|fernsehfilm|kinofilm|filmmittwoch|filmdebüt|montagskino|fernsehfilm der woche|"
                        r"^filme?\b|\bkino\b|großes kino|sommerkino|cinema|filmreihe|film im ersten", re.I)
FILM_TEXT = re.compile(r"\b(Spielfilm|Fernsehfilm|Kinofilm|Tragikomödie|Komödie|Thriller|Drama|Liebesfilm|Western|"
                       r"Science-Fiction-Film|Abenteuerfilm|Actionfilm|Horrorfilm|Roadmovie)\b|\bRegie:", re.I)
KEIN_FILM = re.compile(r"\b(Doku|Dokumentation|Dokumentarfilm|Reportage|Magazin|Talk|Konzert|Oper|Gottesdienst|"
                       r"Making-of|Hintergrund|Interview|Nachrichten)\b|Folge \d|Staffel \d|\(\d+/\d+\)|\bS\d\dE\d\d", re.I)
REIHE = re.compile(r"tatort|polizeiruf|krimi|soko\b|kommissar|wilsberg|starkes team|nord bei nordwest|friesland|"
                   r"der alte\b|rosenheim|bozen|helen dorn|die chefin|kriminalist|spreewald|usedom|stralsund|"
                   r"ostfriesen|dengler|zürich-|taunus|nachtschicht|der bulle|eberhofer|hubert|watzmann|"
                   r"bergdoktor|traumschiff|kreuzfahrt|rosamunde pilcher|inga lindström|katie fforde", re.I)
JAHR = re.compile(r"\b[A-ZÄÖÜ][\wäöüß.]*(?:\s?/\s?[A-ZÄÖÜ][\wäöüß.]*)*,?\s(19[3-9]\d|20[0-2]\d)\b")
MONATE = re.compile(r"(Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember|Jan|Feb|Mär|Apr|Jun|Jul|Aug|Sep|Okt|Nov|Dez)\.?\s", re.I)


def neue_filme(tage, http, max_seiten=4, pause=0):
    """Spielfilme der letzten `tage` Tage aus allen Mediatheken (ab 70 Min., ohne Dokus, Reihenkrimis, Serien)."""
    grenze = dt.datetime.now().timestamp() - tage * 86400
    ohne = [w.lower() for w in FELDER[3]["standard"].split("|")]
    out, gesehen = [], set()
    for seite in range(max_seiten):
        if seite and pause:
            time.sleep(pause)          # MediathekViewWeb schonen
        body = {"queries": [], "sortBy": "timestamp", "sortOrder": "desc", "future": False,
                "offset": seite * 500, "size": 500, "duration_min": 70 * 60, "duration_max": 200 * 60}
        res = http.post_json("https://mediathekviewweb.de/api/query", body, content_type="text/plain")
        if res.get("err"):
            raise RuntimeError("MediathekViewWeb: " + "; ".join(map(str, res["err"])))
        treffer = res.get("result", {}).get("results", [])
        for r in treffer:
            if int(r.get("timestamp") or 0) < grenze:
                continue
            titel = (r.get("title") or "").strip()
            thema = (r.get("topic") or "").strip()
            text = (r.get("description") or "")
            fs = fassung(r)
            if not fs or any(w in titel.lower() for w in ohne):
                continue
            if REIHE.search(thema) or REIHE.search(titel) or KEIN_FILM.search(titel) or KEIN_FILM.search(thema):
                continue
            if not (FILM_THEMA.search(thema) or FILM_TEXT.search(text[:400])):
                continue
            if re.search(r"\b(Dokumentarfilm|Dokumentation|Reportage)\b", text[:200], re.I):
                continue
            key = re.sub(r"\W+", "", titel.casefold())
            if key in gesehen:
                continue
            gesehen.add(key)
            url = r.get("url_video_hd") or r.get("url_video") or r.get("url_video_low")
            if not url:
                continue
            j = next((x for x in JAHR.finditer(text) if not MONATE.match(x.group(0))), None)
            out.append({"id": "mvw:" + str(r.get("id") or url), "titel": titel, "serie": thema,
                        "sender": r.get("channel", ""), "datum": dt.datetime.fromtimestamp(int(r["timestamp"])).date().isoformat(),
                        "jahr": int(j.group(1)) if j else None, "dauer": int(r.get("duration") or 0),
                        "beschreibung": text[:600], "url": url, "endung": "mp4", "fassung": fs,
                        "untertitel": r.get("url_subtitle") or "", "link": r.get("url_website") or ""})
        if not treffer or int(treffer[-1].get("timestamp") or 0) < grenze:
            break
    return out
