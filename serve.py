#!/usr/bin/env python3
"""Sert le tableau de bord (dossier docs/) sans cache. Bibliothèque standard uniquement.

- PythonAnywhere : dans le fichier WSGI de la web app, mettre
      import sys; sys.path.insert(0, "/home/VOTRE_PSEUDO/memecoin-paper-bot")
      from serve import application
- Serveur / VPS : python3 serve.py 8000   puis http://IP_DU_SERVEUR:8000
"""
import mimetypes
import os
import sys

DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")
ALLOWED = {".html": "text/html; charset=utf-8", ".csv": "text/csv; charset=utf-8",
           ".json": "application/json; charset=utf-8"}


def application(environ, start_response):
    path = environ.get("PATH_INFO", "/") or "/"
    if path.endswith("/"):
        path += "index.html"
    full = os.path.realpath(os.path.join(DOCS, path.lstrip("/")))
    ext = os.path.splitext(full)[1].lower()
    if (not full.startswith(os.path.realpath(DOCS) + os.sep) or ext not in ALLOWED
            or not os.path.isfile(full)):
        start_response("404 Not Found", [("Content-Type", "text/plain; charset=utf-8")])
        return [b"Introuvable"]
    with open(full, "rb") as f:
        body = f.read()
    start_response("200 OK", [
        ("Content-Type", ALLOWED.get(ext) or mimetypes.guess_type(full)[0] or "text/plain"),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Content-Length", str(len(body))),
    ])
    return [body]


if __name__ == "__main__":
    from wsgiref.simple_server import make_server
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"Tableau de bord sur http://0.0.0.0:{port}")
    make_server("0.0.0.0", port, application).serve_forever()
