"""Langue de l'interface (anglais par défaut, français au choix dans Configuration).

Les textes sont écrits en français dans le code et passent par tr("texte français", var=valeur).
En anglais, tr() cherche la traduction dans app/locales/en_*.py (dictionnaires « français -> anglais »).
Un texte sans traduction reste en français : rien ne casse, il manque juste la traduction.
Les {noms} entre accolades sont remplacés par les valeurs passées à tr().
"""
from __future__ import annotations

import importlib
import os
import pkgutil
import time

LANGS = {"en": "English", "fr": "Français"}
DEFAULT = os.environ.get("DEFAULT_LANG", "en") if os.environ.get("DEFAULT_LANG", "en") in LANGS else "en"
EN: dict[str, str] = {}
_state = {"lang": None, "at": 0.0, "loaded": False}


def _load() -> None:
    if _state["loaded"]:
        return
    from . import locales
    for m in pkgutil.iter_modules(locales.__path__):
        if m.name.startswith("en_"):
            EN.update(getattr(importlib.import_module(f"{locales.__name__}.{m.name}"), "EN", {}))
    _state["loaded"] = True


def lang() -> str:
    """Langue choisie (réglage « lang »), relue au plus toutes les 2 secondes."""
    if _state["lang"] is None or time.monotonic() - _state["at"] > 2:
        from . import db
        try:
            conn = db.connect()
            try:
                v = db.get_setting(conn, "lang", DEFAULT)
            finally:
                conn.close()
        except Exception:
            v = DEFAULT
        _state["lang"] = v if v in LANGS else DEFAULT
        _state["at"] = time.monotonic()
    return _state["lang"]


def set_lang(v: str) -> None:
    _state["lang"], _state["at"] = v, time.monotonic()


def tr(fr: str, lang_: str | None = None, **kw) -> str:
    lg = lang_ or lang()
    s = fr
    if lg == "en":
        _load()
        s = EN.get(fr, fr)
    if kw:
        for k, v in kw.items():
            s = s.replace("{" + k + "}", str(v))
    return s


def num(n, decimals: int = 0) -> str:
    """Nombre formaté : 1 234,5 (fr) ou 1,234.5 (en)."""
    s = f"{n:,.{decimals}f}"
    if lang() == "fr":
        s = s.replace(",", " ").replace(".", ",")
    return s
