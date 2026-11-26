"""Masquage des termes avant tout envoi à Claude.

Chaque terme à masquer (nom de client, de personne, de projet…) est remplacé par un repère
neutre [[T1]], [[T2]]… dans le texte envoyé (consignes, contexte, chemins, noms de dossiers,
question). La réponse de Claude est remise en clair sur le serveur : les dossiers, chemins et
mots-clés qu'elle cite retrouvent leur vrai nom. Le même texte d'origine reçoit toujours le
même repère dans un envoi, pour que Claude puisse quand même raisonner (« [[T1]] revient souvent »).

La recherche ignore majuscules, accents et séparateurs (« Client-X » masque aussi « client_x »).
Option : masquer aussi les noms de personnes et numéros repérés (n° sécu, IBAN, e-mail…).
"""
from __future__ import annotations

import re

from .engine import fold, merge_spans

TOKEN = re.compile(r"\[\[T(\d+)\]\]", re.I)
_PERSONAL = ["nom", "nir", "iban", "carte", "passeport", "naissance", "email", "tel", "plaque"]


def clean_terms(items) -> list[str]:
    out, seen = [], set()
    for t in items or []:
        t = " ".join(str(t).split())[:100]
        k = fold(t).strip()
        if len(k) >= 2 and k not in seen:
            seen.add(k)
            out.append(t)
    return out[:500]


class Masker:
    def __init__(self, terms: list[str] | None = None, personal: bool = False):
        self.terms = clean_terms(terms)
        norms = sorted({re.sub(r"\s+", " ", fold(t)).strip() for t in self.terms}, key=len, reverse=True)
        self.rx = re.compile("|".join(re.escape(n).replace(r"\ ", " ") for n in norms)) if norms else None
        self.detector = None
        if personal:
            from .detect import Detector
            self.detector = Detector(_PERSONAL)
        self.fwd: dict[str, str] = {}
        self.back: dict[str, str] = {}

    def __bool__(self) -> bool:
        return bool(self.rx or self.detector)

    def _token(self, surface: str) -> str:
        key = surface.lower()
        t = self.fwd.get(key)
        if t is None:
            t = f"[[T{len(self.fwd) + 1}]]"
            self.fwd[key] = t
            self.back[t.lower()] = surface
        return t

    def spans(self, text: str) -> list[tuple[int, int]]:
        sp: list[tuple[int, int]] = []
        if self.rx:
            sp += [m.span() for m in self.rx.finditer(fold(text))]   # fold garde la longueur du texte
        if self.detector:
            for line_start, line in _lines(text):
                for _, _, s in self.detector.find(line):
                    sp += [(line_start + a, line_start + b) for a, b in s]
        return merge_spans(sp) if sp else []

    def mask(self, text: str) -> str:
        if not text or not self:
            return text
        out, pos = [], 0
        for s, e in self.spans(text):
            out.append(text[pos:s])
            out.append(self._token(text[s:e]))
            pos = e
        out.append(text[pos:])
        return "".join(out)

    def count(self) -> int:
        return len(self.fwd)

    def unmask(self, text: str) -> str:
        if not text or not self.back:
            return text
        return TOKEN.sub(lambda m: self.back.get(f"[[t{m.group(1)}]]", m.group(0)), text)

    def unmask_obj(self, obj):
        if isinstance(obj, str):
            return self.unmask(obj)
        if isinstance(obj, list):
            return [self.unmask_obj(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.unmask_obj(v) for k, v in obj.items()}
        return obj


def _lines(text: str):
    pos = 0
    for line in text.split("\n"):
        yield pos, line
        pos += len(line) + 1


def for_space(c, space_id: int | None) -> Masker:
    """Termes communs (Configuration) + termes de l'espace (page Espaces)."""
    import json

    from . import db
    terms = json.loads(db.get_setting(c, "ai_mask_terms", "[]") or "[]")
    personal = db.get_setting(c, "ai_mask_personal", "0") == "1"
    if space_id:
        sp = db.get_space(c, space_id)
        if sp:
            terms += sp.get("mask_terms") or []
    return Masker(terms, personal)
