"""Espaces par client (point 3) : mots-clés, analyses, suivi et réglages séparés.

L'interface envoie l'espace choisi dans l'en-tête « X-Espace » (ou le paramètre ?espace= pour
les liens de téléchargement). Les routes d'une analyse prennent l'espace de l'analyse elle-même.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, detect, packs
from .i18n import tr

router = APIRouter()


def current_space(request: Request) -> int:
    v = request.headers.get("x-espace") or request.query_params.get("espace") or ""
    with db.tx() as c:
        if v.isdigit() and c.execute("SELECT 1 FROM spaces WHERE id=?", (int(v),)).fetchone():
            return int(v)
        return c.execute("SELECT MIN(id) FROM spaces").fetchone()[0] or 1


def _space_out(c, sp: dict) -> dict:
    n = c.execute("SELECT COUNT(*), MAX(created) FROM analyses WHERE space_id=?", (sp["id"],)).fetchone()
    k = c.execute("SELECT COUNT(*) FROM keywords WHERE space_id=? AND list='pos'", (sp["id"],)).fetchone()[0]
    return {**sp, "n_analyses": n[0], "last_analysis": n[1] or "", "n_keywords": k}


@router.get("/api/spaces")
def list_spaces():
    with db.tx() as c:
        return [_space_out(c, db.get_space(c, r[0])) for r in c.execute("SELECT id FROM spaces ORDER BY lower(name)")]


class SpaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    context: str = Field(default="", max_length=2000)
    retention_years: int = Field(default=5, ge=1, le=50)
    mask_terms: list[str] | None = None   # termes masqués avant l'envoi à Claude (None = ne pas changer)


class NewSpaceIn(SpaceIn):
    start: str = "macro"            # macro | copie | vide
    copy_from: int | None = None
    packs: list[str] = []
    detectors: list[str] = list(detect.DEFAULT_ON)


@router.post("/api/spaces")
def create_space(body: NewSpaceIn):
    name = body.name.strip()
    with db.tx() as c:
        if c.execute("SELECT 1 FROM spaces WHERE lower(name)=lower(?)", (name,)).fetchone():
            raise HTTPException(409, tr("Un espace « {name} » existe déjà.", name=name))
        dets = [d for d in detect.DETECTORS if d in body.detectors]
        sid = c.execute("INSERT INTO spaces (name, context, retention_years, detectors, variants) VALUES (?,?,?,?,1) RETURNING id",
                        (name, body.context.strip(), body.retention_years, db.dumps(dets))).fetchone()[0]
        if body.start == "copie" and body.copy_from:
            src = db.get_space(c, body.copy_from)
            if not src:
                raise HTTPException(404, tr("Espace à copier introuvable."))
            kw = db.load_keywords(c, body.copy_from)
            c.execute("UPDATE spaces SET ignore_accents=?, variants=?, det_classes=?, weights=? WHERE id=?",
                      (int(src["ignore_accents"]), int(src["variants"]), db.dumps(src["det_classes"]),
                       db.dumps(src["weights"]), sid))
        elif body.start == "macro":
            from .seed import DEFAULT_NEG, DEFAULT_POS
            kw = {"pos": list(DEFAULT_POS), "neg": list(DEFAULT_NEG), "dir": []}
        else:
            kw = {"pos": [], "neg": [], "dir": []}
        kw["pos"] = merge(kw["pos"], [k for p in body.packs if p in packs.PACKS for k in packs.pack_keywords(p)])
        db.save_keywords(c, sid, kw["pos"], kw["neg"], kw["dir"])
        return _space_out(c, db.get_space(c, sid))


def merge(current: list[dict], extra: list[dict]) -> list[dict]:
    """Ajoute les mots absents (même mot, majuscules et espaces ignorés)."""
    seen = {k["term"].strip().lower() for k in current}
    out = list(current)
    for k in extra:
        t = k["term"].strip().lower()
        if t not in seen:
            seen.add(t)
            out.append(k)
    return out


@router.put("/api/spaces/{sid}")
def update_space(sid: int, body: SpaceIn):
    name = body.name.strip()
    with db.tx() as c:
        if not db.get_space(c, sid):
            raise HTTPException(404, tr("Espace introuvable."))
        if c.execute("SELECT 1 FROM spaces WHERE lower(name)=lower(?) AND id<>?", (name, sid)).fetchone():
            raise HTTPException(409, tr("Un espace « {name} » existe déjà.", name=name))
        c.execute("UPDATE spaces SET name=?, context=?, retention_years=? WHERE id=?",
                  (name, body.context.strip(), body.retention_years, sid))
        if body.mask_terms is not None:
            from .mask import clean_terms
            c.execute("UPDATE spaces SET mask_terms=? WHERE id=?", (db.dumps(clean_terms(body.mask_terms)), sid))
        c.execute("UPDATE analyses SET insights='' WHERE space_id=?", (sid,))
        return _space_out(c, db.get_space(c, sid))


@router.patch("/api/spaces/{sid}/retention")
def set_retention(sid: int, body: dict):
    """Durée au-delà de laquelle un fichier est « ancien » (réglable depuis le tableau de bord)."""
    try:
        years = int(body.get("retention_years"))
    except (TypeError, ValueError):
        raise HTTPException(422, tr("Durée invalide."))
    if not 1 <= years <= 50:
        raise HTTPException(422, tr("Durée entre 1 et 50 ans."))
    with db.tx() as c:
        c.execute("UPDATE spaces SET retention_years=? WHERE id=?", (years, sid))
    return {"ok": True, "retention_years": years}


@router.delete("/api/spaces/{sid}")
def delete_space(sid: int):
    from .main import reclaim
    with db.tx() as c:
        if not db.get_space(c, sid):
            raise HTTPException(404, tr("Espace introuvable."))
        if c.execute("SELECT COUNT(*) FROM spaces").fetchone()[0] <= 1:
            raise HTTPException(409, tr("Impossible de supprimer le dernier espace."))
        if c.execute("SELECT 1 FROM analyses WHERE space_id=? AND status='running'", (sid,)).fetchone():
            raise HTTPException(409, tr("Une analyse de cet espace est en cours : attendez la fin."))
        aids = [r[0] for r in c.execute("SELECT id FROM analyses WHERE space_id=?", (sid,))]
        for aid in aids:
            db.delete_analysis_rows(c, aid)
            c.execute("DELETE FROM folder_levels WHERE analysis_id=?", (aid,))
            c.execute("UPDATE ai_runs SET analysis_id=NULL WHERE analysis_id=?", (aid,))
        c.execute("DELETE FROM analyses WHERE space_id=?", (sid,))
        c.execute("DELETE FROM keywords WHERE space_id=?", (sid,))
        c.execute("DELETE FROM reviews WHERE space_id=?", (sid,))
        c.execute("DELETE FROM spaces WHERE id=?", (sid,))
    reclaim(aids)
    return {"ok": True, "deleted_analyses": len(aids)}


@router.get("/api/packs")
def list_packs():
    return packs.catalog()


@router.get("/api/detectors")
def list_detectors():
    return detect.catalog()
