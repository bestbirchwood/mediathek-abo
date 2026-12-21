"""Schnelltest der Weboberfläche ohne Internet: Seite, Sicherheits-Header, Schutz gegen fremde Anfragen,
Downloads nur aus eigenen Suchergebnissen, Abos nur mit bekannten Feldern."""
import http.client
import json
import os
import sys
import tempfile
import threading

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "nas"))
os.environ.update(NAS_DIR=os.path.join(tmp, "nas"), DATA_DIR=os.path.join(tmp, "data"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import abo  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

srv = ThreadingHTTPServer(("127.0.0.1", 0), abo.Web)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
ok = 0
JS = {"Content-Type": "application/json"}


def req(method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, path, body=json.dumps(body) if isinstance(body, dict) else body, headers=headers or {})
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def check(name, cond):
    global ok
    if not cond:
        sys.exit(f"✗ {name}")
    ok += 1
    print(f"✓ {name}")


s, h, b = req("GET", "/")
check("Startseite lädt", s == 200 and b"Mediathek-Abo" in b)
check("Sicherheits-Header gesetzt", h.get("X-Frame-Options") == "DENY" and "frame-ancestors 'none'" in h.get("Content-Security-Policy", ""))
check("Zustand lesbar", req("GET", "/api/zustand")[0] == 200)

check("Formular-Anfrage ohne JSON abgelehnt", req("POST", "/api/jetzt", "{}", {"Content-Type": "text/plain"})[0] == 403)
check("Fremde Webseite abgelehnt", req("POST", "/api/jetzt", {}, {**JS, "Origin": "https://boese.example"})[0] == 403)
# Nur die Größe ankündigen: der Dienst lehnt ab, bevor er liest (ein echter großer Body würde die Verbindung abbrechen)
check("Zu große Anfrage abgelehnt", req("POST", "/api/wuensche_import", "{}", {**JS, "Content-Length": str(abo.MAX_BODY + 1)})[0] == 413)

# Downloads nur aus eigenen Suchergebnissen: eine Adresse aus dem Browser wird nie geladen
s, _, b = req("POST", "/api/laden", {"item": {"id": "x1", "url": "http://169.254.169.254/geheim", "titel": "t"}, "ziel": "film"}, JS)
check("Fremde Adresse wird nicht geladen", s == 400 and "abgelaufen" in b.decode())
abo.merken([{"id": "mediathek:42", "url": "https://example.org/film.mp4", "titel": "Testfilm"}])
s, _, b = req("POST", "/api/laden", {"item": {"id": "mediathek:42", "url": "http://boese.example/x"}, "ziel": "film"}, JS)
w = json.loads(b)["warteschlange"] if s == 200 else []
check("Eigenes Suchergebnis kommt in die Warteschlange, mit der Adresse vom Server",
      s == 200 and w and w[-1]["item"]["url"] == "https://example.org/film.mp4")

# Abos: nur bekannte Felder, Ordnername entschärft
s, _, b = req("POST", "/api/abo", {"abo": {"name": "Test", "quelle": "mediathek", "basis": "../../etc", "boese": 1,
                                         "felder": {"thema": "Test"}}}, JS)
neu = [a for a in json.loads(b)["abos"] if a["name"] == "Test"] if s == 200 else []
check("Abo angelegt", len(neu) == 1)
check("Unbekannte Felder verworfen", "boese" not in neu[0])
check("Ordnername ohne Pfad-Sprung", "/" not in neu[0]["basis"] and neu[0]["basis"] not in (".", ".."))
check("Unbekannte Quelle abgelehnt", req("POST", "/api/abo", {"abo": {"name": "X", "quelle": "gibtsnicht"}}, JS)[0] == 400)

s, _, b = req("POST", "/api/einstellungen", {"intervall_h": 12, "ordner_filme": "../Filme2"}, JS)
e = json.loads(b)["einstellungen"]
check("Einstellungen gespeichert und Ordner entschärft", e["intervall_h"] == 12 and "/" not in e["ordner_filme"])
check("Eingang-Löschen nur im Eingang", req("POST", "/api/eingang_loeschen", {"datei": "../data/stand.json"}, JS)[0] == 400)
check("Version gesetzt", abo.VERSION.count(".") == 2)
print(f"{ok} Prüfungen bestanden")
