# Architektur

Wie Mediathek-Abo aufgebaut ist. Kurz halten und bei jeder größeren Änderung mitpflegen.

## Überblick

Alle paar Stunden fragt der Dienst für jedes Abo seine Quelle nach neuen Folgen. Neue Folgen kommen in die Warteschlange, werden mit ffmpeg geladen und im Medienordner abgelegt. Was Plex nicht direkt abspielen kann, wird nachts umgewandelt.

```
Quellen (app/quellen/*.py)
  MediathekViewWeb, Internet Archive, Wikimedia Commons, RSS, eigene in data/quellen/
        │  alle intervall_h Stunden
        ▼
app/abo.py ──► Warteschlange ──► ffmpeg ──► Medienordner (/nas)
   │                                          Mediatheken/<Sendung>/, Filme/<Titel (Jahr)>/
   ├──► data/stand.json (Abos, Verlauf, Wünsche, neue Filme, Einstellungen)
   ├──► Weboberfläche (app/index.html), Port 8097
   └──► Push über ntfy bei neuen Filmen
```

## Bausteine

| Teil | Funktion | Aufgabe |
|---|---|---|
| Quellen | `quellen()`, `app/quellen/` | Module laden, auch eigene aus `data/quellen/` |
| Abos | `pruefen()`, `aufraeumen()` | neue Folgen finden, nur die neuesten behalten |
| Laden | `einreihen()`, `lader()`, `herunterladen()` | Warteschlange, Download, Ablage |
| Sprache | `tonsprachen()`, `sprache_pruefen()`, `untertitel_laden()` | Deutsch und Englisch bevorzugen, Originalton mit Untertiteln als Notlösung |
| Umwandeln | `braucht_umwandlung()`, `umwandeln_planen()`, `nachtschicht()` | nur im Nachtfenster |
| Suche | `suche_alle()`, `merken()` | alle Quellen auf einmal, Treffer serverseitig merken |
| Wunschliste | `wuensche_pruefen()`, `wuensche_importieren()` | täglich weitersuchen |
| Neue Filme | `alle_pruefen()`, `frisch_pruefen()`, `frisch_melden()` | Spielfilme der letzten 7 Tage |
| Einsortieren | `eingang_liste()`, `einsortieren()` | eigene Dateien für Plex umbenennen |
| Zeitplan | `planer()` | Takt für alle Aufgaben |
| Weboberfläche | `Web`, `zustand()`, `abo_pruefen()` | Anzeige und Änderungen |
| Tests | `tests/test_web.py` | Seite, Header, CSRF, Größe, Downloads, Abo-Felder |

## Daten

- **Gespeichert:** Abos, geladene Folgen, Verlauf, Wünsche, Liste neuer Filme, Einstellungen.
- **Nicht gespeichert:** Zugangsdaten, denn die Quellen brauchen keine.
- **Sicherung:** `data/` mit der normalen Sicherung. Die Videos liegen im Medienordner.

## Schnittstellen nach außen

| Ziel | Wozu | Zugang |
|---|---|---|
| mediathekviewweb.de | Suche in den Mediatheken | ohne |
| archive.org, commons.wikimedia.org | gemeinfreie und frei lizenzierte Werke | ohne |
| RSS-Feeds | Podcasts und Videos | ohne |
| ntfy (optional) | Push bei neuen Filmen | Thema-Adresse aus `.env` |

## Betrieb

- **Abbild:** `ghcr.io/bestbirchwood/mediathek-abo:1`, amd64 und arm64, mit ffmpeg
- **Start / Update:** `bash install.sh`, danach `docker compose pull && docker compose up -d`
- **Befehle:** `python3 abo.py --jetzt`, `--version`
- **Protokoll:** `docker logs -f mediathek-abo`

## Entscheidungen

| Datum | Entscheidung | Warum |
|---|---|---|
| 2026-12 | Nur Python-Standardbibliothek | läuft überall, nichts bricht bei Updates |
| 2026-12 | Quellen als einzelne Module | neue Quellen ohne Änderung am Kern |
| 2026-12 | Downloads nur aus serverseitig gemerkten Treffern | keine Downloads von Adressen aus dem Browser |
| 2026-12 | Umwandeln nur nachts | der Pi bleibt tagsüber frei für Plex |
| 2026-12 | Dunkle Oberfläche | Medien-Werkzeug, abends genutzt |
