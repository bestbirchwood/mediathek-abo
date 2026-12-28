# Design-System

Gilt für die Weboberfläche in `app/index.html`. Grundlage sind die 20 Regeln gegen KI-Look.

## Farben

Nur dunkel, ein Akzent.

| Rolle | Wert | Einsatz |
|---|---|---|
| Hintergrund | `#121417` | Seite |
| Feld | `#0d0f12` | Eingabefelder |
| Text | `#eef0f4` | Fließtext, Überschriften |
| Gedämpft | `#a7adba` | Nebeninfos, Zeitangaben |
| Linie | `#2c3038` | Trennlinien, Rahmen |
| Akzent | `#c2352b` | Haupt-Button, aktiver Reiter |
| Erfolg | `#4fd1c5` | „gefunden“, „aktiv“ |
| Warnung | `#ff8a80` | Fehler |
| Hinweis | `#f2c46d` | Warteschlange, neue Filme |
| Fokus | `#8aa2ff` | Tastatur-Fokus |

Kontrast Text zu Hintergrund mindestens 4,5:1.

## Schrift

- Systemschrift: `ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif`. Nichts von Google Fonts oder anderen Servern laden.
- Fließtext 16 px, Zeilenhöhe 1,5. Nichts unter 16 px außer Code.
- Überschriften: H1 28 px, H2 18 px, normal geschrieben, keine Großbuchstaben-Zeilen darüber.

## Abstände und Raster

- Seite höchstens 820 bis 980 px breit, Rand 20 px (Handy 16 px)
- Abschnitte durch eine Linie oben und 24 px Abstand trennen, nicht durch Karten
- Listen als Zeilen mit Trennlinie

## Bausteine

| Baustein | Regel |
|---|---|
| Button | mindestens 44 px hoch, Text statt Symbol, Radius 8 px. Haupt-Button in Akzentfarbe, sonst Rahmen |
| Formularfeld | mindestens 44 px hoch, immer mit `<label>`, sichtbarer Fokus |
| Hinweis | Rahmen in Warn- oder Hinweisfarbe, ganzer Satz, kein farbiger Rand links |
| Status | als Wort („Läuft“, „Fehler“), keine pulsierenden Punkte |
| Reiter | unterstrichen, oben fixiert, auf dem Handy seitlich wischbar |

## Bedienung (UX-Gesetze)

| Gesetz | Regel für dieses Projekt |
|---|---|
| Hick | Pro Ansicht eine Hauptaktion, seltene Optionen nach hinten |
| Fitts | Wichtige Ziele groß und nah, Hauptaktion auf dem Handy im Daumenbereich |
| Jakob | Navigation, Formulare und Suche dort, wo man sie von anderen Seiten kennt |
| Miller | Höchstens 5 bis 7 Dinge auf einmal, lange Listen gruppieren |
| Doherty | Reaktion unter 400 ms, sonst sofort als Text zeigen, dass etwas läuft |
| Nähe | Zusammengehöriges dicht beieinander, Abstand trennt |
| Ähnlichkeit | Gleiches sieht gleich aus, etwa alle Löschen-Buttons |
| Gemeinsame Region | Gruppen durch Linie oder Fläche, sparsam |
| Visuelle Hierarchie | Pro Ansicht ist eine Sache klar die wichtigste |
| Schrittweise Offenlegung | Erweiterte Einstellungen einklappen |
| Wiedererkennen statt Erinnern | Auswahl statt Freitext, Beispiele in Feldern |
| Von Restorff | Nur das Wichtigste fällt auf, ein Akzent |
| Höhepunkt und Ende | Klare Bestätigung nach dem Speichern oder Abschließen |
| Ziel-Gradient | Fortschritt zeigen, etwa „67 von 82 verarbeitet“ |
| Serielle Position | Das Wichtigste an den Anfang oder ans Ende einer Liste |
| Tesler | Gute Voreinstellungen statt Pflichtfelder |
| Postel | Tolerant bei Eingaben, einheitlich bei Ausgaben |
| Ästhetik und Nutzbarkeit | Gutes Aussehen ersetzt keinen Test: jede Funktion durchklicken |

## Nicht verwenden

Pfeile auf Buttons, `·` zwischen Wörtern, Eyebrows, Emojis und Deko-Icons, Glows und Verläufe, Pills über Überschriften, nummerierte Abschnitte ohne echte Reihenfolge, Einblend-Effekte beim Scrollen, erfundene Zahlen, Zwei-Wort-Sätze.

## Vor der Abgabe

1. Auf 390 px und 1280 px Breite ansehen
2. Alle Klickflächen und Schriftgrößen messen
3. Mit Tastatur bedienen: jeder Fokus sichtbar
4. Die UX-Gesetze oben durchgehen und Verstöße beheben
