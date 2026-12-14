from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import sqlite3

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
DB = ROOT / "caffe.db"

with sqlite3.connect(DB) as conn:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS coffees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK(kind IN ('normale', 'decaffeinato')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/api/summary":
            return super().do_GET()

        with sqlite3.connect(DB) as conn:
            normal, decaf = conn.execute("""
                SELECT
                    SUM(kind = 'normale'),
                    SUM(kind = 'decaffeinato')
                FROM coffees
                WHERE date(created_at, 'localtime') = date('now', 'localtime')
            """).fetchone()

            recent = conn.execute("""
                SELECT kind, time(created_at, 'localtime')
                FROM coffees
                WHERE date(created_at, 'localtime') = date('now', 'localtime')
                ORDER BY id DESC
                LIMIT 8
            """).fetchall()

        self.send_json({
            "normale": normal or 0,
            "decaffeinato": decaf or 0,
            "recenti": [{"tipo": kind, "ora": time} for kind, time in recent]
        })

    def do_POST(self):
        if self.path != "/api/coffee":
            return self.send_json({"errore": "Percorso non valido"}, 404)

        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length))
            kind = data.get("tipo")
        except (ValueError, json.JSONDecodeError):
            return self.send_json({"errore": "Richiesta non valida"}, 400)

        if kind not in ("normale", "decaffeinato"):
            return self.send_json({"errore": "Tipo non valido"}, 400)

        with sqlite3.connect(DB) as conn:
            conn.execute("INSERT INTO coffees (kind) VALUES (?)", (kind,))

        self.send_json({"ok": True}, 201)

print("PausaCaffè disponibile su http://localhost:8000")
ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()

