"""Version 1.9 : accès à Claude activé compte par compte."""
from fastapi.testclient import TestClient

from app.main import app

CLAUDE_CALLS = [
    ("get", "/api/config/ai"), ("get", "/api/ai/runs"), ("get", "/api/ai/runs/1"), ("get", "/api/analyses/1/ai"),
    ("get", "/api/analyses/1/ai/summary/preview"), ("post", "/api/analyses/1/ai/summary"),
    ("post", "/api/analyses/1/ask"), ("post", "/api/keywords/classify-ai"),
    ("post", "/api/analyses/1/suggest/terms/review"), ("post", "/api/config/ai/test"),
]


def _call(c, method, path):
    return getattr(c, method)(path, json={}) if method == "post" else c.get(path)


def test_claude_access_per_account():
    with TestClient(app) as admin:
        r = admin.post("/api/users", json={"email": "sans-claude@example.test", "password": "sans-claude-mdp",
                                           "role": "member"})
        assert r.status_code == 200 and r.json()["claude"] is False   # par défaut : pas d'accès
        uid = r.json()["id"]
        with TestClient(app, login=False) as m:
            assert m.post("/api/auth/login", json={"email": "sans-claude@example.test",
                                                   "password": "sans-claude-mdp"}).json()["user"]["claude"] is False
            for method, path in CLAUDE_CALLS:
                r = _call(m, method, path)
                assert r.status_code == 403, (method, path, r.status_code)
                assert "Claude" in r.json()["detail"] or "administrateur" in r.json()["detail"]
            # le reste fonctionne, y compris les niveaux de dossiers déjà évalués (données de l'analyse)
            assert m.get("/api/keywords").status_code == 200
            assert m.get("/api/spaces").status_code == 200

            # l'administrateur active Claude : effet immédiat, sans reconnexion
            assert admin.put(f"/api/users/{uid}", json={"claude": True}).json()["claude"] is True
            assert m.get("/api/auth/me").json()["user"]["claude"] is True
            assert m.get("/api/config/ai").status_code == 200
            assert m.get("/api/ai/runs").status_code == 200
            assert admin.put(f"/api/users/{uid}", json={"claude": False}).status_code == 200
            assert m.get("/api/config/ai").status_code == 403
        admin.delete(f"/api/users/{uid}")


def test_admin_keeps_claude_settings_without_access():
    with TestClient(app) as admin:
        me = admin.get("/api/auth/me").json()["user"]
        assert me["claude"] is True   # comptes existants (et premier administrateur) : accès gardé
        assert admin.put(f"/api/users/{me['id']}", json={"claude": False}).status_code == 200
        try:
            assert admin.get("/api/config/ai").status_code == 200     # la clé et la limite restent gérables
            assert admin.get("/api/ai/runs").status_code == 200
            assert admin.post("/api/analyses/1/ask", json={"question": "abc"}).status_code == 403
            assert admin.get("/api/analyses/1/ai").status_code == 403
        finally:
            admin.put(f"/api/users/{me['id']}", json={"claude": True})
