from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import os
import sys

from flask import Flask, jsonify, request, render_template, redirect, url_for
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

load_dotenv(ROOT / ".env", override=True)

DB_CONFIG = {
    "host": os.getenv("PAUSACAFFE_DB_HOST", "localhost"),
    "user": os.getenv("PAUSACAFFE_DB_USER"),
    "password": os.getenv("PAUSACAFFE_DB_PASSWORD"),
    "database": os.getenv("PAUSACAFFE_DB_NAME"),
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
    "autocommit": True,
}

def connect_db():
    return pymysql.connect(**DB_CONFIG)

app = Flask(__name__)

# Sessione
app.config["SECRET_KEY"] = "pausacaffe-secret-key-fissa-2026-xyz"  # cambiala con una stringa lunga e casuale
app.config["SESSION_COOKIE_NAME"] = "pausacaffe_session_v2"
app.config["SESSION_COOKIE_PATH"] = "/"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Flask-Login
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.session_protection = None
login_manager.init_app(app)

class User(UserMixin):
    def __init__(self, id, username, password_hash, active=True):
        self.id = str(id)
        self.username = username
        self.password_hash = password_hash
        self._active = bool(active)

    def get_id(self):
        return self.id

    @property
    def is_active(self):
        return self._active

@login_manager.user_loader
def load_user(user_id):
    try:
        with connect_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, password_hash, is_active FROM users WHERE id = %s",
                    (user_id,),
                )
                row = cur.fetchone()
        if not row:
            return None
        return User(row["id"], row["username"], row["password_hash"], row["is_active"])
    except Exception as e:
        print(f"load_user error: {e}", file=sys.stderr, flush=True)
        return None
    
@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/"):
        return jsonify({"errore": "Non autenticato"}), 401
    return redirect(url_for("login"))

# Creazione tabelle + bootstrap admin
with connect_db() as conn:
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS coffees (
                id INT AUTO_INCREMENT PRIMARY KEY,
                kind ENUM('normale', 'decaffeinato') NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(64) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                is_active TINYINT(1) NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        cur.execute("SELECT COUNT(*) AS c FROM users")
        users_count = cur.fetchone()["c"]

        admin_user = os.getenv("ADMIN_USER")
        admin_pass = os.getenv("ADMIN_PASSWORD")

        if users_count == 0 and admin_user and admin_pass:
            cur.execute(
                "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                (admin_user, generate_password_hash(admin_pass)),
            )
            print(f"Creato utente iniziale '{admin_user}' da .env", file=sys.stderr, flush=True)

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
        print(f"LOGIN attempt user={username!r}", file=sys.stderr, flush=True)

        row = None
        try:
            with connect_db() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT DATABASE() AS db")
                    print(f"LOGIN db={cur.fetchone()}", file=sys.stderr, flush=True)

                    cur.execute("SELECT id, username, is_active FROM users")
                    print(f"LOGIN users={cur.fetchall()}", file=sys.stderr, flush=True)

                    cur.execute(
                        "SELECT id, username, password_hash, is_active FROM users WHERE username = %s",
                        (username,),
                    )
                    row = cur.fetchone()
            print(f"LOGIN row found={bool(row)}", file=sys.stderr, flush=True)
        except Exception as e:
            print(f"LOGIN db error: {e}", file=sys.stderr, flush=True)

        if row:
            print(
                f"LOGIN is_active={row['is_active']} hash_prefix={row['password_hash'][:20]!r}",
                file=sys.stderr, flush=True,
            )
            try:
                ok = check_password_hash(row["password_hash"], password)
                print(f"LOGIN check={ok}", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"LOGIN check error: {e}", file=sys.stderr, flush=True)
                ok = False

            if ok and row["is_active"]:
                user = User(row["id"], row["username"], row["password_hash"], row["is_active"])
                login_user(user, remember=True)
                print("LOGIN SUCCESS", file=sys.stderr, flush=True)
                return redirect(url_for("home"))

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
    return render_template("index.html")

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
            decaf = (row["decaf"] or 0) if row else 0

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