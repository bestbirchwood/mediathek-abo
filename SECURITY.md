# Sicherheit

## Lücke melden

Bitte keine öffentlichen Issues für Sicherheitsprobleme. Melde sie über „Report a vulnerability“ im Reiter **Security** dieses Repositorys.

## Unterstützte Versionen

| Version | Sicherheitsupdates |
|---|---|
| 1.x | ja |
| älter | nein |

## Für den Betrieb

- Die Weboberfläche hat **keine Anmeldung**. Betreibe sie nur im Heimnetz und richte **keine Portfreigabe** im Router ein. Für unterwegs ein VPN nutzen.
- Die Quellen brauchen keine Zugangsdaten. In `.env` stehen nur Medienordner, Port und die ntfy-Adresse (Rechte 600).
- Nur für den privaten Gebrauch frei abrufbarer Inhalte. Eigene Quellen in `data/quellen/` sind Programmcode: nur selbst geschriebene oder geprüfte Dateien ablegen.

## Was das Projekt absichert

- Änderungen nur per JSON von der eigenen Adresse, Anfragen höchstens 512 KB
- Downloads nur aus Treffern, die der Dienst selbst gefunden hat, nie von Adressen aus dem Browser
- Abos übernehmen nur bekannte Felder, Ordner- und Dateinamen werden entschärft
- Löschen nur im Eingang, ffmpeg ohne Shell
- Sicherheits-Header: Content-Security-Policy, X-Frame-Options, nosniff, Referrer-Policy
- Alle Titel und Namen werden beim Anzeigen escaped

## Bekannte Grenzen

- Kein HTTPS im Heimnetz
- Dependabot prüft Actions und das Basis-Abbild. ffmpeg kommt aus Debian und wird nur beim Neubau des Abbilds aktualisiert.
