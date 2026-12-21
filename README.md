# Mediathek-Abo

Mediathek-Abo lädt neue Folgen deiner Lieblingssendungen aus den Mediatheken von ARD, ZDF, arte, 3sat, KiKA und anderen automatisch herunter und legt sie so ab, dass Plex sie mit Titel und Datum findet. Es läuft als Docker-Container auf einem Raspberry Pi, einem NAS oder einem PC.

![Weboberfläche von Mediathek-Abo mit drei Abos](docs/screenshot.png)
*Screenshot mit Beispieldaten.*

## Was es kann

- **Abos:** Prüft alle paar Stunden, ob es neue Folgen gibt, zum Beispiel von „Die Sendung mit der Maus“, und lädt sie in einen eigenen Ordner. Auf Wunsch behält es nur die neuesten Folgen.
- **Suche:** Durchsucht alle Quellen auf einmal. Einzelne Folgen und Filme lädst du mit einem Klick, aus einer Sendung wird mit einem Klick ein Abo.
- **Neue Filme:** Zeigt die Spielfilme der letzten 7 Tage aus den Mediatheken, ohne Dokus, Reihenkrimis und Serien. Was du schon hast, taucht nicht auf. Auf Wunsch kommt eine Push-Nachricht über [ntfy](https://ntfy.sh).
- **Wunschliste:** Was gerade nirgends zu finden ist, sucht es täglich weiter und lädt es, sobald es auftaucht.
- **Einsortieren:** Dateien, die du selbst in `Eingang/Filme` oder `Eingang/Serien` legst, benennst du in der Weboberfläche so um, dass Plex sie erkennt.
- **Sprachen:** Bevorzugt deutsche und englische Fassungen. Originalton mit Untertiteln lädt es nur, wenn nach einer einstellbaren Zahl von Tagen keine andere Fassung kam.
- **Rücksicht auf die Hardware:** Videos, die Plex nicht direkt abspielen kann, werden nur nachts umgewandelt. Ist der Medienordner fast voll, pausiert es.

Quellen: die Mediatheken über [MediathekViewWeb](https://mediathekviewweb.de), das [Internet Archive](https://archive.org), [Wikimedia Commons](https://commons.wikimedia.org) und beliebige Podcast- und Video-RSS-Feeds. Eigene Quellen kannst du als kleine Python-Datei ergänzen (siehe unten).

## Installation

Du brauchst [Docker](https://docs.docker.com/get-docker/) mit Docker Compose v2 und einen Medienordner, den Plex liest.

```bash
mkdir mediathek-abo && cd mediathek-abo
curl -fsSLO https://raw.githubusercontent.com/bestbirchwood/mediathek-abo/main/install.sh
bash install.sh
```

Das Skript fragt einmal nach dem Medienordner, zum Beispiel `/media/nas`. Danach lädt es das fertige Abbild `ghcr.io/bestbirchwood/mediathek-abo:1` (für Raspberry Pi und PC) und startet es. Am Ende steht die Adresse der Weboberfläche, zum Beispiel `http://192.168.1.20:8097`.

In Plex legst du einmal eine Mediathek vom Typ „Andere Videos“ mit dem Ordner `Mediatheken` an. Filme landen in `Filme` und werden von einer normalen Film-Mediathek erkannt.

**Ohne Skript:** `docker-compose.yml` und `.env.example` herunterladen, `.env.example` nach `.env` kopieren, `MEDIEN_ORDNER` eintragen, dann `docker compose up -d`.

## Aktualisieren

```bash
docker compose pull && docker compose up -d
```

Einstellungen (`.env`), Abos und Verlauf (`data/`) bleiben erhalten. Das Abbild-Tag `:1` bekommt jede neue 1.x-Version, aber nie eine mit Brüchen.

**Umstieg von einer selbst gebauten Installation:** `install.sh` in den bisherigen Ordner legen und `bash install.sh` ausführen. Es übernimmt Medienordner und ntfy-Adresse aus der alten `docker-compose.yml`, sichert diese und startet das Abbild von GitHub. `data/` bleibt, wie es ist.

## Einstellungen (`.env`)

| Variable | Standard | Bedeutung |
|---|---|---|
| `MEDIEN_ORDNER` | – | Ordner, den Plex liest. Pflicht. |
| `PORT` | `8097` | Port der Weboberfläche |
| `TZ` | `Europe/Berlin` | Zeitzone |
| `NTFY_URL` | leer | ntfy-Thema für Push-Nachrichten zu neuen Filmen |
| `ABO_URL` | leer | Adresse der Weboberfläche, wird in der Push-Nachricht verlinkt |

Prüfintervall, Mindest-Speicherplatz, Ordnernamen und die Nachtzeit fürs Umwandeln stellst du in der Weboberfläche ein.

## Eigene Quellen

Beim ersten Start legt Mediathek-Abo die Vorlage `data/quellen/_vorlage.py` an. Kopiere sie unter einem neuen Namen ohne Unterstrich, zum Beispiel `data/quellen/meinequelle.py`, pass sie an und starte neu mit `docker restart mediathek-abo`. Die Quelle erscheint dann im Abo-Formular. Bitte nur Angebote einbinden, deren Inhalte du herunterladen darfst.

## Ist das erlaubt?

Mediathek-Abo lädt nur frei abrufbare Inhalte: Sendungen der öffentlich-rechtlichen Mediatheken, gemeinfreie und frei lizenzierte Werke aus dem Internet Archive und Wikimedia Commons sowie Feeds, die zum Herunterladen gedacht sind. Private Kopien frei abrufbarer Sendungen sind in Deutschland erlaubt (§ 53 UrhG). Gib die Dateien nicht weiter und veröffentliche sie nicht. Mediathek-Abo umgeht keinen Kopierschutz.

Das Projekt ist inoffiziell und hat keine Verbindung zu den Sendern oder zu MediathekViewWeb. Es fragt die Dienste nur in großen Abständen ab.

## Sicherheit

- Die Weboberfläche hat **keine Anmeldung**. Betreibe sie nur im Heimnetz und richte **keine Portfreigabe** im Router ein. Für unterwegs ist ein VPN der richtige Weg, zum Beispiel das der FRITZ!Box.
- Die Weboberfläche nimmt Änderungen nur von sich selbst an. Andere Webseiten, die du im selben Browser offen hast, können nichts auslösen.
- Heruntergeladen wird nur, was der Dienst selbst in einer Quelle gefunden hat. Eine Adresse aus dem Browser lädt er nie.
- Eigene Quellen in `data/quellen/` sind Programmcode. Lege dort nur Dateien ab, die du selbst geschrieben oder geprüft hast.

## Befehle

```bash
docker exec mediathek-abo python3 abo.py --jetzt     # alle Abos sofort prüfen
docker exec mediathek-abo python3 abo.py --version   # Version anzeigen
docker logs -f mediathek-abo                         # Protokoll
```

## Projektaufbau

```
app/abo.py                Dienst: Zeitplan, Downloads, Weboberfläche (nur Python-Standardbibliothek)
app/index.html            Weboberfläche
app/quellen/              Eingebaute Quellen: Mediatheken, Internet Archive, Wikimedia Commons, RSS
app/vorlage_quelle.py     Vorlage für eigene Quellen
Dockerfile                Container auf Basis von python:3.12-slim mit ffmpeg
docker-compose.yml        Start mit dem fertigen Abbild von GitHub
docker-compose.dev.yml    Zum Entwickeln: baut aus dem lokalen Code
install.sh                Einrichtung, Aktualisierung und Umstieg
tests/test_web.py         Schnelltest der Weboberfläche, läuft bei jedem Push
.github/workflows/        Tests und das Docker-Abbild (amd64 und arm64) auf ghcr.io
```

**Neue Version veröffentlichen:** Änderungen nach `main` pushen, in `CHANGELOG.md` und `VERSION` in `app/abo.py` die Nummer erhöhen, dann auf GitHub ein Release mit dem Tag `v1.x.y` anlegen. GitHub baut das Abbild, und jede Installation mit `:1` holt es sich beim nächsten `docker compose pull`.

## Danksagung

[MediathekViewWeb](https://mediathekviewweb.de) für die Suche in den Mediatheken, [ffmpeg](https://ffmpeg.org) (LGPL/GPL, im Docker-Abbild enthalten) für Download und Umwandlung.

Code und Anleitung wurden von Claude geschrieben, dem KI-Assistenten von Anthropic.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Nutzung auf eigene Gefahr.

---

## English summary

**Mediathek-Abo** subscribes to shows in the German public broadcasters' media libraries (ARD, ZDF, arte, 3sat, KiKA and more), plus the Internet Archive, Wikimedia Commons and RSS feeds, and downloads new episodes into a folder that Plex reads. It also lists new feature films from the last 7 days, keeps a wish list it searches daily, and helps you rename your own files for Plex. Runs as a Docker container (amd64 and arm64).

Install: download `install.sh` into an empty folder and run `bash install.sh`. Update with `docker compose pull && docker compose up -d`. The web UI has no login, so keep it inside your home network. For private use only. MIT licensed.
