"""Quelle: Wikimedia Commons – frei lizenzierte und gemeinfreie Videos (Commons nimmt nur freie Inhalte auf)."""
import re
import urllib.parse

NAME = "commons"
TITEL = "Wikimedia Commons"
INFO = "Freie Videos von Wikimedia Commons, z. B. historische Filme und Wochenschauen. Meist WebM-Dateien."
ZIEL = "ordner"
FELDER = [
    {"key": "suche", "label": "Suchbegriff", "hilfe": "z. B. Stummfilm Berlin", "pflicht": True},
    {"key": "min_min", "label": "Mindestlänge (Minuten)", "typ": "zahl", "standard": "2"},
]


def _abfrage(text, anzahl, http, min_s=0):
    params = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": "6",
              "gsrsearch": f"filetype:video {text}", "gsrlimit": str(max(anzahl * 3, 20)),
              "prop": "videoinfo", "viprop": "url|size|mime|timestamp|extmetadata",
              "viextmetadatafilter": "LicenseShortName|DateTimeOriginal"}
    res = http.get_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params))
    seiten = sorted(res.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for p in seiten:
        vi = (p.get("videoinfo") or [{}])[0]
        url = vi.get("url")
        if not url:
            continue
        dauer = int(float(vi.get("duration") or 0))
        if min_s and dauer and dauer < min_s:
            continue
        name = re.sub(r"^(File|Datei):", "", p.get("title", ""))
        titel, _, endung = name.rpartition(".")
        meta = vi.get("extmetadata", {})
        lizenz = meta.get("LicenseShortName", {}).get("value", "frei")
        datum = re.sub(r"<[^>]+>", "", meta.get("DateTimeOriginal", {}).get("value", ""))[:10]
        jahr = int(datum[:4]) if datum[:4].isdigit() else None
        out.append({"id": "commons:" + str(p.get("pageid")), "serie": None, "titel": titel or name,
                    "datum": datum if re.match(r"\d{4}-\d\d-\d\d", datum) else None, "jahr": jahr,
                    "url": url, "endung": (endung or "webm").lower(), "dauer": dauer, "info": "Lizenz: " + lizenz})
        if len(out) >= anzahl:
            break
    return out


def suchen(f, anzahl, http):
    return _abfrage(f["suche"], anzahl, http, int(float(f.get("min_min") or 0) * 60))


def suche_frei(text, anzahl, http, opt=None):
    return _abfrage(text, anzahl, http, int(float((opt or {}).get("min_min") or 0) * 60))
