"""Infrastructure for a local-first web application. No application framework state in SQL."""
import hashlib
import hmac
import os
import secrets
import smtplib
import sqlite3
import time
from contextlib import contextmanager
from email.message import EmailMessage
from pathlib import Path

from fastapi import HTTPException, Request

ROOT = Path(__file__).resolve().parent
if (ROOT / ".env").is_file():
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if key.strip().isidentifier():
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
DB_PATH = Path(os.getenv("DATABASE_PATH", str(ROOT / "data" / "app.sqlite3")))
DEMO = os.getenv("DEMO_MODE", "1") == "1"


@contextmanager
def database(write=False):
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=8)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        if write:
            connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize(extra):
    with database() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
          password TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'owner');
        CREATE TABLE IF NOT EXISTS sessions (
          token TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS mail (
          id INTEGER PRIMARY KEY, recipient TEXT NOT NULL, subject TEXT NOT NULL,
          body TEXT NOT NULL, created INTEGER NOT NULL, sent INTEGER, attempts INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS throttles (bucket TEXT PRIMARY KEY, count INTEGER, expires INTEGER);
        """ + extra)


def password_hash(value):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", value.encode(), bytes.fromhex(salt), 600000)
    return salt + ":" + digest.hex()


def verify_password(value, encoded):
    salt, expected = encoded.split(":")
    actual = hashlib.pbkdf2_hmac("sha256", value.encode(), bytes.fromhex(salt), 600000).hex()
    return hmac.compare_digest(actual, expected)


def current_user(request: Request, db):
    authorization = request.headers.get("authorization", "")
    token = authorization[7:] if authorization.startswith("Bearer ") else request.cookies.get("session", "")
    digest = hashlib.sha256(token.encode()).hexdigest()
    row = db.execute("SELECT u.* FROM users u JOIN sessions s ON u.id=s.user_id WHERE s.token=? AND s.expires>?", (digest, int(time.time()))).fetchone()
    if not row:
        raise HTTPException(401, "Entre na sua conta para continuar.")
    return dict(row)


def set_session(response, user_id):
    token = secrets.token_urlsafe(40)
    with database(True) as db:
        db.execute("DELETE FROM sessions WHERE expires<?", (int(time.time()),))
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), user_id, int(time.time()) + 43200))
    response.set_cookie("session", token, httponly=True, samesite="lax", secure=os.getenv("COOKIE_SECURE", "0") == "1", max_age=43200)
    return response


def limit(db, key, maximum=10, seconds=60):
    now = int(time.time())
    db.execute("DELETE FROM throttles WHERE expires<?", (now,))
    db.execute("INSERT INTO throttles VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET count=count+1", (key, now + seconds))
    if db.execute("SELECT count FROM throttles WHERE bucket=?", (key,)).fetchone()[0] > maximum:
        raise HTTPException(429, "Muitas tentativas. Aguarde um minuto.")


def mail_tick():
    host = os.getenv("SMTP_HOST")
    if not host:
        return
    with database() as db:
        pending = db.execute("SELECT * FROM mail WHERE sent IS NULL AND attempts<5 ORDER BY id LIMIT 10").fetchall()
    for item in pending:
        try:
            message = EmailMessage()
            message["Subject"] = item["subject"]
            message["From"] = os.getenv("SMTP_FROM", "noreply@localhost")
            message["To"] = item["recipient"]
            message.set_content(item["body"])
            with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=8) as smtp:
                if os.getenv("SMTP_TLS", "1") == "1":
                    smtp.starttls()
                if os.getenv("SMTP_USER"):
                    smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                smtp.send_message(message)
            with database(True) as db:
                db.execute("UPDATE mail SET sent=? WHERE id=?", (int(time.time()), item["id"]))
        except (OSError, smtplib.SMTPException, ValueError):
            with database(True) as db:
                db.execute("UPDATE mail SET attempts=attempts+1 WHERE id=?", (item["id"],))


def queue_mail(db, recipient, subject, body):
    db.execute("INSERT INTO mail(recipient,subject,body,created) VALUES(?,?,?,?)", (recipient, subject, body, int(time.time())))


def guard_origin(request):
    origin = request.headers.get("origin")
    expected = os.getenv("PUBLIC_URL", str(request.base_url).rstrip("/"))
    if origin and origin.rstrip("/") != expected.rstrip("/"):
        raise HTTPException(403, "Origem da requisição não autorizada.")
