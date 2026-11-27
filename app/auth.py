"""Comptes de l'équipe et connexion (1.8).

- Mots de passe hachés avec scrypt (bibliothèque standard), jamais stockés ni journalisés en clair.
- Session = cookie signé (HMAC avec SESSION_SECRET) : n° du compte, génération, expiration. Changer de mot de
  passe, désactiver un compte ou « déconnecter partout » augmente la génération : les anciens cookies ne valent plus.
- Toutes les routes /api/ demandent une session, sauf la connexion. Les requêtes qui modifient quelque chose
  doivent porter l'en-tête X-Requested-With (protection contre les requêtes venues d'un autre site).
- Administrateur : gère les comptes, la clé et les réglages Claude, la langue. Membre : tout le reste.
- Accès à Claude (1.9) : activé ou non compte par compte par l'administrateur. Sans accès, les routes qui appellent
  Claude ou montrent ses résultats et son journal répondent 403 ; l'interface masque tout ce qui touche à Claude.
- Premier démarrage : le compte administrateur ADMIN_EMAIL est créé avec ADMIN_PASSWORD.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import time
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config, db
from .i18n import tr

COOKIE = "kf_session"
MIN_PASSWORD = 10
router = APIRouter()

# Routes ouvertes sans session, et routes réservées à l'administrateur : (méthode ou "*", préfixe).
PUBLIC = {("POST", "/api/auth/login"), ("GET", "/api/auth/me")}
# Routes de Claude, réservées aux comptes qui y ont accès. Un administrateur garde toujours la configuration
# (clé, modèle, limite, journal) pour pouvoir la gérer.
CLAUDE_ROUTES = re.compile(r"^/api/(analyses/\d+/(ai(/|$)|ask$|suggest/terms/review$)|keywords/classify-ai$|ai/runs|config/ai)")
CLAUDE_ADMIN = re.compile(r"^/api/(config/ai|ai/runs$)")
ADMIN_ONLY = [("*", "/api/users"), ("PUT", "/api/config/ai"), ("POST", "/api/config/ai/test"), ("PUT", "/api/lang")]


# ------------------------------------------------------------------ mots de passe

def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def check_password(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except Exception:  # noqa: BLE001
        return False


_DUMMY = None


def _dummy_hash() -> str:
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(secrets.token_hex(8))
    return _DUMMY


# ------------------------------------------------------------------ cookie de session

def _sign(msg: str) -> str:
    return hmac.new(config.SESSION_SECRET.encode(), msg.encode(), hashlib.sha256).hexdigest()


def make_cookie(uid: int, gen: int) -> str:
    exp = int(time.time()) + config.SESSION_DAYS * 86400
    msg = f"{uid}.{gen}.{exp}"
    return msg + "." + _sign(msg)


def read_cookie(v: str | None) -> tuple[int, int] | None:
    try:
        uid, gen, exp, sig = (v or "").split(".")
        if not hmac.compare_digest(sig, _sign(f"{uid}.{gen}.{exp}")) or int(exp) < time.time():
            return None
        return int(uid), int(gen)
    except ValueError:
        return None


def is_https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def set_cookie(resp, request: Request, value: str) -> None:
    resp.set_cookie(COOKIE, value, max_age=config.SESSION_DAYS * 86400, httponly=True, samesite="lax",
                    secure=is_https(request), path="/")


def current_user(request: Request) -> dict | None:
    s = read_cookie(request.cookies.get(COOKIE))
    if not s:
        return None
    with db.tx() as c:
        r = c.execute("SELECT id, email, name, role, active, session_gen, claude FROM users WHERE id=?", (s[0],)).fetchone()
    if not r or not r["active"] or r["session_gen"] != s[1]:
        return None
    return {"id": r["id"], "email": r["email"], "name": r["name"], "role": r["role"], "claude": bool(r["claude"])}


async def middleware(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)
    method = request.method
    if method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "kf":
        return JSONResponse({"detail": tr("Requête refusée.")}, status_code=403)
    if (method, path) in PUBLIC:
        return await call_next(request)
    try:
        user = current_user(request)
    except Exception:  # noqa: BLE001  base injoignable
        return JSONResponse({"detail": tr("Base de données indisponible.")}, status_code=503)
    if not user:
        return JSONResponse({"detail": tr("Connexion nécessaire.")}, status_code=401)
    if user["role"] != "admin" and any(path.startswith(p) and m in ("*", method) for m, p in ADMIN_ONLY):
        return JSONResponse({"detail": tr("Réservé à l'administrateur.")}, status_code=403)
    if not user["claude"] and CLAUDE_ROUTES.match(path) and not (user["role"] == "admin" and CLAUDE_ADMIN.match(path)):
        return JSONResponse({"detail": tr("Claude n'est pas activé pour votre compte.")}, status_code=403)
    request.state.user = user
    return await call_next(request)


# ------------------------------------------------------------------ premier démarrage

def bootstrap_admin() -> None:
    """Crée l'administrateur ADMIN_EMAIL s'il n'existe aucun administrateur actif."""
    with db.tx() as c:
        c.execute("SELECT pg_advisory_xact_lock(7300119)")
        if c.execute("SELECT 1 FROM users WHERE role='admin' AND active=1").fetchone():
            return
        if len(config.ADMIN_PASSWORD) < MIN_PASSWORD:
            config.fail(f"aucun administrateur en base : ADMIN_PASSWORD (au moins {MIN_PASSWORD} caractères) "
                        "est obligatoire au premier démarrage")
        r = c.execute("SELECT id FROM users WHERE lower(email)=?", (config.ADMIN_EMAIL,)).fetchone()
        if r:
            c.execute("UPDATE users SET role='admin', active=1, password=?, session_gen=session_gen+1 WHERE id=?",
                      (hash_password(config.ADMIN_PASSWORD), r[0]))
        else:
            c.execute("INSERT INTO users (email, name, password, role) VALUES (?,?,?,'admin')",
                      (config.ADMIN_EMAIL, "", hash_password(config.ADMIN_PASSWORD)))
    print("compte administrateur créé", flush=True)


# ------------------------------------------------------------------ limite d'essais de connexion

_fails: dict[str, deque] = defaultdict(deque)
WINDOW, MAX_FAILS = 15 * 60, 10


def _ip(request: Request) -> str:
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


def _blocked(key: str) -> bool:
    q = _fails[key]
    while q and q[0] < time.time() - WINDOW:
        q.popleft()
    return len(q) >= MAX_FAILS


# ------------------------------------------------------------------ routes

class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


def _out(r) -> dict:
    return {"id": r["id"], "email": r["email"], "name": r["name"], "role": r["role"], "active": bool(r["active"]),
            "claude": bool(r["claude"]),
            "created": r["created"], "last_login": r["last_login"]}


@router.post("/api/auth/login")
def login(body: LoginIn, request: Request):
    ip = _ip(request)
    email = body.email.strip().lower()
    if _blocked(ip) or _blocked("mail:" + email):
        raise HTTPException(429, tr("Trop d'essais. Réessayez dans un quart d'heure."))
    with db.tx() as c:
        r = c.execute("SELECT * FROM users WHERE lower(email)=?", (email,)).fetchone()
        ok = check_password(body.password, r["password"] if r else _dummy_hash()) and r and r["active"]
        if ok:
            c.execute(f"UPDATE users SET last_login={db.NOW} WHERE id=?", (r["id"],))
    if not ok:
        _fails[ip].append(time.time())
        _fails["mail:" + email].append(time.time())
        print("connexion refusée", flush=True)
        raise HTTPException(401, tr("Adresse ou mot de passe incorrect."))
    resp = JSONResponse({"user": {"id": r["id"], "email": r["email"], "name": r["name"], "role": r["role"],
                                  "claude": bool(r["claude"])}})
    set_cookie(resp, request, make_cookie(r["id"], r["session_gen"]))
    print(f"connexion du compte {r['id']}", flush=True)
    return resp


@router.post("/api/auth/logout")
def logout(request: Request):
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@router.get("/api/auth/me")
def me(request: Request):
    try:
        user = current_user(request)
    except Exception:  # noqa: BLE001
        raise HTTPException(503, tr("Base de données indisponible."))
    if not user:
        raise HTTPException(401, tr("Connexion nécessaire."))
    return {"user": user}


class PasswordIn(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


@router.post("/api/auth/password")
def change_password(body: PasswordIn, request: Request):
    """Changer son propre mot de passe : les autres sessions de ce compte sont fermées."""
    uid = request.state.user["id"]
    if len(body.new) < MIN_PASSWORD:
        raise HTTPException(422, tr("Le mot de passe doit faire au moins {n} caractères.", n=MIN_PASSWORD))
    with db.tx() as c:
        r = c.execute("SELECT password, session_gen FROM users WHERE id=?", (uid,)).fetchone()
        if not check_password(body.current, r["password"]):
            raise HTTPException(422, tr("Mot de passe actuel incorrect."))
        gen = r["session_gen"] + 1
        c.execute("UPDATE users SET password=?, session_gen=? WHERE id=?", (hash_password(body.new), gen, uid))
    resp = JSONResponse({"ok": True})
    set_cookie(resp, request, make_cookie(uid, gen))
    return resp


@router.get("/api/users")
def list_users():
    with db.tx() as c:
        return [_out(r) for r in c.execute("SELECT * FROM users ORDER BY lower(email)")]


class UserIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    name: str = Field(default="", max_length=100)
    role: str = "member"
    password: str = Field(max_length=200)
    claude: bool = False


@router.post("/api/users")
def create_user(body: UserIn):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(422, tr("Adresse e-mail invalide."))
    if body.role not in ("admin", "member"):
        raise HTTPException(422, tr("Rôle inconnu."))
    if len(body.password) < MIN_PASSWORD:
        raise HTTPException(422, tr("Le mot de passe doit faire au moins {n} caractères.", n=MIN_PASSWORD))
    with db.tx() as c:
        if c.execute("SELECT 1 FROM users WHERE lower(email)=?", (email,)).fetchone():
            raise HTTPException(409, tr("Ce compte existe déjà."))
        uid = c.execute("INSERT INTO users (email, name, password, role, claude) VALUES (?,?,?,?,?) RETURNING id",
                        (email, body.name.strip(), hash_password(body.password), body.role,
                         int(body.claude))).fetchone()[0]
        r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    print(f"compte {uid} créé", flush=True)
    return _out(r)


class UserPatch(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    role: str | None = None
    active: bool | None = None
    claude: bool | None = None
    password: str | None = Field(default=None, max_length=200)


@router.put("/api/users/{uid}")
def update_user(uid: int, body: UserPatch, request: Request):
    me_id = request.state.user["id"]
    with db.tx() as c:
        r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not r:
            raise HTTPException(404, tr("Compte introuvable."))
        if uid == me_id and (body.active is False or body.role == "member"):
            raise HTTPException(422, tr("Vous ne pouvez pas retirer vos propres droits d'administrateur."))
        if body.role is not None and body.role not in ("admin", "member"):
            raise HTTPException(422, tr("Rôle inconnu."))
        bump = False
        if body.name is not None:
            c.execute("UPDATE users SET name=? WHERE id=?", (body.name.strip(), uid))
        if body.role is not None:
            c.execute("UPDATE users SET role=? WHERE id=?", (body.role, uid))
        if body.claude is not None:
            c.execute("UPDATE users SET claude=? WHERE id=?", (int(body.claude), uid))
        if body.active is not None:
            c.execute("UPDATE users SET active=? WHERE id=?", (int(body.active), uid))
            bump = bump or not body.active
        if body.password:
            if len(body.password) < MIN_PASSWORD:
                raise HTTPException(422, tr("Le mot de passe doit faire au moins {n} caractères.", n=MIN_PASSWORD))
            c.execute("UPDATE users SET password=? WHERE id=?", (hash_password(body.password), uid))
            bump = True
        if bump:
            c.execute("UPDATE users SET session_gen=session_gen+1 WHERE id=?", (uid,))
        r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return _out(r)


@router.delete("/api/users/{uid}")
def delete_user(uid: int, request: Request):
    if uid == request.state.user["id"]:
        raise HTTPException(422, tr("Vous ne pouvez pas supprimer votre propre compte."))
    with db.tx() as c:
        c.execute("DELETE FROM users WHERE id=?", (uid,))
    return {"ok": True}
