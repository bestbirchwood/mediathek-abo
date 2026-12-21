"""Quelle: Internet Archive (archive.org) – gemeinfreie und frei lizenzierte Filme und Videos.
Standardmäßig nur Einträge mit Public-Domain- oder Creative-Commons-Lizenzangabe."""
import urllib.parse

NAME = "archive"
TITEL = "Internet Archive (archive.org)"
INFO = ("Suche wie auf archive.org, z. B. collection:feature_films AND subject:\"silent film\". "
        "Mit Lizenzprüfung werden nur Einträge mit Public-Domain- oder CC-Lizenz geladen.")
ZIEL = "film"
FELDER = [
    {"key": "suche", "label": "Suche", "hilfe": 'z. B. collection:feature_films AND subject:"silent film"', "pflicht": True},
    {"key": "lizenz", "label": "Nur mit freier Lizenzangabe", "typ": "haken", "standard": "1"},
    {"key": "max_gb", "label": "Höchstens (GB pro Datei)", "typ": "zahl", "standard": "4"},
]
FORMATE = ["h.264", "h.264 ia", "mpeg4", "512kb mpeg4"]


def frei(lic):
    lic = (lic or "").lower()
    return "publicdomain" in lic or "creativecommons" in lic


DEUTSCH_ODER_STUMM = {"german", "ger", "deu", "deutsch", "de", "english", "eng", "en", "englisch",
                      "silent", "zxx", "none", "no linguistic content", ""}


def fremd(lang):
    """True, wenn archive.org ausdrücklich nur andere Sprachen als Deutsch/Englisch angibt (keine Angabe = ok)."""
    werte = lang if isinstance(lang, list) else [lang or ""]
    werte = [str(x).strip().lower() for x in werte]
    return bool(werte) and not any(x in DEUTSCH_ODER_STUMM for x in werte)


def suchen(f, anzahl, http):
    q = f"({f['suche']}) AND mediatype:(movies)"
    params = [("q", q), ("rows", str(max(anzahl * 3, 20))), ("page", "1"), ("output", "json"),
              ("sort[]", "addeddate desc")]
    for fl in ("identifier", "title", "year", "date", "licenseurl", "language"):
        params.append(("fl[]", fl))
    res = http.get_json("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(params))
    out = []
    max_b = float(f.get("max_gb") or 4) * 1e9
    for d in res.get("response", {}).get("docs", []):
        if f.get("lizenz", "1") == "1" and not frei(d.get("licenseurl")):
            continue
        if f.get("nicht_fremd") == "1" and fremd(d.get("language")):
            continue
        ident = d["identifier"]
        meta = http.get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        files = meta.get("files", [])
        best = None
        for fmt in FORMATE:
            kand = [x for x in files if (x.get("format") or "").lower() == fmt and x.get("name", "").lower().endswith(".mp4")
                    and float(x.get("size") or 0) <= max_b]
            if kand:
                best = max(kand, key=lambda x: float(x.get("size") or 0))
                break
        if not best:
            continue
        m = meta.get("metadata", {})
        titel = m.get("title") or d.get("title") or ident
        if isinstance(titel, list):
            titel = titel[0]
        jahr = str(d.get("year") or (m.get("date") or "")[:4] or "")
        jahr = int(jahr) if jahr.isdigit() else None
        out.append({"id": "ia:" + ident, "serie": None, "titel": titel, "jahr": jahr,
                    "datum": (str(m.get("date") or d.get("date") or "")[:10]) or None,
                    "url": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(best['name'])}",
                    "endung": "mp4", "dauer": int(float(best.get("length") or 0)) if str(best.get("length", "")).replace(".", "").isdigit() else 0,
                    "info": "Lizenz: " + ("frei" if frei(d.get("licenseurl")) else "ohne Angabe")})
        if len(out) >= anzahl:
            break
    return out


def suche_frei(text, anzahl, http, opt=None):
    """Freie Suche – nur Videos mit freier Lizenzangabe, auf Wunsch nur deutschsprachige."""
    opt = opt or {}
    q = f"({text}) AND mediatype:(movies)"
    if opt.get("deutsch", True):
        q += " AND language:(German OR ger OR Deutsch OR deu)"
    return suchen({"suche": q.replace(" AND mediatype:(movies)", ""), "lizenz": "1", "max_gb": "6",
                   "nicht_fremd": "1"}, anzahl, http)
