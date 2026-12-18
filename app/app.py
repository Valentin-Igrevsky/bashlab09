"""Local DAST lab: hardened version; demo accounts are for this stand only."""
import hmac
import operator
import os
import secrets
import sqlite3
from datetime import timedelta

from flask import Flask, abort, redirect, render_template_string, request, session, url_for, jsonify
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.serving import WSGIRequestHandler

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("APP_SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("APP_HTTPS") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
    MAX_CONTENT_LENGTH=16 * 1024,
)
DB_PATH = os.environ.get("APP_DB_PATH", "app.db")


def init_db():
    # This disposable lab database is recreated on startup, including password hashes.
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DROP TABLE IF EXISTS users")
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT UNIQUE, password TEXT, role TEXT)")
        conn.executemany(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            [(name, generate_password_hash(password), role) for name, password, role in
             [("admin", "admin123", "admin"), ("user", "user123", "user")]],
        )


@app.after_request
def security_headers(response):
    response.headers.update({
        "Content-Security-Policy": "default-src 'none'; script-src 'none'; style-src 'none'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Cache-Control": "no-store",
    })
    if app.config["SESSION_COOKIE_SECURE"]:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.route("/")
def index():
    return """<h1>DAST Demo App</h1>
    <ul>
      <li><a href="/echo?msg=Hello">Echo</a></li>
      <li><a href="/search?username=admin">Поиск</a></li>
      <li><a href="/login">Войти</a></li>
      <li><a href="/profile">Профиль</a></li>
      <li><a href="/admin">Администрирование</a></li>
      <li><a href="/files/">Файлы</a></li>
    </ul>"""


@app.route("/echo")
def echo():
    # User input is data in a fixed template: no HTML or Jinja evaluation.
    return render_template_string("<h2>Echo</h2><p>Сообщение: {{ msg }}</p><a href='/'>Назад</a>", msg=request.args.get("msg", ""))


@app.route("/search")
def search():
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT id, username, role FROM users WHERE username = ?", (request.args.get("username", ""),)).fetchall()
    return render_template_string("""<h2>Поиск пользователя</h2>
    {% if rows %}<ul>{% for id, username, role in rows %}<li>{{ id }} – {{ username }} ({{ role }})</li>{% endfor %}</ul>
    {% else %}<p>Ничего не найдено</p>{% endif %}<a href='/'>Назад</a>""", rows=rows)


def current_user():
    # Role comes from the database, user ID from a signed session cookie.
    with sqlite3.connect(DB_PATH) as conn:
        return conn.execute("SELECT id, username, role FROM users WHERE id = ?", (session.get("uid"),)).fetchone()


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        session.setdefault("csrf_token", secrets.token_urlsafe(32))
        return render_template_string("""<h2>Логин</h2><form method="post">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
        <label>Username: <input name="username" autocomplete="username"></label><br>
        <label>Password: <input type="password" name="password" autocomplete="current-password"></label><br>
        <button type="submit">Login</button></form><a href='/'>Назад</a>""", csrf_token=session["csrf_token"])
    token = session.get("csrf_token", "")
    if not token or not hmac.compare_digest(token, request.form.get("csrf_token", "")):
        abort(400)
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT id, password FROM users WHERE username = ?", (request.form.get("username", ""),)).fetchone()
    if row is None or not check_password_hash(row[1], request.form.get("password", "")):
        return "<h2>Неверные учетные данные</h2>", 401
    session.clear()
    session["uid"] = row[0]
    session.permanent = True
    return redirect(url_for("profile"))


@app.route("/profile")
def profile():
    user = current_user()
    return render_template_string("<h2>Профиль пользователя</h2><p>Имя: {{ username }}</p><p>Роль: {{ role }}</p>", username=user[1] if user else "guest", role=user[2] if user else "guest")


@app.route("/admin")
def admin():
    user = current_user()
    if user is None or user[2] != "admin":
        abort(403)
    return "<h2>Admin panel</h2><p>Секретные настройки приложения (демо).</p>"


@app.route("/files/")
@app.route("/files/<path:subpath>")
def files(subpath=""):
    # No public file publishing is required by this application.
    abort(403)


class QuietVersionHandler(WSGIRequestHandler):
    def version_string(self):
        return "LabServer"


@app.route("/calculate")
def calculate():
    operations = {"add": operator.add, "sub": operator.sub, "mul": operator.mul}
    if "expr" in request.args:
        abort(400)
    operation = operations.get(request.args.get("op", "add"))
    try:
        a, b = int(request.args.get("a", "0")), int(request.args.get("b", "0"))
    except ValueError:
        abort(400)
    if operation is None or abs(a) > 1_000_000 or abs(b) > 1_000_000:
        abort(400)
    return jsonify(result=operation(a, b))


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=8080, debug=False, request_handler=QuietVersionHandler)
