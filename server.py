"""RadarDev: analytics, tracked links and portfolio telemetry."""
import asyncio
import csv
import hashlib
import io
import json
import os
import secrets
import time
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core import DEMO, ROOT, current_user, database, guard_origin, initialize, limit, mail_tick, password_hash, queue_mail, set_session, verify_password

SCHEMA = """
CREATE TABLE IF NOT EXISTS sites(id TEXT PRIMARY KEY, owner INTEGER REFERENCES users(id), name TEXT, origin TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS links(id TEXT PRIMARY KEY, site TEXT REFERENCES sites(id), label TEXT, opened INTEGER, created INTEGER);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, site TEXT REFERENCES sites(id), visit TEXT, kind TEXT, name TEXT, seconds INTEGER, ref TEXT, country TEXT, created INTEGER, nonce TEXT UNIQUE, project TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS event_site_time ON events(site,created);
CREATE INDEX IF NOT EXISTS event_visit ON events(site,visit);
CREATE TABLE IF NOT EXISTS oauth_states(state TEXT PRIMARY KEY, expires INTEGER);
CREATE TABLE IF NOT EXISTS oauth_accounts(github_id INTEGER PRIMARY KEY, user_id INTEGER UNIQUE REFERENCES users(id), email TEXT);
CREATE TABLE IF NOT EXISTS donations(id TEXT PRIMARY KEY, amount INTEGER, status TEXT, created INTEGER);
"""


def seed():
    initialize(SCHEMA)
    with database(True) as db:
        if 'project' not in [row['name'] for row in db.execute('PRAGMA table_info(events)')]:
            db.execute("ALTER TABLE events ADD COLUMN project TEXT DEFAULT ''")
    if not DEMO:
        return
    with database(True) as db:
        if db.execute("SELECT id FROM users WHERE email='demo@radardev.local'").fetchone():
            return
        uid = db.execute("INSERT INTO users(name,email,password) VALUES(?,?,?)", ("Visitante", "demo@radardev.local", password_hash(secrets.token_urlsafe(32)))).lastrowid
        now = int(time.time())
        db.execute("INSERT INTO sites VALUES('demo',?,?,?,?)", (uid, "Meu portfólio", "http://localhost:8101", now))
        db.execute("INSERT INTO links VALUES('demo-link','demo','Candidatura · exemplo',NULL,?)", (now,))
        for index in range(168):
            stamp = now - (index * 3971)
            visit = f"sample-{index}"
            project = ["Mesa", "Pulso", "Arena"][index % 3]
            country = ["BR", "BR", "BR", "PT", "US"][index % 5]
            for kind, name, seconds in [("visit", "Portfólio", 0), ("attention", project, 12 + index % 94), ("section", "projetos", 8)]:
                db.execute("INSERT INTO events(site,visit,kind,name,seconds,ref,country,created) VALUES('demo',?,?,?,?,?,?,?)", (visit, kind, name, seconds, "demo-link" if index % 4 == 0 else "", country, stamp))
            if index % 3:
                db.execute("INSERT INTO events(site,visit,kind,name,seconds,ref,country,created) VALUES('demo',?,'click',?,0,'',?,?)", (visit, ["github", "demo", "cv", "email"][index % 4], country, stamp))


@asynccontextmanager
async def lifespan(app):
    seed()
    async def delivery():
        while True:
            await asyncio.to_thread(mail_tick)
            await asyncio.sleep(30)
    task = asyncio.create_task(delivery())
    yield
    task.cancel()


app = FastAPI(title="RadarDev API", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def browser_policy(request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path not in {"/api/events", "/api/payments/webhook"}:
        try:
            guard_origin(request)
        except HTTPException as error:
            return JSONResponse({"detail": error.detail}, error.status_code)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    return response


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default="Desenvolvedor", min_length=1, max_length=80)


@app.post("/api/register")
def register(body: Credentials):
    if "@" not in body.email:
        raise HTTPException(422, "Informe um e-mail válido.")
    with database(True) as db:
        email = body.email.strip().lower()
        limit(db, "register", 15)
        if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            raise HTTPException(409, "Este e-mail já está cadastrado.")
        uid = db.execute("INSERT INTO users(name,email,password) VALUES(?,?,?)", (body.name.strip(), email, password_hash(body.password))).lastrowid
    return set_session(JSONResponse({"ok": True}), uid)


@app.post("/api/login")
def login(body: Credentials):
    with database(True) as db:
        limit(db, "login:" + hashlib.sha256(body.email.lower().encode()).hexdigest())
    with database() as db:
        user = db.execute("SELECT * FROM users WHERE email=?", (body.email.lower().strip(),)).fetchone()
    if not user or not verify_password(body.password, user["password"]):
        raise HTTPException(401, "E-mail ou senha incorretos.")
    return set_session(JSONResponse({"ok": True}), user["id"])


@app.post("/api/demo")
def demo():
    if not DEMO:
        raise HTTPException(404, "Demonstração desativada.")
    with database() as db:
        uid = db.execute("SELECT id FROM users WHERE email='demo@radardev.local'").fetchone()[0]
    return set_session(JSONResponse({"ok": True}), uid)


@app.post("/api/logout")
def logout(request: Request):
    with database(True) as db:
        db.execute("DELETE FROM sessions WHERE token=?", (hashlib.sha256(request.cookies.get("session", "").encode()).hexdigest(),))
    response = JSONResponse({"ok": True})
    response.delete_cookie("session")
    return response


@app.get("/api/me")
def me(request: Request):
    with database() as db:
        user = current_user(request, db)
    return {"name": user["name"], "email": user["email"], "demo": user["email"] == "demo@radardev.local"}


@app.get("/api/config")
def config():
    return {"demo": DEMO, "github": bool(os.getenv("GITHUB_CLIENT_ID") and os.getenv("GITHUB_CLIENT_SECRET")), "payments": bool(os.getenv("STRIPE_SECRET_KEY")), "email": bool(os.getenv("SMTP_HOST"))}


@app.get("/auth/github")
def github_start():
    if not os.getenv("GITHUB_CLIENT_ID") or not os.getenv("GITHUB_CLIENT_SECRET"):
        raise HTTPException(503, "Configure o OAuth do GitHub ou use uma conta local.")
    state = secrets.token_urlsafe(32)
    with database(True) as db:
        db.execute("DELETE FROM oauth_states WHERE expires<?", (int(time.time()),))
        db.execute("INSERT INTO oauth_states VALUES(?,?)", (state, int(time.time()) + 600))
    response = RedirectResponse("https://github.com/login/oauth/authorize?" + urlencode({"client_id": os.environ["GITHUB_CLIENT_ID"], "state": state, "scope": "read:user user:email", "redirect_uri": os.environ["PUBLIC_URL"] + "/auth/github/callback"}))
    response.set_cookie("oauth_state", state, httponly=True, samesite="lax", max_age=600, secure=os.getenv("COOKIE_SECURE", "0") == "1")
    return response


@app.get("/auth/github/callback")
async def github_callback(request: Request, code: str, state: str):
    if not secrets.compare_digest(request.cookies.get("oauth_state", ""), state):
        raise HTTPException(400, "Sessão de login inválida. Tente novamente.")
    with database(True) as db:
        item = db.execute("DELETE FROM oauth_states WHERE state=? AND expires>? RETURNING state", (state, int(time.time()))).fetchone()
        if not item:
            raise HTTPException(400, "Login expirado.")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            token_reply = await client.post("https://github.com/login/oauth/access_token", data={"client_id": os.environ["GITHUB_CLIENT_ID"], "client_secret": os.environ["GITHUB_CLIENT_SECRET"], "code": code, "redirect_uri": os.environ["PUBLIC_URL"] + "/auth/github/callback"}, headers={"Accept": "application/json"})
            token_reply.raise_for_status()
            token = token_reply.json().get("access_token")
            if not token:
                raise HTTPException(400, "O GitHub recusou o login.")
            profile_reply = await client.get("https://api.github.com/user", headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"})
            profile_reply.raise_for_status()
            profile = profile_reply.json()
            emails_reply = await client.get("https://api.github.com/user/emails", headers={"Authorization": "Bearer " + token})
            emails_reply.raise_for_status()
            verified_email = next((item['email'] for item in emails_reply.json() if item.get('primary') and item.get('verified')), None)
    except httpx.HTTPError:
        raise HTTPException(502, "Não foi possível falar com o GitHub.")
    identity = f"github-{profile['id']}@radardev.oauth"
    with database(True) as db:
        user = db.execute("SELECT id FROM users WHERE email=?", (identity,)).fetchone()
        uid = user[0] if user else db.execute("INSERT INTO users(name,email,password) VALUES(?,?,?)", (profile.get("name") or profile["login"], identity, password_hash(secrets.token_urlsafe(40)))).lastrowid
        db.execute("INSERT INTO oauth_accounts VALUES(?,?,?) ON CONFLICT(github_id) DO UPDATE SET email=excluded.email", (profile['id'], uid, verified_email))
    response = set_session(RedirectResponse("/painel"), uid)
    response.delete_cookie("oauth_state")
    return response


class SiteBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    origin: str = Field(max_length=250)


def owned(db, request, sid):
    user = current_user(request, db)
    site = db.execute("SELECT * FROM sites WHERE id=? AND owner=?", (sid, user["id"])).fetchone()
    if not site:
        raise HTTPException(404, "Portfólio não encontrado.")
    return dict(site)


@app.get("/api/sites")
def sites(request: Request):
    with database() as db:
        user = current_user(request, db)
        return [dict(row) for row in db.execute("SELECT * FROM sites WHERE owner=? ORDER BY created", (user["id"],))]


@app.post("/api/sites")
def create_site(body: SiteBody, request: Request):
    parsed = urlparse(body.origin)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise HTTPException(422, "Use a origem completa: https://meuportfolio.com, sem caminho ou credenciais.")
    sid = secrets.token_urlsafe(12)
    with database(True) as db:
        user = current_user(request, db)
        if db.execute("SELECT count(*) FROM sites WHERE owner=?", (user["id"],)).fetchone()[0] >= 25:
            raise HTTPException(422, "Limite de 25 portfólios por conta.")
        db.execute("INSERT INTO sites VALUES(?,?,?,?,?)", (sid, user["id"], body.name.strip(), body.origin.rstrip("/"), int(time.time())))
    return {"id": sid}


@app.delete("/api/sites/{sid}")
def remove_site(sid: str, request: Request):
    with database(True) as db:
        owned(db, request, sid)
        if sid == "demo":
            raise HTTPException(403, "O portfólio de exemplo é compartilhado e não pode ser excluído.")
        db.execute("DELETE FROM events WHERE site=?", (sid,))
        db.execute("DELETE FROM links WHERE site=?", (sid,))
        db.execute("DELETE FROM sites WHERE id=?", (sid,))
    return {"ok": True}


class LinkBody(BaseModel):
    label: str = Field(min_length=1, max_length=80)


@app.get("/api/sites/{sid}/links")
def links(sid: str, request: Request):
    with database() as db:
        site = owned(db, request, sid)
        rows = [dict(row) for row in db.execute("SELECT l.*,count(DISTINCT e.visit) visits FROM links l LEFT JOIN events e ON e.ref=l.id AND e.site=l.site WHERE l.site=? GROUP BY l.id ORDER BY l.created DESC", (sid,))]
        for row in rows:
            row["url"] = site["origin"] + "/?ref=" + row["id"]
        return rows


@app.post("/api/sites/{sid}/links")
def create_link(sid: str, body: LinkBody, request: Request):
    lid = secrets.token_urlsafe(10)
    with database(True) as db:
        site = owned(db, request, sid)
        db.execute("INSERT INTO links VALUES(?,?,?,NULL,?)", (lid, sid, body.label.strip(), int(time.time())))
    return {"id": lid, "url": site["origin"] + "/?ref=" + lid}


@app.get("/api/sites/{sid}/timeline/{lid}")
def timeline(sid: str, lid: str, request: Request):
    with database() as db:
        owned(db, request, sid)
        return [dict(row) for row in db.execute("SELECT visit,kind,name,seconds,created FROM events WHERE site=? AND ref=? ORDER BY created DESC LIMIT 200", (sid, lid))]


class Event(BaseModel):
    site: str = Field(max_length=80)
    visit: str = Field(min_length=10, max_length=100)
    kind: str = Field(pattern="^(visit|attention|section|click|engaged)$")
    name: str = Field(default="", max_length=120)
    seconds: int = Field(default=0, ge=0, le=300)
    ref: str = Field(default="", max_length=80)
    nonce: str = Field(min_length=10, max_length=100)
    project: str = Field(default="", max_length=120)


@app.options("/api/events")
def event_options():
    return Response(status_code=204, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type"})


@app.post("/api/events")
async def collect(request: Request):
    if int(request.headers.get("content-length", "0")) > 8192:
        raise HTTPException(413, "Evento muito grande.")
    raw = await request.body()
    if len(raw) > 8192:
        raise HTTPException(413, "Evento muito grande.")
    try:
        event = Event.model_validate_json(raw)
    except ValueError:
        raise HTTPException(422, "Evento inválido.")
    if request.headers.get("dnt") == "1" or request.headers.get("sec-gpc") == "1":
        return Response(status_code=204, headers={"Access-Control-Allow-Origin": "*"})
    if any(bot in request.headers.get("user-agent", "").lower() for bot in ["bot", "crawler", "spider"]):
        return Response(status_code=204, headers={"Access-Control-Allow-Origin": "*"})
    with database(True) as db:
        site = db.execute("SELECT s.*,COALESCE(a.email,u.email) email FROM sites s JOIN users u ON u.id=s.owner LEFT JOIN oauth_accounts a ON a.user_id=u.id WHERE s.id=?", (event.site,)).fetchone()
        same_demo_origin = site and site["id"] == "demo" and DEMO and request.headers.get("origin") == str(request.base_url).rstrip("/")
        if not site or (request.headers.get("origin") != site["origin"] and not same_demo_origin):
            raise HTTPException(403, "Origem não cadastrada para este portfólio.")
        limit(db, "site:" + event.site, 10000)
        country = request.headers.get("cf-ipcountry", "").upper() if os.getenv("TRUST_CLOUDFLARE", "0") == "1" else ""
        if len(country) != 2 or not country.isalpha():
            country = "ND"
        ref = event.ref if db.execute("SELECT id FROM links WHERE site=? AND id=?", (event.site, event.ref)).fetchone() else ""
        inserted = db.execute("INSERT OR IGNORE INTO events(site,visit,kind,name,seconds,ref,country,created,nonce,project) VALUES(?,?,?,?,?,?,?,?,?,?)", (event.site, event.visit, event.kind, event.name, event.seconds, ref, country, int(time.time()), event.nonce, event.project)).rowcount
        if inserted and ref and db.execute("UPDATE links SET opened=? WHERE id=? AND opened IS NULL", (int(time.time()), ref)).rowcount:
            queue_mail(db, site["email"], "RadarDev · seu link foi aberto", f"O link {ref} do portfólio {site['name']} recebeu a primeira visita. Abra o RadarDev para acompanhar os eventos.")
    return JSONResponse({"ok": True}, headers={"Access-Control-Allow-Origin": "*"})


@app.get("/api/sites/{sid}/overview")
def overview(sid: str, request: Request, days: int = 7):
    days = min(max(days, 1), 90)
    now = int(time.time())
    with database() as db:
        owned(db, request, sid)
        since = now - (now % 86400) - (days - 1) * 86400
        events = [dict(row) for row in db.execute("SELECT visit,kind,name,seconds,ref,country,created,project FROM events WHERE site=? AND created>=? ORDER BY created", (sid, since))]
    visits, engaged, seen, opened, contacts = set(), set(), set(), set(), set()
    projects, dates, countries, conversions = defaultdict(lambda: {"seconds": 0, "visits": set(), "clicks": 0}), defaultdict(set), defaultdict(set), Counter()
    for item in events:
        visit = item["visit"]
        visits.add(visit)
        dates[datetime.fromtimestamp(item["created"], timezone.utc).strftime("%Y-%m-%d")].add(visit)
        countries[item["country"]].add(visit)
        if item["kind"] == "engaged" or item["seconds"] >= 10:
            engaged.add(visit)
        if item["kind"] == "attention":
            seen.add(visit)
            projects[item["name"]]["seconds"] += item["seconds"]
            projects[item["name"]]["visits"].add(visit)
        if item["kind"] == "click":
            if item["project"]:
                projects[item["project"]]["clicks"] += 1
            conversions[item["name"]] += 1
            opened.add(visit)
            if item["name"] in {"cv", "email", "linkedin", "whatsapp"}:
                contacts.add(visit)
    ranking = sorted([{"name": key, "seconds": value["seconds"], "visits": len(value["visits"]), "clicks":value["clicks"]} for key, value in projects.items()], key=lambda item: item["seconds"], reverse=True)
    daily = []
    for offset in reversed(range(days)):
        label = datetime.fromtimestamp(now - offset * 86400, timezone.utc).strftime("%Y-%m-%d")
        daily.append({"date": label, "visits": len(dates[label])})
    return {"visits": len(visits), "attention": round(sum(item["seconds"] for item in events) / max(len(visits), 1)), "clicks": sum(conversions.values()), "projects": ranking, "daily": daily, "countries": [{"country": key, "visits": len(value)} for key, value in sorted(countries.items(), key=lambda pair: len(pair[1]), reverse=True)], "conversions": dict(conversions), "funnel": [{"name": "Chegaram", "value": len(visits)}, {"name": "Ficaram 10s", "value": len(engaged)}, {"name": "Viram projetos", "value": len(seen)}, {"name": "Clicaram", "value": len(opened)}, {"name": "Contato", "value": len(contacts)}], "events": events[-30:][::-1]}


@app.get("/api/sites/{sid}/export")
def export(sid: str, request: Request):
    with database() as db:
        owned(db, request, sid)
        rows = db.execute("SELECT visit,kind,name,seconds,ref,country,created FROM events WHERE site=? ORDER BY created LIMIT 100000", (sid,)).fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["visita", "evento", "nome", "segundos", "referencia", "pais", "timestamp"])
    for row in rows:
        writer.writerow([("'" + item) if isinstance(item, str) and item.startswith(("=", "+", "-", "@")) else item for item in row])
    return Response(output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="radardev-eventos.csv"'})


class Donation(BaseModel):
    amount: int = Field(ge=500, le=100000)


@app.post("/api/donations")
def donate(body: Donation):
    key = os.getenv("STRIPE_SECRET_KEY")
    if not key:
        return {"demo": True, "message": "Demonstração: nenhum pagamento foi criado ou cobrado."}
    import stripe
    stripe.api_key = key
    base = os.environ["PUBLIC_URL"].rstrip("/")
    try:
        session = stripe.checkout.Session.create(mode="payment", line_items=[{"price_data": {"currency": "brl", "unit_amount": body.amount, "product_data": {"name": "Apoiar RadarDev"}}, "quantity": 1}], success_url=base + "/?apoio=sucesso", cancel_url=base + "/?apoio=cancelado")
    except stripe.StripeError:
        raise HTTPException(502, "O provedor de pagamentos está indisponível.")
    with database(True) as db:
        db.execute("INSERT INTO donations VALUES(?,?,'pending',?)", (session.id, body.amount, int(time.time())))
    return {"url": session.url, "demo": False}


@app.post("/api/payments/webhook")
async def payment_webhook(request: Request):
    import stripe
    if not os.getenv("STRIPE_WEBHOOK_SECRET"):
        raise HTTPException(503, "Webhook não configurado.")
    try:
        event = stripe.Webhook.construct_event(await request.body(), request.headers.get("stripe-signature", ""), os.environ["STRIPE_WEBHOOK_SECRET"])
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "Assinatura inválida.")
    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        if session.get("payment_status") == "paid":
            with database(True) as db:
                db.execute("UPDATE donations SET status='paid' WHERE id=? AND amount=?", (session["id"], session["amount_total"]))
    return {"received": True}


@app.get("/health")
def health():
    with database() as db:
        db.execute("SELECT 1")
    return {"status": "ok", "app": "RadarDev"}


@app.get("/t.js")
def tracker():
    return FileResponse(ROOT / "static" / "tracker.js", media_type="application/javascript")


@app.get("/portfolio")
def portfolio():
    return FileResponse(ROOT / "static" / "portfolio.html")


@app.get("/")
@app.get("/painel")
def home():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8101")))
