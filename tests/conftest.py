"""Réglages communs des tests.

- Les tests existants vérifient les textes français : la langue par défaut y est le français.
- Base PostgreSQL jetable : TEST_DATABASE_URL (ou DATABASE_URL) ; tout le schéma public est effacé au départ.
- TestClient se connecte tout seul avec le compte administrateur de test et envoie l'en-tête X-Requested-With.
"""
import os
import tempfile

os.environ.setdefault("DEFAULT_LANG", "fr")
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or os.environ["DATABASE_URL"]
os.environ.setdefault("SESSION_SECRET", "test-secret-0123456789abcdef0123456789abcdef")
os.environ.setdefault("ADMIN_EMAIL", "admin@example.test")
os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")

import psycopg  # noqa: E402

with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as _c:
    _c.execute("DROP SCHEMA public CASCADE")
    _c.execute("CREATE SCHEMA public")

import fastapi.testclient as _ftc  # noqa: E402

_Base = _ftc.TestClient


class AuthClient(_Base):
    """TestClient déjà connecté (administrateur), sauf AuthClient(app, login=False)."""

    def __init__(self, *a, login: bool = True, **k):
        super().__init__(*a, **k)
        self.headers["X-Requested-With"] = "kf"
        self._login = login

    def __enter__(self):
        c = super().__enter__()
        if self._login:
            r = c.post("/api/auth/login", json={"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]})
            assert r.status_code == 200, r.text
        return c


_ftc.TestClient = AuthClient
