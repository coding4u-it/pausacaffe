from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import sys
import os

from flask import Flask, jsonify, request, send_from_directory, render_template, redirect, url_for
from flask_login import (
    LoginManager, UserMixin, login_user,
    logout_user, login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import pymysql

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
TZ = ZoneInfo("Europe/Rome")

load_dotenv(ROOT / ".env")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "database": os.getenv("DB_NAME"),
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
    "autocommit": True,
}

def connect_db():
    return pymysql.connect(**DB_CONFIG)

# === UNICA istanza di Flask ===
app = Flask(__name__)

app.config["SECRET_KEY"] = "pausacaffe-secret-key-fissa-2026-xyz"
app.config["SESSION_COOKIE_NAME"] = "pausacaffe_session_v2"
app.config["SESSION_COOKIE_PATH"] = "/"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.session_protection = None 
login_manager.init_app(app)

class User(UserMixin):
    def __init__(self, id, username, password_hash):
        self.id = id
        self.username = username
        self.password_hash = password_hash

    def get_id(self):
        return str(self.id)

    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        return True

    @property
    def is_anonymous(self):
        return False

USERS = {
    "1": User("1", "admin", generate_password_hash("test1234"))
}

@login_manager.user_loader
def load_user(user_id):
    print(f"LOAD_USER chiamato con id={user_id}", file=sys.stderr, flush=True)
    return USERS.get(user_id)

@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/"):
        return jsonify({"errore": "Non autenticato"}), 401
    return redirect(url_for("login"))

# Creazione tabella all'avvio
with connect_db() as conn:
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS coffees (
                id INT AUTO_INCREMENT PRIMARY KEY,
                kind ENUM('normale', 'decaffeinato') NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

def get_today_window_utc():
    now = datetime.now(TZ)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    start_utc = start.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    end_utc = end.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return start_utc, end_utc

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    errore = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        print(f"LOGIN TRY: username={username!r} password_len={len(password)}", file=sys.stderr, flush=True)
        for u in USERS.values():
            if u.username == username and check_password_hash(u.password_hash, password):
                print("LOGIN OK", file=sys.stderr, flush=True)
                login_user(u, remember=True)
                return redirect(url_for("home"))
        print("LOGIN FAIL", file=sys.stderr, flush=True)
        errore = "Credenziali errate"
    return render_template("login.html", errore=errore)

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

@app.get("/")
@login_required
def home():
    return send_from_directory(STATIC, "index.html")

@app.route("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(STATIC, filename)

@app.get("/api/summary")
@login_required
def summary():
    start, end = get_today_window_utc()
    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    SUM(CASE WHEN kind = 'normale' THEN 1 ELSE 0 END) AS normal,
                    SUM(CASE WHEN kind = 'decaffeinato' THEN 1 ELSE 0 END) AS decaf
                FROM coffees
                WHERE created_at >= %s AND created_at < %s
            """, (start, end))
            row = cur.fetchone()
            normal = (row["normal"] or 0) if row else 0
            decaf  = (row["decaf"]  or 0) if row else 0

            cur.execute("""
                SELECT kind, created_at
                FROM coffees
                WHERE created_at >= %s AND created_at < %s
                ORDER BY id DESC
                LIMIT 8
            """, (start, end))
            recent = cur.fetchall()

    items = []
    for r in recent:
        created = r["created_at"]
        if isinstance(created, str):
            created = datetime.strptime(created, "%Y-%m-%d %H:%M:%S")
        utc_time = created.replace(tzinfo=timezone.utc)
        items.append({
            "tipo": r["kind"],
            "ora": utc_time.astimezone(TZ).strftime("%H:%M")
        })

    return jsonify({
        "normale": normal,
        "decaffeinato": decaf,
        "recenti": items
    })

@app.post("/api/coffee")
@login_required
def add_coffee():
    data = request.get_json(silent=True) or {}
    kind = data.get("tipo")
    if kind not in ("normale", "decaffeinato"):
        return jsonify({"errore": "Tipo non valido"}), 400
    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO coffees (kind) VALUES (%s)", (kind,))
    return jsonify({"ok": True}), 201