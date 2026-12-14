from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import sqlite3

from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DB = ROOT / "caffe.db"
TZ = ZoneInfo("Europe/Rome")  # Cambiala se l'ufficio usa un altro fuso orario.

app = Flask(__name__)

def connect_db():
    return sqlite3.connect(DB, timeout=10)

def get_today_window_utc():
    now = datetime.now(TZ)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)

    start_utc = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    end_utc = end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return start_utc, end_utc

with connect_db() as conn:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS coffees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK(kind IN ('normale', 'decaffeinato')),
            created_at TEXT NOT NULL
                DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        )
    """)

@app.get("/")
def home():
    return send_from_directory(STATIC, "index.html")

@app.get("/api/summary")
def summary():
    start, end = get_today_window_utc()

    with connect_db() as conn:
        normal, decaf = conn.execute("""
            SELECT
                SUM(CASE WHEN kind = 'normale' THEN 1 ELSE 0 END),
                SUM(CASE WHEN kind = 'decaffeinato' THEN 1 ELSE 0 END)
            FROM coffees
            WHERE created_at >= ? AND created_at < ?
        """, (start, end)).fetchone()

        recent = conn.execute("""
            SELECT kind, created_at
            FROM coffees
            WHERE created_at >= ? AND created_at < ?
            ORDER BY id DESC
            LIMIT 8
        """, (start, end)).fetchall()

    items = []
    for kind, created_at in recent:
        utc_time = datetime.strptime(
            created_at, "%Y-%m-%dT%H:%M:%SZ"
        ).replace(tzinfo=timezone.utc)
        items.append({
            "tipo": kind,
            "ora": utc_time.astimezone(TZ).strftime("%H:%M")
        })

    return jsonify({
        "normale": normal or 0,
        "decaffeinato": decaf or 0,
        "recenti": items
    })

@app.post("/api/coffee")
def add_coffee():
    data = request.get_json(silent=True) or {}
    kind = data.get("tipo")

    if kind not in ("normale", "decaffeinato"):
        return jsonify({"errore": "Tipo non valido"}), 400

    with connect_db() as conn:
        conn.execute("INSERT INTO coffees (kind) VALUES (?)", (kind,))

    return jsonify({"ok": True}), 201

