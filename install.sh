#!/usr/bin/env bash
# Mediathek-Abo einrichten oder aktualisieren (Linux/macOS mit Docker, z. B. Raspberry Pi oder NAS).
# Erneut ausführen ist gefahrlos: Einstellungen (.env), Abos und Verlauf (data/) bleiben erhalten.
# Eine ältere, lokal gebaute Installation im selben Ordner wird übernommen.
set -euo pipefail
cd "$(dirname "$0")"
RAW="https://raw.githubusercontent.com/bestbirchwood/mediathek-abo/main"

DOCKER="docker"
if ! docker info >/dev/null 2>&1; then
  if sudo -n docker info >/dev/null 2>&1 || sudo docker info >/dev/null 2>&1; then DOCKER="sudo docker"
  else echo "FEHLER: Docker läuft nicht oder ist nicht installiert (https://docs.docker.com/get-docker/)."; exit 1; fi
fi
$DOCKER compose version >/dev/null 2>&1 || { echo "FEHLER: „docker compose“ fehlt (Docker Compose v2)."; exit 1; }

echo "=== Mediathek-Abo einrichten bzw. aktualisieren ==="

# 1) Ältere Installation (baute das Abbild selbst) übernehmen: Werte aus der alten docker-compose.yml lesen
ALT_MEDIEN=""; ALT_NTFY=""; ALT_URL=""
if [ -f docker-compose.yml ] && grep -q "build: \." docker-compose.yml && ! grep -q "ghcr.io" docker-compose.yml; then
  ALT_MEDIEN=$(sed -n 's#^ *- *\(/[^:]*\):/nas *$#\1#p' docker-compose.yml | head -1)
  ALT_NTFY=$(sed -n 's#^ *- *NTFY_URL=\(.*\)$#\1#p' docker-compose.yml | head -1)
  ALT_URL=$(sed -n 's#^ *- *ABO_URL=\(.*\)$#\1#p' docker-compose.yml | head -1)
  mv docker-compose.yml "docker-compose.alt-$(date +%Y%m%d-%H%M).yml"
  echo "✓ Ältere Installation gefunden, Einstellungen werden übernommen (alte docker-compose.yml gesichert)"
fi

# 2) Fehlende Dateien von GitHub holen
for f in docker-compose.yml .env.example; do
  [ -f "$f" ] || curl -fsSL -o "$f" "$RAW/$f"
done

# 3) Einstellungen (nur beim ersten Mal)
if [ ! -f .env ]; then
  MO="$ALT_MEDIEN"
  if [ -z "$MO" ]; then
    read -rp "Medienordner, den Plex liest (z. B. /media/nas): " MO
  fi
  NT="$ALT_NTFY"
  [ -z "$NT" ] && [ -f /etc/pi-melden.conf ] && NT=$(sed -n 's/^NTFY_URL="\([^"]*\)".*/\1/p' /etc/pi-melden.conf | head -1)
  IP=$( (hostname -I 2>/dev/null || ipconfig getifaddr en0 2>/dev/null || echo localhost) | awk '{print $1}')
  umask 077
  cat > .env <<EOF
MEDIEN_ORDNER=$MO
PORT=8097
TZ=Europe/Berlin
NTFY_URL=$NT
ABO_URL=${ALT_URL:-http://$IP:8097}
EOF
  chmod 600 .env
  echo "✓ Einstellungen gespeichert in .env"
fi

MO=$(sed -n 's/^MEDIEN_ORDNER=//p' .env | tail -1)
if [ -z "$MO" ] || [ ! -d "$MO" ]; then
  echo "FEHLER: Medienordner „$MO“ gibt es nicht. Ist die Festplatte eingebunden? Pfad in .env prüfen."
  exit 1
fi
if command -v mountpoint >/dev/null && ! mountpoint -q "$MO" && [ "$(df -P "$MO" | awk 'NR==2{print $6}')" = "/" ]; then
  echo "WARNUNG: $MO liegt auf der Systemplatte. Downloads können sie füllen."
fi
mkdir -p data "$MO/Mediatheken" "$MO/Filme" "$MO/Eingang/Filme" "$MO/Eingang/Serien"

# 4) Aktuelles Abbild laden und starten
$DOCKER compose pull -q
$DOCKER compose up -d --remove-orphans

PORT=$(sed -n 's/^PORT=//p' .env | tail -1); PORT="${PORT:-8097}"
IP=$( (hostname -I 2>/dev/null || ipconfig getifaddr en0 2>/dev/null || echo localhost) | awk '{print $1}')
echo
echo "✓ Mediathek-Abo läuft:  http://$IP:$PORT"
echo "  Downloads landen in:  $MO/Mediatheken/<Sendung>/, Filme in $MO/Filme/"
echo "  Einmalig in Plex:     Mediathek „Andere Videos“ mit dem Ordner $MO/Mediatheken anlegen"
echo "  Aktualisieren:        docker compose pull && docker compose up -d"
echo "  Protokoll:            $DOCKER logs -f mediathek-abo"
