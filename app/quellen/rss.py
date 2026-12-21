"""Quelle: beliebiger RSS-/Podcast-Feed mit Video- oder Audiodateien (z. B. Video-Podcasts der Sender).
Damit lassen sich viele weitere legale Angebote ohne eigenen Code abonnieren."""
import email.utils
import re
import xml.etree.ElementTree as ET

NAME = "rss"
TITEL = "RSS / Podcast-Feed"
INFO = "Adresse eines RSS- oder Podcast-Feeds mit Video- oder Audiodateien."
ZIEL = "ordner"
FELDER = [
    {"key": "url", "label": "Feed-Adresse", "hilfe": "https://…", "pflicht": True},
    {"key": "ohne", "label": "Ausschließen (mit | trennen)", "standard": "Trailer|Teaser"},
    {"key": "nur", "label": "Nur Dateitypen", "typ": "auswahl", "optionen": ["video", "audio", "alle"], "standard": "video"},
]
MEDIA = "{http://search.yahoo.com/mrss/}"


def suchen(f, anzahl, http):
    xml = http.get_text(f["url"])
    root = ET.fromstring(xml)
    kanal = root.find("channel")
    serie = (kanal.findtext("title") if kanal is not None else None) or "Feed"
    ohne = [w.strip().lower() for w in (f.get("ohne") or "").split("|") if w.strip()]
    nur = f.get("nur", "video")
    out = []
    for it in root.iter("item"):
        titel = (it.findtext("title") or "").strip()
        if any(w in titel.lower() for w in ohne):
            continue
        url, typ = None, ""
        enc = it.find("enclosure")
        if enc is not None:
            url, typ = enc.get("url"), enc.get("type", "")
        if not url:
            mc = it.find(MEDIA + "content")
            if mc is not None:
                url, typ = mc.get("url"), mc.get("type", "")
        if not url:
            continue
        if nur != "alle" and typ and not typ.startswith(nur):
            continue
        datum = None
        if it.findtext("pubDate"):
            try:
                datum = email.utils.parsedate_to_datetime(it.findtext("pubDate")).date()
            except (TypeError, ValueError):
                pass
        endung = (re.search(r"\.(\w{2,4})(?:\?|$)", url) or [None, "mp4"])[1]
        out.append({"id": "rss:" + (it.findtext("guid") or url), "serie": serie, "titel": titel or "Folge",
                    "datum": datum.isoformat() if datum else None, "jahr": datum.year if datum else None,
                    "url": url, "endung": endung, "dauer": 0, "info": typ})
        if len(out) >= anzahl:
            break
    return out
