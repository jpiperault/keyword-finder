"""Version 1.8 : PostgreSQL, connexion de l'équipe, /health, migrations rejouables, clé Claude chiffrée."""
import os

from fastapi.testclient import TestClient

from app import config, db
from app.main import app

ADMIN = (os.environ["ADMIN_EMAIL"], os.environ["ADMIN_PASSWORD"])


def test_health_and_login_required():
    with TestClient(app, login=False) as c:
        assert c.get("/health").status_code == 200
        assert c.get("/api/keywords").status_code == 401
        assert c.get("/api/auth/me").status_code == 401
        assert c.get("/").status_code == 200   # la page s'affiche (écran de connexion)
        r = c.post("/api/auth/login", json={"email": ADMIN[0], "password": "mauvais"})
        assert r.status_code == 401
        r = c.post("/api/auth/login", json={"email": ADMIN[0].upper(), "password": ADMIN[1]})
        assert r.status_code == 200 and r.json()["user"]["role"] == "admin"
        assert c.get("/api/keywords").status_code == 200
        # requête qui modifie sans l'en-tête X-Requested-With : refusée (autre site)
        del c.headers["X-Requested-With"]
        assert c.post("/api/auth/logout").status_code == 403


def test_team_roles_and_sessions():
    with TestClient(app) as admin:
        r = admin.post("/api/users", json={"email": "Membre@Example.test", "name": "Membre", "role": "member",
                                           "password": "court"})
        assert r.status_code == 422
        r = admin.post("/api/users", json={"email": "Membre@Example.test", "name": "Membre", "role": "member",
                                           "password": "membre-mot-de-passe", "claude": True})
        assert r.status_code == 200
        uid = r.json()["id"]
        assert admin.post("/api/users", json={"email": "membre@example.test", "password": "x" * 12}).status_code == 409
        users = admin.get("/api/users").json()
        assert all("password" not in u for u in users)

        with TestClient(app, login=False) as m:
            assert m.post("/api/auth/login", json={"email": "membre@example.test",
                                                   "password": "membre-mot-de-passe"}).status_code == 200
            assert m.get("/api/spaces").status_code == 200          # un membre voit les espaces
            assert m.get("/api/users").status_code == 403           # mais pas l'équipe
            assert m.put("/api/lang", json={"lang": "en"}).status_code == 403
            assert m.put("/api/config/ai", json={"model": "claude-opus-5-5"}).status_code == 403
            assert m.get("/api/config/ai").status_code == 200       # lecture permise
            # changer son mot de passe garde la session courante
            assert m.post("/api/auth/password", json={"current": "faux-faux-faux", "new": "y" * 12}).status_code == 422
            assert m.post("/api/auth/password", json={"current": "membre-mot-de-passe",
                                                      "new": "nouveau-mot-de-passe"}).status_code == 200
            assert m.get("/api/auth/me").status_code == 200
            # désactivé par l'administrateur : la session tombe aussitôt
            assert admin.put(f"/api/users/{uid}", json={"active": False}).status_code == 200
            assert m.get("/api/auth/me").status_code == 401
            assert m.post("/api/auth/login", json={"email": "membre@example.test",
                                                   "password": "nouveau-mot-de-passe"}).status_code == 401
        me = admin.get("/api/auth/me").json()["user"]
        assert admin.put(f"/api/users/{me['id']}", json={"role": "member"}).status_code == 422
        assert admin.delete(f"/api/users/{me['id']}").status_code == 422
        assert admin.delete(f"/api/users/{uid}").status_code == 200


def test_migrations_are_repeatable_and_additive():
    db.init()
    db.init()   # deux fois de suite : rien ne casse, rien n'est dupliqué
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM spaces WHERE id=1").fetchone()[0] == 1
        assert db.get_setting(c, "schema") == db.SCHEMA_VERSION
        n = c.execute("SELECT COUNT(*) FROM keywords WHERE space_id=1").fetchone()[0]
    db.init()
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM keywords WHERE space_id=1").fetchone()[0] == n


def test_claude_key_encrypted_at_rest():
    with TestClient(app) as c:
        r = c.put("/api/config/ai", json={"key": "sk-ant-test-123456", "model": "claude-opus-5-5", "effort": "medium",
                                          "daily_limit": 2, "context": ""})
        assert r.status_code == 200, r.text
        with db.tx() as conn:
            raw = db.get_setting(conn, "anthropic_key")
            assert raw.startswith("enc:") and "sk-ant" not in raw
            assert db.get_secret(conn, "anthropic_key") == "sk-ant-test-123456"
        c.put("/api/config/ai", json={"key": "", "model": "claude-opus-5-5", "effort": "medium", "daily_limit": 2,
                                      "context": ""})


def test_config_check_reports_missing_variables(monkeypatch, capsys):
    monkeypatch.setattr(config, "SESSION_SECRET", "")
    try:
        config.check()
        raise AssertionError("aurait dû s'arrêter")
    except config.ConfigError:
        pass
    assert "SESSION_SECRET" in capsys.readouterr().err
