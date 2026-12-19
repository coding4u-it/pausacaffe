from datetime import datetime, timedelta, timezone, date as date_cls
from pathlib import Path
from zoneinfo import ZoneInfo
import os
import re
import sys
import csv
import io

from flask import (
    Flask, jsonify, request, render_template, redirect,
    url_for, abort, flash, session, Response
)
from flask_login import (
    LoginManager, UserMixin, login_user,
    logout_user, login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import pymysql
import secrets

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
TZ = ZoneInfo("Europe/Rome")
SALE_PRICE = 0.50   # € per caffè erogato
load_dotenv(ROOT / ".env")

DB_CONFIG = {
    "host": os.getenv("PAUSACAFFE_DB_HOST") or os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("PAUSACAFFE_DB_USER") or os.getenv("DB_USER"),
    "password": os.getenv("PAUSACAFFE_DB_PASSWORD") or os.getenv("DB_PASSWORD"),
    "database": os.getenv("PAUSACAFFE_DB_NAME") or os.getenv("DB_NAME"),
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
    "autocommit": True,
}

def connect_db():
    return pymysql.connect(**DB_CONFIG)

app = Flask(__name__)

from werkzeug.middleware.proxy_fix import ProxyFix

app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)
secret_key = os.getenv("PAUSACAFFE_SECRET_KEY") or os.getenv("SECRET_KEY")
if not secret_key:
    raise RuntimeError("Chiave sessione mancante: imposta PAUSACAFFE_SECRET_KEY nel file .env")

app.config["PREFERRED_URL_SCHEME"] = os.getenv("PAUSACAFFE_URL_SCHEME", "http")
app.config["SESSION_COOKIE_SECURE"] = os.getenv("PAUSACAFFE_HTTPS", "0") == "1"
app.config["SECRET_KEY"] = secret_key
app.config["SESSION_COOKIE_NAME"] = "pausacaffe_session_v2"
app.config["SESSION_COOKIE_PATH"] = "/"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.session_protection = None
login_manager.init_app(app)

def get_csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token

app.jinja_env.globals["csrf_token"] = get_csrf_token

@app.before_request
def protect_post_requests():
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return None

    supplied = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
    if not supplied or not secrets.compare_digest(supplied, get_csrf_token()):
        abort(400, description="Richiesta non valida")
    return None

@app.before_request
def force_password_change():
    if (
        current_user.is_authenticated
        and getattr(current_user, "must_change_password", False)
        and request.endpoint not in ("change_password", "logout", "static")
    ):
        return redirect(url_for("change_password"))

class User(UserMixin):
    def __init__(self, id, username, password_hash, active=True, is_admin=False, tokens=0, must_change_password=False):
        self.id = str(id)
        self.username = username
        self.password_hash = password_hash
        self._active = bool(active)
        self.is_admin = bool(is_admin)
        self.tokens = int(tokens or 0)
        self.must_change_password = bool(must_change_password)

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
                    "SELECT id, username, password_hash, is_active, is_admin, tokens, must_change_password "
                    "FROM users WHERE id = %s",
                    (user_id,),
                )
                row = cur.fetchone()
        if not row:
            return None
        return User(
            row["id"], row["username"], row["password_hash"],
            row["is_active"], row["is_admin"], row["tokens"], row["must_change_password"]
        )
    except Exception as e:
        print(f"load_user error: {e}", file=sys.stderr, flush=True)
        return None

@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/"):
        return jsonify({"errore": "Non autenticato"}), 401
    return redirect(url_for("login"))

def is_registration_enabled():
    try:
        with connect_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT `value` FROM settings WHERE `key` = %s",
                    ("registration_enabled",),
                )
                row = cur.fetchone()
                return bool(row and row["value"] == "1")
    except Exception:
        return False

def set_registration_enabled(enabled: bool):
    val = "1" if enabled else "0"
    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO settings (`key`, `value`) VALUES ('registration_enabled', %s) "
                "ON DUPLICATE KEY UPDATE `value` = VALUES(`value`)",
                (val,),
            )

# --- Migrazioni ---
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
                is_admin TINYINT(1) NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        for col, ddl in (
            ("is_admin", "ALTER TABLE users ADD COLUMN is_admin TINYINT(1) NOT NULL DEFAULT 0 AFTER is_active"),
            ("tokens", "ALTER TABLE users ADD COLUMN tokens INT NOT NULL DEFAULT 0 AFTER is_admin"),
            ("must_change_password", "ALTER TABLE users ADD COLUMN must_change_password TINYINT(1) NOT NULL DEFAULT 0 AFTER tokens"),
        ):
            cur.execute(f"SHOW COLUMNS FROM users LIKE '{col}'")
            if not cur.fetchone():
                cur.execute(ddl)

        cur.execute("SHOW COLUMNS FROM coffees LIKE 'user_id'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE coffees ADD COLUMN user_id INT NULL AFTER kind")
            cur.execute("ALTER TABLE coffees ADD INDEX idx_coffees_user_id (user_id)")

        for col, ddl in (
            ("voided_at", "ALTER TABLE coffees ADD COLUMN voided_at DATETIME NULL AFTER created_at"),
            ("voided_by", "ALTER TABLE coffees ADD COLUMN voided_by INT NULL AFTER voided_at"),
            ("void_reason", "ALTER TABLE coffees ADD COLUMN void_reason VARCHAR(255) NULL AFTER voided_by"),
        ):
            cur.execute(f"SHOW COLUMNS FROM coffees LIKE '{col}'")
            if not cur.fetchone():
                cur.execute(ddl)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                `key` VARCHAR(64) PRIMARY KEY,
                `value` VARCHAR(255) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS token_grants (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                amount INT NOT NULL,
                note VARCHAR(255) NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_grants_created (created_at),
                INDEX idx_grants_user (user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS stock_loads (
                id INT AUTO_INCREMENT PRIMARY KEY,
                kind ENUM('normale', 'decaffeinato') NOT NULL,
                qty INT NOT NULL,
                cost DECIMAL(10,2) NOT NULL DEFAULT 0,
                loaded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_stock_loaded (loaded_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        cur.execute("SHOW COLUMNS FROM stock_loads LIKE 'cost'")
        if not cur.fetchone():
            cur.execute(
                "ALTER TABLE stock_loads ADD COLUMN cost DECIMAL(10,2) NOT NULL DEFAULT 0 AFTER qty"
            )

        cur.execute(
            "INSERT IGNORE INTO settings (`key`, `value`) "
            "VALUES ('registration_enabled', '0')"
        )

        cur.execute("SHOW COLUMNS FROM token_grants LIKE 'event_type'")
        if not cur.fetchone():
            cur.execute(
                "ALTER TABLE token_grants ADD COLUMN event_type VARCHAR(16) "
                "NOT NULL DEFAULT 'grant' AFTER amount"
            )

        admin_env = os.getenv("ADMIN_USER") or "admin"
        cur.execute("UPDATE users SET is_admin = 1 WHERE username = %s", (admin_env,))

        cur.execute("SELECT COUNT(*) AS c FROM users")
        users_count = cur.fetchone()["c"]
        admin_pass = os.getenv("ADMIN_PASSWORD")

        if users_count == 0 and admin_env and admin_pass:
            cur.execute(
                "INSERT INTO users (username, password_hash, is_active, is_admin, tokens, must_change_password) "
                "VALUES (%s, %s, 1, 1, 0, 1)",
                (admin_env, generate_password_hash(admin_pass, method="pbkdf2:sha256")),
            )
            print(f"Creato utente iniziale '{admin_env}' da .env", file=sys.stderr, flush=True)

# --- Utility date ---
def day_window_utc(d: date_cls):
    start = datetime(d.year, d.month, d.day, tzinfo=TZ)
    end = start + timedelta(days=1)
    s = start.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    e = end.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return s, e

def today_window_utc():
    return day_window_utc(datetime.now(TZ).date())

def period_window_utc(mode: str, ref_date: date_cls):
    """Restituisce (start_utc, end_utc, start_date, end_date) per day/week/month."""
    if mode == "week":
        start_date = ref_date - timedelta(days=ref_date.weekday())  # lunedì
        end_date = start_date + timedelta(days=6)
    elif mode == "month":
        start_date = ref_date.replace(day=1)
        if start_date.month == 12:
            next_month = start_date.replace(year=start_date.year + 1, month=1, day=1)
        else:
            next_month = start_date.replace(month=start_date.month + 1, day=1)
        end_date = next_month - timedelta(days=1)
    else:
        start_date = ref_date
        end_date = ref_date

    start_local = datetime(start_date.year, start_date.month, start_date.day, tzinfo=TZ)
    end_local = datetime(end_date.year, end_date.month, end_date.day, tzinfo=TZ) + timedelta(days=1)

    start_utc = start_local.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    end_utc = end_local.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return start_utc, end_utc, start_date, end_date


def get_period_stats(start_utc: str, end_utc: str):
    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(amount),0) AS g FROM token_grants "
                "WHERE event_type = 'grant' AND amount > 0 "
                "AND created_at >= %s AND created_at < %s",
                (start_utc, end_utc),
            )
            granted = int(cur.fetchone()["g"] or 0)

            cur.execute(
                "SELECT "
                "  SUM(CASE WHEN kind='normale' THEN 1 ELSE 0 END) AS n, "
                "  SUM(CASE WHEN kind='decaffeinato' THEN 1 ELSE 0 END) AS dc, "
                "  COUNT(*) AS tot "
                "FROM coffees WHERE voided_at IS NULL "
                "AND created_at >= %s AND created_at < %s",
                (start_utc, end_utc),
            )
            row = cur.fetchone() or {}
            normal = int(row.get("n") or 0)
            decaf = int(row.get("dc") or 0)
            total = int(row.get("tot") or 0)

            cur.execute(
                "SELECT COALESCE(SUM(cost),0) AS c FROM stock_loads "
                "WHERE loaded_at >= %s AND loaded_at < %s",
                (start_utc, end_utc),
            )
            uscite = float(cur.fetchone()["c"] or 0)

    entrate = total * SALE_PRICE
    return {
        "granted": granted,
        "spent": total,
        "normal": normal,
        "decaf": decaf,
        "total": total,
        "uscite": uscite,
        "entrate": entrate,
        "saldo": entrate - uscite,
    }

def get_report_series(start_utc: str, end_utc: str, start_date: date_cls, end_date: date_cls):
    dates = []
    current = start_date
    while current <= end_date:
        dates.append(current)
        current += timedelta(days=1)

    series = {
        d.isoformat(): {
            "normal": 0,
            "decaf": 0,
            "granted": 0,
            "stock_cost": 0.0,
        }
        for d in dates
    }

    def local_date(value):
        if isinstance(value, str):
            value = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(TZ).date().isoformat()

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT kind, created_at FROM coffees "
                "WHERE voided_at IS NULL "
                "AND created_at >= %s AND created_at < %s",
                (start_utc, end_utc),
            )
            for row in cur.fetchall():
                key = local_date(row["created_at"])
                if key in series:
                    field = "normal" if row["kind"] == "normale" else "decaf"
                    series[key][field] += 1

            cur.execute(
                "SELECT amount, created_at FROM token_grants "
                "WHERE event_type = 'grant' AND amount > 0 "
                "AND created_at >= %s AND created_at < %s",
                (start_utc, end_utc),
            )
            for row in cur.fetchall():
                key = local_date(row["created_at"])
                if key in series:
                    series[key]["granted"] += int(row["amount"] or 0)

            cur.execute(
                "SELECT cost, loaded_at FROM stock_loads "
                "WHERE loaded_at >= %s AND loaded_at < %s",
                (start_utc, end_utc),
            )
            for row in cur.fetchall():
                key = local_date(row["loaded_at"])
                if key in series:
                    series[key]["stock_cost"] += float(row["cost"] or 0)

    return [
        {
            "date": d.isoformat(),
            "normal": values["normal"],
            "decaf": values["decaf"],
            "total": values["normal"] + values["decaf"],
            "granted": values["granted"],
            "stock_cost": values["stock_cost"],
        }
        for d, values in ((d, series[d.isoformat()]) for d in dates)
    ]

# --- Statistiche ---
def get_day_stats(d: date_cls):
    start, end = day_window_utc(d)

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(amount),0) AS g FROM token_grants "
                "WHERE event_type = 'grant' AND amount > 0 "
                "AND created_at >= %s AND created_at < %s",
                (start, end),
            )
            granted = int(cur.fetchone()["g"] or 0)

            cur.execute(
                "SELECT "
                "  SUM(CASE WHEN kind='normale' THEN 1 ELSE 0 END) AS n, "
                "  SUM(CASE WHEN kind='decaffeinato' THEN 1 ELSE 0 END) AS dc, "
                "  COUNT(*) AS tot "
                "FROM coffees WHERE voided_at IS NULL "
                "AND created_at >= %s AND created_at < %s",
                (start, end),
            )
            row = cur.fetchone() or {}
            normal = int(row.get("n") or 0)
            decaf = int(row.get("dc") or 0)
            total = int(row.get("tot") or 0)

    return {
        "date": d.isoformat(),
        "granted": granted,
        "spent": total,
        "normal": normal,
        "decaf": decaf,
        "total": total,
    }

def get_user_period_stats(user_id: int, period: str, ref_date: date_cls):
    start, end, start_date, end_date = period_window_utc(period, ref_date)

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT "
                "  SUM(CASE WHEN kind='normale' THEN 1 ELSE 0 END) AS normal, "
                "  SUM(CASE WHEN kind='decaffeinato' THEN 1 ELSE 0 END) AS decaf, "
                "  COUNT(*) AS total "
                "FROM coffees "
                "WHERE user_id = %s AND voided_at IS NULL "
                "AND created_at >= %s AND created_at < %s",
                (user_id, start, end),
            )
            coffees = cur.fetchone() or {}

            cur.execute(
                "SELECT COALESCE(SUM(amount), 0) AS granted "
                "FROM token_grants "
                "WHERE user_id = %s AND event_type = 'grant' AND amount > 0 "
                "AND created_at >= %s AND created_at < %s",
                (user_id, start, end),
            )
            granted = int(cur.fetchone()["granted"] or 0)

    normal = int(coffees.get("normal") or 0)
    decaf = int(coffees.get("decaf") or 0)
    total = int(coffees.get("total") or 0)
    return {
        "normal": normal,
        "decaf": decaf,
        "total": total,
        "granted": granted,
        "cost": total * SALE_PRICE,
        "recharge_cost": granted * SALE_PRICE,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }

def get_total_tokens_available():
    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(tokens),0) AS t FROM users "
                "WHERE is_admin = 0 AND is_active = 1"
            )
            return int(cur.fetchone()["t"] or 0)

# --- Auth ---
@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    errore = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        row = None
        try:
            with connect_db() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, username, password_hash, is_active, is_admin, tokens, must_change_password "
                        "FROM users WHERE username = %s",
                        (username,),
                    )
                    row = cur.fetchone()
        except Exception as e:
            print(f"login db error: {e}", file=sys.stderr, flush=True)

        if row and row["is_active"] and check_password_hash(row["password_hash"], password):
            user = User(
                row["id"], row["username"], row["password_hash"],
                row["is_active"], row["is_admin"], row["tokens"], row["must_change_password"]
            )
            login_user(user, remember=True)
            return redirect(url_for("home"))

        errore = "Credenziali errate"

    return render_template(
        "login.html",
        errore=errore,
        registration_enabled=is_registration_enabled(),
    )

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if not is_registration_enabled():
        return render_template("register.html", registration_enabled=False, errore=None)

    errore = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        password2 = request.form.get("password2", "")

        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            errore = "Username non valido (3-32 caratteri: lettere, numeri, _ . -)"
        elif len(password) < 6:
            errore = "La password deve avere almeno 6 caratteri"
        elif password != password2:
            errore = "Le password non coincidono"
        else:
            try:
                with connect_db() as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT id FROM users WHERE username = %s", (username,))
                        if cur.fetchone():
                            errore = "Username già in uso"
                        else:
                            pwd_hash = generate_password_hash(password, method="pbkdf2:sha256")
                            cur.execute(
                                "INSERT INTO users (username, password_hash, is_active, is_admin, tokens) "
                                "VALUES (%s, %s, 1, 0, 0)",
                                (username, pwd_hash),
                            )
                if not errore:
                    flash("Registrazione completata. Ora puoi accedere.")
                    return redirect(url_for("login"))
            except pymysql.err.IntegrityError:
                errore = "Username già in uso"
            except Exception as e:
                print(f"register error: {e}", file=sys.stderr, flush=True)
                errore = "Errore durante la registrazione"

    return render_template("register.html", registration_enabled=True, errore=errore)

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    errore = None
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        password = request.form.get("password", "")
        password2 = request.form.get("password2", "")

        if not check_password_hash(current_user.password_hash, current_password):
            errore = "Password attuale errata"
        elif len(password) < 10:
            errore = "La nuova password deve avere almeno 10 caratteri"
        elif password != password2:
            errore = "Le nuove password non coincidono"
        elif password == current_password:
            errore = "La nuova password deve essere diversa dalla password attuale"
        else:
            password_hash = generate_password_hash(password, method="pbkdf2:sha256")
            with connect_db() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE users SET password_hash = %s, must_change_password = 0 "
                        "WHERE id = %s",
                        (password_hash, current_user.id),
                    )
            current_user.password_hash = password_hash
            current_user.must_change_password = False
            flash("Password aggiornata.")
            return redirect(url_for("home"))

    return render_template("change_password.html", errore=errore)

def get_stock_stats(d: date_cls):
    start, end = day_window_utc(d)

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT kind, COALESCE(SUM(qty),0) AS q, COALESCE(SUM(cost),0) AS c "
                "FROM stock_loads "
                "WHERE loaded_at >= %s AND loaded_at < %s GROUP BY kind",
                (start, end),
            )
            loaded = {r["kind"]: (int(r["q"] or 0), float(r["c"] or 0)) for r in cur.fetchall()}

            cur.execute(
                "SELECT "
                "  SUM(CASE WHEN kind='normale' THEN 1 ELSE 0 END) AS n, "
                "  SUM(CASE WHEN kind='decaffeinato' THEN 1 ELSE 0 END) AS dc "
                "FROM coffees WHERE voided_at IS NULL "
                "AND created_at >= %s AND created_at < %s",
                (start, end),
            )
            row = cur.fetchone() or {}
            served_n = int(row.get("n") or 0)
            served_d = int(row.get("dc") or 0)

    ln, cn = loaded.get("normale", (0, 0.0))
    ld, cd = loaded.get("decaffeinato", (0, 0.0))

    return {
        "date": d.isoformat(),
        "loaded_normale": ln,
        "loaded_decaf": ld,
        "cost_normale": cn,
        "cost_decaf": cd,
        "unit_normale": (cn / ln) if ln else 0.0,
        "unit_decaf": (cd / ld) if ld else 0.0,
        "served_normale": served_n,
        "served_decaf": served_d,
        "residuo_normale": ln - served_n,
        "residuo_decaf": ld - served_d,
    }


def get_stock_totals():
    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT kind, COALESCE(SUM(qty),0) AS q, COALESCE(SUM(cost),0) AS c "
                "FROM stock_loads GROUP BY kind"
            )
            loaded = {r["kind"]: (int(r["q"] or 0), float(r["c"] or 0)) for r in cur.fetchall()}

            cur.execute(
                "SELECT "
                "  SUM(CASE WHEN kind='normale' THEN 1 ELSE 0 END) AS n, "
                "  SUM(CASE WHEN kind='decaffeinato' THEN 1 ELSE 0 END) AS dc "
                "FROM coffees WHERE voided_at IS NULL"
            )
            row = cur.fetchone() or {}
            served_n = int(row.get("n") or 0)
            served_d = int(row.get("dc") or 0)

    ln, cn = loaded.get("normale", (0, 0.0))
    ld, cd = loaded.get("decaffeinato", (0, 0.0))

    return {
        "loaded_normale": ln,
        "loaded_decaf": ld,
        "cost_normale": cn,
        "cost_decaf": cd,
        "unit_normale": (cn / ln) if ln else 0.0,
        "unit_decaf": (cd / ld) if ld else 0.0,
        "served_normale": served_n,
        "served_decaf": served_d,
        "residuo_normale": ln - served_n,
        "residuo_decaf": ld - served_d,
    }

# --- Dashboard ---
@app.get("/")
@login_required
def home():
    if current_user.is_admin:
        today = datetime.now(TZ).date()
        start, end = day_window_utc(today)

        with connect_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, tokens FROM users "
                    "WHERE is_admin = 0 AND is_active = 1 ORDER BY username"
                )
                users_rows = cur.fetchall()

                cur.execute(
                    "SELECT user_id, COALESCE(SUM(amount),0) AS g "
                    "FROM token_grants "
                    "WHERE event_type = 'grant' AND amount > 0 "
                    "AND created_at >= %s AND created_at < %s "
                    "GROUP BY user_id",
                    (start, end),
                )
                grants_today = {r["user_id"]: int(r["g"] or 0) for r in cur.fetchall()}

                cur.execute(
                    "SELECT user_id, COUNT(*) AS s "
                    "FROM coffees "
                    "WHERE voided_at IS NULL "
                    "AND created_at >= %s AND created_at < %s "
                    "GROUP BY user_id",
                    (start, end),
                )
                spent_today = {r["user_id"]: int(r["s"] or 0) for r in cur.fetchall()}

                cur.execute(
                    "SELECT c.id, c.kind, c.created_at, c.voided_at, u.username "
                    "FROM coffees c "
                    "LEFT JOIN users u ON u.id = c.user_id "
                    "ORDER BY c.id DESC LIMIT 10"
                )
                recent_coffees = cur.fetchall()

        users_table = []
        tot_tokens = tot_granted = tot_spent = 0
        for u in users_rows:
            t = int(u["tokens"] or 0)
            g = grants_today.get(u["id"], 0)
            s = spent_today.get(u["id"], 0)
            users_table.append({
                "id": u["id"],
                "username": u["username"],
                "tokens": t,
                "granted": g,
                "spent": s,
            })
            tot_tokens += t
            tot_granted += g
            tot_spent += s

        stock_today = get_stock_stats(today)
        stock_all = get_stock_totals()

        for coffee in recent_coffees:
            created = coffee["created_at"]
            if isinstance(created, str):
                created = datetime.strptime(created, "%Y-%m-%d %H:%M:%S")
            coffee["created_label"] = created.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%d/%m %H:%M")

        return render_template(
            "index.html",
            is_admin=True,
            registration_enabled=is_registration_enabled(),
            users_table=users_table,
            users_totals={
                "tokens": tot_tokens,
                "granted": tot_granted,
                "spent": tot_spent,
            },
            stock_today=stock_today,
            stock_all=stock_all,
            today_iso=today.isoformat(),
            recent_coffees=recent_coffees,
        )

    # Dashboard utente normale
    return render_template(
        "index.html",
        is_admin=False,
        registration_enabled=is_registration_enabled(),
    )

# --- Admin: toggle registrazione ---
@app.post("/admin/toggle-registration")
@login_required
def admin_toggle_registration():
    if not current_user.is_admin:
        abort(403)
    enabled = request.form.get("enabled")
    if enabled in ("0", "1"):
        set_registration_enabled(enabled == "1")
        flash("Impostazione registrazione aggiornata.")
    return redirect(url_for("home"))

# --- Admin: utenti e gettoni ---
@app.get("/admin/users")
@login_required
def admin_users():
    if not current_user.is_admin:
        abort(403)

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, tokens, is_active "
                "FROM users WHERE is_admin = 0 ORDER BY username"
            )
            users = cur.fetchall()

            cur.execute(
                "SELECT user_id, "
                "  SUM(CASE WHEN kind='normale' THEN 1 ELSE 0 END) AS n, "
                "  SUM(CASE WHEN kind='decaffeinato' THEN 1 ELSE 0 END) AS dc "
                "FROM coffees WHERE voided_at IS NULL GROUP BY user_id"
            )
            total_map = {
                r["user_id"]: (int(r["n"] or 0), int(r["dc"] or 0))
                for r in cur.fetchall()
            }

    tot_tokens = 0
    tot_n = 0
    tot_d = 0

    for u in users:
        u["total_n"], u["total_d"] = total_map.get(u["id"], (0, 0))
        tot_tokens += int(u["tokens"] or 0)
        tot_n += u["total_n"]
        tot_d += u["total_d"]

    totals = {
        "tokens": tot_tokens,
        "normale": tot_n,
        "decaf": tot_d,
    }

    return render_template("admin_users.html", users=users, totals=totals)

@app.post("/admin/set-tokens")
@login_required
def admin_set_tokens():
    if not current_user.is_admin:
        abort(403)

    try:
        user_id = int(request.form.get("user_id", 0))
        tokens = int(request.form.get("tokens", -1))
        action = request.form.get("action", "set")
    except ValueError:
        flash("Valori non validi")
        return redirect(url_for("admin_users"))

    if tokens < 0:
        flash("I gettoni non possono essere negativi")
        return redirect(url_for("admin_users"))

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT tokens, is_admin FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
            if not row or row["is_admin"]:
                flash("Utente non valido")
                return redirect(url_for("admin_users"))

            old = int(row["tokens"] or 0)

            if action == "add":
                delta = tokens
                new_val = old + delta
                note = "Aggiunta gettoni"
            else:
                new_val = tokens
                delta = new_val - old
                note = "Impostazione saldo"

            if delta == 0:
                flash("Nessuna variazione")
                return redirect(url_for("admin_users"))

            cur.execute("UPDATE users SET tokens = %s WHERE id = %s", (new_val, user_id))
            cur.execute(
                "INSERT INTO token_grants (user_id, amount, event_type, note) "
                "VALUES (%s, %s, 'grant', %s)",
                (user_id, delta, note),
            )

    flash(f"Gettoni aggiornati: {new_val} per l'utente ID {user_id}")
    return redirect(url_for("admin_users"))

# --- Admin: annullamento e storico ---
@app.post("/admin/coffees/<int:coffee_id>/void")
@login_required
def admin_void_coffee(coffee_id):
    if not current_user.is_admin:
        abort(403)

    reason = request.form.get("reason", "").strip()[:255]
    if not reason:
        reason = "Annullamento erogazione"

    conn = connect_db()
    try:
        conn.autocommit(False)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, user_id, voided_at "
                "FROM coffees WHERE id = %s FOR UPDATE",
                (coffee_id,),
            )
            coffee = cur.fetchone()
            if not coffee:
                conn.rollback()
                flash("Erogazione non trovata")
                return redirect(url_for("home"))
            if coffee["voided_at"]:
                conn.rollback()
                flash("Erogazione già annullata")
                return redirect(url_for("home"))
            if not coffee["user_id"]:
                conn.rollback()
                flash("Erogazione senza utente associato")
                return redirect(url_for("home"))

            cur.execute(
                "UPDATE coffees SET voided_at = %s, voided_by = %s, void_reason = %s "
                "WHERE id = %s",
                (datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                 current_user.id, reason, coffee_id),
            )
            cur.execute(
                "UPDATE users SET tokens = tokens + 1 WHERE id = %s",
                (coffee["user_id"],),
            )
            cur.execute(
                "INSERT INTO token_grants "
                "(user_id, amount, event_type, note) "
                "VALUES (%s, 1, 'void', %s)",
                (coffee["user_id"], reason),
            )
        conn.commit()
        flash("Erogazione annullata e gettone rimborsato.")
    except Exception as e:
        conn.rollback()
        print(f"void coffee error: {e}", file=sys.stderr, flush=True)
        flash("Errore durante l'annullamento")
    finally:
        conn.close()

    return redirect(url_for("home"))

@app.get("/admin/token-history")
@login_required
def admin_token_history():
    if not current_user.is_admin:
        abort(403)

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT g.id, g.amount, g.event_type, g.note, g.created_at, "
                "u.username "
                "FROM token_grants g "
                "LEFT JOIN users u ON u.id = g.user_id "
                "ORDER BY g.created_at DESC, g.id DESC LIMIT 200"
            )
            movements = cur.fetchall()

    for movement in movements:
        created = movement["created_at"]
        if isinstance(created, str):
            created = datetime.strptime(created, "%Y-%m-%d %H:%M:%S")
        movement["created_label"] = created.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%d/%m/%Y %H:%M")

    return render_template("admin_token_history.html", movements=movements)

# --- Admin: report generale ---
@app.get("/admin/report")
@login_required
def admin_report():
    if not current_user.is_admin:
        abort(403)

    period = request.args.get("period", "day")
    if period not in ("day", "week", "month"):
        period = "day"

    d_str = request.args.get("date", "")
    try:
        d = datetime.strptime(d_str, "%Y-%m-%d").date() if d_str else datetime.now(TZ).date()
    except ValueError:
        d = datetime.now(TZ).date()

    start, end, start_date, end_date = period_window_utc(period, d)
    stats = get_period_stats(start, end)
    total_available = get_total_tokens_available()
    series = get_report_series(start, end, start_date, end_date)

    labels = {"day": "Giornaliero", "week": "Settimanale", "month": "Mensile"}

    return render_template(
        "admin_report.html",
        stats=stats,
        total_available=total_available,
        period=period,
        period_label=labels[period],
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        selected_date=d.isoformat(),
        today=datetime.now(TZ).date().isoformat(),
        sale_price=SALE_PRICE,
        series=series,
    )

@app.get("/admin/report.csv")
@login_required
def admin_report_csv():
    if not current_user.is_admin:
        abort(403)

    period = request.args.get("period", "day")
    if period not in ("day", "week", "month"):
        period = "day"

    d_str = request.args.get("date", "")
    try:
        d = datetime.strptime(d_str, "%Y-%m-%d").date() if d_str else datetime.now(TZ).date()
    except ValueError:
        d = datetime.now(TZ).date()

    start, end, start_date, end_date = period_window_utc(period, d)
    stats = get_period_stats(start, end)
    series = get_report_series(start, end, start_date, end_date)

    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(["PausaCaffè - Report"])
    writer.writerow(["Periodo", period])
    writer.writerow(["Dal", start_date.isoformat()])
    writer.writerow(["Al", end_date.isoformat()])
    writer.writerow([])
    writer.writerow(["Voce", "Valore"])
    writer.writerow(["Gettoni assegnati", stats["granted"]])
    writer.writerow(["Gettoni spesi", stats["spent"]])
    writer.writerow(["Caffè normali", stats["normal"]])
    writer.writerow(["Caffè decaffeinati", stats["decaf"]])
    writer.writerow(["Totali erogati", stats["total"]])
    writer.writerow(["Entrate (€)", f'{stats["entrate"]:.2f}'.replace(".", ",")])
    writer.writerow(["Uscite (€)", f'{stats["uscite"]:.2f}'.replace(".", ",")])
    writer.writerow(["Saldo (€)", f'{stats["saldo"]:.2f}'.replace(".", ",")])
    writer.writerow([])
    writer.writerow(["Data", "Caffè normali", "Caffè decaffeinati", "Totali", "Gettoni assegnati", "Acquisti (€)"])
    for row in series:
        writer.writerow([
            row["date"],
            row["normal"],
            row["decaf"],
            row["total"],
            row["granted"],
            f'{row["stock_cost"]:.2f}'.replace(".", ","),
        ])

    filename = f"pausacaffe_{start_date.isoformat()}_{end_date.isoformat()}.csv"
    response = Response("\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response

@app.post("/admin/stock-load")
@login_required
def admin_stock_load():
    if not current_user.is_admin:
        abort(403)

    try:
        kind = request.form.get("kind", "").strip()
        qty = int(request.form.get("qty", 0) or 0)
        cost = float(request.form.get("cost", 0) or 0)
        d_str = request.form.get("date", "").strip()
        d = datetime.strptime(d_str, "%Y-%m-%d").date() if d_str else datetime.now(TZ).date()
    except ValueError:
        flash("Valori non validi")
        return redirect(url_for("home"))

    if kind not in ("normale", "decaffeinato"):
        flash("Tipo caffè non valido")
        return redirect(url_for("home"))

    if qty <= 0:
        flash("La quantità deve essere maggiore di zero")
        return redirect(url_for("home"))

    if cost < 0:
        flash("L'importo non può essere negativo")
        return redirect(url_for("home"))

    loaded_at_local = datetime(d.year, d.month, d.day, 12, 0, 0, tzinfo=TZ)
    loaded_at_utc = loaded_at_local.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO stock_loads (kind, qty, cost, loaded_at) "
                "VALUES (%s, %s, %s, %s)",
                (kind, qty, cost, loaded_at_utc),
            )

    unit = cost / qty if qty else 0
    tipo_label = "Normale" if kind == "normale" else "Dek"
    flash(
        f"Carico {tipo_label} registrato per il {d.isoformat()}: "
        f"{qty} pz, € {cost:.2f} (€ {unit:.2f}/caffè)"
    )
    return redirect(url_for("home"))

# --- API ---
@app.get("/api/summary")
@login_required
def summary():
    start, end = today_window_utc()
    today = datetime.now(TZ).date()
    period_stats = {
        period: get_user_period_stats(current_user.id, period, today)
        for period in ("day", "week", "month")
    }

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    SUM(CASE WHEN kind = 'normale' THEN 1 ELSE 0 END) AS normal,
                    SUM(CASE WHEN kind = 'decaffeinato' THEN 1 ELSE 0 END) AS decaf
                FROM coffees
                WHERE voided_at IS NULL
                  AND created_at >= %s AND created_at < %s
            """, (start, end))
            row = cur.fetchone()
            normal = (row["normal"] or 0) if row else 0
            decaf = (row["decaf"] or 0) if row else 0

            cur.execute("""
                SELECT c.kind, c.created_at, u.username
                FROM coffees c
                LEFT JOIN users u ON u.id = c.user_id
                WHERE c.voided_at IS NULL
                  AND c.created_at >= %s AND c.created_at < %s
                ORDER BY c.id DESC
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
            "ora": utc_time.astimezone(TZ).strftime("%H:%M"),
            "username": r.get("username") or "–",
        })

    return jsonify({
        "normale": normal,
        "decaffeinato": decaf,
        "recenti": items,
        "tokens": current_user.tokens if not current_user.is_admin else 0,
        "periodi": period_stats,
        "sale_price": SALE_PRICE,
    })

@app.post("/api/coffee")
@login_required
def add_coffee():
    if current_user.is_admin:
        return jsonify({"errore": "L'amministratore non consuma gettoni"}), 403

    data = request.get_json(silent=True) or {}
    kind = data.get("tipo")

    if kind not in ("normale", "decaffeinato"):
        return jsonify({"errore": "Tipo non valido"}), 400

    conn = connect_db()
    try:
        conn.autocommit(False)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tokens FROM users WHERE id = %s AND is_admin = 0 FOR UPDATE",
                (current_user.id,),
            )
            row = cur.fetchone()
            if not row or int(row["tokens"] or 0) <= 0:
                conn.rollback()
                return jsonify({"errore": "Gettoni esauriti"}), 400

            cur.execute(
                "UPDATE users SET tokens = tokens - 1 WHERE id = %s",
                (current_user.id,),
            )
            cur.execute(
                "INSERT INTO coffees (kind, user_id) VALUES (%s, %s)",
                (kind, current_user.id),
            )
        conn.commit()
        new_tokens = int(row["tokens"]) - 1
    except Exception as e:
        conn.rollback()
        print(f"add_coffee error: {e}", file=sys.stderr, flush=True)
        return jsonify({"errore": "Errore salvataggio"}), 500
    finally:
        conn.close()

    return jsonify({"ok": True, "tokens": new_tokens}), 201