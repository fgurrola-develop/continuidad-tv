from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, make_response, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("CONTINUIDAD_DB", BASE_DIR / "data" / "continuidad.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("CONTINUIDAD_SECRET_KEY", "CAMBIA-ESTA-CLAVE-SECRETA-POR-UNA-LARGA-Y-ALEATORIA"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 10,
    JSON_SORT_KEYS=False,
)
ADMIN_USER = os.environ.get("CONTINUIDAD_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("CONTINUIDAD_ADMIN_PASSWORD", "CAMBIA-ESTA-CONTRASENA")


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def db_session():
    conn = connect_db()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db_session() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS programs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                air_date TEXT NOT NULL,
                title TEXT NOT NULL,
                scheduled_start TEXT NOT NULL,
                scheduled_end TEXT NOT NULL,
                actual_start TEXT,
                actual_end TEXT,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS breaks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                scheduled_time TEXT NOT NULL,
                actual_start TEXT,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS mention_catalog (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                description TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sponsor_id_catalog (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL CHECK (kind IN ('PRESENTA', 'PRESENTÓ')),
                name TEXT NOT NULL COLLATE NOCASE,
                description TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                UNIQUE(kind, name)
            );
            CREATE TABLE IF NOT EXISTS sponsor_ids (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id) ON DELETE CASCADE,
                catalog_id INTEGER REFERENCES sponsor_id_catalog(id) ON DELETE SET NULL,
                kind TEXT NOT NULL CHECK (kind IN ('PRESENTA', 'PRESENTÓ')),
                placement TEXT NOT NULL CHECK (placement IN ('program_start', 'after_break', 'after_break_end', 'program_end')),
                break_id INTEGER REFERENCES breaks(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                scheduled_time TEXT NOT NULL,
                actual_time TEXT,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS mentions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id) ON DELETE CASCADE,
                after_break_id INTEGER NOT NULL REFERENCES breaks(id) ON DELETE CASCADE,
                catalog_id INTEGER REFERENCES mention_catalog(id) ON DELETE SET NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                scheduled_time TEXT NOT NULL,
                actual_time TEXT,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS spots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                break_id INTEGER NOT NULL REFERENCES breaks(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                client TEXT NOT NULL DEFAULT '',
                client_type TEXT NOT NULL DEFAULT 'Local',
                duration_sec INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                color TEXT NOT NULL DEFAULT 'default'
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'operator')),
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_login_at TEXT
            );
            CREATE TABLE IF NOT EXISTS event_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                occurred_at TEXT NOT NULL,
                operator TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                occurred_at TEXT NOT NULL,
                actor_user_id INTEGER,
                actor_username TEXT NOT NULL,
                actor_display_name TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id INTEGER,
                entity_label TEXT NOT NULL DEFAULT '',
                before_json TEXT,
                after_json TEXT,
                ip_address TEXT NOT NULL DEFAULT '',
                user_agent TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS program_catalog (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL COLLATE NOCASE UNIQUE,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                break_template TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS spot_catalog (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                client TEXT NOT NULL DEFAULT '',
                duration_sec INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_programs_date ON programs(air_date, sort_order);
            CREATE INDEX IF NOT EXISTS idx_breaks_program ON breaks(program_id, sort_order);
            CREATE INDEX IF NOT EXISTS idx_spots_break ON spots(break_id, sort_order);
            CREATE INDEX IF NOT EXISTS idx_event_log_time ON event_log(occurred_at);
            CREATE INDEX IF NOT EXISTS idx_audit_log_time ON audit_log(occurred_at DESC, id DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_log_actor ON audit_log(actor_user_id, occurred_at DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_log_entity ON audit_log(entity_type, entity_id);
            CREATE TRIGGER IF NOT EXISTS audit_log_no_update
                BEFORE UPDATE ON audit_log
                BEGIN SELECT RAISE(ABORT, 'audit_log es de solo anexado'); END;
            CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
                BEFORE DELETE ON audit_log
                BEGIN SELECT RAISE(ABORT, 'audit_log es de solo anexado'); END;
            CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role, active);
            CREATE INDEX IF NOT EXISTS idx_program_catalog_active ON program_catalog(active, title);
            CREATE INDEX IF NOT EXISTS idx_spot_catalog_active ON spot_catalog(active, name);
            """
        )
        mention_columns = {row[1] for row in db.execute("PRAGMA table_info(mentions)").fetchall()}
        if "catalog_id" not in mention_columns:
            db.execute("ALTER TABLE mentions ADD COLUMN catalog_id INTEGER REFERENCES mention_catalog(id) ON DELETE SET NULL")
        # Preserve existing mentions and import them into the reusable catalog.
        old_mentions = db.execute("SELECT DISTINCT name, description FROM mentions WHERE TRIM(name) <> ''").fetchall()
        for mention in old_mentions:
            db.execute(
                "INSERT OR IGNORE INTO mention_catalog (name, description, active, created_at) VALUES (?, ?, 1, ?)",
                (mention["name"], mention["description"], timestamp_now()),
            )
        db.execute(
            "UPDATE mentions SET catalog_id = (SELECT mc.id FROM mention_catalog mc WHERE mc.name = mentions.name COLLATE NOCASE ORDER BY mc.id LIMIT 1) WHERE catalog_id IS NULL"
        )
        # Safe, additive migrations for databases created by earlier versions.
        catalog_columns = {row[1] for row in db.execute("PRAGMA table_info(program_catalog)").fetchall()}
        if "break_template" not in catalog_columns:
            db.execute("ALTER TABLE program_catalog ADD COLUMN break_template TEXT NOT NULL DEFAULT '[]'")
        if "content_rating" not in catalog_columns:
            db.execute("ALTER TABLE program_catalog ADD COLUMN content_rating TEXT NOT NULL DEFAULT ''")
        if "requires_curtain" not in catalog_columns:
            db.execute("ALTER TABLE program_catalog ADD COLUMN requires_curtain INTEGER NOT NULL DEFAULT 0")
        if "program_type" not in catalog_columns:
            db.execute("ALTER TABLE program_catalog ADD COLUMN program_type TEXT NOT NULL DEFAULT ''")
        event_columns = {row[1] for row in db.execute("PRAGMA table_info(event_log)").fetchall()}
        if "user_id" not in event_columns:
            db.execute("ALTER TABLE event_log ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE SET NULL")
        program_columns = {row[1] for row in db.execute("PRAGMA table_info(programs)").fetchall()}
        if "catalog_id" not in program_columns:
            db.execute("ALTER TABLE programs ADD COLUMN catalog_id INTEGER REFERENCES program_catalog(id) ON DELETE SET NULL")
        spot_columns = {row[1] for row in db.execute("PRAGMA table_info(spots)").fetchall()}
        if "catalog_id" not in spot_columns:
            db.execute("ALTER TABLE spots ADD COLUMN catalog_id INTEGER REFERENCES spot_catalog(id) ON DELETE SET NULL")
        if "color" not in spot_columns:
            db.execute("ALTER TABLE spots ADD COLUMN color TEXT NOT NULL DEFAULT 'default'")
        if "client_type" not in spot_columns:
            db.execute("ALTER TABLE spots ADD COLUMN client_type TEXT NOT NULL DEFAULT 'Local'")
        if "content_rating" not in spot_columns:
            db.execute("ALTER TABLE spots ADD COLUMN content_rating TEXT NOT NULL DEFAULT ''")
        if "requires_curtain" not in spot_columns:
            db.execute("ALTER TABLE spots ADD COLUMN requires_curtain INTEGER NOT NULL DEFAULT 0")
        spot_catalog_columns = {row[1] for row in db.execute("PRAGMA table_info(spot_catalog)").fetchall()}
        if "client_type" not in spot_catalog_columns:
            db.execute("ALTER TABLE spot_catalog ADD COLUMN client_type TEXT NOT NULL DEFAULT 'Local'")
        if "content_rating" not in spot_catalog_columns:
            db.execute("ALTER TABLE spot_catalog ADD COLUMN content_rating TEXT NOT NULL DEFAULT ''")
        if "requires_curtain" not in spot_catalog_columns:
            db.execute("ALTER TABLE spot_catalog ADD COLUMN requires_curtain INTEGER NOT NULL DEFAULT 0")
        # Import any records already used by earlier versions into the reusable catalogs.
        existing_programs = db.execute("SELECT DISTINCT title FROM programs WHERE TRIM(title) <> ''").fetchall()
        for row in existing_programs:
            db.execute(
                "INSERT OR IGNORE INTO program_catalog (title, active, created_at) VALUES (?, 1, ?)",
                (row["title"], timestamp_now()),
            )
        db.execute(
            "UPDATE programs SET catalog_id = (SELECT id FROM program_catalog pc WHERE pc.title = programs.title COLLATE NOCASE LIMIT 1) WHERE catalog_id IS NULL"
        )
        existing_spots = db.execute(
            "SELECT DISTINCT name, client, client_type, duration_sec FROM spots WHERE TRIM(name) <> ''"
        ).fetchall()
        for row in existing_spots:
            found = db.execute(
                "SELECT id FROM spot_catalog WHERE name = ? COLLATE NOCASE AND client = ? AND client_type = ? AND duration_sec = ? ORDER BY id LIMIT 1",
                (row["name"], row["client"], row["client_type"], row["duration_sec"]),
            ).fetchone()
            if not found:
                db.execute(
                    "INSERT INTO spot_catalog (name, client, client_type, duration_sec, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                    (row["name"], row["client"], row["client_type"], row["duration_sec"], timestamp_now()),
                )
        db.execute(
            "UPDATE spots SET catalog_id = (SELECT id FROM spot_catalog sc WHERE sc.name = spots.name COLLATE NOCASE AND sc.client = spots.client AND sc.client_type = spots.client_type AND sc.duration_sec = spots.duration_sec ORDER BY sc.id LIMIT 1) WHERE catalog_id IS NULL"
        )
        # Create the first administrator only once, using the bootstrap credentials
        # configured in the environment / run_windows.bat. Passwords are hashed.
        active_admins = db.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1"
        ).fetchone()[0]
        if active_admins == 0:
            bootstrap_username = clean_text(ADMIN_USER, "usuario inicial", 32)
            if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", bootstrap_username):
                raise RuntimeError("El usuario inicial debe tener entre 3 y 32 caracteres: letras, números, punto, guion o guion bajo.")
            bootstrap_password = str(ADMIN_PASSWORD or "")
            if len(bootstrap_password) < 10:
                raise RuntimeError("La contraseña inicial del administrador debe tener al menos 10 caracteres.")
            existing_bootstrap = db.execute(
                "SELECT id, role FROM users WHERE username = ? COLLATE NOCASE", (bootstrap_username,)
            ).fetchone()
            now = timestamp_now()
            if existing_bootstrap and existing_bootstrap["role"] != "admin":
                raise RuntimeError("El usuario inicial ya existe con rol de operador. Cambia CONTINUIDAD_ADMIN_USER en la configuración.")
            if existing_bootstrap:
                db.execute(
                    "UPDATE users SET display_name = 'Administrador', password_hash = ?, role = 'admin', active = 1, updated_at = ? WHERE id = ?",
                    (generate_password_hash(bootstrap_password), now, existing_bootstrap["id"]),
                )
                bootstrap_id = existing_bootstrap["id"]
                bootstrap_action = "bootstrap_reset"
            else:
                cur = db.execute(
                    "INSERT INTO users (username, display_name, password_hash, role, active, created_at, updated_at) VALUES (?, ?, ?, 'admin', 1, ?, ?)",
                    (bootstrap_username, "Administrador", generate_password_hash(bootstrap_password), now, now),
                )
                bootstrap_id = cur.lastrowid
                bootstrap_action = "bootstrap_create"
            db.execute(
                """INSERT INTO audit_log (
                    occurred_at, actor_user_id, actor_username, actor_display_name, actor_role,
                    action, entity_type, entity_id, entity_label, before_json, after_json,
                    ip_address, user_agent
                ) VALUES (?, NULL, 'sistema', 'Instalación inicial', 'system', ?, 'user', ?, ?, NULL, ?, '', 'bootstrap')""",
                (now, bootstrap_action, bootstrap_id, bootstrap_username,
                 json.dumps({"username": bootstrap_username, "display_name": "Administrador", "role": "admin", "active": True, "password_set": True}, ensure_ascii=False)),
            )


def timestamp_now() -> str:
    # Configure the server's timezone and synchronize its clock before real operation.
    return datetime.now().astimezone().isoformat(timespec="seconds")


def valid_date(value: str | None) -> str:
    value = value or date.today().isoformat()
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("La fecha debe tener formato AAAA-MM-DD.") from exc


def valid_time(value: str, label: str = "hora") -> str:
    try:
        return datetime.strptime(value, "%H:%M").strftime("%H:%M")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"La {label} debe tener formato HH:MM.") from exc


def find_program_overlap(db: sqlite3.Connection, air_date: str, start: str, end: str, exclude_id: int | None = None):
    """Busca programas del mismo día cuyos intervalos se crucen. Los límites contiguos sí se permiten."""
    if start >= end:
        raise ValueError("La hora de término debe ser posterior a la hora de inicio. No se permiten programas que crucen la medianoche.")
    sql = (
        "SELECT id, title, scheduled_start, scheduled_end FROM programs "
        "WHERE air_date = ? AND scheduled_start < ? AND scheduled_end > ?"
    )
    params: list[Any] = [air_date, end, start]
    if exclude_id is not None:
        sql += " AND id <> ?"
        params.append(exclude_id)
    sql += " ORDER BY scheduled_start LIMIT 1"
    return db.execute(sql, params).fetchone()


def clean_text(value: Any, label: str, max_len: int = 160, allow_empty: bool = False) -> str:
    result = str(value or "").strip()
    if not result and not allow_empty:
        raise ValueError(f"El campo {label} es obligatorio.")
    if len(result) > max_len:
        raise ValueError(f"El campo {label} no puede superar {max_len} caracteres.")
    return result


def api_error(message: str, status: int = 400):
    return jsonify({"ok": False, "error": message}), status


def session_user():
    """Return the active database account associated with this browser session."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    conn = connect_db()
    try:
        row = conn.execute(
            "SELECT id, username, display_name, role, active FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    if not row or not row["active"]:
        session.clear()
        return None
    if session.get("role") != row["role"]:
        session.clear()
        return None
    return dict(row)


def audit_action(
    db: sqlite3.Connection,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    entity_label: str = "",
    before: dict | None = None,
    after: dict | None = None,
    actor: dict | None = None,
) -> None:
    """Write an immutable audit snapshot in the same transaction as the change.

    Passwords and password hashes must never be included in before/after snapshots.
    Actor identity is copied into the row so the history remains readable if an
    account is later renamed or deactivated.
    """
    if actor is None:
        # Use the authenticated session snapshot instead of opening another SQLite
        # connection while the current write transaction is in progress.
        actor = {
            "id": session.get("user_id"),
            "username": session.get("username", "sistema"),
            "display_name": session.get("display_name", "Sistema"),
            "role": session.get("role", "system"),
        }
    actor_user_id = actor.get("id")
    actor_username = actor.get("username", "sistema")
    actor_name = actor.get("display_name", "Sistema")
    actor_role = actor.get("role", "system")

    before_json = json.dumps(before, ensure_ascii=False, sort_keys=True) if before is not None else None
    after_json = json.dumps(after, ensure_ascii=False, sort_keys=True) if after is not None else None
    db.execute(
        """INSERT INTO audit_log (
            occurred_at, actor_user_id, actor_username, actor_display_name,
            actor_role, action, entity_type, entity_id, entity_label,
            before_json, after_json, ip_address, user_agent
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            timestamp_now(), actor_user_id, actor_username, actor_name, actor_role,
            action, entity_type, entity_id, entity_label,
            before_json, after_json,
            (request.remote_addr or "")[:64] if request else "",
            (request.headers.get("User-Agent", "") or "")[:300] if request else "",
        ),
    )


def row_snapshot(row: sqlite3.Row | None, fields: tuple[str, ...]) -> dict | None:
    if row is None:
        return None
    return {field: row[field] for field in fields if field in row.keys()}


def has_role(role: str) -> bool:
    user = session_user()
    return bool(user and user["role"] == role)


def require_api_role(role: str):
    if not has_role(role):
        return api_error("No tienes permiso para realizar esta operación.", 403)
    return None


def login_redirect():
    user = session_user()
    if not user:
        return redirect(url_for("login"))
    if user["role"] == "admin":
        return redirect(url_for("admin_view"))
    return redirect(url_for("operator_view"))


@app.get("/")
def index():
    return login_redirect()


@app.get("/operador")
def operator_view():
    user = session_user()
    if not user:
        return redirect(url_for("login"))
    if user["role"] != "operator":
        return redirect(url_for("admin_view"))
    return render_template("index.html", view="operator", current_user=user)


@app.route("/login", methods=["GET", "POST"])
@app.route("/admin/login", methods=["GET", "POST"])
def login():
    existing_user = session_user()
    if existing_user:
        return login_redirect()

    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        conn = connect_db()
        try:
            row = conn.execute(
                "SELECT id, username, display_name, password_hash, role, active FROM users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
        finally:
            conn.close()

        password_ok = bool(row and row["active"] and check_password_hash(row["password_hash"], password))
        if password_ok:
            now = timestamp_now()
            session.clear()
            session["user_id"] = row["id"]
            session["username"] = row["username"]
            session["display_name"] = row["display_name"]
            session["role"] = row["role"]
            session.permanent = True
            actor = {
                "id": row["id"], "username": row["username"],
                "display_name": row["display_name"], "role": row["role"]
            }
            with db_session() as db:
                db.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
                audit_action(db, "login", "session", row["id"], row["username"], after={"role": row["role"]}, actor=actor)
            return login_redirect()
        error = "Usuario o contraseña incorrectos, o la cuenta está desactivada."

    return render_template("login.html", error=error)


@app.get("/logout")
@app.get("/admin/logout")
def logout():
    user = session_user()
    if user:
        with db_session() as db:
            audit_action(db, "logout", "session", user["id"], user["username"], before={"role": user["role"]}, actor=user)
    session.clear()
    return redirect(url_for("login"))


@app.get("/admin")
def admin_view():
    user = session_user()
    if not user:
        return redirect(url_for("login"))
    if user["role"] != "admin":
        return redirect(url_for("operator_view"))
    return render_template("index.html", view="admin", current_user=user)


@app.get("/api/status")
def status():
    user = session_user()
    if not user:
        return api_error("Inicia sesión para continuar.", 401)
    return jsonify({
        "ok": True,
        "server_time": timestamp_now(),
        "database": "SQLite",
        "role": user["role"],
        "user": {"id": user["id"], "username": user["username"], "display_name": user["display_name"]},
    })


@app.get("/api/day")
def get_day():
    if not session_user():
        return api_error("Inicia sesión para consultar la continuidad.", 401)
    try:
        air_date = valid_date(request.args.get("date"))
    except ValueError as exc:
        return api_error(str(exc))

    with db_session() as db:
        programs = db.execute(
            "SELECT p.*, pc.content_rating AS program_content_rating, pc.requires_curtain AS program_requires_curtain, pc.program_type AS program_type FROM programs p LEFT JOIN program_catalog pc ON pc.id = p.catalog_id WHERE p.air_date = ? ORDER BY p.scheduled_start, p.sort_order, p.id", (air_date,)
        ).fetchall()
        payload = []
        for program in programs:
            breaks = db.execute(
                "SELECT * FROM breaks WHERE program_id = ? ORDER BY scheduled_time, sort_order, id",
                (program["id"],),
            ).fetchall()
            mention_items = [dict(row) for row in db.execute(
                "SELECT * FROM mentions WHERE program_id = ? ORDER BY scheduled_time, sort_order, id",
                (program["id"],),
            ).fetchall()]
            break_items = []
            for item in breaks:
                spots = db.execute(
                    "SELECT * FROM spots WHERE break_id = ? ORDER BY sort_order, id", (item["id"],)
                ).fetchall()
                break_items.append({**dict(item), "spots": [dict(spot) for spot in spots]})
            sponsor_items = [dict(row) for row in db.execute(
                "SELECT * FROM sponsor_ids WHERE program_id = ? ORDER BY CASE placement WHEN 'program_start' THEN 0 WHEN 'after_break' THEN 1 WHEN 'after_break_end' THEN 2 ELSE 3 END, scheduled_time, sort_order, id",
                (program["id"],),
            ).fetchall()]
            payload.append({**dict(program), "breaks": break_items, "mentions": mention_items, "sponsor_ids": sponsor_items})
    return jsonify({"ok": True, "date": air_date, "programs": payload})


@app.get("/api/users")
def list_users():
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        rows = db.execute(
            "SELECT id, username, display_name, role, active, created_at, last_login_at FROM users ORDER BY active DESC, role, username COLLATE NOCASE"
        ).fetchall()
    return jsonify({"ok": True, "users": [dict(row) for row in rows]})


@app.post("/api/users")
def create_user():
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        username = clean_text(data.get("username"), "usuario", 32)
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            raise ValueError("El usuario debe tener entre 3 y 32 caracteres: letras, números, punto, guion o guion bajo.")
        display_name = clean_text(data.get("display_name"), "nombre", 80)
        password = str(data.get("password") or "")
        role = str(data.get("role") or "")
        if role not in {"admin", "operator"}:
            raise ValueError("Selecciona un rol válido.")
        if len(password) < 10:
            raise ValueError("La contraseña debe tener al menos 10 caracteres.")
        now = timestamp_now()
        with db_session() as db:
            cur = db.execute(
                "INSERT INTO users (username, display_name, password_hash, role, active, created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
                (username, display_name, generate_password_hash(password), role, now, now),
            )
            audit_action(
                db, "create", "user", cur.lastrowid, username,
                after={"username": username, "display_name": display_name, "role": role, "active": True, "password_set": True},
            )
            return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except sqlite3.IntegrityError:
        return api_error("Ya existe una cuenta con ese nombre de usuario.", 409)
    except ValueError as exc:
        return api_error(str(exc))


@app.put("/api/users/<int:user_id>")
def update_user(user_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    current = session_user()
    try:
        username = clean_text(data.get("username"), "usuario", 32)
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            raise ValueError("El usuario debe tener entre 3 y 32 caracteres: letras, números, punto, guion o guion bajo.")
        display_name = clean_text(data.get("display_name"), "nombre", 80)
        role = str(data.get("role") or "")
        if role not in {"admin", "operator"}:
            raise ValueError("Selecciona un rol válido.")
        active = 1 if data.get("active", True) else 0
        password = str(data.get("password") or "")
        if password and len(password) < 10:
            raise ValueError("La nueva contraseña debe tener al menos 10 caracteres.")
        if current and current["id"] == user_id and (role != "admin" or not active):
            raise ValueError("No puedes desactivar ni cambiar el rol de tu propia cuenta mientras estás conectado.")

        with db_session() as db:
            target = db.execute(
                "SELECT id, username, display_name, role, active FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if not target:
                return api_error("No se encontró la cuenta.", 404)
            if target["role"] == "admin" and target["active"] and (role != "admin" or not active):
                active_admins = db.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1").fetchone()[0]
                if active_admins <= 1:
                    return api_error("No puedes dejar el sistema sin un administrador activo.", 409)
            before = row_snapshot(target, ("username", "display_name", "role", "active"))
            after = {"username": username, "display_name": display_name, "role": role, "active": bool(active)}
            if password:
                after["password_changed"] = True
                db.execute(
                    "UPDATE users SET username = ?, display_name = ?, role = ?, active = ?, password_hash = ?, updated_at = ? WHERE id = ?",
                    (username, display_name, role, active, generate_password_hash(password), timestamp_now(), user_id),
                )
            else:
                after["password_changed"] = False
                db.execute(
                    "UPDATE users SET username = ?, display_name = ?, role = ?, active = ?, updated_at = ? WHERE id = ?",
                    (username, display_name, role, active, timestamp_now(), user_id),
                )
            if before != {k: after[k] for k in before.keys()} or password:
                audit_action(db, "update", "user", user_id, username, before=before, after=after)
        if current and current["id"] == user_id:
            session["username"] = username
            session["display_name"] = display_name
            session["role"] = role
        return jsonify({"ok": True})
    except sqlite3.IntegrityError:
        return api_error("Ya existe una cuenta con ese nombre de usuario.", 409)
    except ValueError as exc:
        return api_error(str(exc))


@app.get("/api/catalogs")
def get_catalogs():
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        programs = db.execute(
            "SELECT id, title, break_template, content_rating, requires_curtain, program_type FROM program_catalog WHERE active = 1 ORDER BY title COLLATE NOCASE"
        ).fetchall()
        program_items = []
        for row in programs:
            item = dict(row)
            try:
                item["break_template"] = json.loads(item.get("break_template") or "[]")
            except (TypeError, json.JSONDecodeError):
                item["break_template"] = []
            program_items.append(item)
        spots = db.execute(
            "SELECT id, name, client, client_type, duration_sec, content_rating, requires_curtain FROM spot_catalog WHERE active = 1 ORDER BY name COLLATE NOCASE, id"
        ).fetchall()
        mentions = db.execute(
            "SELECT id, name, description FROM mention_catalog WHERE active = 1 ORDER BY name COLLATE NOCASE"
        ).fetchall()
    with db_session() as db:
        sponsor_ids = db.execute("SELECT id, kind, name, description FROM sponsor_id_catalog WHERE active = 1 ORDER BY kind, name COLLATE NOCASE").fetchall()
    return jsonify({"ok": True, "programs": program_items, "spots": [dict(row) for row in spots], "mentions": [dict(row) for row in mentions], "sponsor_ids": [dict(row) for row in sponsor_ids]})


@app.post("/api/catalog/programs")
def create_program_catalog_item():
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        title = clean_text(data.get("title"), "nombre del programa")
        content_rating = str(data.get("content_rating") or "")
        if content_rating not in {"", "AA", "A", "B", "B15", "C", "D"}:
            raise ValueError("Selecciona una clasificación válida.")
        program_type = str(data.get("program_type") or "")
        if program_type not in {"", "Programa Mixto", "Programa de Opinión"}:
            raise ValueError("Selecciona un tipo de programa válido.")
        requires_curtain = 1 if data.get("requires_curtain") in (True, 1, "1", "true", "on") else 0
        with db_session() as db:
            cur = db.execute(
                "INSERT INTO program_catalog (title, content_rating, requires_curtain, program_type, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                (title, content_rating, requires_curtain, program_type, timestamp_now()),
            )
            audit_action(db, "create", "program_catalog", cur.lastrowid, title,
                         after={"title": title, "content_rating": content_rating, "requires_curtain": bool(requires_curtain), "program_type": program_type, "active": True})
            return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except sqlite3.IntegrityError:
        return api_error("Ese programa ya existe en el catálogo.", 409)
    except ValueError as exc:
        return api_error(str(exc))


@app.put("/api/catalog/programs/<int:item_id>")
def update_program_catalog_item(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        title = clean_text(data.get("title"), "nombre del programa")
        content_rating = str(data.get("content_rating") or "")
        if content_rating not in {"", "AA", "A", "B", "B15", "C", "D"}:
            raise ValueError("Selecciona una clasificación válida.")
        program_type = str(data.get("program_type") or "")
        if program_type not in {"", "Programa Mixto", "Programa de Opinión"}:
            raise ValueError("Selecciona un tipo de programa válido.")
        requires_curtain = 1 if data.get("requires_curtain") in (True, 1, "1", "true", "on") else 0
        with db_session() as db:
            target = db.execute("SELECT id, title, content_rating, requires_curtain, program_type, active FROM program_catalog WHERE id = ? AND active = 1", (item_id,)).fetchone()
            if not target:
                return api_error("No se encontró el programa del catálogo.", 404)
            before = row_snapshot(target, ("title", "content_rating", "requires_curtain", "program_type", "active"))
            after = {"title": title, "content_rating": content_rating, "requires_curtain": bool(requires_curtain), "program_type": program_type, "active": True}
            db.execute("UPDATE program_catalog SET title = ?, content_rating = ?, requires_curtain = ?, program_type = ? WHERE id = ? AND active = 1", (title, content_rating, requires_curtain, program_type, item_id))
            if before != after:
                audit_action(db, "update", "program_catalog", item_id, title, before=before, after=after)
    except sqlite3.IntegrityError:
        return api_error("Ya existe otro programa con ese nombre.", 409)
    except ValueError as exc:
        return api_error(str(exc))
    return jsonify({"ok": True})


@app.delete("/api/catalog/programs/<int:item_id>")
def archive_program_catalog_item(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        target = db.execute("SELECT id, title, active FROM program_catalog WHERE id = ? AND active = 1", (item_id,)).fetchone()
        if not target:
            return api_error("No se encontró el programa del catálogo.", 404)
        before = row_snapshot(target, ("title", "active"))
        db.execute("UPDATE program_catalog SET active = 0 WHERE id = ? AND active = 1", (item_id,))
        audit_action(db, "archive", "program_catalog", item_id, target["title"], before=before,
                     after={"title": target["title"], "active": False})
    return jsonify({"ok": True})


@app.post("/api/catalog/spots")
def create_spot_catalog_item():
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        name = clean_text(data.get("name"), "nombre del spot")
        client = clean_text(data.get("client"), "cliente", 120, allow_empty=True)
        client_type = clean_text(data.get("client_type"), "tipo de cliente", 40)
        allowed_client_types = {"Local", "Clasificación", "Ley audiencia", "Ayuntamiento", "Gobierno", "Promocionales", "INE", "RTC"}
        if client_type not in allowed_client_types:
            raise ValueError("Selecciona un tipo de cliente válido.")
        content_rating = str(data.get("content_rating") or "")
        if content_rating not in {"", "AA", "A", "B", "B15", "C", "D"}:
            raise ValueError("Selecciona una clasificación válida.")
        requires_curtain = 1 if data.get("requires_curtain") in (True, 1, "1", "true", "on") else 0
        duration = int(data.get("duration_sec") or 0)
        if duration < 0 or duration > 3600:
            raise ValueError("La duración debe estar entre 0 y 3600 segundos.")
        with db_session() as db:
            cur = db.execute(
                "INSERT INTO spot_catalog (name, client, client_type, duration_sec, content_rating, requires_curtain, active, created_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                (name, client, client_type, duration, content_rating, requires_curtain, timestamp_now()),
            )
            audit_action(db, "create", "spot_catalog", cur.lastrowid, name,
                         after={"name": name, "client": client, "client_type": client_type, "duration_sec": duration, "content_rating": content_rating, "requires_curtain": bool(requires_curtain), "active": True})
            return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Revisa los datos del spot.")


@app.put("/api/catalog/spots/<int:item_id>")
def update_spot_catalog_item(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        name = clean_text(data.get("name"), "nombre del spot")
        client = clean_text(data.get("client"), "cliente", 120, allow_empty=True)
        client_type = clean_text(data.get("client_type"), "tipo de cliente", 40)
        allowed_client_types = {"Local", "Clasificación", "Ley audiencia", "Ayuntamiento", "Gobierno", "Promocionales", "INE", "RTC"}
        if client_type not in allowed_client_types:
            raise ValueError("Selecciona un tipo de cliente válido.")
        content_rating = str(data.get("content_rating") or "")
        if content_rating not in {"", "AA", "A", "B", "B15", "C", "D"}:
            raise ValueError("Selecciona una clasificación válida.")
        requires_curtain = 1 if data.get("requires_curtain") in (True, 1, "1", "true", "on") else 0
        duration = int(data.get("duration_sec") or 0)
        if duration < 0 or duration > 3600:
            raise ValueError("La duración debe estar entre 0 y 3600 segundos.")
        with db_session() as db:
            target = db.execute(
                "SELECT id, name, client, client_type, duration_sec, content_rating, requires_curtain, active FROM spot_catalog WHERE id = ? AND active = 1",
                (item_id,),
            ).fetchone()
            if not target:
                return api_error("No se encontró el spot del catálogo.", 404)
            before = row_snapshot(target, ("name", "client", "client_type", "duration_sec", "content_rating", "requires_curtain", "active"))
            after = {"name": name, "client": client, "client_type": client_type, "duration_sec": duration, "content_rating": content_rating, "requires_curtain": bool(requires_curtain), "active": True}
            db.execute(
                "UPDATE spot_catalog SET name = ?, client = ?, client_type = ?, duration_sec = ?, content_rating = ?, requires_curtain = ? WHERE id = ? AND active = 1",
                (name, client, client_type, duration, content_rating, requires_curtain, item_id),
            )
            if before != after:
                audit_action(db, "update", "spot_catalog", item_id, name, before=before, after=after)
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Revisa los datos del spot.")
    return jsonify({"ok": True})


@app.delete("/api/catalog/spots/<int:item_id>")
def archive_spot_catalog_item(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        target = db.execute("SELECT id, name, client, client_type, duration_sec, content_rating, requires_curtain, active FROM spot_catalog WHERE id = ? AND active = 1", (item_id,)).fetchone()
        if not target:
            return api_error("No se encontró el spot del catálogo.", 404)
        before = row_snapshot(target, ("name", "client", "client_type", "duration_sec", "content_rating", "requires_curtain", "active"))
        db.execute("UPDATE spot_catalog SET active = 0 WHERE id = ? AND active = 1", (item_id,))
        audit_action(db, "archive", "spot_catalog", item_id, target["name"], before=before, after={**before, "active": False})
    return jsonify({"ok": True})


@app.post("/api/catalog/mentions")
def create_mention_catalog_item():
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        name = clean_text(data.get("name"), "nombre de la mención", 160)
        description = clean_text(data.get("description", ""), "descripción", 1000, allow_empty=True)
        with db_session() as db:
            cur = db.execute(
                "INSERT INTO mention_catalog (name, description, active, created_at) VALUES (?, ?, 1, ?)",
                (name, description, timestamp_now()),
            )
            audit_action(db, "create", "mention_catalog", cur.lastrowid, name,
                         after={"name": name, "description": description, "active": True})
            return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except sqlite3.IntegrityError:
        return api_error("Esa mención ya existe en el catálogo.", 409)
    except ValueError as exc:
        return api_error(str(exc))


@app.put("/api/catalog/mentions/<int:item_id>")
def update_mention_catalog_item(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        name = clean_text(data.get("name"), "nombre de la mención", 160)
        description = clean_text(data.get("description", ""), "descripción", 1000, allow_empty=True)
        with db_session() as db:
            target = db.execute("SELECT id, name, description, active FROM mention_catalog WHERE id = ? AND active = 1", (item_id,)).fetchone()
            if not target:
                return api_error("No se encontró la mención del catálogo.", 404)
            before = row_snapshot(target, ("name", "description", "active"))
            after = {"name": name, "description": description, "active": True}
            db.execute("UPDATE mention_catalog SET name = ?, description = ? WHERE id = ?", (name, description, item_id))
            if before != after:
                audit_action(db, "update", "mention_catalog", item_id, name, before=before, after=after)
    except sqlite3.IntegrityError:
        return api_error("Ya existe una mención con ese nombre.", 409)
    except ValueError as exc:
        return api_error(str(exc))
    return jsonify({"ok": True})


@app.delete("/api/catalog/mentions/<int:item_id>")
def archive_mention_catalog_item(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        target = db.execute("SELECT id, name, description, active FROM mention_catalog WHERE id = ? AND active = 1", (item_id,)).fetchone()
        if not target:
            return api_error("No se encontró la mención del catálogo.", 404)
        before = row_snapshot(target, ("name", "description", "active"))
        db.execute("UPDATE mention_catalog SET active = 0 WHERE id = ?", (item_id,))
        audit_action(db, "archive", "mention_catalog", item_id, target["name"], before=before,
                     after={**before, "active": False})
    return jsonify({"ok": True})


@app.post("/api/programs")
def create_program():
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        air_date = valid_date(data.get("air_date"))
        catalog_id = int(data.get("catalog_id"))
        start = valid_time(data.get("scheduled_start", ""), "hora de inicio")
        end = valid_time(data.get("scheduled_end", ""), "hora de término")
        raw_breaks = data.get("breaks", [])
        if not isinstance(raw_breaks, list) or len(raw_breaks) > 30:
            raise ValueError("La cantidad de cortes debe estar entre 0 y 30.")
        break_times = [valid_time(item.get("scheduled_time", ""), f"hora deseada del corte {index + 1}")
                       for index, item in enumerate(raw_breaks) if isinstance(item, dict)]
        if len(break_times) != len(raw_breaks):
            raise ValueError("La lista de cortes contiene datos no válidos.")
        with db_session() as db:
            catalog_item = db.execute(
                "SELECT id, title, break_template FROM program_catalog WHERE id = ? AND active = 1", (catalog_id,)
            ).fetchone()
            if not catalog_item:
                return api_error("Selecciona un programa válido del catálogo.")
            conflict = find_program_overlap(db, air_date, start, end)
            if conflict:
                return api_error(
                    f"Horario ocupado: {conflict['title']} está pautado de {conflict['scheduled_start']} a {conflict['scheduled_end']}. Ajusta el horario para que no se encime.", 409
                )
            title = catalog_item["title"]
            order = db.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM programs WHERE air_date = ?", (air_date,)
            ).fetchone()[0]
            cur = db.execute(
                "INSERT INTO programs (air_date, title, scheduled_start, scheduled_end, sort_order, created_at, catalog_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (air_date, title, start, end, order, timestamp_now(), catalog_id),
            )
            created_breaks = []
            for index, scheduled_time in enumerate(break_times, start=1):
                break_name = f"Corte comercial {index}"
                break_cur = db.execute(
                    "INSERT INTO breaks (program_id, name, scheduled_time, sort_order, created_at) VALUES (?, ?, ?, ?, ?)",
                    (cur.lastrowid, break_name, scheduled_time, index, timestamp_now()),
                )
                created_breaks.append({"id": break_cur.lastrowid, "name": break_name, "scheduled_time": scheduled_time})
                audit_action(db, "create", "break", break_cur.lastrowid, break_name,
                             after={"program_id": cur.lastrowid, "program": title, "air_date": air_date,
                                    "name": break_name, "scheduled_time": scheduled_time})
            # La primera continuidad establece la plantilla; después solo cambia si se solicita.
            try:
                saved_template = json.loads(catalog_item["break_template"] or "[]")
            except (TypeError, json.JSONDecodeError):
                saved_template = []
            save_template = bool(data.get("save_break_template")) or not saved_template
            if save_template:
                new_template = json.dumps(break_times, ensure_ascii=False)
                if new_template != (catalog_item["break_template"] or "[]"):
                    db.execute("UPDATE program_catalog SET break_template = ? WHERE id = ?",
                               (new_template, catalog_id))
                    audit_action(db, "update_template", "program_catalog", catalog_id, title,
                                 before={"break_template": saved_template},
                                 after={"break_template": break_times})
            audit_action(db, "create", "program", cur.lastrowid, title,
                         after={"air_date": air_date, "title": title, "scheduled_start": start,
                                "scheduled_end": end, "catalog_id": catalog_id, "break_count": len(created_breaks)})
            return jsonify({"ok": True, "id": cur.lastrowid, "breaks": created_breaks,
                            "template_saved": save_template}), 201
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Selecciona un programa del catálogo.")

@app.put("/api/programs/<int:item_id>")
def update_program(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        catalog_id = int(data.get("catalog_id"))
        start = valid_time(data.get("scheduled_start", ""), "hora de inicio")
        end = valid_time(data.get("scheduled_end", ""), "hora de término")
        with db_session() as db:
            catalog_item = db.execute(
                "SELECT title FROM program_catalog WHERE id = ? AND active = 1", (catalog_id,)
            ).fetchone()
            if not catalog_item:
                return api_error("Selecciona un programa válido del catálogo.")
            target = db.execute("SELECT id, air_date, title, scheduled_start, scheduled_end, catalog_id FROM programs WHERE id = ?", (item_id,)).fetchone()
            if not target:
                return api_error("No se encontró el programa.", 404)
            conflict = find_program_overlap(db, target["air_date"], start, end, exclude_id=item_id)
            if conflict:
                return api_error(
                    f"Horario ocupado: {conflict['title']} está pautado de {conflict['scheduled_start']} a {conflict['scheduled_end']}. Ajusta el horario para que no se encime.", 409
                )
            before = row_snapshot(target, ("air_date", "title", "scheduled_start", "scheduled_end", "catalog_id"))
            after = {"air_date": target["air_date"], "title": catalog_item["title"],
                     "scheduled_start": start, "scheduled_end": end, "catalog_id": catalog_id}
            db.execute(
                "UPDATE programs SET title = ?, scheduled_start = ?, scheduled_end = ?, catalog_id = ? WHERE id = ?",
                (catalog_item["title"], start, end, catalog_id, item_id),
            )
            if before != after:
                audit_action(db, "update", "program", item_id, catalog_item["title"], before=before, after=after)
        return jsonify({"ok": True})
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Selecciona un programa del catálogo.")

@app.post("/api/breaks")
def create_break():
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        program_id = int(data.get("program_id"))
        name = clean_text(data.get("name") or "Corte comercial", "nombre del corte")
        scheduled_time = valid_time(data.get("scheduled_time", ""), "horario deseado")
        with db_session() as db:
            program = db.execute("SELECT id FROM programs WHERE id = ?", (program_id,)).fetchone()
            if not program:
                return api_error("No se encontró el programa seleccionado.", 404)
            order = db.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM breaks WHERE program_id = ?", (program_id,)
            ).fetchone()[0]
            cur = db.execute(
                "INSERT INTO breaks (program_id, name, scheduled_time, sort_order, created_at) VALUES (?, ?, ?, ?, ?)",
                (program_id, name, scheduled_time, order, timestamp_now()),
            )
            parent = db.execute("SELECT title, air_date FROM programs WHERE id = ?", (program_id,)).fetchone()
            audit_action(db, "create", "break", cur.lastrowid, name,
                         after={"program_id": program_id, "program": parent["title"],
                                "air_date": parent["air_date"], "name": name, "scheduled_time": scheduled_time})
            return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Selecciona un programa válido.")


@app.put("/api/breaks/<int:item_id>")
def update_break(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        name = clean_text(data.get("name"), "nombre del corte")
        scheduled_time = valid_time(data.get("scheduled_time", ""), "horario deseado")
        with db_session() as db:
            target = db.execute(
                "SELECT b.id, b.program_id, b.name, b.scheduled_time, p.title AS program_title, p.air_date "
                "FROM breaks b JOIN programs p ON p.id = b.program_id WHERE b.id = ?", (item_id,)
            ).fetchone()
            if not target:
                return api_error("No se encontró el corte.", 404)
            before = row_snapshot(target, ("program_id", "name", "scheduled_time", "program_title", "air_date"))
            after = {**before, "name": name, "scheduled_time": scheduled_time}
            db.execute("UPDATE breaks SET name = ?, scheduled_time = ? WHERE id = ?", (name, scheduled_time, item_id))
            if before != after:
                audit_action(db, "update", "break", item_id, name, before=before, after=after)
        return jsonify({"ok": True})
    except ValueError as exc:
        return api_error(str(exc))



@app.post("/api/mentions")
def create_mention():
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        program_id = int(data.get("program_id"))
        after_break_id = int(data.get("after_break_id"))
        catalog_id = int(data.get("catalog_id"))
        scheduled_time = valid_time(data.get("scheduled_time", ""), "hora deseada")
        with db_session() as db:
            catalog_item = db.execute(
                "SELECT id, name, description FROM mention_catalog WHERE id = ? AND active = 1", (catalog_id,)
            ).fetchone()
            if not catalog_item:
                return api_error("Selecciona una mención válida del catálogo.")
            name = catalog_item["name"]
            description = catalog_item["description"]
            parent = db.execute(
                "SELECT b.name AS break_name, p.title AS program_title, p.air_date FROM breaks b "
                "JOIN programs p ON p.id = b.program_id WHERE b.id = ? AND p.id = ?",
                (after_break_id, program_id),
            ).fetchone()
            if not parent:
                return api_error("El corte seleccionado no pertenece al programa.", 400)
            order = db.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM mentions WHERE program_id = ? AND after_break_id = ?",
                (program_id, after_break_id),
            ).fetchone()[0]
            cur = db.execute(
                "INSERT INTO mentions (program_id, after_break_id, catalog_id, name, description, scheduled_time, sort_order, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (program_id, after_break_id, catalog_id, name, description, scheduled_time, order, timestamp_now()),
            )
            audit_action(db, "create", "mention", cur.lastrowid, name,
                         after={"program": parent["program_title"], "air_date": parent["air_date"],
                                "after_break": parent["break_name"], "name": name,
                                "description": description, "scheduled_time": scheduled_time})
        return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Revisa los datos de la mención.")


@app.put("/api/mentions/<int:item_id>")
def update_mention(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        catalog_id = int(data.get("catalog_id"))
        scheduled_time = valid_time(data.get("scheduled_time", ""), "hora deseada")
        with db_session() as db:
            catalog_item = db.execute(
                "SELECT id, name, description FROM mention_catalog WHERE id = ? AND active = 1", (catalog_id,)
            ).fetchone()
            if not catalog_item:
                return api_error("Selecciona una mención válida del catálogo.")
            name = catalog_item["name"]
            description = catalog_item["description"]
            row = db.execute("SELECT * FROM mentions WHERE id = ?", (item_id,)).fetchone()
            if not row:
                return api_error("No se encontró la mención.", 404)
            if row["actual_time"]:
                return api_error("No se puede modificar una mención ya registrada.", 409)
            before = {"catalog_id": row["catalog_id"], "name": row["name"], "description": row["description"], "scheduled_time": row["scheduled_time"]}
            after = {"catalog_id": catalog_id, "name": name, "description": description, "scheduled_time": scheduled_time}
            db.execute("UPDATE mentions SET catalog_id = ?, name = ?, description = ?, scheduled_time = ? WHERE id = ?",
                       (catalog_id, name, description, scheduled_time, item_id))
            if before != after:
                audit_action(db, "update", "mention", item_id, name, before=before, after=after)
        return jsonify({"ok": True})
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Revisa los datos de la mención.")


@app.delete("/api/mentions/<int:item_id>")
def delete_mention(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        row = db.execute("SELECT id, name, actual_time FROM mentions WHERE id = ?", (item_id,)).fetchone()
        if not row:
            return api_error("No se encontró la mención.", 404)
        if row["actual_time"]:
            return api_error("No se puede eliminar una mención ya registrada.", 409)
        audit_action(db, "delete", "mention", item_id, row["name"], before=dict(row))
        db.execute("DELETE FROM mentions WHERE id = ?", (item_id,))
    return jsonify({"ok": True})



@app.post("/api/catalog/sponsor-ids")
def create_sponsor_id_catalog_item():
    denied = require_api_role("admin")
    if denied: return denied
    data = request.get_json(silent=True) or {}
    try:
        kind = str(data.get("kind") or "")
        if kind not in {"PRESENTA", "PRESENTÓ"}: raise ValueError("Selecciona PRESENTA o PRESENTÓ.")
        name = clean_text(data.get("name"), "nombre", 160)
        description = clean_text(data.get("description", ""), "descripción", 1000, allow_empty=True)
        with db_session() as db:
            cur = db.execute("INSERT INTO sponsor_id_catalog (kind, name, description, active, created_at) VALUES (?, ?, ?, 1, ?)", (kind, name, description, timestamp_now()))
            audit_action(db, "create", "sponsor_id_catalog", cur.lastrowid, kind + ": " + name, after={"kind": kind, "name": name, "description": description, "active": True})
            return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except sqlite3.IntegrityError: return api_error("Ese nombre ya existe para ese tipo de identificador.", 409)
    except ValueError as exc: return api_error(str(exc))


@app.put("/api/catalog/sponsor-ids/<int:item_id>")
def update_sponsor_id_catalog_item(item_id: int):
    denied = require_api_role("admin")
    if denied: return denied
    data = request.get_json(silent=True) or {}
    try:
        kind = str(data.get("kind") or "")
        if kind not in {"PRESENTA", "PRESENTÓ"}: raise ValueError("Selecciona PRESENTA o PRESENTÓ.")
        name = clean_text(data.get("name"), "nombre", 160)
        description = clean_text(data.get("description", ""), "descripción", 1000, allow_empty=True)
        with db_session() as db:
            target = db.execute("SELECT * FROM sponsor_id_catalog WHERE id = ? AND active = 1", (item_id,)).fetchone()
            if not target: return api_error("No se encontró el identificador del catálogo.", 404)
            before = {"kind": target["kind"], "name": target["name"], "description": target["description"], "active": True}
            after = {"kind": kind, "name": name, "description": description, "active": True}
            db.execute("UPDATE sponsor_id_catalog SET kind = ?, name = ?, description = ? WHERE id = ?", (kind, name, description, item_id))
            db.execute("UPDATE sponsor_ids SET kind = ?, name = ?, description = ? WHERE catalog_id = ? AND actual_time IS NULL", (kind, name, description, item_id))
            if before != after: audit_action(db, "update", "sponsor_id_catalog", item_id, kind + ": " + name, before=before, after=after)
        return jsonify({"ok": True})
    except sqlite3.IntegrityError: return api_error("Ya existe ese nombre para el tipo seleccionado.", 409)
    except ValueError as exc: return api_error(str(exc))


@app.delete("/api/catalog/sponsor-ids/<int:item_id>")
def archive_sponsor_id_catalog_item(item_id: int):
    denied = require_api_role("admin")
    if denied: return denied
    with db_session() as db:
        target = db.execute("SELECT * FROM sponsor_id_catalog WHERE id = ? AND active = 1", (item_id,)).fetchone()
        if not target: return api_error("No se encontró el identificador del catálogo.", 404)
        before = {"kind": target["kind"], "name": target["name"], "description": target["description"], "active": True}
        db.execute("UPDATE sponsor_id_catalog SET active = 0 WHERE id = ?", (item_id,))
        audit_action(db, "archive", "sponsor_id_catalog", item_id, target["kind"] + ": " + target["name"], before=before, after={**before, "active": False})
    return jsonify({"ok": True})


@app.post("/api/sponsor-ids")
def create_sponsor_id():
    denied = require_api_role("admin")
    if denied: return denied
    data = request.get_json(silent=True) or {}
    try:
        program_id = int(data.get("program_id"))
        catalog_id = int(data.get("catalog_id"))
        placement = str(data.get("placement") or "")
        break_id = data.get("break_id")
        break_id = int(break_id) if break_id not in (None, "", 0, "0") else None
        scheduled_time = valid_time(data.get("scheduled_time", ""), "hora deseada")
        if placement not in {"program_start", "after_break", "after_break_end", "program_end"}: raise ValueError("Selecciona una ubicación válida.")
        with db_session() as db:
            item = db.execute("SELECT * FROM sponsor_id_catalog WHERE id = ? AND active = 1", (catalog_id,)).fetchone()
            if not item: return api_error("Selecciona un identificador válido del catálogo.")
            if (placement in {"program_start", "after_break"} and item["kind"] != "PRESENTA") or (placement in {"after_break_end", "program_end"} and item["kind"] != "PRESENTÓ"):
                return api_error("El tipo de identificador no corresponde con la ubicación seleccionada.")
            parent = db.execute("SELECT id, title, air_date FROM programs WHERE id = ?", (program_id,)).fetchone()
            if not parent: return api_error("No se encontró el programa.", 404)
            if placement in {"after_break", "after_break_end"}:
                br = db.execute("SELECT id, name FROM breaks WHERE id = ? AND program_id = ?", (break_id, program_id)).fetchone()
                if not br: return api_error("El corte seleccionado no pertenece al programa.")
                break_name = br["name"]
            else:
                break_id = None
                break_name = "Inicio del programa" if placement == "program_start" else "Final del programa"
            order = db.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM sponsor_ids WHERE program_id = ? AND placement = ? AND COALESCE(break_id, 0) = COALESCE(?, 0)", (program_id, placement, break_id)).fetchone()[0]
            cur = db.execute("""INSERT INTO sponsor_ids (program_id, catalog_id, kind, placement, break_id, name, description, scheduled_time, sort_order, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (program_id, catalog_id, item["kind"], placement, break_id, item["name"], item["description"], scheduled_time, order, timestamp_now()))
            audit_action(db, "create", "sponsor_id", cur.lastrowid, item["kind"] + ": " + item["name"], after={"program": parent["title"], "air_date": parent["air_date"], "placement": placement, "break": break_name, "kind": item["kind"], "name": item["name"], "scheduled_time": scheduled_time})
            return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except (ValueError, TypeError) as exc: return api_error(str(exc) or "Revisa los datos del identificador.")


@app.put("/api/sponsor-ids/<int:item_id>")
def update_sponsor_id(item_id: int):
    denied = require_api_role("admin")
    if denied: return denied
    data = request.get_json(silent=True) or {}
    try:
        catalog_id = int(data.get("catalog_id"))
        scheduled_time = valid_time(data.get("scheduled_time", ""), "hora deseada")
        with db_session() as db:
            row = db.execute("SELECT * FROM sponsor_ids WHERE id = ?", (item_id,)).fetchone()
            if not row: return api_error("No se encontró el identificador.", 404)
            if row["actual_time"]: return api_error("No se puede modificar un identificador ya registrado.", 409)
            item = db.execute("SELECT * FROM sponsor_id_catalog WHERE id = ? AND active = 1", (catalog_id,)).fetchone()
            if not item or item["kind"] != row["kind"]: return api_error("Selecciona un elemento activo del catálogo del mismo tipo.")
            before = {"catalog_id": row["catalog_id"], "name": row["name"], "scheduled_time": row["scheduled_time"]}
            after = {"catalog_id": catalog_id, "name": item["name"], "scheduled_time": scheduled_time}
            db.execute("UPDATE sponsor_ids SET catalog_id = ?, name = ?, description = ?, scheduled_time = ? WHERE id = ?", (catalog_id, item["name"], item["description"], scheduled_time, item_id))
            if before != after: audit_action(db, "update", "sponsor_id", item_id, row["kind"] + ": " + item["name"], before=before, after=after)
        return jsonify({"ok": True})
    except (ValueError, TypeError) as exc: return api_error(str(exc) or "Revisa los datos del identificador.")


@app.delete("/api/sponsor-ids/<int:item_id>")
def delete_sponsor_id(item_id: int):
    denied = require_api_role("admin")
    if denied: return denied
    with db_session() as db:
        row = db.execute("SELECT * FROM sponsor_ids WHERE id = ?", (item_id,)).fetchone()
        if not row: return api_error("No se encontró el identificador.", 404)
        if row["actual_time"]: return api_error("No se puede eliminar un identificador ya registrado.", 409)
        audit_action(db, "delete", "sponsor_id", item_id, row["kind"] + ": " + row["name"], before=dict(row))
        db.execute("DELETE FROM sponsor_ids WHERE id = ?", (item_id,))
    return jsonify({"ok": True})


@app.post("/api/spots")
def create_spot():
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        break_id = int(data.get("break_id"))
        catalog_id = int(data.get("catalog_id"))
        color = str(data.get("color") or "default")
        allowed_colors = {"default", "blue", "green", "yellow", "orange", "red", "purple"}
        if color not in allowed_colors:
            return api_error("El color seleccionado no es válido.")
        with db_session() as db:
            catalog_item = db.execute(
                "SELECT name, client, client_type, duration_sec, content_rating, requires_curtain FROM spot_catalog WHERE id = ? AND active = 1", (catalog_id,)
            ).fetchone()
            if not catalog_item:
                return api_error("Selecciona un spot válido del catálogo.")
            item = db.execute("SELECT id FROM breaks WHERE id = ?", (break_id,)).fetchone()
            if not item:
                return api_error("No se encontró el corte seleccionado.", 404)
            order = db.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM spots WHERE break_id = ?", (break_id,)
            ).fetchone()[0]
            cur = db.execute(
                "INSERT INTO spots (break_id, name, client, client_type, duration_sec, sort_order, created_at, catalog_id, color, content_rating, requires_curtain) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (break_id, catalog_item["name"], catalog_item["client"], catalog_item["client_type"], catalog_item["duration_sec"], order, timestamp_now(), catalog_id, color, catalog_item["content_rating"], catalog_item["requires_curtain"]),
            )
            parent = db.execute(
                "SELECT b.name AS break_name, p.title AS program_title, p.air_date "
                "FROM breaks b JOIN programs p ON p.id = b.program_id WHERE b.id = ?", (break_id,)
            ).fetchone()
            audit_action(db, "create", "spot", cur.lastrowid, catalog_item["name"],
                         after={"break_id": break_id, "break": parent["break_name"],
                                "program": parent["program_title"], "air_date": parent["air_date"],
                                "name": catalog_item["name"], "client": catalog_item["client"],
                                "client_type": catalog_item["client_type"], "duration_sec": catalog_item["duration_sec"],
                                "content_rating": catalog_item["content_rating"], "requires_curtain": bool(catalog_item["requires_curtain"]),
                                "catalog_id": catalog_id, "color": color})
            return jsonify({"ok": True, "id": cur.lastrowid}), 201
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Selecciona un corte y un spot válidos.")

@app.post("/api/programs/<int:program_id>/spots/bulk")
def create_spots_for_program(program_id: int):
    """Agrega una misma pieza del catálogo a varios cortes del mismo programa."""
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        catalog_id = int(data.get("catalog_id"))
        break_ids = data.get("break_ids")
        color = str(data.get("color") or "default")
        allowed_colors = {"default", "blue", "green", "yellow", "orange", "red", "purple"}
        if color not in allowed_colors:
            return api_error("El color seleccionado no es válido.")
        if not isinstance(break_ids, list) or not break_ids:
            return api_error("Selecciona al menos un corte.")
        if not all(isinstance(value, int) and not isinstance(value, bool) for value in break_ids):
            return api_error("La selección de cortes no es válida.")
        if len(break_ids) != len(set(break_ids)):
            return api_error("Hay cortes repetidos en la selección.")
        with db_session() as db:
            program = db.execute("SELECT id, title, air_date FROM programs WHERE id = ?", (program_id,)).fetchone()
            if not program:
                return api_error("No se encontró el programa.", 404)
            catalog_item = db.execute(
                "SELECT name, client, client_type, duration_sec, content_rating, requires_curtain FROM spot_catalog WHERE id = ? AND active = 1",
                (catalog_id,),
            ).fetchone()
            if not catalog_item:
                return api_error("Selecciona un spot válido del catálogo.")
            placeholders = ",".join("?" for _ in break_ids)
            selected = db.execute(
                f"SELECT id, name FROM breaks WHERE program_id = ? AND id IN ({placeholders}) ORDER BY sort_order, id",
                [program_id, *break_ids],
            ).fetchall()
            if len(selected) != len(break_ids):
                return api_error("Todos los cortes seleccionados deben pertenecer a este programa.")
            created = []
            for br in selected:
                order = db.execute(
                    "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM spots WHERE break_id = ?", (br["id"],)
                ).fetchone()[0]
                cur = db.execute(
                    "INSERT INTO spots (break_id, name, client, client_type, duration_sec, sort_order, created_at, catalog_id, color, content_rating, requires_curtain) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (br["id"], catalog_item["name"], catalog_item["client"], catalog_item["client_type"],
                     catalog_item["duration_sec"], order, timestamp_now(), catalog_id, color, catalog_item["content_rating"], catalog_item["requires_curtain"]),
                )
                audit_action(
                    db, "create", "spot", cur.lastrowid, catalog_item["name"],
                    after={"break_id": br["id"], "break": br["name"], "program": program["title"],
                           "air_date": program["air_date"], "name": catalog_item["name"],
                           "client": catalog_item["client"], "client_type": catalog_item["client_type"],
                           "duration_sec": catalog_item["duration_sec"], "catalog_id": catalog_id,
                           "content_rating": catalog_item["content_rating"], "requires_curtain": bool(catalog_item["requires_curtain"]),
                           "color": color, "bulk_added": True},
                )
                created.append({"id": cur.lastrowid, "break_id": br["id"], "break": br["name"]})
        return jsonify({"ok": True, "created": created, "count": len(created)}), 201
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Revisa el spot y los cortes seleccionados.")


@app.put("/api/spots/<int:item_id>")
def update_spot(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        catalog_id = int(data.get("catalog_id"))
        color = str(data.get("color") or "default")
        allowed_colors = {"default", "blue", "green", "yellow", "orange", "red", "purple"}
        if color not in allowed_colors:
            return api_error("El color seleccionado no es válido.")
        with db_session() as db:
            catalog_item = db.execute(
                "SELECT name, client, client_type, duration_sec, content_rating, requires_curtain FROM spot_catalog WHERE id = ? AND active = 1", (catalog_id,)
            ).fetchone()
            if not catalog_item:
                return api_error("Selecciona un spot válido del catálogo.")
            target = db.execute(
                "SELECT s.id, s.break_id, s.name, s.client, s.client_type, s.duration_sec, s.catalog_id, s.color, s.content_rating, s.requires_curtain, "
                "b.name AS break_name, p.title AS program_title, p.air_date "
                "FROM spots s JOIN breaks b ON b.id = s.break_id JOIN programs p ON p.id = b.program_id "
                "WHERE s.id = ?", (item_id,)
            ).fetchone()
            if not target:
                return api_error("No se encontró el spot.", 404)
            before = row_snapshot(target, ("break_id", "name", "client", "client_type", "duration_sec", "catalog_id", "color", "content_rating", "requires_curtain", "break_name", "program_title", "air_date"))
            after = {**before, "name": catalog_item["name"], "client": catalog_item["client"], "client_type": catalog_item["client_type"],
                     "duration_sec": catalog_item["duration_sec"], "catalog_id": catalog_id, "color": color, "content_rating": catalog_item["content_rating"], "requires_curtain": catalog_item["requires_curtain"]}
            db.execute(
                "UPDATE spots SET name = ?, client = ?, client_type = ?, duration_sec = ?, catalog_id = ?, color = ?, content_rating = ?, requires_curtain = ? WHERE id = ?",
                (catalog_item["name"], catalog_item["client"], catalog_item["client_type"], catalog_item["duration_sec"], catalog_id, color, catalog_item["content_rating"], catalog_item["requires_curtain"], item_id),
            )
            if before != after:
                audit_action(db, "update", "spot", item_id, catalog_item["name"], before=before, after=after)
        return jsonify({"ok": True})
    except (ValueError, TypeError) as exc:
        return api_error(str(exc) or "Selecciona un spot del catálogo.")

@app.post("/api/breaks/<int:break_id>/spots/order")
def reorder_break_spots(break_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    spot_ids = data.get("spot_ids")
    if not isinstance(spot_ids, list) or not all(isinstance(value, int) and not isinstance(value, bool) for value in spot_ids):
        return api_error("La lista de posiciones enviada no es válida.")
    if len(spot_ids) != len(set(spot_ids)):
        return api_error("La lista contiene spots repetidos.")
    with db_session() as db:
        parent = db.execute(
            "SELECT b.id, b.name AS break_name, p.title AS program_title, p.air_date "
            "FROM breaks b JOIN programs p ON p.id = b.program_id WHERE b.id = ?", (break_id,)
        ).fetchone()
        if not parent:
            return api_error("No se encontró el corte.", 404)
        current = db.execute(
            "SELECT id, name, sort_order FROM spots WHERE break_id = ? ORDER BY sort_order, id", (break_id,)
        ).fetchall()
        current_ids = [row["id"] for row in current]
        if len(spot_ids) != len(current_ids) or set(spot_ids) != set(current_ids):
            return api_error("La lista debe contener todos los spots de este corte, sin moverlos a otro corte.")
        before = [{"id": row["id"], "name": row["name"], "position": index + 1}
                  for index, row in enumerate(current)]
        by_id = {row["id"]: row["name"] for row in current}
        for position, spot_id in enumerate(spot_ids, start=1):
            db.execute("UPDATE spots SET sort_order = ? WHERE id = ? AND break_id = ?",
                       (position, spot_id, break_id))
        after = [{"id": spot_id, "name": by_id[spot_id], "position": index + 1}
                 for index, spot_id in enumerate(spot_ids)]
        if before != after:
            audit_action(db, "reorder", "break", break_id, parent["break_name"],
                         before={"program": parent["program_title"], "air_date": parent["air_date"], "spots": before},
                         after={"program": parent["program_title"], "air_date": parent["air_date"], "spots": after})
    return jsonify({"ok": True})


@app.post("/api/record")
def record_event():
    denied = require_api_role("operator")
    if denied:
        return denied
    user = session_user()
    if not user or user["role"] != "operator":
        return api_error("Inicia sesión con una cuenta de operador.", 403)
    data = request.get_json(silent=True) or {}
    event_type = str(data.get("event_type") or "")
    try:
        target_id = int(data.get("target_id"))
    except (TypeError, ValueError) as exc:
        return api_error(str(exc) or "El registro seleccionado no es válido.")
    if event_type not in {"program_start", "program_end", "break_start", "mention_start", "sponsor_id_start"}:
        return api_error("Tipo de registro no válido.")

    now = timestamp_now()
    column = {"program_start": "actual_start", "program_end": "actual_end", "break_start": "actual_start", "mention_start": "actual_time", "sponsor_id_start": "actual_time"}[event_type]
    table = "sponsor_ids" if event_type == "sponsor_id_start" else ("mentions" if event_type == "mention_start" else ("breaks" if event_type == "break_start" else "programs"))
    label = {"program_start": "Entrada de programa", "program_end": "Fin de programa", "break_start": "Entrada de corte", "mention_start": "Entrada de mención", "sponsor_id_start": "Registro PRESENTA/PRESENTÓ"}[event_type]
    try:
        with db_session() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (target_id,)).fetchone()
            if not row:
                db.rollback()
                return api_error("No se encontró el elemento seleccionado.", 404)
            if event_type in {"mention_start", "sponsor_id_start"}:
                parent_program = db.execute(
                    "SELECT actual_start, actual_end FROM programs WHERE id = ?", (row["program_id"],)
                ).fetchone()
                if not parent_program or not parent_program["actual_start"] or parent_program["actual_end"]:
                    db.rollback()
                    return api_error("La mención solo puede registrarse mientras el programa está en transmisión.", 409)
            if row[column]:
                db.rollback()
                return api_error(f"Este registro ya tiene hora real: {row[column]}.", 409)
            if event_type == "program_end":
                if not row["actual_start"]:
                    db.rollback()
                    return api_error("Primero registra la entrada del programa.", 409)
                pending_breaks = db.execute(
                    "SELECT COUNT(*) FROM breaks WHERE program_id = ? AND actual_start IS NULL",
                    (target_id,),
                ).fetchone()[0]
                pending_mentions = db.execute(
                    "SELECT COUNT(*) FROM mentions WHERE program_id = ? AND actual_time IS NULL",
                    (target_id,),
                ).fetchone()[0]
                pending_sponsor_ids = db.execute(
                    "SELECT COUNT(*) FROM sponsor_ids WHERE program_id = ? AND actual_time IS NULL",
                    (target_id,),
                ).fetchone()[0]
                if pending_breaks or pending_mentions or pending_sponsor_ids:
                    db.rollback()
                    return api_error(
                        f"No puedes finalizar el programa: faltan {pending_breaks} corte(s), {pending_mentions} mención(es) y {pending_sponsor_ids} PRESENTA/PRESENTÓ por registrar.",
                        409,
                    )
            db.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (now, target_id))
            db.execute(
                "INSERT INTO event_log (event_type, target_id, occurred_at, operator, detail, user_id) VALUES (?, ?, ?, ?, ?, ?)",
                (event_type, target_id, now, user["display_name"], label, user["id"]),
            )
            entity_label = row["title"] if table == "programs" else row["name"]
            before = {column: None}
            after = {column: now}
            entity_type = "program" if table == "programs" else ("mention" if table == "mentions" else ("sponsor_id" if table == "sponsor_ids" else "break"))
            audit_action(db, "record", entity_type, target_id, entity_label,
                         before=before, after=after, actor=user)
            db.commit()
        return jsonify({"ok": True, "recorded_at": now, "message": f"{label} registrada."})
    except sqlite3.Error:
        return api_error("No fue posible guardar el registro. Intenta nuevamente.", 500)


@app.delete("/api/programs/<int:item_id>")
def delete_program(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        target = db.execute("SELECT id, air_date, title, scheduled_start, scheduled_end FROM programs WHERE id = ?", (item_id,)).fetchone()
        if not target:
            return api_error("No se encontró el programa.", 404)
        break_rows = db.execute(
            "SELECT id, name, scheduled_time, actual_start FROM breaks WHERE program_id = ? ORDER BY sort_order, id",
            (item_id,),
        ).fetchall()
        nested_breaks = []
        for break_row in break_rows:
            child_spots = db.execute(
                "SELECT id, name, client, client_type, duration_sec, catalog_id FROM spots WHERE break_id = ? ORDER BY sort_order, id",
                (break_row["id"],),
            ).fetchall()
            nested_breaks.append({**dict(break_row), "spots": [dict(spot) for spot in child_spots]})
        before = {"program": dict(target), "breaks": nested_breaks}
        audit_action(db, "delete", "program", item_id, target["title"], before=before)
        db.execute("DELETE FROM programs WHERE id = ?", (item_id,))
    return jsonify({"ok": True})


@app.delete("/api/breaks/<int:item_id>")
def delete_break(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        target = db.execute(
            "SELECT b.id, b.program_id, b.name, b.scheduled_time, p.title AS program_title, p.air_date "
            "FROM breaks b JOIN programs p ON p.id = b.program_id WHERE b.id = ?", (item_id,)
        ).fetchone()
        if not target:
            return api_error("No se encontró el corte.", 404)
        child_spots = db.execute(
            "SELECT id, name, client, duration_sec, catalog_id FROM spots WHERE break_id = ? ORDER BY sort_order, id",
            (item_id,),
        ).fetchall()
        before = {"break": dict(target), "spots": [dict(spot) for spot in child_spots]}
        audit_action(db, "delete", "break", item_id, target["name"], before=before)
        db.execute("DELETE FROM breaks WHERE id = ?", (item_id,))
    return jsonify({"ok": True})


@app.delete("/api/spots/<int:item_id>")
def delete_spot(item_id: int):
    denied = require_api_role("admin")
    if denied:
        return denied
    with db_session() as db:
        target = db.execute(
            "SELECT s.id, s.name, s.client, s.client_type, s.duration_sec, s.catalog_id, s.color, s.break_id, "
            "b.name AS break_name, p.title AS program_title, p.air_date "
            "FROM spots s JOIN breaks b ON b.id = s.break_id JOIN programs p ON p.id = b.program_id "
            "WHERE s.id = ?", (item_id,)
        ).fetchone()
        if not target:
            return api_error("No se encontró el spot.", 404)
        audit_action(db, "delete", "spot", item_id, target["name"], before=dict(target))
        db.execute("DELETE FROM spots WHERE id = ?", (item_id,))
    return jsonify({"ok": True})


@app.get("/api/audit")
def get_audit_log():
    denied = require_api_role("admin")
    if denied:
        return denied

    try:
        limit = int(request.args.get("limit", "250"))
    except ValueError:
        limit = 250
    limit = max(1, min(limit, 1000))
    query = (request.args.get("q") or "").strip()[:120]
    date_from = (request.args.get("from") or "").strip()
    date_to = (request.args.get("to") or "").strip()

    clauses = []
    params: list[Any] = []
    if date_from:
        try:
            date_from = valid_date(date_from)
        except ValueError as exc:
            return api_error(str(exc))
        clauses.append("date(occurred_at) >= date(?)")
        params.append(date_from)
    if date_to:
        try:
            date_to = valid_date(date_to)
        except ValueError as exc:
            return api_error(str(exc))
        clauses.append("date(occurred_at) <= date(?)")
        params.append(date_to)
    if query:
        like = f"%{query}%"
        clauses.append("(actor_username LIKE ? OR actor_display_name LIKE ? OR action LIKE ? OR entity_type LIKE ? OR entity_label LIKE ? OR before_json LIKE ? OR after_json LIKE ?)")
        params.extend([like] * 7)

    where_sql = " WHERE " + " AND ".join(clauses) if clauses else ""
    with db_session() as db:
        rows = db.execute(
            "SELECT id, occurred_at, actor_username, actor_display_name, actor_role, action, "
            "entity_type, entity_id, entity_label, before_json, after_json, ip_address "
            f"FROM audit_log{where_sql} ORDER BY id DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
    entries = []
    for row in rows:
        item = dict(row)
        for key in ("before_json", "after_json"):
            raw = item[key]
            try:
                item[key] = json.loads(raw) if raw else None
            except (TypeError, json.JSONDecodeError):
                item[key] = None
        entries.append(item)
    return jsonify({"ok": True, "entries": entries, "count": len(entries), "limit": limit})


@app.get("/api/export.csv")
def export_csv():
    denied = require_api_role("admin")
    if denied:
        return denied
    try:
        air_date = valid_date(request.args.get("date"))
    except ValueError as exc:
        return api_error(str(exc))
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Fecha", "Programa", "Inicio programado", "Fin programado", "Inicio real", "Fin real",
        "Corte", "Horario deseado", "Entrada real del corte", "Spot", "Cliente", "Tipo de cliente", "Duración (segundos)"
    ])
    with db_session() as db:
        programs = db.execute(
            "SELECT * FROM programs WHERE air_date = ? ORDER BY scheduled_start, sort_order, id", (air_date,)
        ).fetchall()
        for program in programs:
            breaks = db.execute(
                "SELECT * FROM breaks WHERE program_id = ? ORDER BY scheduled_time, sort_order, id", (program["id"],)
            ).fetchall()
            if not breaks:
                writer.writerow([air_date, program["title"], program["scheduled_start"], program["scheduled_end"],
                                 program["actual_start"] or "", program["actual_end"] or "", "", "", "", "", "", "", ""])
            for br in breaks:
                spots = db.execute("SELECT * FROM spots WHERE break_id = ? ORDER BY sort_order, id", (br["id"],)).fetchall()
                common = [air_date, program["title"], program["scheduled_start"], program["scheduled_end"],
                          program["actual_start"] or "", program["actual_end"] or "", br["name"],
                          br["scheduled_time"], br["actual_start"] or ""]
                if spots:
                    for spot in spots:
                        writer.writerow(common + [spot["name"], spot["client"], spot["client_type"], spot["duration_sec"]])
                else:
                    writer.writerow(common + ["", "", ""])
    response = make_response("\ufeff" + output.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = f"attachment; filename=continuidad_{air_date}.csv"
    return response


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
