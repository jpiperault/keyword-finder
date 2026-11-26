"""Configuration, lue uniquement dans les variables d'environnement (rien en dur dans le code ni l'image).

Obligatoires : DATABASE_URL, SESSION_SECRET, ADMIN_EMAIL ; ADMIN_PASSWORD seulement tant qu'aucun
administrateur n'existe (premier démarrage). Facultatives : APP_TIMEZONE (Europe/Paris), DEFAULT_LANG (en),
DATA_DIR (/data), ANTHROPIC_BASE_URL (tests).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

DATABASE_URL = os.environ.get("DATABASE_URL", "")
SESSION_SECRET = os.environ.get("SESSION_SECRET", "")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "Europe/Paris")
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
SESSION_DAYS = 14


class ConfigError(SystemExit):
    pass


def check() -> None:
    """Arrête le démarrage avec un message clair si une variable obligatoire manque."""
    missing = [k for k, v in (("DATABASE_URL", DATABASE_URL), ("SESSION_SECRET", SESSION_SECRET),
                              ("ADMIN_EMAIL", ADMIN_EMAIL)) if not v]
    if missing:
        fail("variable(s) d'environnement obligatoire(s) manquante(s) : " + ", ".join(missing))
    if len(SESSION_SECRET) < 32:
        fail("SESSION_SECRET doit faire au moins 32 caractères (par ex. : openssl rand -hex 32)")
    if not DATABASE_URL.startswith(("postgresql://", "postgres://")):
        fail("DATABASE_URL doit être une URI PostgreSQL (postgresql://utilisateur:motdepasse@hote:5432/base)")
    if "@" not in ADMIN_EMAIL:
        fail("ADMIN_EMAIL n'est pas une adresse e-mail")


def fail(msg: str) -> None:
    print(f"ERREUR DE CONFIGURATION : {msg}", file=sys.stderr, flush=True)
    raise ConfigError(2)
