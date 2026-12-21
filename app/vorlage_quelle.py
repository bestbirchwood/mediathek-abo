"""VORLAGE für eine eigene Quelle. Kopieren nach ~/mediathek-abo/data/quellen/meinequelle.py,
den Unterstrich weglassen, anpassen – nach einem Neustart erscheint sie in der Weboberfläche:
    docker restart mediathek-abo
Bitte nur Angebote einbinden, deren Inhalte du herunterladen darfst."""

NAME = "meinequelle"            # eindeutiger Kurzname
TITEL = "Meine Quelle"          # Anzeige in der Weboberfläche
INFO = "Kurze Erklärung, was hier eingetragen wird."
ZIEL = "ordner"                 # "ordner" (Sendung) oder "film"
FELDER = [                      # Eingabefelder im Abo-Formular
    {"key": "suche", "label": "Suchbegriff", "hilfe": "z. B. …", "pflicht": True},
    # weitere Typen: "typ": "zahl" | "haken" | "auswahl" (mit "optionen": [...]), "standard": "…"
]


def suchen(felder, anzahl, http):
    """Liefert die neuesten Folgen als Liste (neueste zuerst). http hat:
    http.get_json(url), http.get_text(url), http.post_json(url, body, content_type=...)"""
    daten = http.get_json("https://example.org/api?q=" + felder["suche"])
    return [{
        "id": "meinequelle:" + str(e["id"]),   # muss je Folge eindeutig und dauerhaft sein
        "titel": e["title"],
        "datum": e.get("date"),                # "JJJJ-MM-TT" oder None
        "jahr": None,                           # für Filme: Erscheinungsjahr
        "url": e["video_url"],                  # direkte Datei oder .m3u8
        "endung": "mp4",
        "dauer": 0,                             # Sekunden, nur zur Anzeige
        "info": "",
    } for e in daten.get("items", [])][:anzahl]
