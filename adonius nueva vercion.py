# app.py
# World Jewerly — Sistema modular (Dashboard, Clientes, Empeños, Pagos, Caja, Reportes, Config, Inventario, Ventas)
# Compatible con PyInstaller (guarda DB y uploads fuera del exe), abre navegador.

# -*- coding: utf-8 -*-

from __future__ import annotations
from flask import Flask, request, redirect, url_for, Response, render_template_string, send_from_directory, session
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, date
import csv
import io
import os
import sys
import smtplib
import ssl
import secrets
from email.mime.text import MIMEText
from pathlib import Path
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import threading, time, webbrowser
from functools import wraps
from urllib.parse import quote_plus
# ==============================
# UI GLOBAL — iPHONE + GLASS MODE
# ==============================



GLOBAL_IOS_STYLE = """
<style>
body {
  background: linear-gradient(180deg, #0b0b0b, #111);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto;
  font-size: 15px;
}

.glass {
  background: rgba(20,20,20,0.55);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border: 1px solid rgba(255,255,255,0.08);
  box-shadow: 0 10px 30px rgba(0,0,0,0.45);
}

button, a.btn, .btn {
  min-height: 48px;
  padding: 12px 18px;
  border-radius: 14px;
  font-size: 16px;
  font-weight: 700;
}

.gold-gradient {
  background: linear-gradient(135deg, #facc15, #f59e0b);
  color: #000;
}

input, select, textarea {
  min-height: 48px;
  border-radius: 14px;
  font-size: 16px;
}

.empeno-ficha {
  background: rgba(0,0,0,0.35);
  border-radius: 18px;
  padding: 14px;
  margin-bottom: 12px;
}

.ficha-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 12px;
}

.ficha-actions a {
  flex: 1 1 45%;
  text-align: center;
  border-radius: 14px;
  padding: 10px;
  border: 1px solid rgba(255,255,255,0.15);
  color: #facc15;
  font-weight: 700;
}

@media (max-width: 768px) {
  table { display: block; }
  thead { display: none; }
  tr {
    display: block;
    margin-bottom: 12px;
    border-radius: 18px;
    background: rgba(0,0,0,0.35);
    padding: 10px;
  }
  td {
    display: block;
    padding: 6px 0;
  }
}
</style>
"""


APP_BRAND = "World Jewerly"

# ===== Rutas para .exe / desarrollo =====
BASE_PATH = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APPDATA_DIR = Path.home() / "WorldJewerlyData"
APPDATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = str(APPDATA_DIR / "empenos.db")
STATIC_DIR = str(BASE_PATH / "static")
UPLOAD_DIR = APPDATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
app.config['UPLOAD_FOLDER'] = str(UPLOAD_DIR)
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024  # 10 MB
app.secret_key = "cambia-esta-clave-secreta-por-una-larga-y-unica"  # IMPORTANTE: cámbiala en producción

# ===== Esquema =====
SCHEMA = """
CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,

    item_name TEXT NOT NULL,
    weight_grams REAL NOT NULL,

    customer_name TEXT DEFAULT '',
    customer_id TEXT DEFAULT '',

    phone TEXT NOT NULL,

    amount REAL NOT NULL,
    interest_rate REAL NOT NULL,
    due_date TEXT NOT NULL,

    photo_path TEXT DEFAULT '',
    id_front_path TEXT DEFAULT '',
    id_back_path TEXT DEFAULT '',
    signature_path TEXT DEFAULT '',

    status TEXT NOT NULL DEFAULT 'ACTIVO',
    redeemed_at TEXT
);

CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    document TEXT NOT NULL,
    phone TEXT,
    address TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    loan_id INTEGER NOT NULL,
    paid_at TEXT NOT NULL,
    amount REAL NOT NULL,
    type TEXT NOT NULL,
    notes TEXT,
    FOREIGN KEY(loan_id) REFERENCES loans(id)
);

CREATE TABLE IF NOT EXISTS cash_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    when_at TEXT NOT NULL,
    concept TEXT NOT NULL,
    amount REAL NOT NULL,
    ref TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_desc TEXT NOT NULL,
    price REAL NOT NULL,
    sold_at TEXT,
    status TEXT NOT NULL DEFAULT 'EN_VENTA'
);

CREATE TABLE IF NOT EXISTS inventory_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_desc TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PERDIDO',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    pass_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS password_resets (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id)
);
"""

def get_db():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c

# Inicializa DB y semillas
with closing(get_db()) as conn:
    conn.executescript(SCHEMA)
    # settings por defecto
    defaults = {
        "default_interest_rate": "20",
        "default_term_days": "90",
        "recovery_email": "jdm299102@gmail.com",
        "smtp_host": "",
        "smtp_port": "587",
        "smtp_user": "",
        "smtp_pass": "",
        "renew_days": "30"
    }
    for k,v in defaults.items():
        if not conn.execute("SELECT 1 FROM settings WHERE key=?", (k,)).fetchone():
            conn.execute("INSERT INTO settings(key,value) VALUES(?,?)", (k,v))
    # usuario admin por defecto
    if not conn.execute("SELECT 1 FROM users").fetchone():
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT INTO users(username, pass_hash, role, created_at) VALUES(?,?,?,?)",
            ("admin", generate_password_hash("admin123"), "admin", now)
        )
    conn.commit()

def set_setting(key, value):
    with closing(get_db()) as conn:
        conn.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
        conn.commit()

def get_setting(key, default=None):
    with closing(get_db()) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return (row["value"] if row else default)

# ===== Email helper =====
def send_email(to_email:str, subject:str, html_body:str) -> bool:
    host = get_setting("smtp_host","")
    port = int(get_setting("smtp_port","587") or 587)
    user = get_setting("smtp_user","")
    pwd  = get_setting("smtp_pass","")
    msg = MIMEText(html_body, "html", "utf-8")
    msg["Subject"] = subject
    msg["From"] = user or "no-reply@localhost"
    msg["To"] = to_email
    if host and user and pwd:
        try:
            ctx = ssl.create_default_context()
            with smtplib.SMTP(host, port, timeout=10) as s:
                s.starttls(context=ctx)
                s.login(user, pwd)
                s.send_message(msg)
            return True
        except Exception as e:
            print("== ERROR SMTP ==>", e)
            print("== CONTENIDO DEL CORREO (fallback) ==>\n", html_body)
            return False
    else:
        # Fallback: imprime en consola
        print("== SMTP NO CONFIGURADO. MOSTRANDO CORREO EN CONSOLA ==")
        print("Para:", to_email)
        print("Asunto:", subject)
        print(html_body)
        return False

# ====== Auth helpers ======
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        return f(*args, **kwargs)  # 🔓 acceso libre temporal
    return decorated


# ======= Páginas de autenticación =======
LOGIN_TPL = """
<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{{ brand }} - Iniciar sesión</title>
<script src="https://cdn.tailwindcss.com"></script>
<style>.glass{background:rgba(255,255,255,.08);backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,.12);}</style>
</head>
<body class="min-h-screen flex items-center justify-center bg-stone-900 text-stone-100">
  <div class="w-full max-w-sm glass p-6 rounded-2xl">
    <div class="text-center mb-4">
      <div class="text-4xl">💎</div>
      <h1 class="text-2xl font-extrabold mt-1">{{ brand }}</h1>
      <p class="text-sm text-yellow-200/70 mt-1">Inicia sesión para continuar</p>
    </div>
    {% if msg %}<div class="mb-3 p-2 bg-emerald-900/40 border border-emerald-700 rounded">{{ msg }}</div>{% endif %}
    {% if error %}<div class="mb-3 p-2 bg-red-900/40 border border-red-700 rounded">{{ error }}</div>{% endif %}
    <form method="post" class="space-y-3">
      <input name="username" placeholder="Usuario" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
      <input name="password" type="password" placeholder="Contraseña" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
      <button class="w-full bg-yellow-400 text-stone-900 font-semibold px-4 py-2 rounded-xl">Entrar</button>
    </form>
    <div class="text-center mt-3">
      <a class="text-yellow-300 underline" href="{{ url_for('recover') }}">¿Olvidaste usuario o contraseña?</a>
    </div>
  </div>
</body>
</html>
"""
@app.route("/uploads/legal/<path:filename>")
def legal_uploads(filename):
    return send_from_directory("uploads/legal", filename)


@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        u = request.form.get("username","").strip()
        p = request.form.get("password","")
        with closing(get_db()) as conn:
            row = conn.execute("SELECT * FROM users WHERE username=?", (u,)).fetchone()
        if row and check_password_hash(row["pass_hash"], p):
            session["uid"] = row["id"]
            session["username"] = row["username"]
            return redirect(request.args.get("next") or url_for("dashboard"))
        else:
            return render_template_string(LOGIN_TPL, brand=APP_BRAND, error="Usuario o contraseña inválidos", msg=None)
    return render_template_string(LOGIN_TPL, brand=APP_BRAND, error=None, msg=request.args.get("msg"))

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ===== Recuperación de acceso =====
RECOVER_TPL = """
<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{{ brand }} — Recuperar acceso</title>
<script src="https://cdn.tailwindcss.com"></script>
<style>.glass{background:rgba(255,255,255,.08);backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,.12);}</style>
</head>
<body class="min-h-screen flex items-center justify-center bg-stone-900 text-stone-100">
  <div class="w-full max-w-lg glass p-6 rounded-2xl">
    <h1 class="text-xl font-bold text-yellow-300 mb-3">Recuperar acceso</h1>
    <p class="text-sm text-yellow-200/80 mb-3">Se enviará un correo con tus usuarios y enlaces para restablecer la contraseña a <b>{{ email }}</b>.</p>
    {% if msg %}<div class="mb-3 p-2 bg-emerald-900/40 border border-emerald-700 rounded">{{ msg }}</div>{% endif %}
    {% if error %}<div class="mb-3 p-2 bg-red-900/40 border border-red-700 rounded">{{ error }}</div>{% endif %}
    <form method="post" class="space-y-3">
      <button class="bg-yellow-400 text-stone-900 font-semibold px-4 py-2 rounded-xl">Enviar correo de recuperación</button>
      <a href="{{ url_for('login') }}" class="px-4 py-2 rounded-xl border border-yellow-200/30">Volver</a>
    </form>
  </div>
</body>
</html>
"""

@app.route("/recover", methods=["GET","POST"])
def recover():
    email = get_setting("recovery_email", "jdm299102@gmail.com")
    if request.method == "POST":
        with closing(get_db()) as conn:
            users = conn.execute("SELECT id,username FROM users ORDER BY id").fetchall()
            if not users:
                return render_template_string(RECOVER_TPL, brand=APP_BRAND, email=email, msg=None, error="No hay usuarios registrados.")
            lines = []
            base_url = request.host_url.rstrip("/")
            for u in users:
                token = secrets.token_urlsafe(24)
                now = datetime.now()
                exp = now + timedelta(hours=1)
                conn.execute("INSERT OR REPLACE INTO password_resets(token,user_id,expires_at,created_at) VALUES (?,?,?,?)",
                             (token, u["id"], exp.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")))
                link = f"{base_url}{url_for('reset')}?token={token}&u={u['username']}"
                lines.append(f"<li><b>{u['username']}</b>: <a href='{link}' target='_blank'>{link}</a> (expira en 1 hora)</li>")
            conn.commit()
        html = f"""
        <h2>Recuperación de acceso — {APP_BRAND}</h2>
        <p>Usuarios encontrados:</p>
        <ul>{''.join(lines)}</ul>
        <p>Si no solicitaste este correo, ignóralo.</p>
        """
        ok = send_email(email, f"Recuperación — {APP_BRAND}", html)
        msg = "Correo enviado. Revisa tu bandeja (o consola si SMTP no está configurado)."
        if not ok:
            msg += " (SMTP no configurado: se imprimió el contenido en la consola.)"
        return render_template_string(RECOVER_TPL, brand=APP_BRAND, email=email, msg=msg, error=None)
    return render_template_string(RECOVER_TPL, brand=APP_BRAND, email=email, msg=None, error=None)

RESET_TPL = """
<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{{ brand }} — Restablecer contraseña</title>
<script src="https://cdn.tailwindcss.com"></script>
<!-- ===== PWA FULL SCREEN ===== -->
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="{{ brand }}">

<link rel="apple-touch-icon" href="{{ url_for('static', filename='icon-192.png') }}">
<link rel="manifest" href="{{ url_for('static', filename='manifest.json') }}">

<meta name="theme-color" content="#000000">

<style>.glass{background:rgba(255,255,255,.08);backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,.12);}</style>
</head>
<body class="min-h-screen flex items-center justify-center bg-stone-900 text-stone-100">
  <div class="w-full max-w-sm glass p-6 rounded-2xl">
    <h1 class="text-xl font-bold text-yellow-300 mb-3">Restablecer contraseña</h1>
    <p class="text-sm text-yellow-200/80 mb-3">Usuario: <b>{{ username }}</b></p>
    {% if error %}<div class="mb-3 p-2 bg-red-900/40 border border-red-700 rounded">{{ error }}</div>{% endif %}
    <form method="post" class="space-y-3">
      <input type="hidden" name="token" value="{{ token }}"/>
      <input type="hidden" name="u" value="{{ username }}"/>
      <input name="password" type="password" placeholder="Nueva contraseña" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
      <input name="password2" type="password" placeholder="Repetir contraseña" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
      <button class="w-full bg-yellow-400 text-stone-900 font-semibold px-4 py-2 rounded-xl">Guardar</button>
    </form>
  </div>
</body>
</html>
"""

@app.route("/reset", methods=["GET","POST"])
def reset():
    if request.method == "GET":
        token = request.args.get("token","")
        username = request.args.get("u","")
        if not token or not username:
            return "Link inválido", 400
        with closing(get_db()) as conn:
            u = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
            t = conn.execute("SELECT * FROM password_resets WHERE token=? AND user_id=?", (token, u["id"] if u else -1)).fetchone()
        if not u or not t:
            return "Token inválido", 400
        if datetime.strptime(t["expires_at"], "%Y-%m-%d %H:%M:%S") < datetime.now():
            return "Token expirado", 400
        return render_template_string(RESET_TPL, brand=APP_BRAND, token=token, username=username, error=None)
    # POST
    token = request.form.get("token","")
    username = request.form.get("u","")
    p1 = request.form.get("password","")
    p2 = request.form.get("password2","")
    if not token or not username or not p1 or p1!=p2:
        return render_template_string(RESET_TPL, brand=APP_BRAND, token=token, username=username, error="Datos inválidos o contraseñas no coinciden")
    with closing(get_db()) as conn:
        u = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        t = conn.execute("SELECT * FROM password_resets WHERE token=? AND user_id=?", (token, u["id"] if u else -1)).fetchone()
        if not u or not t:
            return render_template_string(RESET_TPL, brand=APP_BRAND, token=token, username=username, error="Token inválido")
        if datetime.strptime(t["expires_at"], "%Y-%m-%d %H:%M:%S") < datetime.now():
            return render_template_string(RESET_TPL, brand=APP_BRAND, token=token, username=username, error="Token expirado")
        with conn:
            conn.execute("UPDATE users SET pass_hash=? WHERE id=?", (generate_password_hash(p1), u["id"]))
            conn.execute("DELETE FROM password_resets WHERE token=?", (token,))
    return redirect(url_for("login", msg="Contraseña actualizada. Inicia sesión."))

# ====== PLANTILLA BASE ======

BASE_SHELL = """
<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1"/>
<title>{{ brand }} — {{ title or '' }}</title>

<script src="https://cdn.tailwindcss.com"></script>

<style>
/* ================= DATE PICKER FIX (iPhone / Android) ================= */
input[type="date"]{
  background-color: rgba(255,255,255,0.95) !important;
  color: #111827 !important;
  border-radius: 12px;
  padding: 10px 12px;
  font-weight: 600;
}

input[type="date"]::-webkit-calendar-picker-indicator{
  filter: invert(0);
  cursor: pointer;
}

input[type="date"]:focus{
  outline: none;
  box-shadow: 0 0 0 3px rgba(250,204,21,.35);
}

/* ===================== iPHONE BANK APP ===================== */
:root{
  --gold:#facc15;
  --gold-dark:#d97706;
  --bg:#020617;
  --glass:rgba(255,255,255,.08);
}

html,body{
  background:
    radial-gradient(1200px 600px at 10% -10%, #1e293b 0%, transparent 60%),
    radial-gradient(900px 500px at 90% 10%, #0f172a 0%, transparent 60%),
    linear-gradient(180deg,#020617,#000);
  color:#e5e7eb;
  -webkit-font-smoothing:antialiased;
}

/* ===================== HEADER ===================== */
header{
  background:linear-gradient(135deg,#facc15,#f59e0b);
  box-shadow:0 20px 40px rgba(0,0,0,.45);
}

.app-logo{
  height:56px;width:56px;
  border-radius:18px;
  background:#020617;
  display:flex;
  align-items:center;
  justify-content:center;
  font-size:28px;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.15);
}

/* ===================== NAV ===================== */
.nav a{
  padding:10px 16px;
  border-radius:16px;
  font-weight:700;
  font-size:15px;
  transition:.25s;
}

.nav a.active,
.nav a:hover{
  background:rgba(0,0,0,.25);
  color:#fff;
}

/* ===================== GLASS ===================== */
.glass{
  background:linear-gradient(
    180deg,
    rgba(255,255,255,.12),
    rgba(255,255,255,.03)
  );
  backdrop-filter:blur(18px);
  border-radius:22px;
  border:1px solid rgba(255,255,255,.12);
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,.1),
    0 30px 60px rgba(0,0,0,.55);
}

/* ===================== METRIC CARDS ===================== */
.metric{
  transition:.25s;
}
.metric:hover{
  transform:translateY(-4px) scale(1.01);
}

/* ===================== BUTTONS ===================== */
button,.btn{
  border-radius:18px;
  padding:14px 18px;
  font-weight:800;
  transition:.25s;
}
button:active{ transform:scale(.97); }

.gold-gradient{
  background:linear-gradient(135deg,#facc15,#f59e0b);
  color:#020617;
  box-shadow:0 12px 25px rgba(250,204,21,.45);
}

/* ===================== TABLE ===================== */
table{
  border-collapse:separate;
  border-spacing:0 12px;
}
thead th{
  color:var(--gold);
  font-weight:800;
}
tbody tr{
  background:rgba(0,0,0,.35);
  border-radius:18px;
}
tbody td:first-child{
  border-radius:18px 0 0 18px;
}
tbody td:last-child{
  border-radius:0 18px 18px 0;
}

/* ===================== EMPENO CARD ===================== */
.empeno-ficha{
  background:linear-gradient(135deg,#020617,#020617cc);
  border-radius:20px;
  padding:16px;
  border:1px solid rgba(250,204,21,.4);
  box-shadow:0 20px 40px rgba(0,0,0,.6);
}
.ficha-header{
  display:flex;
  justify-content:space-between;
  font-weight:800;
  color:var(--gold);
}
.ficha-actions{
  display:flex;
  flex-wrap:wrap;
  gap:8px;
  margin-top:10px;
}
.ficha-actions a{
  padding:8px 14px;
  border-radius:14px;
  background:#020617;
  border:1px solid var(--gold);
  font-weight:700;
}

/* ===================== STATUS ===================== */
.estado.activo{color:#22c55e;font-weight:800}
.estado.vencido{color:#ef4444;font-weight:800}
.estado.retirado{color:#3b82f6;font-weight:800}
.estado.ejecutado{color:#f97316;font-weight:800}

/* ===================== iPHONE TOUCH ===================== */
*{ -webkit-tap-highlight-color:transparent; }

footer{
  opacity:.6;
  font-size:12px;
}
</style>
</head>

<body>

<header>
  <div class="max-w-7xl mx-auto px-4 py-6">
    <div class="flex flex-col items-center gap-3">
      <div class="flex items-center gap-4">
        <div class="app-logo">💎</div>
        <h1 class="text-3xl md:text-4xl font-extrabold text-black tracking-tight">
          {{ brand }}
        </h1>
      </div>

      <nav class="nav flex flex-wrap gap-2 justify-center">
        <a href="{{ url_for('dashboard') }}" class="{{ 'active' if active=='dashboard' else '' }}">Inicio</a>
        <a href="{{ url_for('empenos_index') }}" class="{{ 'active' if active=='loans' else '' }}">Empeños</a>
        <a href="{{ url_for('cash') }}" class="{{ 'active' if active=='cash' else '' }}">Caja</a>
        <a href="{{ url_for('reports') }}" class="{{ 'active' if active=='reports' else '' }}">Reportes</a>
        <a href="{{ url_for('inventory') }}" class="{{ 'active' if active=='inventory' else '' }}">Inventario</a>
        <a href="{{ url_for('sales_page') }}" class="{{ 'active' if active=='sales' else '' }}">Ventas</a>
        <a href="{{ url_for('users_page') }}" class="{{ 'active' if active=='users' else '' }}">Usuarios</a>
        <a href="{{ url_for('settings_page') }}" class="{{ 'active' if active=='settings' else '' }}">Config</a>
        <a href="{{ url_for('logout') }}">Salir</a>
      </nav>
    </div>
  </div>
</header>

<main class="max-w-7xl mx-auto px-4 py-6 space-y-6">
  {{ body|safe }}
</main>

<footer class="text-center py-6">
  © {{ now.year if now else '' }} {{ brand }}
</footer>

</body>
</html>
"""


def render_page(body_html, title="", active=""):
    now = datetime.now()
    return render_template_string(BASE_SHELL, body=body_html, brand=APP_BRAND, title=title, active=active, now=now)

# ===== Utilidades de fechas y texto =====
def parse_dt(s): return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
def parse_date(s): return datetime.strptime(s, "%Y-%m-%d").date()

def normalize_phone(raw:str) -> str:
    raw = (raw or "").strip()
    if raw.startswith('+'):
        return '+' + ''.join([c for c in raw[1:] if c.isdigit()])
    return ''.join([c for c in raw if c.isdigit()])

# === Utilidades de interés mensual y vencimientos ===
def last_interest_paid_dt(conn, loan_id:int) -> datetime|None:
    r = conn.execute("SELECT MAX(paid_at) AS last FROM payments WHERE loan_id=? AND type='INTERES'", (loan_id,)).fetchone()
    if r and r["last"]:
        try:
            return datetime.strptime(r["last"], "%Y-%m-%d %H:%M:%S")
        except:
            return None
    return None

def next_interest_due_date_raw(loan_row, last_int_dt:datetime|None, base_as_of:date|None=None) -> date:
    """Próximo interés vence = (último pago de interés o fecha de inicio) + 30 días."""
    start_dt = parse_dt(loan_row["created_at"])
    ref_dt = last_int_dt or start_dt
    candidate = (ref_dt + timedelta(days=30)).date()
    return candidate

def months_overdue_since(conn, loan_row, as_of_date:date) -> int:
    """Meses enteros vencidos de interés desde último pago o inicio."""
    last_int = last_interest_paid_dt(conn, loan_row["id"])
    start = (last_int or parse_dt(loan_row["created_at"])).date()
    if as_of_date <= start:
        return 0
    days = (as_of_date - start).days
    return max(0, days // 30)

def month_key(dt:date) -> str:
    return dt.strftime("%Y-%m")

def months_range_inclusive(y1:int,m1:int,y2:int,m2:int):
    y, m = y1, m1
    while (y < y2) or (y == y2 and m <= m2):
        yield (y, m)
        m += 1
        if m > 12: m = 1; y += 1

def months_between_inclusive(d1:date, d2:date) -> int:
    return (d2.year - d1.year) * 12 + (d2.month - d1.month) + 1

def monthly_interest(amount:float, monthly_rate_pct:float) -> float:
    return float(amount) * (float(monthly_rate_pct)/100.0)

def interest_due_as_of(loan_id:int, as_of_date:date, start_override:date|None=None) -> float:
    """Interés pendiente desde el último pago de INTERES (o inicio) hasta as_of_date."""
    with closing(get_db()) as conn:
        loan = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
        if not loan:
            return 0.0
        created_dt = parse_dt(loan["created_at"])
        last_int = conn.execute(
            "SELECT MAX(paid_at) AS last FROM payments WHERE loan_id=? AND type='INTERES'",
            (loan_id,)
        ).fetchone()
        if start_override is not None:
            start_dt = datetime.combine(start_override, datetime.min.time())
        elif last_int and last_int["last"]:
            start_dt = datetime.strptime(last_int["last"], "%Y-%m-%d %H:%M:%S")
        else:
            start_dt = created_dt

        end_dt = datetime.combine(as_of_date, datetime.min.time())
        days = (end_dt - start_dt).days
        days = max(1, days)  # mínimo 1 día

        monthly = (loan["interest_rate"] or 20)/100.0
        daily = monthly/30.0
        principal = float(loan["amount"] or 0.0)
        return max(0.0, principal * daily * days)

def monthly_interest_breakdown(loan_row, from_month:str, to_month:str):
    """from_month / to_month en formato 'YYYY-MM'. Devuelve lista [(AAAA-MM, interes_mes)], total."""
    y1, m1 = map(int, from_month.split("-"))
    y2, m2 = map(int, to_month.split("-"))
    months = list(months_range_inclusive(y1, m1, y2, m2))
    per_month = monthly_interest(loan_row["amount"], loan_row["interest_rate"])
    rows = [("%04d-%02d" % (y, m), per_month) for (y,m) in months]
    total = per_month * len(months)
    return rows, total

# ======= DASHBOARD (iPhone / Glass Pro) =======
@app.route("/dashboard")
@login_required
def dashboard():

    conn = get_db()
    cur = conn.cursor()

    # ================== MÉTRICAS ==================
    cur.execute("SELECT COUNT(*) FROM loans WHERE status='ACTIVO'")
    activos = cur.fetchone()[0]

    cur.execute("SELECT SUM(amount) FROM loans WHERE status='ACTIVO'")
    capital_prestado = cur.fetchone()[0] or 0

    cur.execute("""
        SELECT COALESCE(SUM(amount),0) AS neto
        FROM cash_movements
        WHERE DATE(when_at) = DATE('now')
    """)
    caja = cur.fetchone()["neto"]

    # ================== PRÓXIMOS VENCIMIENTOS ==================
    cur.execute("""
        SELECT id, customer_name, item_name, amount, due_date
        FROM loans
        WHERE status='ACTIVO'
          AND due_date BETWEEN DATE('now') AND DATE('now','+7 day')
        ORDER BY due_date
    """)
    upcoming = cur.fetchall()

    cur.close()
    conn.close()

    # ================== FICHAS ==================
    fichas = ""
    for r in upcoming:
        fichas += f"""
        <div class="empeno-ficha">
          <div class="ficha-header">
            <span># {r['id']}</span>
            <span>{r['due_date']}</span>
          </div>
          <div><b>Cliente:</b> {r['customer_name']}</div>
          <div><b>Artículo:</b> {r['item_name']}</div>
          <div><b>Monto:</b> ${r['amount']:.2f}</div>
        </div>
        """

    if not fichas:
        fichas = """
        <div class="text-center text-yellow-200/70 py-10">
          Sin próximos vencimientos
        </div>
        """

    # ================== BODY ==================
    body = f"""
<div class="space-y-6">

  <div class="flex justify-end">
    <a href="{url_for('facturacion')}"
       class="gold-gradient px-6 py-3 rounded-2xl text-lg font-extrabold shadow-xl">
       Facturación
    </a>
  </div>

  <section class="grid grid-cols-1 md:grid-cols-3 gap-4">
    <div class="glass rounded-3xl p-6">
      <div class="text-xs text-yellow-200/70">Empeños activos</div>
      <div class="text-4xl font-extrabold mt-2">{activos}</div>
    </div>

    <div class="glass rounded-3xl p-6">
      <div class="text-xs text-yellow-200/70">Capital activo</div>
      <div class="text-4xl font-extrabold mt-2">
        ${capital_prestado:,.2f}
      </div>
    </div>

    <div class="glass rounded-3xl p-6">
      <div class="text-xs text-yellow-200/70">Caja de hoy</div>
      <div class="text-4xl font-extrabold mt-2">
        ${caja:,.2f}
      </div>
    </div>
  </section>

  <section class="glass rounded-3xl p-6">
    <h2 class="text-xl font-bold text-yellow-300 mb-4">
      Vencimientos próximos (7 días)
    </h2>
    <div class="space-y-4">
      {fichas}
    </div>
  </section>

  <!-- RESET SISTEMA -->
  <div class="glass rounded-2xl p-4 mt-6 border border-red-500/30">
    <h3 class="text-red-400 font-bold mb-2">⚠️ Sistema</h3>
    <p class="text-sm text-red-300/80 mb-3">
      Esta acción elimina <b>todos los empeños, pagos y caja</b>.
    </p>
    <a href="/system/reset"
       class="inline-block bg-red-600 hover:bg-red-700
              text-white font-extrabold
              px-5 py-3 rounded-xl shadow-lg transition">
      🧹 BORRAR TODO EL SISTEMA
    </a>
  </div>

</div>
"""

    return render_page(body, title="Dashboard", active="dashboard")



@app.route("/clientes/nuevo", methods=["POST"])
@login_required
def clients_new():
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with closing(get_db()) as conn:
        conn.execute("INSERT INTO clients(name,document,phone,address,created_at) VALUES (?,?,?,?,?)",
                     (request.form["name"].strip(), request.form["document"].strip(),
                      request.form.get("phone","").strip(), request.form.get("address","").strip(), now))
        conn.commit()
    return redirect(url_for("clients"))

@app.route("/clientes/confirm/<int:client_id>")
@login_required
def clients_confirm_delete(client_id:int):
    with closing(get_db()) as conn:
        c = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
    if not c: return "No encontrado", 404
    return render_page(render_template_string(CONFIRM_DELETE_CLIENT_TPL, client=c, error=None), title="Eliminar cliente", active="clients")

@app.route("/clientes/delete/<int:client_id>", methods=["POST"])
@login_required
def clients_delete(client_id:int):
    password = request.form.get("password","")
    with closing(get_db()) as conn:
        user = conn.execute("SELECT * FROM users WHERE id=?", (session.get("uid"),)).fetchone()
        c = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
        if not user or not check_password_hash(user["pass_hash"], password):
            return render_page(render_template_string(CONFIRM_DELETE_CLIENT_TPL, client=c, error="Contraseña incorrecta"), title="Eliminar cliente", active="clients")
        conn.execute("DELETE FROM clients WHERE id=?", (client_id,))
        conn.commit()
    return redirect(url_for("clients"))

# ==============================
# UI GLOBAL — iPHONE + GLASS MODE
# ==============================

GLOBAL_IOS_STYLE = """
<style>

/* ===== BASE iPHONE ===== */
body {
  background: linear-gradient(180deg, #0b0b0b, #111);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto;
  font-size: 15px;
}

/* ===== GLASS ===== */
.glass {
  background: rgba(20,20,20,0.55);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border: 1px solid rgba(255,255,255,0.08);
  box-shadow: 0 10px 30px rgba(0,0,0,0.45);
}

/* ===== BOTONES GRANDES ===== */
button, a.btn, .btn {
  min-height: 48px;
  padding: 12px 18px;
  border-radius: 14px;
  font-size: 16px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}

/* ===== BOTÓN PRINCIPAL ===== */
.gold-gradient {
  background: linear-gradient(135deg, #facc15, #f59e0b);
  color: #000;
  border: none;
}

/* ===== INPUTS iOS ===== */
input, select, textarea {
  min-height: 48px;
  border-radius: 14px;
  font-size: 16px;
}

/* ===== FICHAS DE EMPEÑO ===== */
.empeno-ficha {
  background: rgba(0,0,0,0.35);
  border-radius: 18px;
  padding: 14px;
  margin-bottom: 12px;
}

/* ===== ACCIONES ===== */
.ficha-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 12px;
}

.ficha-actions a {
  flex: 1 1 45%;
  text-align: center;
  border-radius: 14px;
  padding: 10px;
  border: 1px solid rgba(255,255,255,0.15);
  color: #facc15;
  font-weight: 700;
}

/* ===== HEADER ===== */
h2, h3 {
  letter-spacing: .3px;
}

/* ===== TABLAS -> TARJETAS ===== */
@media (max-width: 768px) {
  table { display: block; }
  thead { display: none; }
  tr {
    display: block;
    margin-bottom: 12px;
    border-radius: 18px;
    background: rgba(0,0,0,0.35);
    padding: 10px;
  }
  td {
    display: block;
    padding: 6px 0;
  }
}

/* ===== SAFE TOUCH ===== */
a, button {
  touch-action: manipulation;
}

</style>
"""


LOANS_LIST_TPL = """
<!-- ================= LISTA DE EMPEÑOS ================= -->
<section class="lg:col-span-2 glass rounded-2xl p-4">

  <!-- HEADER + BUSCADOR -->
  <div class="flex flex-col md:flex-row md:items-center md:justify-between gap-3 mb-4">
    <h2 class="text-lg font-bold text-yellow-300">Empeños</h2>

    <a href="/empenos/nuevo"
       class="gold-gradient px-4 py-2 rounded-xl font-bold">
       ➕ Nuevo empeño
    </a>

    <!-- 🔍 BARRA DE BÚSQUEDA -->
    <form method="get" class="flex gap-2">
      <input
        name="q"
        value="{{ q or '' }}"
        placeholder="Buscar cliente, ID, tel o artículo"
        class="w-64 rounded-xl border border-yellow-200/30 bg-black/40 p-2 text-sm"
      />
      <button
        class="px-4 py-2 rounded-xl bg-yellow-400 text-stone-900 font-semibold text-sm">
        Buscar
      </button>
    </form>
  </div>

  <div class="overflow-auto rounded-xl border border-yellow-200/30">
    <table class="min-w-full text-sm">
      <tbody class="divide-y divide-stone-800/40 bg-black/40">

      {% for r in rows %}
      {% set monthly_amt = (r.amount or 0) * ((r.interest_rate or 20) / 100) %}

      <tr>
        <td colspan="9" class="p-3">

          <div class="empeno-ficha">

            <div class="ficha-header">
              <div>#{{ r.id }}</div>
              <div>{{ r.created_at[:10] }}</div>
            </div>

            <div class="ficha-line">
              <b>Artículo:</b> {{ r.item_name }}
              {% if r.weight_grams %}
                - {{ "%.2f"|format(r.weight_grams) }} g
              {% endif %}
            </div>

            <div class="ficha-line">
              <b>Cliente:</b> {{ r.customer_name }}
            </div>

            <div class="ficha-line">
              <b>Monto:</b> ${{ "%.2f"|format(r.amount or 0) }}
            </div>

            <div class="ficha-line">
              <b>Interés:</b> ${{ "%.2f"|format(monthly_amt) }} / mes
            </div>

            <div class="ficha-line">
              <b>Estado:</b>
              <span class="estado {{ r.status|lower }}">{{ r.status }}</span>
            </div>

            <div class="ficha-actions">
              <!-- 🧾 RECIBO / TICKET -->
              <a href="{{ url_for('loan_ticket', loan_id=r.id) }}">🧾 Recibo</a>

              <!-- ✏️ EDITAR -->
              <a href="{{ url_for('edit_loan_page', loan_id=r.id) }}">✏️ Editar</a>

              <!-- 💵 PAGO -->
              <a href="{{ url_for('payment_page', loan_id=r.id) }}">💵 Pago</a>

              <!-- 📜 DOCUMENTO LEGAL -->
              <a href="{{ url_for('empeno_legal_view', loan_id=r.id) }}">📜 Documento legal</a>

              <!-- 🗑 ELIMINAR -->
              <a href="{{ url_for('loan_confirm_delete', loan_id=r.id) }}">🗑 Eliminar</a>
            </div>

          </div>

        </td>
      </tr>
      {% endfor %}

      </tbody>
    </table>
  </div>
</section>
"""




@app.route("/")
def __root():
    return redirect(url_for("empenos_index"))


@app.route("/index")
@login_required
def index():
    return redirect(url_for("empenos_index"))
    
@app.route("/clients")
@login_required
def clients():
    return redirect(url_for("clients_new"))

@app.route("/empenos")
@login_required
def empenos_index():

    q = request.args.get("q", "").strip()
    status = request.args.get("status", "TODOS")

    params = []
    where = []

    if q:
        like = f"%{q}%"
        where.append("(l.item_name LIKE ? OR l.customer_name LIKE ? OR l.phone LIKE ?)")
        params += [like, like, like]

    if status and status != "TODOS":
        where.append("l.status = ?")
        params.append(status)

    where_sql = "WHERE " + " AND ".join(where) if where else ""

    # SQL 100% SEGURO — SOLO COLUMNAS BÁSICAS
    sql = f"""
        SELECT
            l.id,
            l.created_at,
            l.item_name,
            l.weight_grams,
            l.amount,
            l.interest_rate,
            l.status,
            l.due_date,
            l.customer_name,
            l.phone
        FROM loans l
        {where_sql}
        ORDER BY l.id DESC
        LIMIT 500
    """

    with closing(get_db()) as conn:
        rows = conn.execute(sql, params).fetchall()

    fixed_rows = []
    for r in rows:
        r = dict(r)
        r["loan_customer_name"] = (r.get("customer_name") or "").strip()
        fixed_rows.append(r)

    now = datetime.now()
    default_rate = float(get_setting("default_interest_rate", "20"))
    term_days = int(get_setting("default_term_days", "90"))
    default_due = (now + timedelta(days=term_days)).strftime("%Y-%m-%d")

    body = render_template_string(
        LOANS_LIST_TPL,
        rows=fixed_rows,
        q=q,
        status=status,
        now=now,
        default_rate=default_rate,
        default_due=default_due
    )

    return render_page(body, title="Empeños", active="loans")





# ========= DETALLE COMPLETO DEL EMPEÑO =========
@app.route("/empeno/<int:loan_id>")
@login_required
def loan_detail(loan_id):

    with closing(get_db()) as conn:
        row = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()

    if not row:
        return "No encontrado", 404

    created_dt = parse_dt(row["created_at"])
    today = date.today()
    days = max(1, (today - created_dt.date()).days)

    monthly_rate = (row["interest_rate"] or 20) / 100
    daily_rate = monthly_rate / 30

    interest_today = row["amount"] * daily_rate * days
    total_today = row["amount"] + interest_today

    body = f"""
    <div class="max-w-3xl mx-auto glass p-6 rounded-2xl">

      <div class="ficha-header mb-4">
        <div>Empeño #{row['id']}</div>
        <div>{row['created_at'][:10]}</div>
      </div>

      <div class="grid md:grid-cols-2 gap-4 text-sm">

        <div>
          <div class="ficha-line"><b>Cliente:</b> {row['customer_name']}</div>
          <div class="ficha-line"><b>Teléfono:</b> {row['phone']}</div>
          <div class="ficha-line"><b>Artículo:</b> {row['item_name']}</div>
          <div class="ficha-line"><b>Peso:</b> {row['weight_grams']:.2f} g</div>
        </div>

        <div>
          <div class="ficha-line"><b>Capital:</b> ${row['amount']:.2f}</div>
          <div class="ficha-line"><b>Interés mensual:</b> {row['interest_rate']:.2f}%</div>
          <div class="ficha-line"><b>Interés al día:</b> ${interest_today:.2f}</div>
          <div class="ficha-line"><b>Total hoy:</b> ${total_today:.2f}</div>
        </div>

      </div>

      <div class="ficha-line mt-4">
        <b>Vence:</b> {row['due_date']}
      </div>

      <div class="ficha-line">
        <b>Estado:</b>
        <span class="estado {row['status'].lower()}">{row['status']}</span>
      </div>

      <div class="ficha-actions mt-6">
        <a href="{url_for('ticket', loan_id=row['id'])}">🧾 Recibo</a>
        <a href="{url_for('payment_page', loan_id=row['id'])}">💰 Pago</a>
        <a href="{url_for('edit_loan_page', loan_id=row['id'])}">✏️ Editar</a>
        <a href="{url_for('index')}">⬅ Volver</a>
      </div>

    </div>
    """

    return render_page(body, title=f"Empeño #{loan_id}", active="loans")

@app.route("/empenos/nuevo", methods=["GET"])
@login_required
def nuevo_empeno_page():

    now = datetime.now()
    default_rate = float(get_setting("default_interest_rate", "20"))
    term_days = int(get_setting("default_term_days", "90"))
    default_due = (now + timedelta(days=term_days)).strftime("%Y-%m-%d")

    body = f"""
    <div class="max-w-3xl mx-auto glass p-6 rounded-2xl">
      <h2 class="text-xl font-bold text-yellow-300 mb-4">
        ➕ Nuevo Empeño
      </h2>

      <!-- ⚠️ IMPORTANTE: action apunta al POST real -->
      <form method="post" action="/empenos/nuevo" enctype="multipart/form-data" class="space-y-4">

        <!-- NOMBRE -->
        <input name="customer_name" placeholder="Nombre del cliente" required
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- ID DEL CLIENTE (NUEVO) -->
        <input name="customer_id" placeholder="ID del cliente" required
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- TELÉFONO -->
        <input name="phone" placeholder="Teléfono" required
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- ARTÍCULO -->
        <input name="item_name" placeholder="Artículo" required
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- PESO -->
        <input name="weight_grams" type="number" step="0.01"
          placeholder="Peso (g)"
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- MONTO -->
        <input name="amount" type="number" step="0.01" required
          placeholder="Monto entregado"
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- INTERÉS -->
        <input name="interest_rate" type="number" step="0.01"
          value="{default_rate}"
          placeholder="Interés mensual (%)"
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- FECHA VENCIMIENTO -->
        <input name="due_date" type="date"
          value="{default_due}"
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- FOTO -->
        <label class="text-sm text-yellow-200">Foto del artículo</label>
        <input name="photo" type="file" accept="image/*"
          class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <!-- BOTONES -->
        <div class="flex gap-2 pt-4">
          <button class="gold-gradient px-6 py-3 rounded-xl font-extrabold">
            Guardar empeño
          </button>
          <a href="/empenos"
             class="px-6 py-3 rounded-xl border border-yellow-200/30">
            Cancelar
          </a>
        </div>

      </form>
    </div>
    """

    return render_page(body, title="Nuevo empeño", active="loans")


@app.route("/empenos/nuevo", methods=["GET", "POST"])
@login_required
def nuevo_empeno_page_form():

    if request.method == "POST":

        now_dt = datetime.now()
        now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

        # =========================
        # DATOS DEL FORMULARIO
        # =========================
        customer_name = request.form.get("customer_name", "").strip()
        customer_id   = request.form.get("customer_id", "").strip()
        phone         = request.form.get("phone", "").strip()
        item_name     = request.form.get("item_name", "").strip()
        weight_grams  = float(request.form.get("weight_grams", 0) or 0)
        amount        = float(request.form.get("amount", 0) or 0)

        interest_rate = float(
            request.form.get(
                "interest_rate",
                get_setting("default_interest_rate", "20")
            ) or 20
        )

        due_date = request.form.get("due_date")

        # =========================
        # VALIDACIONES
        # =========================
        missing = []
        if not customer_name: missing.append("Nombre del cliente")
        if not customer_id:   missing.append("ID del cliente")
        if not phone:         missing.append("Teléfono")
        if not item_name:     missing.append("Artículo")
        if amount <= 0:       missing.append("Monto")

        if missing:
            return "Faltan campos: " + ", ".join(missing), 400

        # =========================
        # FOTO DEL ARTÍCULO
        # =========================
        photo_path = ""
        file = request.files.get("photo")

        if file and file.filename:
            fname = f"{int(time.time())}_" + secure_filename(file.filename)
            disk_path = UPLOAD_DIR / fname
            file.save(str(disk_path))
            photo_path = "/uploads/" + fname

        # =========================
        # GUARDAR EN BD
        # =========================
        with closing(get_db()) as conn:

            conn.execute("""
                INSERT INTO loans (
                    created_at,
                    item_name,
                    weight_grams,
                    customer_name,
                    customer_id,
                    phone,
                    amount,
                    interest_rate,
                    due_date,
                    photo_path
                )
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (
                now_str,
                item_name,
                weight_grams,
                customer_name,
                customer_id,
                phone,
                amount,
                interest_rate,
                due_date,
                photo_path
            ))

            # Movimiento de caja (desembolso)
            conn.execute("""
                INSERT INTO cash_movements (
                    when_at,
                    concept,
                    amount,
                    ref
                )
                VALUES (?,?,?,?)
            """, (
                now_str,
                f"Desembolso empeño {customer_name}",
                -amount,
                "LOAN"
            ))

            conn.commit()

        return redirect(url_for("empenos_index"))

    # =========================
    # GET → MOSTRAR FORMULARIO
    # =========================
    return render_page(
        render_template_string(NEW_LOAN_TPL),
        title="Nuevo empeño",
        active="loans"
    )


    # =========================
    # GET → FORMULARIO
    # =========================
    now = datetime.now()
    default_rate = float(get_setting("default_interest_rate", "20"))
    term_days = int(get_setting("default_term_days", "90"))
    default_due = (now + timedelta(days=term_days)).strftime("%Y-%m-%d")

    body = f"""
    <div class="max-w-3xl mx-auto glass p-6 rounded-2xl">
      <h2 class="text-xl font-bold text-yellow-300 mb-4">➕ Nuevo Empeño</h2>

      <form method="post" enctype="multipart/form-data" class="space-y-4">

        <input name="customer_name" placeholder="Nombre del cliente" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
        <input name="customer_id" placeholder="ID del cliente" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
        <input name="phone" placeholder="Teléfono" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
        <input name="item_name" placeholder="Artículo" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
        <input name="weight_grams" type="number" step="0.01" placeholder="Peso (g)" class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
        <input name="amount" type="number" step="0.01" required placeholder="Monto" class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
        <input name="interest_rate" type="number" step="0.01" value="{default_rate}" class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
        <input name="due_date" type="date" value="{default_due}" class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <input name="photo" type="file" accept="image/*" class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

        <div class="flex gap-2 pt-4">
          <button class="gold-gradient px-6 py-3 rounded-xl font-extrabold">Guardar empeño</button>
          <a href="/empenos" class="px-6 py-3 rounded-xl border border-yellow-200/30">Cancelar</a>
        </div>

      </form>
    </div>
    """

    return render_page(body, title="Nuevo empeño", active="loans")



# ====== Editar, ticket ======
EDIT_TPL = """
<div class="max-w-2xl mx-auto glass p-6 rounded-2xl">

  <div class="ficha-header mb-4">
    <div>Editar empeño #{{ row.id }}</div>
    <div>{{ row.created_at[:10] }}</div>
  </div>

  <form method="post" enctype="multipart/form-data" class="space-y-4">

    <div class="ficha-line">
      <label class="block text-sm mb-1">Artículo</label>
      <input name="item_name" value="{{ row.item_name }}"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-line">
      <label class="block text-sm mb-1">Peso (gramos)</label>
      <input name="weight_grams" type="number" step="0.01" value="{{ row.weight_grams }}"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-line">
      <label class="block text-sm mb-1">Cliente</label>
      <input name="customer_name" value="{{ row.customer_name }}"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-line">
      <label class="block text-sm mb-1">ID Cliente</label>
      <input name="customer_id" value="{{ row.customer_id }}"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-line">
      <label class="block text-sm mb-1">Teléfono</label>
      <input name="phone" value="{{ row.phone }}"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-line">
      <label class="block text-sm mb-1">Monto</label>
      <input name="amount" type="number" step="0.01" value="{{ row.amount }}"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-line">
      <label class="block text-sm mb-1">Interés (%) mensual</label>
      <input name="interest_rate" type="number" step="0.01" value="{{ row.interest_rate }}"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-line">
      <label class="block text-sm mb-1">Fecha de vencimiento</label>
      <input name="due_date" type="date" value="{{ row.due_date }}"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-line">
      <label class="block text-sm mb-1">Foto del artículo</label>
      {% if row.photo_path %}
        <img src="{{ row.photo_path }}"
          class="h-28 w-28 object-cover rounded-lg ring-2 ring-amber-300 mb-2"/>
      {% endif %}
      <input name="photo" type="file" accept="image/*"
        class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="ficha-actions pt-4">
      <button class="gold-gradient text-stone-900 font-semibold px-6 py-2 rounded-xl">
        Guardar cambios
      </button>
      <a href="{{ url_for('index') }}"
        class="px-6 py-2 rounded-xl border border-yellow-200/30">
        Cancelar
      </a>
    </div>

  </form>
</div>
"""
DETAIL_TPL = """
<div class="max-w-3xl mx-auto empeno-ficha">

  <div class="ficha-header">
    <div>Empeño #{{ row.id }}</div>
    <div>{{ row.created_at[:10] }}</div>
  </div>

  <div class="grid md:grid-cols-2 gap-4 text-sm">

    <div>
      <div class="ficha-line"><b>Cliente:</b> {{ row.customer_name }}</div>
      <div class="ficha-line"><b>ID:</b> {{ row.customer_id }}</div>
      <div class="ficha-line"><b>Teléfono:</b> {{ row.phone }}</div>
    </div>

    <div>
      <div class="ficha-line"><b>Artículo:</b> {{ row.item_name }}</div>
      <div class="ficha-line"><b>Peso:</b> {{ "%.2f"|format(row.weight_grams) }} g</div>
      <div class="ficha-line"><b>Estado:</b>
        <span class="estado {{ row.status|lower }}">{{ row.status }}</span>
      </div>
    </div>

  </div>

  <div class="my-3 h-px bg-gradient-to-r from-transparent via-amber-300 to-transparent"></div>

  <div class="grid md:grid-cols-2 gap-4 text-sm">

    <div>
      <div class="ficha-line"><b>Capital:</b> ${{ "%.2f"|format(row.amount) }}</div>
      <div class="ficha-line"><b>Interés mensual:</b> {{ "%.2f"|format(row.interest_rate) }}%</div>
      <div class="ficha-line"><b>Interés al día:</b> ${{ "%.2f"|format(interest_today) }}</div>
      <div class="ficha-line"><b>Total hoy:</b> ${{ "%.2f"|format(total_today) }}</div>
    </div>

    <div>
      <div class="ficha-line"><b>Fecha inicio:</b> {{ row.created_at[:10] }}</div>
      <div class="ficha-line"><b>Vence:</b> {{ row.due_date }}</div>
    </div>

  </div>

  {% if row.photo_path %}
  <div class="mt-4">
    <b>Foto del artículo:</b><br>
    <img src="{{ row.photo_path }}" class="mt-2 h-48 rounded-xl ring-2 ring-amber-300">
  </div>
  {% endif %}

  <div class="ficha-actions mt-4">
    <a href="{{ url_for('ticket', loan_id=row.id) }}">🧾 Recibo</a>
    <a href="{{ url_for('edit_loan_page', loan_id=row.id) }}">✏️ Editar</a>
    <a href="{{ url_for('payment_page', loan_id=row.id) }}">💰 Pago</a>
    <a href="{{ url_for('index') }}">⬅ Volver</a>
  </div>

</div>
"""



@app.route("/edit/<int:loan_id>")
@login_required
def edit_loan_page(loan_id: int):
    with closing(get_db()) as conn:
        row = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
    if not row: return "No encontrado", 404
    return render_page(render_template_string(EDIT_TPL, row=row), title=f"Editar {loan_id}", active="loans")

@app.route("/edit/<int:loan_id>", methods=["POST"])
@login_required
def edit_loan(loan_id: int):
    file = request.files.get('photo')
    photo_path = None
    if file and getattr(file, 'filename',''):
        fname = f"{int(time.time())}_" + secure_filename(file.filename)
        disk_path = UPLOAD_DIR / fname
        file.save(str(disk_path))
        photo_path = '/uploads/' + fname
    fields = (
        request.form.get("item_name","").strip(),
        float(request.form.get("weight_grams",0) or 0),
        request.form.get("customer_name","").strip(),
        request.form.get("customer_id","").strip(),
        request.form.get("phone","").strip(),
        float(request.form.get("amount",0) or 0),
        float(request.form.get("interest_rate",20) or 20),
        request.form.get("due_date"),
        loan_id
    )
    with closing(get_db()) as conn:
        conn.execute("""UPDATE loans SET item_name=?, weight_grams=?, customer_name=?, customer_id=?, phone=?,
                        amount=?, interest_rate=?, due_date=? WHERE id=?""", fields)
        if photo_path:
            conn.execute("UPDATE loans SET photo_path=? WHERE id=?", (photo_path, loan_id))
        conn.commit()
    return redirect(url_for("index"))

# ====== Ticket (incluye WhatsApp/SMS) ======
TICKET_TPL = """
<div class='max-w-xl mx-auto glass p-6 rounded-2xl'>
  <h1 class='text-2xl font-extrabold text-stone-950 text-center mb-1'>{{ brand }}</h1>
  <p class='text-center text-sm text-stone-300 mb-4'>Recibo #{{ row.id }} · {{ row.created_at[:10] }}</p>
  <div class='grid grid-cols-2 gap-3 text-sm'>
    <div><div class='font-semibold'>Cliente</div><div>{{ row.customer_name }}</div><div>ID: {{ row.customer_id }}</div><div>Tel: {{ row.phone }}</div></div>
    <div><div class='font-semibold'>Artículo</div><div>{{ row.item_name }}</div><div>Peso: {{ ("%.2f"|format(row.weight_grams)) }} g</div></div>
  </div>
  <div class='my-3 h-px bg-gradient-to-r from-transparent via-amber-300 to-transparent'></div>
  <div class='text-sm space-y-1'>
    <div>Monto: <b>${{ '%.2f'|format(row.amount or 0) }}</b></div>
    <div>Interés mensual: <b>{{ '%.2f'|format(row.interest_rate) }}%</b></div>
    <div>Vence (empeño): <b>{{ row.due_date }}</b></div>
    <div>Próximo interés vence: <b>{{ next_interest_due }}</b></div>
    <div class='mt-2'>Interés acumulado hoy (mín. 1 día): <b>${{ '%.2f'|format(interest_today) }}</b></div>
    <div>Total a la fecha: <b>${{ '%.2f'|format(total_today) }}</b></div>
    <div class='my-2 h-px bg-gradient-to-r from-transparent via-amber-300 to-transparent'></div>
    <div>Interés al vencimiento (~{{ '%.0f'|format(months_to_due) }} meses): <b>${{ '%.2f'|format(interest_at_due) }}</b></div>
    <div>Total al vencimiento: <b>${{ '%.2f'|format(total_at_due) }}</b></div>
    {% if m_rows %}
      <div class='mt-3'>
        <div class='font-semibold mb-1'>Desglose mensual estimado:</div>
        <ul class='list-disc pl-5'>
          {% for mk, mi in m_rows %}
            <li>{{ mk }}: ${{ '%.2f'|format(mi) }}</li>
          {% endfor %}
        </ul>
        <div class='mt-1'>Suma ({{ m_rows|length }} mes/es): <b>${{ '%.2f'|format(m_total) }}</b></div>
      </div>
    {% endif %}
  </div>
  <div class='mt-4 flex gap-2 justify-center no-print'>
    <button onclick='window.print()' class='px-4 py-2 rounded-xl bg-stone-900 text-yellow-300'>Imprimir</button>
    {% if wa_url %}
      <a href='{{ wa_url }}' target='_blank' class='px-4 py-2 rounded-xl bg-green-700 hover:bg-green-800'>Enviar WhatsApp</a>
    {% endif %}
    {% if sms_url %}
      <a href='{{ sms_url }}' class='px-4 py-2 rounded-xl bg-blue-700 hover:bg-blue-800'>Enviar SMS</a>
    {% endif %}
  </div>
</div>
"""

def build_ticket_message(row, interest_today, total_today, interest_at_due, total_at_due, next_interest_due):
    lines = [
        f"{APP_BRAND} - Recibo #{row['id']}",
        f"Fecha: {row['created_at'][:10]}",
        f"Cliente: {row['customer_name']} (ID {row['customer_id']})",
        f"Artículo: {row['item_name']} - {row['weight_grams']:.2f} g",
        f"Capital: ${row['amount']:.2f}",
        f"Interés mensual: {row['interest_rate']:.2f}%",
        f"Vence (empeño): {row['due_date']}",
        f"Próximo interés: {next_interest_due}",
        f"Interés al día: ${interest_today:.2f}",
        f"Total a la fecha: ${total_today:.2f}",
        f"Interés al vencimiento: ${interest_at_due:.2f}",
        f"Total al vencimiento: ${total_at_due:.2f}"
    ]
    return "\n".join(lines)

# ======================================================
# TICKET / RECIBO DE EMPEÑO — FORMATO EMPRESARIAL
# ======================================================

TICKET_TPL = """
<style>

/* ================== PAGE ================== */
@page {
  size: auto;
  margin: 10mm;
}

/* ================== CONTENEDOR ================== */
.ticket {
  max-width: 420px;
  margin: 30px auto;
  background: #fff;
  color: #111;
  border-radius: 16px;
  font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto;
}

/* ================== HEADER ================== */
.header {
  background: #000;
  color: #d4af37;
  text-align: center;
  padding: 20px 16px;
  border-radius: 16px 16px 0 0;
}

.header img {
  width: 70px;
  margin: 0 auto 6px;
  display: block;
}

.header h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 900;
}

.header small {
  font-size: 12px;
  color: #f5d98c;
}

/* ================== SECCIONES ================== */
.section {
  padding: 16px 20px;
  font-size: 14px;
}

.section-title {
  font-weight: 800;
  border-bottom: 1px solid #eee;
  margin-bottom: 6px;
  padding-bottom: 4px;
}

.row {
  display: flex;
  justify-content: space-between;
  margin: 5px 0;
}

.row span { color: #555; }

.highlight {
  background: #fff8eb;
  border: 1px solid #f1d8a8;
  border-radius: 12px;
  padding: 12px;
  margin-top: 8px;
}

.total {
  font-size: 18px;
  font-weight: 900;
}

/* ================== MENSAJE ================== */
.msg {
  text-align: center;
  font-size: 13px;
  margin-top: 10px;
  color: #333;
}

.contact {
  text-align: center;
  font-size: 12px;
  margin-top: 12px;
  line-height: 1.6;
  color: #333;
}

/* ================== BOTONES (SOLO PANTALLA) ================== */
.actions {
  display: flex;
  gap: 10px;
  padding: 16px 20px 20px;
}

.btn {
  flex: 1;
  padding: 12px;
  border-radius: 10px;
  font-weight: 700;
  border: none;
  cursor: pointer;
}

.print { background:#111; color:#d4af37; }
.whatsapp { background:#16a34a; color:#fff; }
.sms { background:#2563eb; color:#fff; }

/* ================== IMPRESIÓN LIMPIA ================== */
@media print {

  body {
    background: #fff !important;
  }

  /* OCULTAR TODO */
  body * {
    display: none !important;
  }

  /* MOSTRAR SOLO EL TICKET */
  .ticket, .ticket * {
    display: block !important;
  }

  .ticket {
    margin: 0 !important;
    border-radius: 0 !important;
    box-shadow: none !important;
  }

  /* OCULTAR BOTONES SIEMPRE */
  .actions {
    display: none !important;
  }
}

</style>

<div class="ticket">

  <div class="header">
    <img src="/static/world_jewelry_logo.png">
    <h1>World Jewelry</h1>
    <small>Recibo de Empeño · #{{ row.id }} · {{ row.created_at[:10] }}</small>
  </div>

  <div class="section">
    <div class="section-title">CLIENTE</div>
    <div class="row"><span>Nombre</span><strong>{{ row.customer_name }}</strong></div>
    <div class="row"><span>ID</span><strong>{{ row.customer_id }}</strong></div>
    <div class="row"><span>Teléfono</span><strong>{{ row.phone }}</strong></div>
  </div>

  <div class="section">
    <div class="section-title">ARTÍCULO EMPEÑADO</div>
    <div class="row"><span>Artículo</span><strong>{{ row.item_name }}</strong></div>
    <div class="row"><span>Peso</span><strong>{{ "%.2f"|format(row.weight_grams) }} g</strong></div>

    <div class="highlight">
      <div class="row"><span>Monto entregado</span><strong>${{ "%.2f"|format(row.amount) }}</strong></div>
      <div class="row"><span>Interés mensual</span><strong>{{ "%.2f"|format(row.interest_rate) }}%</strong></div>
      <div class="row"><span>Vence</span><strong>{{ row.due_date }}</strong></div>
    </div>
  </div>

  <div class="section">
    <div class="section-title">RESUMEN</div>
    <div class="row total">
      <span>Total a pagar hoy</span>
      <strong>${{ "%.2f"|format(row.amount) }}</strong>
    </div>

    <div class="msg">
      Gracias por preferirnos 🙏<br>
      Agradecemos su confianza en <b>World Jewelry</b>.
    </div>

    <div class="contact">
      📍 Av. Rexach 671 Calle 14, San Juan, Puerto Rico 00915<br>
      📞 787-320-5842 · 320-414-2211<br>
      📱 787-451-4342<br>
      Instagram: <b>@worldjewelrypr</b>
    </div>
  </div>

  <!-- BOTONES (NO SE IMPRIMEN) -->
  <div class="actions">

    <button class="btn print" onclick="window.print()">🖨️ Imprimir</button>

    <a class="btn whatsapp"
       target="_blank"
       href="https://api.whatsapp.com/send?phone=1{{ row.phone|replace(' ','')|replace('-','') }}&text={{ 
         ('World Jewelry Recibo #' ~ row.id ~
          '\\nCliente: ' ~ row.customer_name ~
          '\\nArtículo: ' ~ row.item_name ~
          '\\nMonto: $' ~ ('%.2f'|format(row.amount)) ~
          '\\nVence: ' ~ row.due_date
         ) | urlencode }}">
       WhatsApp
    </a>

    <a class="btn sms"
       href="sms:{{ row.phone }}?body={{ 
         ('World Jewelry Recibo #' ~ row.id ~
          ' Monto $' ~ ('%.2f'|format(row.amount)) ~
          ' Vence ' ~ row.due_date
         ) | urlencode }}">
       SMS
    </a>

  </div>

</div>
"""


# ======================================================
# RUTA DEL RECIBO
# ======================================================

@app.route("/ticket/<int:loan_id>")
@login_required
def loan_ticket(loan_id:int):

    from contextlib import closing

    with closing(get_db()) as conn:
        r = conn.execute("""
            SELECT
                l.id,
                l.created_at,
                l.item_name,
                l.weight_grams,
                l.amount,
                l.interest_rate,
                l.due_date,
                l.customer_name,
                l.customer_id,
                l.phone
            FROM loans l
            WHERE l.id = ?
        """, (loan_id,)).fetchone()

    if not r:
        return "No encontrado", 404

    body = f"""
<style>
.ticket {{
  max-width: 420px;
  margin: 40px auto;
  background: #fff;
  color: #111;
  border-radius: 18px;
  font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto;
  box-shadow: 0 12px 40px rgba(0,0,0,.25);
}}
.header {{
  background: linear-gradient(180deg,#111,#000);
  color: #d4af37;
  text-align: center;
  padding: 22px 18px;
  border-radius: 18px 18px 0 0;
}}
.header img {{
  width: 70px;
  margin: 0 auto 6px;
  display: block;
}}
.header h1 {{
  margin: 0;
  font-size: 22px;
  font-weight: 900;
}}
.header small {{
  color: #f5d98c;
  font-size: 12px;
}}
.section {{
  padding: 18px 22px;
  font-size: 14px;
}}
.section-title {{
  font-weight: 800;
  margin-bottom: 8px;
  color: #111;
  border-bottom: 1px solid #eee;
  padding-bottom: 4px;
}}
.row {{
  display: flex;
  justify-content: space-between;
  margin: 6px 0;
}}
.row span {{ color: #555; }}
.highlight {{
  background: #fff8eb;
  border: 1px solid #f1d8a8;
  border-radius: 12px;
  padding: 14px;
  margin-top: 10px;
}}
.total {{
  font-size: 18px;
  font-weight: 900;
}}
.actions {{
  display: flex;
  gap: 10px;
  padding: 18px 22px 22px;
}}
.btn {{
  flex: 1;
  padding: 12px;
  border-radius: 10px;
  font-weight: 700;
  border: none;
  cursor: pointer;
}}
.print {{ background:#111; color:#d4af37; }}
.whatsapp {{ background:#16a34a; color:#fff; }}
.sms {{ background:#2563eb; color:#fff; }}
.footer {{
  text-align: center;
  font-size: 12px;
  color: #555;
  padding: 14px 22px 20px;
  line-height: 1.5;
}}
@media print {{
  body * {{ visibility: hidden; }}
  .ticket, .ticket * {{ visibility: visible; }}
  .ticket {{ box-shadow:none; margin:0; }}
}}
</style>

<div class="ticket">

  <div class="header">
    <img src="/static/world_jewelry_logo.png">
    <h1>World Jewelry</h1>
    <small>Recibo de Empeño · #{r['id']} · {r['created_at'][:10]}</small>
  </div>

  <div class="section">
    <div class="section-title">CLIENTE</div>
    <div class="row"><span>Nombre</span><strong>{r['customer_name']}</strong></div>
    <div class="row"><span>ID</span><strong>{r['customer_id'] or '-'}</strong></div>
    <div class="row"><span>Teléfono</span><strong>{r['phone']}</strong></div>
  </div>

  <div class="section">
    <div class="section-title">ARTÍCULO EMPEÑADO</div>
    <div class="row"><span>Artículo</span><strong>{r['item_name']}</strong></div>
    <div class="row"><span>Peso</span><strong>{r['weight_grams']:.2f} g</strong></div>

    <div class="highlight">
      <div class="row"><span>Monto entregado</span><strong>${r['amount']:.2f}</strong></div>
      <div class="row"><span>Interés mensual</span><strong>{r['interest_rate']:.2f}%</strong></div>
      <div class="row"><span>Vence</span><strong>{r['due_date']}</strong></div>
    </div>
  </div>

  <div class="section">
    <div class="section-title">RESUMEN</div>
    <div class="row total">
      <span>Total a pagar hoy</span>
      <strong>${r['amount']:.2f}</strong>
    </div>
  </div>

  <div class="actions">
    <button class="btn print" onclick="window.print()">🖨️ Imprimir</button>
    <button class="btn whatsapp">WhatsApp</button>
    <button class="btn sms">SMS</button>
  </div>

  <div class="footer">
    📍 Av. Rexach 671 Calle 14, San Juan, Puerto Rico 00915<br>
    📞 787-320-5842 · 320-414-2211<br>
    📱 <strong>787-451-4342</strong><br>
    Instagram: <strong>@worldjewelrypr</strong>
  </div>

</div>
"""

    return render_page(body, title="Recibo", active="loans")

@app.route("/pago/recibo/<int:payment_id>")
@login_required
def payment_receipt(payment_id: int):

    from contextlib import closing

    with closing(get_db()) as conn:

        # 🔹 PAGO BASE (EVENTO)
        base = conn.execute("""
            SELECT
                p.id            AS receipt_number,
                p.loan_id,
                p.paid_at,
                DATE(p.paid_at) AS paid_date,
                l.item_name,
                l.customer_name
            FROM payments p
            JOIN loans l ON l.id = p.loan_id
            WHERE p.id = ?
        """, (payment_id,)).fetchone()

        if not base:
            return "Pago no encontrado", 404

        # 🔹 SOLO LOS MOVIMIENTOS DE ESTE EVENTO (MISMO paid_at)
        rows = conn.execute("""
            SELECT
                type,
                amount
            FROM payments
            WHERE loan_id = ?
              AND paid_at = ?
        """, (base["loan_id"], base["paid_at"])).fetchall()

    # 🔢 CALCULAR SOLO ESTE RECIBO
    interest_amt = sum(r["amount"] for r in rows if r["type"] == "INTERES")
    capital_amt  = sum(r["amount"] for r in rows if r["type"] == "ABONO")
    total_amount = interest_amt + capital_amt

    body = f"""
<style>
.pay-wrap {{
  max-width: 430px;
  margin: 40px auto;
  background: #fff;
  color: #111;
  font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto;
  border-radius: 16px;
  box-shadow: 0 12px 40px rgba(0,0,0,.2);
}}
.pay-header {{
  text-align: center;
  padding: 24px 20px 18px;
}}
.pay-header img {{
  width: 90px;
  margin: 0 auto 8px;
  display: block;
}}
.pay-header h1 {{
  margin: 0;
  font-size: 20px;
  font-weight: 800;
}}
.pay-header small {{ color: #555; }}
.divider {{
  height: 1px;
  background: #eee;
  margin: 14px 0;
}}
.pay-body {{
  padding: 0 22px 22px;
  font-size: 14px;
}}
.row {{
  display: flex;
  justify-content: space-between;
  margin: 6px 0;
}}
.row span {{ color: #555; }}
.row strong {{ font-weight: 600; }}
.total {{
  font-size: 20px;
  font-weight: 800;
}}
.thanks {{
  text-align: center;
  font-size: 13px;
  color: #444;
  margin-top: 18px;
}}
.contact {{
  text-align: center;
  font-size: 12px;
  color: #555;
  margin-top: 10px;
  line-height: 1.5;
}}
.footer {{
  text-align: center;
  font-size: 11px;
  color: #777;
  margin-top: 14px;
}}
.print-btn {{
  width: 100%;
  margin-top: 16px;
  padding: 12px;
  background: #111;
  color: #d4af37;
  border: none;
  border-radius: 10px;
  font-weight: 700;
  cursor: pointer;
}}
@media print {{
  body * {{ visibility: hidden; }}
  .pay-wrap, .pay-wrap * {{ visibility: visible; }}
  .pay-wrap {{ box-shadow: none; margin: 0; }}
}}
</style>

<div class="pay-wrap">

  <div class="pay-header">
    <img src="/static/world_jewelry_logo.png">
    <h1>World Jewelry</h1>
    <small>Recibo de Pago</small>
  </div>

  <div class="divider"></div>

  <div class="pay-body">

    <div class="row"><span>Recibo #</span><strong>{base['receipt_number']}</strong></div>
    <div class="row"><span>Empeño #</span><strong>{base['loan_id']}</strong></div>
    <div class="row"><span>Cliente</span><strong>{base['customer_name']}</strong></div>
    <div class="row"><span>Artículo</span><strong>{base['item_name']}</strong></div>
    <div class="row"><span>Fecha</span><strong>{base['paid_date']}</strong></div>

    <div class="divider"></div>

    <div class="row"><span>Interés aplicado</span><strong>$ {interest_amt:.2f}</strong></div>
    <div class="row"><span>Capital aplicado</span><strong>$ {capital_amt:.2f}</strong></div>

    <div class="divider"></div>

    <div class="row total">
      <span>Total pagado</span>
      <strong>$ {total_amount:.2f}</strong>
    </div>

    <div class="thanks">
      Gracias por preferirnos 🙏<br>
      Agradecemos su pago y confianza.
    </div>

    <div class="contact">
      📍 Av. Rexach 671 Calle 14, San Juan<br>
      Puerto Rico, 00915<br><br>
      📞 787-320-5842 · 320-414-2211<br>
      📱 <strong>787-451-4342</strong>
    </div>

    <div class="footer">
      Instagram: <strong>@worldjewelrypr</strong>
    </div>

    <button class="print-btn" onclick="window.print()">
      🖨️ Imprimir recibo
    </button>

  </div>
</div>
"""

    return render_page(body, title="Recibo de pago", active="loans")

# ====== Estimador de interés mensual por rango ======
INTEREST_CALC_TPL = """
<div class="max-w-xl mx-auto glass p-6 rounded-2xl">
  <h2 class="text-xl font-bold text-yellow-300 mb-3">
    Interés por meses - Empeño #{{ row.id }}
  </h2>

  <form method="get" class="grid grid-cols-2 gap-2 mb-3">
    <div>
      <label class="text-xs">Desde (mes)</label>
      <input type="month" name="from_m" value="{{ from_m or default_from }}"
             class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div>
      <label class="text-xs">Hasta (mes)</label>
      <input type="month" name="to_m" value="{{ to_m or default_to }}"
             class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>

    <div class="col-span-2 flex gap-2">
      <button class="gold-gradient text-stone-900 font-semibold px-4 py-2 rounded-xl">
        Calcular
      </button>
      <a href="{{ url_for('index') }}"
         class="px-4 py-2 rounded-xl border border-yellow-200/30">
        Volver
      </a>
    </div>
  </form>

  {% if rows is not none %}
    <div class="overflow-auto rounded-xl border border-yellow-200/30">
      <table class="min-w-full text-sm">
        <thead class="thead-gold">
          <tr>
            <th class="py-2 pl-3">Mes</th>
            <th class="text-right pr-3">Interés</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-stone-800/40 bg-black/40">
          {% for mk, mi in rows %}
            <tr>
              <td class="py-2 pl-3">{{ mk }}</td>
              <td class="text-right pr-3">${{ '%.2f'|format(mi) }}</td>
            </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    <div class="text-right mt-2">
      Total ({{ rows|length }} mes/es):
      <b>${{ '%.2f'|format(total) }}</b>
    </div>
  {% endif %}
</div>
"""

@app.route("/interes/<int:loan_id>")
@login_required
def interest_calc_page(loan_id:int):
    with closing(get_db()) as conn:
        row = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
    if not row: return "No encontrado", 404
    start = parse_dt(row["created_at"]).date()
    today = date.today()
    default_from = f"{start.year:04d}-{start.month:02d}"
    default_to = f"{today.year:04d}-{today.month:02d}"
    from_m = request.args.get("from_m", default_from)
    to_m = request.args.get("to_m", default_to)
    rows = None
    total = 0.0
    if from_m and to_m:
        rows, total = monthly_interest_breakdown(row, from_m, to_m)
    body = render_template_string(INTEREST_CALC_TPL, row=row, rows=rows, total=total, from_m=from_m, to_m=to_m,
                                  default_from=default_from, default_to=default_to)
    return render_page(body, title="Interés por meses", active="loans")

# ====== Pagos con fechas y modo de aplicación ======
# ====== Pagos con historial y recibos ======
PAY_TPL = """
<h2 class="text-xl font-bold text-yellow-300 mb-3">
  Pago — empeño #{{ row.id }} ({{ row.customer_name }})
</h2>

<div class="glass p-4 rounded-2xl mb-4 text-sm">
  <div class="flex justify-between">
    <span>Capital pendiente</span>
    <b>${{ '%.2f'|format(capital_pendiente) }}</b>
  </div>
  <div class="flex justify-between">
    <span>Interés pendiente al {{ as_of }}</span>
    <b>${{ '%.2f'|format(interest_due) }}</b>
  </div>
  <div class="flex justify-between text-yellow-300 text-lg font-extrabold mt-2">
    <span>TOTAL ADEUDADO</span>
    <span>${{ '%.2f'|format(total_debiendo) }}</span>
  </div>
</div>

<form method="post" class="glass p-4 rounded-2xl space-y-3">

  <div class="grid md:grid-cols-6 gap-2">
    <div class="md:col-span-2">
      <label class="text-xs">Desde (opcional)</label>
      <input name="from_date" type="date"
             class="w-full rounded-xl border bg-black/40 p-2"/>
    </div>

    <div class="md:col-span-2">
      <label class="text-xs">Hasta</label>
      <input name="as_of_date" type="date" value="{{ as_of }}" required
             class="w-full rounded-xl border bg-black/40 p-2"/>
    </div>

    <div class="md:col-span-2">
      <label class="text-xs">Aplicar a</label>
      <select name="apply_mode"
              class="w-full rounded-xl border bg-black/40 p-2">
        <option value="AUTO">AUTO (interés → capital)</option>
        <option value="SOLO_INTERES">SOLO INTERÉS</option>
        <option value="SOLO_CAPITAL">SOLO CAPITAL</option>
      </select>
    </div>

    <div class="md:col-span-2">
      <label class="text-xs">Monto</label>
      <input name="amount" type="number" step="0.01" required
             class="w-full rounded-xl border bg-black/40 p-2"/>
    </div>
  </div>

  <input name="notes" placeholder="Notas (opcional)"
         class="w-full rounded-xl border bg-black/40 p-2"/>

  <button class="gold-gradient px-4 py-2 rounded-xl">
    Registrar pago
  </button>
</form>

<h3 class="text-lg font-bold text-yellow-300 mt-8">
  Historial de pagos
</h3>

<table class="w-full text-sm mt-3 border rounded-xl overflow-hidden">
  <thead>
    <tr>
      <th class="p-2">Pago</th>
      <th>Fecha</th>
      <th>Monto</th>
      <th>Detalle</th>
      <th>Notas</th>
      <th>Recibo</th>
    </tr>
  </thead>

  <tbody>
  {% for p in payments %}
    <tr class="border-t">
      <td class="p-2 font-bold text-yellow-300">
        Pago #{{ loop.index }}
      </td>

      <td>{{ p['paid_date'] }}</td>

      <td class="font-bold">
        ${{ '%.2f'|format(p['total_amount']) }}
      </td>

      <td class="text-xs">
        {% if p['interest_amount'] > 0 %}
          Interés: ${{ '%.2f'|format(p['interest_amount']) }}<br>
        {% endif %}
        {% if p['capital_amount'] > 0 %}
          Capital: ${{ '%.2f'|format(p['capital_amount']) }}
        {% endif %}
      </td>

      <td>{{ p['notes'] or '' }}</td>

      <td>
        <a href="{{ url_for('payment_receipt', payment_id=p['receipt_id']) }}">
          Ver recibo
        </a>
      </td>
    </tr>
  {% else %}
    <tr>
      <td colspan="6" class="p-3 text-center">
        No hay pagos registrados
      </td>
    </tr>
  {% endfor %}
  </tbody>
</table>
"""

@app.route("/pago/<int:loan_id>", methods=["GET", "POST"])
@login_required
def payment_page(loan_id: int):

    # =========================
    # POST → REGISTRAR PAGO
    # =========================
    if request.method == "POST":

        amt = float(request.form.get("amount", 0) or 0)
        notes = request.form.get("notes", "").strip()
        mode = (request.form.get("apply_mode", "AUTO") or "AUTO").upper()

        if amt <= 0:
            return "Monto inválido", 400

        try:
            as_of = datetime.strptime(
                request.form.get("as_of_date", date.today().isoformat()),
                "%Y-%m-%d"
            ).date()
        except Exception:
            as_of = date.today()

        from_str = request.form.get("from_date", "").strip()
        start_override = None
        if from_str:
            try:
                start_override = datetime.strptime(from_str, "%Y-%m-%d").date()
            except Exception:
                start_override = None

        paid_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with closing(get_db()) as conn:

            loan = conn.execute(
                "SELECT * FROM loans WHERE id=?",
                (loan_id,)
            ).fetchone()

            if not loan:
                return "No encontrado", 404

            interest_due = interest_due_as_of(loan_id, as_of, start_override)

            to_interest = min(amt, interest_due)
            to_principal = max(0.0, amt - to_interest)

            if mode == "SOLO_INTERES":
                to_interest = amt
                to_principal = 0.0
            elif mode == "SOLO_CAPITAL":
                to_interest = 0.0
                to_principal = amt

            if to_interest > 0:
                conn.execute("""
                    INSERT INTO payments (loan_id, paid_at, amount, type, notes)
                    VALUES (?,?,?,?,?)
                """, (loan_id, paid_ts, round(to_interest, 2), "INTERES", notes))

            if to_principal > 0:
                conn.execute("""
                    INSERT INTO payments (loan_id, paid_at, amount, type, notes)
                    VALUES (?,?,?,?,?)
                """, (loan_id, paid_ts, round(to_principal, 2), "ABONO", notes))

                conn.execute("""
                    UPDATE loans
                    SET amount = amount - ?
                    WHERE id=?
                """, (round(to_principal, 2), loan_id))

            conn.execute("""
                INSERT INTO cash_movements (when_at, concept, amount, ref)
                VALUES (?,?,?,?)
            """, (now_ts, f"Pago empeño #{loan_id}", round(amt, 2), "PAY"))

            conn.commit()

        return redirect(url_for("payment_page", loan_id=loan_id))

    # =========================
    # GET → MOSTRAR FORM + HISTORIAL
    # =========================
    with closing(get_db()) as conn:

        row = conn.execute(
            "SELECT * FROM loans WHERE id=?",
            (loan_id,)
        ).fetchone()

        if not row:
            return "No encontrado", 404

        as_of = date.today()

        interest_due = interest_due_as_of(loan_id, as_of, None)
        capital_pendiente = float(row["amount"] or 0.0)
        total_debiendo = capital_pendiente + interest_due

        # ===== HISTORIAL AGRUPADO POR EVENTO DE PAGO =====
        payments = conn.execute("""
            SELECT
                DATE(paid_at) AS paid_date,
                SUM(amount) AS total_amount,
                SUM(CASE WHEN type='INTERES' THEN amount ELSE 0 END) AS interest_amount,
                SUM(CASE WHEN type='ABONO' THEN amount ELSE 0 END) AS capital_amount,
                GROUP_CONCAT(notes, ' | ') AS notes,
                MIN(id) AS receipt_id
            FROM payments
            WHERE loan_id = ?
            GROUP BY paid_at
            ORDER BY paid_at ASC
        """, (loan_id,)).fetchall()

    body = render_template_string(
        PAY_TPL,
        row=row,
        payments=payments,
        as_of=as_of,
        interest_due=interest_due,
        capital_pendiente=capital_pendiente,
        total_debiendo=total_debiendo
    )

    return render_page(body, title="Pago", active="loans")



# ====== Confirmación de eliminación de Empeños ======
CONFIRM_DELETE_LOAN_TPL = """
<div class="max-w-md mx-auto glass p-6 rounded-2xl">
  <h2 class="text-xl font-bold text-yellow-300 mb-2">Eliminar empeño</h2>
  <p class="text-sm mb-3">Vas a eliminar el empeño <b>#{{ loan.id }}</b> del cliente <b>{{ loan.customer_name }}</b>. Esta acción no se puede deshacer.</p>
  {% if error %}<div class="mb-3 p-2 bg-red-900/40 border border-red-700 rounded">{{ error }}</div>{% endif %}
  <form method="post" action="{{ url_for('loan_delete', loan_id=loan.id) }}" class="space-y-3">
    <label class="text-xs">Confirma tu contraseña</label>
    <input name="password" type="password" placeholder="Tu contraseña" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    <div class="flex gap-2">
      <button class="px-4 py-2 rounded-xl bg-red-700 hover:bg-red-800">Eliminar definitivamente</button>
      <a href="{{ url_for('index') }}" class="px-4 py-2 rounded-xl border border-yellow-200/30">Cancelar</a>
    </div>
  </form>
</div>
"""

@app.route("/empenos/confirm/<int:loan_id>")
@login_required
def loan_confirm_delete(loan_id:int):
    with closing(get_db()) as conn:
        loan = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
    if not loan: return "No encontrado", 404
    return render_page(render_template_string(CONFIRM_DELETE_LOAN_TPL, loan=loan, error=None), title="Eliminar empeño", active="loans")

@app.route("/empenos/delete/<int:loan_id>", methods=["POST"])
@login_required
def loan_delete(loan_id:int):
    password = request.form.get("password","")
    with closing(get_db()) as conn:
        user = conn.execute("SELECT * FROM users WHERE id=?", (session.get("uid"),)).fetchone()
        loan = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
        if not user or not check_password_hash(user["pass_hash"], password):
            return render_page(render_template_string(CONFIRM_DELETE_LOAN_TPL, loan=loan, error="Contraseña incorrecta"), title="Eliminar empeño", active="loans")
        conn.execute("DELETE FROM loans WHERE id=?", (loan_id,))
        conn.commit()
    return redirect(url_for("index"))

# ===============================
# EMPEÑO → MARCAR COMO PERDIDO
# ===============================
@app.route("/empenos/perdido/<int:loan_id>")
@login_required
def loan_mark_lost(loan_id):

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with closing(get_db()) as conn:
        loan = conn.execute(
            "SELECT * FROM loans WHERE id=?",
            (loan_id,)
        ).fetchone()

        if not loan:
            return "Empeño no encontrado", 404

        # 1️⃣ Marcar empeño como PERDIDO
        conn.execute("""
            UPDATE loans
            SET status='PERDIDO'
            WHERE id=?
        """, (loan_id,))

        # 2️⃣ Pasar artículo a INVENTARIO
        conn.execute("""
            INSERT INTO inventory_items (
                item_desc,
                status,
                created_at
            ) VALUES (?,?,?)
        """, (
            f"{loan['item_name']} - Cliente {loan['customer_name']} (Empeño #{loan_id})",
            "EN_VENTA",
            now
        ))

        conn.commit()

    return redirect(url_for("empenos_index"))

INVENTORY_TPL = """
<h2 class="text-xl font-bold text-yellow-300 mb-3">
  Inventario — Empeños perdidos
</h2>

<div class="glass rounded-2xl p-4">

  <div class="overflow-auto rounded-xl border border-yellow-200/30">
    <table class="min-w-full text-sm">
      <thead class="thead-gold">
        <tr>
          <th class="py-2 pl-3">ID</th>
          <th>Descripción</th>
          <th>Status</th>
          <th class="text-right pr-3">Acciones</th>
        </tr>
      </thead>

      <tbody class="divide-y divide-stone-800/40 bg-black/40">

      {% for item in rows %}
        <tr>
          <td class="py-2 pl-3">{{ item.id }}</td>
          <td>{{ item.item_desc }}</td>
          <td>
            {% if item.status == 'PERDIDO' %}
              <span class="text-red-400 font-semibold">PERDIDO</span>
            {% elif item.status == 'VENDIDO' %}
              <span class="text-emerald-400 font-semibold">VENDIDO</span>
            {% else %}
              {{ item.status }}
            {% endif %}
          </td>

          <td class="text-right pr-3">

            {% if item.status == 'PERDIDO' %}
              <form method="post"
                    action="{{ url_for('inventory_sell', item_id=item.id) }}"
                    class="flex gap-2 justify-end">

                <input type="number"
                       name="price"
                       step="0.01"
                       placeholder="Precio"
                       required
                       class="w-24 rounded-xl border border-yellow-200/30 bg-black/40 p-1 text-sm"/>

                <button
                  class="bg-emerald-700 hover:bg-emerald-800 text-white px-3 py-1 rounded-xl text-sm">
                  💰 Vender
                </button>
              </form>
            {% else %}
              <span class="text-stone-400 text-sm">✔ Cerrado</span>
            {% endif %}

          </td>
        </tr>
      {% endfor %}

      {% if not rows %}
        <tr>
          <td colspan="4" class="py-4 text-center text-yellow-200/60">
            No hay artículos en inventario
          </td>
        </tr>
      {% endif %}

      </tbody>
    </table>
  </div>

</div>
"""



# ====== Caja (+ eliminar) ======
CASH_TPL = """
<h2 class="text-xl font-bold text-yellow-300 mb-3">Caja</h2>
<form method="post" class="glass p-4 rounded-2xl space-y-2">
  <div class="grid grid-cols-3 gap-2">
    <input name="concept" placeholder="Concepto" required class="rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    <input name="amount" type="number" step="0.01" placeholder="Monto (+ingreso / -egreso)" required class="rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    <input name="ref" placeholder="Referencia (opcional)" class="rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
  </div>
  <button class="gold-gradient text-stone-900 font-semibold px-4 py-2 rounded-xl">Registrar</button>
</form>
<div class="glass rounded-2xl p-4 mt-4">
  <h3 class="font-semibold mb-2">Movimientos recientes</h3>
  <div class="overflow-auto rounded-xl border border-yellow-200/30">
    <table class="min-w-full text-sm">
      <thead class="thead-gold"><tr><th class="py-2 pl-3">#</th><th>Fecha</th><th>Concepto</th><th>Ref</th><th class="text-right pr-3">Monto</th><th class="text-right pr-3 no-print">Acciones</th></tr></thead>
      <tbody class="divide-y divide-stone-800/40 bg-black/40">
        {% for m in rows %}
          <tr>
            <td class="py-2 pl-3">{{ m.id }}</td>
            <td>{{ m.when_at }}</td>
            <td>{{ m.concept }}</td>
            <td>{{ m.ref or '' }}</td>
            <td class="pr-3 text-right">${{ '%.2f'|format(m.amount) }}</td>
            <td class="pr-3 text-right no-print">
              <a href="{{ url_for('cash_confirm_delete', mov_id=m.id) }}" class="px-2 py-1 bg-red-700 rounded hover:bg-red-800">Eliminar</a>
            </td>
          </tr>
        {% endfor %}
        {% if not rows %}<tr><td class="py-2 pl-3" colspan="6">Sin movimientos</td></tr>{% endif %}
      </tbody>
    </table>
  </div>
</div>
"""

CONFIRM_DELETE_CASH_TPL = """
<div class="max-w-md mx-auto glass p-6 rounded-2xl">
  <h2 class="text-xl font-bold text-yellow-300 mb-2">Eliminar movimiento de caja</h2>
  <p class="text-sm mb-3">Vas a eliminar el movimiento <b>#{{ mov.id }}</b>: {{ mov.when_at }} — {{ mov.concept }} — ${{ '%.2f'|format(mov.amount) }}.</p>
  {% if error %}<div class="mb-3 p-2 bg-red-900/40 border border-red-700 rounded">{{ error }}</div>{% endif %}
  <form method="post" action="{{ url_for('cash_delete', mov_id=mov.id) }}" class="space-y-3">
    <label class="text-xs">Confirma tu contraseña</label>
    <input name="password" type="password" placeholder="Tu contraseña" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    <div class="flex gap-2">
      <button class="px-4 py-2 rounded-xl bg-red-700 hover:bg-red-800">Eliminar definitivamente</button>
      <a href="{{ url_for('cash') }}" class="px-4 py-2 rounded-xl border border-yellow-200/30">Cancelar</a>
    </div>
  </form>
</div>
"""
# ====== Caja (Resumen diario por cliente) ======

CASH_DAILY_TPL = """
<h2 class="text-xl font-bold text-yellow-300 mb-3">💵 Caja del día</h2>

<div class="grid md:grid-cols-3 gap-3 mb-4">
  <div class="glass rounded-2xl p-4">
    <div class="text-xs text-yellow-200/70">Total pagado hoy</div>
    <div class="text-2xl font-extrabold">${{ '%.2f'|format(t_total) }}</div>
  </div>
  <div class="glass rounded-2xl p-4">
    <div class="text-xs text-yellow-200/70">Interés cobrado hoy</div>
    <div class="text-2xl font-extrabold">${{ '%.2f'|format(t_int) }}</div>
  </div>
  <div class="glass rounded-2xl p-4">
    <div class="text-xs text-yellow-200/70">Capital cobrado hoy</div>
    <div class="text-2xl font-extrabold">${{ '%.2f'|format(t_cap) }}</div>
  </div>
</div>

<form method="get" class="glass p-4 rounded-2xl mb-4 grid md:grid-cols-4 gap-2">
  <div class="md:col-span-2">
    <label class="text-xs text-yellow-200/70">Fecha</label>
    <input type="date" name="d" value="{{ d }}" class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
  </div>

  <div class="md:col-span-2">
    <label class="text-xs text-yellow-200/70">Buscar (nombre)</label>
    <input name="q" value="{{ q or '' }}" placeholder="Ej: jose"
           class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
  </div>

  <div class="md:col-span-4">
    <button class="gold-gradient text-stone-900 font-semibold px-4 py-2 rounded-xl">
      Ver caja
    </button>
  </div>
</form>

<div class="glass rounded-2xl p-4">
  <h3 class="font-semibold mb-3">👤 Pagos del día por cliente</h3>

  <div class="space-y-3">
    {% for r in rows %}
      <div class="empeno-ficha">
        <div class="ficha-header">
          <div>{{ r.customer_name }}</div>
          <div>${{ '%.2f'|format(r.total) }}</div>
        </div>

        <div class="ficha-line">💸 Interés: <b>${{ '%.2f'|format(r.interes) }}</b></div>
        <div class="ficha-line">💰 Capital: <b>${{ '%.2f'|format(r.capital) }}</b></div>

        {% if r.loans_count %}
          <div class="ficha-docs">
            <span>Empeños: {{ r.loans_count }}</span>
            <span>Pagos: {{ r.payments_count }}</span>
          </div>
        {% endif %}
      </div>
    {% else %}
      <div class="text-center text-yellow-200/70 py-10">
        No hay pagos para esa fecha.
      </div>
    {% endfor %}
  </div>
</div>
"""



@app.route("/caja", methods=["GET"])
@login_required
def cash():

    # Fecha (por defecto hoy)
    d = request.args.get("d", date.today().isoformat())
    q = (request.args.get("q", "") or "").strip().lower()

    dfrom_ts = f"{d} 00:00:00"
    dto_ts   = f"{d} 23:59:59"

    with closing(get_db()) as conn:

        # Traer resumen por cliente desde payments + loans
        rows = conn.execute("""
            SELECT
                COALESCE(NULLIF(TRIM(l.customer_name),''),'(Sin nombre)') AS customer_name,

                SUM(CASE WHEN p.type='INTERES' THEN p.amount ELSE 0 END) AS interes,
                SUM(CASE WHEN p.type='ABONO' THEN p.amount ELSE 0 END)    AS capital,
                SUM(p.amount) AS total,

                COUNT(DISTINCT l.id) AS loans_count,
                COUNT(p.id) AS payments_count

            FROM payments p
            JOIN loans l ON l.id = p.loan_id
            WHERE p.paid_at BETWEEN ? AND ?
            GROUP BY COALESCE(NULLIF(TRIM(l.customer_name),''),'(Sin nombre)')
            ORDER BY total DESC
        """, (dfrom_ts, dto_ts)).fetchall()

    # Filtro por nombre (en python para no complicar SQL)
    fixed = []
    t_total = 0.0
    t_int   = 0.0
    t_cap   = 0.0

    for r in rows:
        r = dict(r)
        name = (r.get("customer_name") or "").strip()
        if q and q not in name.lower():
            continue

        r["interes"] = float(r.get("interes") or 0.0)
        r["capital"] = float(r.get("capital") or 0.0)
        r["total"]   = float(r.get("total") or 0.0)

        fixed.append(r)

        t_total += r["total"]
        t_int   += r["interes"]
        t_cap   += r["capital"]

    return render_page(
        render_template_string(
            CASH_DAILY_TPL,
            rows=fixed,
            d=d,
            q=q,
            t_total=t_total,
            t_int=t_int,
            t_cap=t_cap
        ),
        title="Caja",
        active="cash"
    )

# ====== REPORTES SIMPLES (3 OPCIONES) ======

REPORTS_TPL = """
<h2 class="text-xl font-bold text-yellow-300 mb-4">📊 Reportes</h2>

<form method="get" class="glass p-4 rounded-2xl grid md:grid-cols-4 gap-3 mb-5">

  <div>
    <label class="text-xs text-yellow-200">Desde</label>
    <input type="date" name="from" value="{{ dfrom }}"
           class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
  </div>

  <div>
    <label class="text-xs text-yellow-200">Hasta</label>
    <input type="date" name="to" value="{{ dto }}"
           class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
  </div>

  <div>
    <label class="text-xs text-yellow-200">Tipo de reporte</label>
    <select name="kind"
            class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2">
      <option value="intereses" {% if kind=='intereses' %}selected{% endif %}>
        💰 Intereses cobrados
      </option>
      <option value="capital" {% if kind=='capital' %}selected{% endif %}>
        💵 Capital recuperado
      </option>
      <option value="riesgo" {% if kind=='riesgo' %}selected{% endif %}>
        ⚠️ Empeños en riesgo
      </option>
    </select>
  </div>

  <div class="flex items-end">
    <button class="w-full gold-gradient text-stone-900 font-semibold px-4 py-2 rounded-xl">
      Ver reporte
    </button>
  </div>

</form>

<div class="glass rounded-2xl p-4">

{% if kind in ['intereses','capital'] %}

  <div class="overflow-auto rounded-xl border border-yellow-200/30">
    <table class="min-w-full text-sm">
      <thead class="thead-gold">
        <tr>
          <th class="py-2 pl-3">Fecha</th>
          <th>Empeño</th>
          <th>Tipo</th>
          <th class="text-right pr-3">Monto</th>
        </tr>
      </thead>
      <tbody class="divide-y divide-stone-800/40 bg-black/40">
        {% for r in rows %}
        <tr>
          <td class="py-2 pl-3">{{ r.paid_at[:10] }}</td>
          <td>#{{ r.loan_id }}</td>
          <td>{{ r.type }}</td>
          <td class="text-right pr-3">${{ '%.2f'|format(r.amount) }}</td>
        </tr>
        {% endfor %}
        {% if not rows %}
        <tr><td colspan="4" class="p-3 text-center text-yellow-200/60">Sin datos</td></tr>
        {% endif %}
      </tbody>
    </table>
  </div>

  <div class="text-right mt-3 text-lg">
    Total: <b class="text-yellow-300">${{ '%.2f'|format(total) }}</b>
  </div>

{% else %}

  <div class="overflow-auto rounded-xl border border-yellow-200/30">
    <table class="min-w-full text-sm">
      <thead class="thead-gold">
        <tr>
          <th class="py-2 pl-3">ID</th>
          <th>Cliente</th>
          <th>Artículo</th>
          <th>Monto</th>
          <th>Vence</th>
        </tr>
      </thead>
      <tbody class="divide-y divide-stone-800/40 bg-black/40">
        {% for r in rows %}
        <tr>
          <td class="py-2 pl-3">{{ r.id }}</td>
          <td>{{ r.customer_name }}</td>
          <td>{{ r.item_name }}</td>
          <td>${{ '%.2f'|format(r.amount) }}</td>
          <td class="text-red-400 font-semibold">{{ r.due_date }}</td>
        </tr>
        {% endfor %}
        {% if not rows %}
        <tr><td colspan="5" class="p-3 text-center text-yellow-200/60">Sin empeños en riesgo</td></tr>
        {% endif %}
      </tbody>
    </table>
  </div>

{% endif %}
</div>
"""

@app.route("/reportes")
@login_required
def reports():

    kind = request.args.get("kind", "intereses")
    dfrom = request.args.get("from", date.today().replace(day=1).isoformat())
    dto = request.args.get("to", date.today().isoformat())

    rows = []
    total = 0.0

    with closing(get_db()) as conn:

        if kind == "intereses":
            rows = conn.execute("""
                SELECT loan_id, paid_at, amount, type
                FROM payments
                WHERE type='INTERES'
                  AND paid_at BETWEEN ? AND ?
                ORDER BY paid_at DESC
            """, (dfrom+" 00:00:00", dto+" 23:59:59")).fetchall()
            total = sum(r["amount"] for r in rows)

        elif kind == "capital":
            rows = conn.execute("""
                SELECT loan_id, paid_at, amount, type
                FROM payments
                WHERE type='ABONO'
                  AND paid_at BETWEEN ? AND ?
                ORDER BY paid_at DESC
            """, (dfrom+" 00:00:00", dto+" 23:59:59")).fetchall()
            total = sum(r["amount"] for r in rows)

        else:  # EMPEÑOS EN RIESGO
            today = date.today().isoformat()
            rows = conn.execute("""
                SELECT id, customer_name, item_name, amount, due_date
                FROM loans
                WHERE status='ACTIVO'
                  AND due_date BETWEEN ? AND date(?, '+7 day')
                ORDER BY due_date
            """, (today, today)).fetchall()

    return render_page(
        render_template_string(
            REPORTS_TPL,
            rows=rows,
            total=total,
            kind=kind,
            dfrom=dfrom,
            dto=dto
        ),
        title="Reportes",
        active="reports"
    )

# ==============================
# CONFIGURACIÓN BÁSICA (SIMPLE)
# ==============================

SETTINGS_TPL = """
<h2 class="text-xl font-bold text-yellow-300 mb-4">Configuración</h2>

<form method="post" class="glass rounded-2xl p-5 space-y-4 max-w-xl">

  <div>
    <label class="text-xs text-yellow-200/70">Interés mensual por defecto (%)</label>
    <input name="default_interest_rate" value="{{ ir }}"
           class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
  </div>

  <div>
    <label class="text-xs text-yellow-200/70">Días del empeño</label>
    <input name="default_term_days" value="{{ td }}"
           class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
  </div>

  <div>
    <label class="text-xs text-yellow-200/70">Días de renovación</label>
    <input name="renew_days" value="{{ renew_days }}"
           class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
  </div>

  <button class="gold-gradient text-stone-900 font-semibold px-6 py-3 rounded-xl">
    Guardar configuración
  </button>

</form>
"""

@app.route("/config", methods=["GET","POST"])
def settings_page():

    if request.method == "POST":
        set_setting("default_interest_rate", request.form.get("default_interest_rate","20"))
        set_setting("default_term_days", request.form.get("default_term_days","90"))
        set_setting("renew_days", request.form.get("renew_days","30"))
        return redirect(url_for("settings_page"))

    ir = get_setting("default_interest_rate","20")
    td = get_setting("default_term_days","90")
    renew_days = get_setting("renew_days","30")

    return render_page(
        render_template_string(
            SETTINGS_TPL,
            ir=ir,
            td=td,
            renew_days=renew_days
        ),
        title="Configuración",
        active="settings"
    )


# ==============================
# INVENTARIO — EMPEÑOS PERDIDOS
# ==============================

INVENTORY_TPL = """
<h2 class="text-xl font-bold text-yellow-300 mb-4">
  📦 Inventario — Empeños perdidos
</h2>

<div class="space-y-4">

{% for r in rows %}
  <div class="glass p-4 rounded-2xl border border-yellow-200/20">

    <div class="text-lg font-semibold text-yellow-200">
      {{ r.item_name }}
    </div>

    <div class="text-sm text-stone-400 mt-1">
      Empeño #{{ r.id }} · {{ r.customer_name }} ·
      ${{ "%.2f"|format(r.amount) }}
    </div>

    <div class="mt-2 text-red-400 font-semibold">
      Estado: PERDIDO
    </div>

    <form method="post"
          action="{{ url_for('inventory_sell', loan_id=r.id) }}"
          class="mt-4 flex gap-2">

      <input type="number" step="0.01" name="price" required
             placeholder="Precio de venta"
             class="flex-1 rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>

      <button class="px-4 py-2 rounded-xl bg-emerald-600 text-black font-semibold">
        💰 Vender
      </button>

    </form>

  </div>
{% endfor %}

{% if not rows %}
  <div class="text-center text-yellow-200/70 py-10">
    No hay empeños perdidos
  </div>
{% endif %}

</div>
"""

@app.route("/inventario")
def inventory():
    with closing(get_db()) as conn:
        rows = conn.execute("""
            SELECT
                id,
                item_name,
                customer_name,
                amount
            FROM loans
            WHERE status = 'PERDIDO'
            ORDER BY id DESC
        """).fetchall()

    return render_page(
        render_template_string(INVENTORY_TPL, rows=rows),
        title="Inventario",
        active="inventory"
    )


@app.route("/inventario/vender/<int:loan_id>", methods=["POST"])
def inventory_sell(loan_id:int):

    price = float(request.form.get("price", 0) or 0)
    if price <= 0:
        return redirect(url_for("inventory"))

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with closing(get_db()) as conn:

        loan = conn.execute(
            "SELECT item_name FROM loans WHERE id=?",
            (loan_id,)
        ).fetchone()

        if not loan:
            return redirect(url_for("inventory"))

        # 1️⃣ Marcar empeño como vendido
        conn.execute(
            "UPDATE loans SET status='VENDIDO' WHERE id=?",
            (loan_id,)
        )

        # 2️⃣ Registrar dinero en CAJA
        conn.execute("""
            INSERT INTO cash_movements(when_at, concept, amount, ref)
            VALUES (?,?,?,?)
        """, (
            now,
            f"Venta empeño perdido #{loan_id} - {loan['item_name']}",
            price,
            "VENTA"
        ))

        conn.commit()

    return redirect(url_for("inventory"))


# ====== VENTAS ======
SALES_TPL = """
<h2 class="text-xl font-bold text-yellow-300 mb-3">Ventas — Artículos en venta</h2>
<section class="grid md:grid-cols-3 gap-6">
  <div class="glass rounded-2xl p-4">
    <h3 class="text-lg font-bold text-yellow-300 mb-2">Agregar a venta</h3>
    <form method="post" action="{{ url_for('sales_add') }}" class="space-y-2">
      <input name="item_desc" placeholder="Descripción del artículo" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
      <input name="price" type="number" step="0.01" placeholder="Precio" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
      <button class="gold-gradient text-stone-900 font-semibold px-4 py-2 rounded-xl">Guardar</button>
    </form>
  </div>
  <div class="md:col-span-2 glass rounded-2xl p-4">
    <div class="overflow-auto rounded-xl border border-yellow-200/30">
      <table class="min-w-full text-sm">
        <thead class="thead-gold"><tr><th class="py-2 pl-3">ID</th><th>Descripción</th><th>Precio</th><th>Status</th><th>Vendido</th><th class="text-right pr-3">Acciones</th></tr></thead>
        <tbody class="divide-y divide-stone-800/40 bg-black/40">
          {% for s in rows %}
            <tr>
              <td class="py-2 pl-3">{{ s.id }}</td>
              <td>{{ s.item_desc }}</td>
              <td>${{ '%.2f'|format(s.price) }}</td>
              <td>{{ s.status }}</td>
              <td>{{ s.sold_at or '' }}</td>
              <td class="text-right pr-3">
                {% if s.status != 'VENDIDO' %}
                  <form method="post" action="{{ url_for('sales_mark_sold', sale_id=s.id) }}" class="inline">
                    <button class="px-2 py-1 bg-emerald-700 rounded">Marcar vendido</button>
                  </form>
                {% endif %}
                <a href="{{ url_for('sales_confirm_delete', sale_id=s.id) }}" class="px-2 py-1 bg-red-700 rounded">Eliminar</a>
              </td>
            </tr>
          {% endfor %}
          {% if not rows %}<tr><td class="py-2 pl-3" colspan="6">Sin artículos</td></tr>{% endif %}
        </tbody>
      </table>
    </div>
  </div>
</section>
"""

CONFIRM_DELETE_SALE_TPL = """
<div class="max-w-md mx-auto glass p-6 rounded-2xl">
  <h2 class="text-xl font-bold text-yellow-300 mb-2">Eliminar artículo de ventas</h2>
  <p class="text-sm mb-3">Vas a eliminar el artículo <b>#{{ item.id }}</b>: {{ item.item_desc }} — estado: {{ item.status }}.</p>
  {% if error %}<div class="mb-3 p-2 bg-red-900/40 border border-red-700 rounded">{{ error }}</div>{% endif %}
  <form method="post" action="{{ url_for('sales_delete', sale_id=item.id) }}" class="space-y-3">
    <label class="text-xs">Confirma tu contraseña</label>
    <input name="password" type="password" placeholder="Tu contraseña" required class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    <div class="flex gap-2">
      <button class="px-4 py-2 rounded-xl bg-red-700 hover:bg-red-800">Eliminar definitivamente</button>
      <a href="{{ url_for('sales_page') }}" class="px-4 py-2 rounded-xl border border-yellow-200/30">Cancelar</a>
    </div>
  </form>
</div>
"""

@app.route("/ventas")
@login_required
def sales_page():
    with closing(get_db()) as conn:
        rows = conn.execute("SELECT * FROM sales ORDER BY id DESC LIMIT 500").fetchall()
    return render_page(render_template_string(SALES_TPL, rows=rows), title="Ventas", active="sales")

@app.route("/ventas/nuevo", methods=["POST"])
@login_required
def sales_add():
    desc = request.form.get("item_desc","").strip()
    price = float(request.form.get("price",0) or 0)
    if not desc or price <= 0:
        return redirect(url_for("sales_page"))
    with closing(get_db()) as conn:
        conn.execute("INSERT INTO sales(item_desc,price,status) VALUES (?,?,?)", (desc, price, "EN_VENTA"))
        conn.commit()
    return redirect(url_for("sales_page"))

@app.route("/ventas/vender/<int:sale_id>", methods=["POST"])
@login_required
def sales_mark_sold(sale_id:int):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with closing(get_db()) as conn:
        conn.execute("UPDATE sales SET status='VENDIDO', sold_at=? WHERE id=?", (now, sale_id))
        conn.commit()
    return redirect(url_for("sales_page"))

@app.route("/ventas/confirm/<int:sale_id>")
@login_required
def sales_confirm_delete(sale_id:int):
    with closing(get_db()) as conn:
        item = conn.execute("SELECT * FROM sales WHERE id=?", (sale_id,)).fetchone()
    if not item: return "No encontrado", 404
    return render_page(render_template_string(CONFIRM_DELETE_SALE_TPL, item=item, error=None), title="Eliminar venta", active="sales")

@app.route("/ventas/delete/<int:sale_id>", methods=["POST"])
@login_required
def sales_delete(sale_id:int):
    password = request.form.get("password","")
    with closing(get_db()) as conn:
        user = conn.execute("SELECT * FROM users WHERE id=?", (session.get("uid"),)).fetchone()
        item = conn.execute("SELECT * FROM sales WHERE id=?", (sale_id,)).fetchone()
        if not user or not check_password_hash(user["pass_hash"], password):
            return render_page(render_template_string(CONFIRM_DELETE_SALE_TPL, item=item, error="Contraseña incorrecta"), title="Eliminar venta", active="sales")
        conn.execute("DELETE FROM sales WHERE id=?", (sale_id,))
        conn.commit()
    return redirect(url_for("sales_page"))

# ====== Uploads fuera del exe ======
@app.route("/uploads/<path:filename>")
def uploads(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# ====== Export CSV ======
@app.route("/export.csv")
@login_required
def export_csv():
    with closing(get_db()) as conn:
        rows = conn.execute("SELECT * FROM loans ORDER BY id DESC").fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id","created_at","item_name","weight_grams","customer_name","customer_id","phone","amount","interest_rate","due_date","photo_path","status","redeemed_at"])
    for r in rows:
        writer.writerow([r["id"], r["created_at"], r["item_name"], r["weight_grams"], r["customer_name"], r["customer_id"], r["phone"],
                        r["amount"], r["interest_rate"], r["due_date"], r["photo_path"], r["status"], r["redeemed_at"]])
    csv_data = output.getvalue().encode("utf-8")
    return Response(csv_data, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=empenos.csv"})

# ====== Empeño retirado (marcar) ======
@app.route("/redeem/<int:loan_id>", methods=["POST"])
@login_required
def mark_redeemed(loan_id: int):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with closing(get_db()) as conn:
        conn.execute("UPDATE loans SET status='RETIRADO', redeemed_at=? WHERE id=?", (now, loan_id))
        conn.commit()
    return redirect(url_for("index"))

# ====== Usuarios (placeholder visual) ======
@app.route("/usuarios")
@login_required
def users_page():
    body = """
    <h2 class="text-xl font-bold text-yellow-300 mb-3">Usuarios y permisos</h2>
    <p class="glass p-4 rounded-2xl">La gestión completa de usuarios está en Configuración ➜ Usuarios.</p>
    """
    return render_page(body, title="Usuarios", active="users")

# ====== Facturación (simple): abrir ticket por # de empeño ======
FACT_TPL = """
<div class="max-w-xl mx-auto glass p-6 rounded-2xl">
  <h2 class="text-xl font-bold text-yellow-300 mb-3">Facturación</h2>

  <form method="get" class="grid md:grid-cols-3 gap-2">
    <div class="md:col-span-2">
      <label class="text-xs"># de Empeño</label>
      <input name="loan_id" type="number" min="1"
             placeholder="Ej. 101"
             class="w-full rounded-xl border border-yellow-200/30 bg-black/40 p-2"/>
    </div>
    <div class="flex items-end">
      <button class="gold-gradient text-stone-900 font-semibold px-4 py-2 rounded-xl">
        Abrir Ticket / Recibo
      </button>
    </div>
  </form>

  <div class="mt-4 text-sm text-yellow-200/80">
    Tip: también puedes entrar desde Empeños ➜ “Recibo”.
  </div>

  <h3 class="text-lg font-semibold mt-5 mb-2">Empeños recientes</h3>

  <div class="overflow-auto rounded-xl border border-yellow-200/30">
    <table class="min-w-full text-sm">
      <thead class="thead-gold">
        <tr>
          <th class="py-2 pl-3">#</th>
          <th>Cliente</th>
          <th>Artículo</th>
          <th>Monto</th>
          <th>Acción</th>
        </tr>
      </thead>

      <tbody class="divide-y divide-stone-800/40 bg-black/40">
        {% for r in rows %}
          <tr>
            <td class="py-2 pl-3">{{ r.id }}</td>
            <td>{{ r.customer_name }}</td>
            <td>{{ r.item_name }}</td>
            <td>${{ '%.2f'|format(r.amount or 0) }}</td>
            <td>
              <a href="{{ url_for('loan_ticket', loan_id=r.id) }}"
                 class="px-2 py-1 border border-yellow-200/40 rounded text-yellow-300 hover:bg-yellow-300 hover:text-black transition">
                Abrir Ticket
              </a>
            </td>
          </tr>
        {% endfor %}

        {% if not rows %}
          <tr>
            <td class="py-2 pl-3 text-center text-yellow-200/60" colspan="5">
              Sin datos
            </td>
          </tr>
        {% endif %}
      </tbody>
    </table>
  </div>
</div>
"""
@app.route("/empenos/legal/upload/<side>/<int:loan_id>", methods=["POST"])
@login_required
def upload_legal_id(side, loan_id):

    from pathlib import Path
    from werkzeug.utils import secure_filename

    file = request.files.get("file")
    if not file:
        return redirect(url_for("empeno_legal_view", loan_id=loan_id))

    upload_dir = Path("uploads/legal")
    upload_dir.mkdir(parents=True, exist_ok=True)

    fname = secure_filename(file.filename)
    final = upload_dir / f"{side}_{loan_id}_{fname}"
    file.save(final)

    col = "id_front_path" if side == "front" else "id_back_path"

    with get_db() as conn:
        conn.execute(
            f"UPDATE loans SET {col}=? WHERE id=?",
            (f"/uploads/legal/{final.name}", loan_id)
        )
        conn.commit()

    # 👇 ESTO ES LO QUE ACTIVA EL MODO VIEW
    return redirect(url_for("empeno_legal_view", loan_id=loan_id))
@app.route("/empenos/legal/view/<int:loan_id>", methods=["GET","POST"])
@login_required
def empeno_legal_view(loan_id):

    from contextlib import closing
    from pathlib import Path
    import base64, uuid

    upload_dir = Path("uploads/legal")
    upload_dir.mkdir(parents=True, exist_ok=True)

    with closing(get_db()) as conn:
        row = conn.execute(
            "SELECT * FROM loans WHERE id=?",
            (loan_id,)
        ).fetchone()

    if not row:
        return "No encontrado", 404

    # ========= GUARDAR FIRMA =========
    if request.method == "POST" and request.form.get("signature_data"):
        raw = request.form["signature_data"]
        img = base64.b64decode(raw.split(",")[1])

        fname = f"signature_{loan_id}_{uuid.uuid4().hex}.png"
        (upload_dir / fname).write_bytes(img)

        with closing(get_db()) as conn:
            conn.execute(
                "UPDATE loans SET signature_path=? WHERE id=?",
                (f"/uploads/legal/{fname}", loan_id)
            )
            conn.commit()

        return redirect(url_for("empeno_legal_view", loan_id=loan_id))

    id_front = row["id_front_path"]
    id_back = row["id_back_path"]
    signature = row["signature_path"]

    body = f"""
<style>
@media print {{
  button, form, nav, footer {{ display:none !important; }}
  body {{ background:white; }}
}}

.legal {{
  max-width:1000px;
  margin:40px auto;
  background:#ffffff;
  padding:40px;
  border-radius:20px;
  box-shadow:0 20px 60px rgba(0,0,0,.25);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto;
  color:#0f172a;
}}

.section {{ margin-top:30px; }}

.grid {{
  display:grid;
  grid-template-columns:1fr 1fr;
  gap:30px;
}}

.box {{
  background:#f8fafc;
  padding:16px;
  border-radius:14px;
  text-align:center;
}}

.box img {{
  width:100%;
  max-height:320px;
  object-fit:contain;
  border-radius:12px;
}}

canvas {{
  width:100%;
  height:220px;
  background:white;
  border:2px dashed #16a34a;
  border-radius:14px;
  touch-action:none;
}}

.btn {{
  background:#16a34a;
  color:white;
  padding:12px 26px;
  border-radius:999px;
  border:none;
  font-weight:900;
  cursor:pointer;
}}
</style>

<div class="legal">

<h2>📜 Contrato Legal de Empeño</h2>

<p><b>Cliente:</b> {row["customer_name"]}</p>
<p><b>Monto entregado:</b> USD$ {row["amount"]:.2f}</p>
<p><b>Fecha:</b> {row["created_at"][:10]}</p>

<hr>

<div class="section">
<b>DECLARACIÓN LEGAL</b>
<p>
El cliente <b>{row["customer_name"]}</b> declara de manera libre, voluntaria e
irrevocable que <b>ENTREGA UNA PRENDA EN GARANTÍA</b> a favor de
<b>WORLD JEWELRY</b>.
</p>
<p>
La prenda queda bajo custodia de WORLD JEWELRY hasta el pago total del capital,
intereses y cargos aplicables.
</p>
<p>
En caso de incumplimiento, el cliente autoriza expresamente a WORLD JEWELRY a
disponer de la prenda conforme a la ley vigente.
</p>
</div>

<hr>

<div class="section">
<b>🪪 Identificación del Cliente</b>

<div class="grid">

<div class="box">
<b>ID (Frente)</b><br><br>
{f"<img src='{id_front}'>" if id_front else f'''
<form method="post" action="/empenos/legal/upload/front/{loan_id}" enctype="multipart/form-data">
<input type="file" name="file" accept="image/*" required><br><br>
<button class="btn">Subir ID Frente</button>
</form>
'''}
</div>

<div class="box">
<b>ID (Atrás)</b><br><br>
{f"<img src='{id_back}'>" if id_back else f'''
<form method="post" action="/empenos/legal/upload/back/{loan_id}" enctype="multipart/form-data">
<input type="file" name="file" accept="image/*" required><br><br>
<button class="btn">Subir ID Atrás</button>
</form>
'''}
</div>

</div>
</div>

<hr>

<div class="section">
<b>✍️ Firma del Cliente</b><br><br>

{f"<img src='{signature}' style='max-width:420px'>" if signature else '''
<form method="post">
<canvas id="sig"></canvas>
<input type="hidden" name="signature_data" id="sigdata"><br><br>
<button type="submit" class="btn" onclick="saveSig()">Guardar firma</button>
</form>
'''}
</div>

<br>
<button class="btn" onclick="window.print()">🖨️ Imprimir contrato</button>

</div>

<script>
const canvas = document.getElementById("sig");
if (canvas) {{
  const ctx = canvas.getContext("2d");

  function resize() {{
    const r = canvas.getBoundingClientRect();
    canvas.width = r.width;
    canvas.height = r.height;
    ctx.lineWidth = 2;
    ctx.lineCap = "round";
    ctx.strokeStyle = "#000";
  }}
  resize();
  window.addEventListener("resize", resize);

  let drawing = false;

  function pos(e) {{
    const r = canvas.getBoundingClientRect();
    const p = e.touches ? e.touches[0] : e;
    return {{ x: p.clientX - r.left, y: p.clientY - r.top }};
  }}

  function start(e) {{
    drawing = true;
    const p = pos(e);
    ctx.beginPath();
    ctx.moveTo(p.x, p.y);
  }}

  function draw(e) {{
    if (!drawing) return;
    e.preventDefault();
    const p = pos(e);
    ctx.lineTo(p.x, p.y);
    ctx.stroke();
  }}

  function end() {{ drawing = false; }}

  canvas.addEventListener("mousedown", start);
  canvas.addEventListener("mousemove", draw);
  canvas.addEventListener("mouseup", end);
  canvas.addEventListener("touchstart", start, {{passive:false}});
  canvas.addEventListener("touchmove", draw, {{passive:false}});
  canvas.addEventListener("touchend", end);
}}

function saveSig() {{
  document.getElementById("sigdata").value =
    document.getElementById("sig").toDataURL("image/png");
}}
</script>
"""

    return render_page(body, title="Documento Legal", active="loans")




@app.route("/facturacion")
@login_required
def facturacion():
    loan_id = request.args.get("loan_id")
    if loan_id and str(loan_id).isdigit():
        return redirect(url_for("ticket", loan_id=int(loan_id)))
    with closing(get_db()) as conn:
        rows = conn.execute("SELECT id,customer_name,item_name,amount FROM loans ORDER BY id DESC LIMIT 20").fetchall()
    return render_page(render_template_string(FACT_TPL, rows=rows), title="Facturación", active="dashboard")

# ====== Main ======
@app.route("/inicio")
def root_redirect():
    return redirect(url_for("empenos_index"))

# ==============================
# 🔐 RESET TOTAL DEL SISTEMA (CLAVE 0219)
# ==============================
@app.route("/system/reset", methods=["GET", "POST"])
@login_required
def system_reset():

    from contextlib import closing
    import shutil

    ERROR = ""
    OK = ""

    if request.method == "POST":
        password = request.form.get("password", "").strip()

        if password != "0219":
            ERROR = "❌ Clave incorrecta"
        else:
            # ===== LIMPIAR BASE DE DATOS =====
            with closing(get_db()) as conn:
                cur = conn.cursor()

                cur.execute("DELETE FROM payments")
                cur.execute("DELETE FROM loans")
                cur.execute("DELETE FROM cash_movements")

                # Reiniciar IDs
                cur.execute("""
                    DELETE FROM sqlite_sequence
                    WHERE name IN ('payments','loans','cash_movements')
                """)

                conn.commit()

            # ===== LIMPIAR UPLOADS =====
            try:
                if UPLOAD_DIR.exists():
                    shutil.rmtree(UPLOAD_DIR)
                    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                print("Error limpiando uploads:", e)

            OK = "✅ SISTEMA LIMPIO — Todo fue borrado correctamente"

    return render_template_string("""
    <div style="max-width:420px;margin:60px auto;
                background:#111;color:#fff;
                padding:30px;border-radius:16px;
                font-family:Arial;text-align:center">

      <h2 style="color:#facc15">⚠️ RESET TOTAL DEL SISTEMA</h2>

      <p style="font-size:14px;color:#ccc">
        Esta acción elimina TODOS los empeños, pagos y caja.<br>
        <b>NO se puede deshacer.</b>
      </p>

      {% if ERROR %}
        <div style="background:#7f1d1d;padding:10px;border-radius:8px;margin-bottom:12px">
          {{ ERROR }}
        </div>
      {% endif %}

      {% if OK %}
        <div style="background:#14532d;padding:12px;border-radius:8px;margin-bottom:12px">
          {{ OK }}
        </div>
        <a href="/" style="color:#facc15">Volver al inicio</a>
      {% else %}
        <form method="post">
          <input type="password" name="password"
                 placeholder="Clave de seguridad"
                 style="width:100%;padding:10px;
                        border-radius:8px;border:none;
                        margin-bottom:14px">

          <button style="width:100%;padding:12px;
                         background:#dc2626;
                         color:white;font-weight:800;
                         border:none;border-radius:10px">
            🔥 BORRAR TODO
          </button>
        </form>
      {% endif %}
    </div>
    """, ERROR=ERROR, OK=OK)


    
    

if __name__ == "__main__":
    # abre el navegador automáticamente
    def _open(): time.sleep(1.0); webbrowser.open("http://127.0.0.1:5010")
    threading.Thread(target=_open, daemon=True).start()
    print(f"=== Iniciando {APP_BRAND} en http://127.0.0.1:5010 ===")
    app.run(debug=False, host="127.0.0.1", port=5010)

