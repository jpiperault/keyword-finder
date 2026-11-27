"""API web de Repérage mots-clés."""
from __future__ import annotations

import csv
import io
import json
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, auth, classify, config, db, i18n, insights, jobs, outputs, spaces, suggest
from .i18n import tr
from .detect import DETECTORS
from .spaces import current_space
from .engine import MODES, CsvSource, guess_extra_columns, guess_path_column, read_csv, read_header

config.check()   # variable obligatoire manquante : arrêt immédiat avec un message clair, avant tout le reste

VERSION = "1.9.0"
MAX_UPLOAD = 95 * 1024 * 1024   # Cloudflare refuse les requêtes de plus de 100 Mo
STATIC = Path(__file__).resolve().parent / "static"
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

def _start_db() -> None:
    """Migrations au démarrage ; la base peut mettre quelques secondes à accepter les connexions."""
    for attempt in range(30):
        try:
            db.init()
            return
        except Exception as e:  # noqa: BLE001
            if isinstance(e, config.ConfigError):
                raise
            print(f"base de données pas encore joignable (essai {attempt + 1}/30) : {type(e).__name__}", flush=True)
            time.sleep(2)
    config.fail("base de données injoignable après 60 s (vérifier DATABASE_URL)")


@asynccontextmanager
async def lifespan(_app):
    _start_db()
    auth.bootstrap_admin()
    jobs.STOP.clear()
    print(f"Keyword finder {VERSION} prêt sur le port 8080", flush=True)
    jobs.resume_pending()
    ai.resume_runs()  # lots différés chez Anthropic : l'attente reprend
    ai.warm_up()  # charge le SDK Claude en fond : le premier clic n'attend pas ~4 s
    yield
    print("arrêt demandé", flush=True)
    jobs.STOP.set()   # l'analyse en cours s'arrête au prochain lot ; elle reprendra au démarrage
    deadline = time.time() + 5
    while time.time() < deadline and jobs.busy():
        time.sleep(0.2)
    stuck = jobs.busy()
    db.close_pool()
    print("arrêt terminé", flush=True)
    if stuck:   # calcul encore en cours : on n'attend pas (il reprendra au démarrage)
        import os
        os._exit(0)


app = FastAPI(title="Repérage mots-clés", version=VERSION, docs_url=None, redoc_url=None, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)  # réponses compressées (listes, exports CSV)
app.middleware("http")(auth.middleware)
app.include_router(auth.router)
app.include_router(insights.router)
app.include_router(ai.router)
app.include_router(spaces.router)
app.include_router(outputs.router)
app.include_router(suggest.router)


@app.get("/health")
def health():
    """Sans connexion : 200 si la base répond, 503 sinon (Hangar valide le déploiement sur ce code)."""
    if not db.ping():
        return JSONResponse({"ok": False, "version": VERSION, "db": "down"}, status_code=503)
    return {"ok": True, "version": VERSION}


# ---------------------------------------------------------------- mots-clés

class KeywordIn(BaseModel):
    term: str = Field(min_length=1, max_length=200)
    mode: str = "debut"
    color: str = "#FFFF00"
    group: str = Field(default="", max_length=60)
    level: str = ""   # faible | moyen | eleve (mots positifs)
    cat: str = ""     # catégorie RGPD (mots positifs)


class KeywordsIn(BaseModel):
    pos: list[KeywordIn]
    neg: list[KeywordIn]
    dir: list[KeywordIn] = []  # dossiers exclus en entier
    ignore_accents: bool = True
    detectors: list[str] | None = None  # None = ne pas changer
    variants: bool | None = None
    det_classes: dict | None = None     # {id: {level, cat}}
    weights: dict | None = None         # poids du score de risque


def _clean(items: list[KeywordIn]) -> list[dict]:
    out, seen = [], set()
    for k in items:
        term = k.term.strip()
        if not term:
            continue
        if k.mode not in MODES:
            raise HTTPException(422, tr("Mode inconnu pour « {term} »", term=term))
        key = (term.lower(), k.mode)
        if key in seen:
            continue
        seen.add(key)
        color = k.color.upper() if HEX.match(k.color or "") else "#FFFF00"
        out.append({"term": term, "mode": k.mode, "color": color, "group": k.group.strip(),
                    "level": k.level if k.level in classify.LEVELS else "",
                    "cat": k.cat if k.cat in classify.CATEGORIES else ""})
    return out


def _current(c, sid: int) -> dict:
    """Réglages de détection de l'espace : listes, accents, détecteurs de données personnelles."""
    kw = db.load_keywords(c, sid)
    sp = db.get_space(c, sid) or {"ignore_accents": True, "detectors": []}
    kw["ignore_accents"] = sp["ignore_accents"]
    kw["detectors"] = [d for d in DETECTORS if d in sp["detectors"]]
    kw["variants"] = sp.get("variants", False)
    kw["det_classes"] = classify.det_classes(sp)
    kw["weights"] = classify.weights_of(sp)
    return kw


def _options(c, sid: int, groups_off: list[str]) -> dict:
    """Réglages figés pour une analyse : les groupes décochés au lancement ne sont pas cherchés."""
    kw = _current(c, sid)
    off = set(groups_off)
    kw["pos"] = [k for k in kw["pos"] if (k["group"] or "") not in off]
    kw["groups_off"] = sorted(off)
    return kw


@app.get("/api/keywords")
def get_keywords(sid: int = Depends(current_space)):
    with db.tx() as c:
        return _current(c, sid)


@app.put("/api/keywords")
def put_keywords(body: KeywordsIn, sid: int = Depends(current_space)):
    pos, neg, dirs = _clean(body.pos), _clean(body.neg), _clean(body.dir)
    with db.tx() as c:
        db.save_keywords(c, sid, pos, neg, dirs)
        c.execute("UPDATE spaces SET ignore_accents=? WHERE id=?", (int(body.ignore_accents), sid))
        if body.detectors is not None:
            c.execute("UPDATE spaces SET detectors=? WHERE id=?",
                      (db.dumps([d for d in DETECTORS if d in body.detectors]), sid))
        if body.variants is not None:
            c.execute("UPDATE spaces SET variants=? WHERE id=?", (int(body.variants), sid))
        if body.det_classes is not None:
            dc = classify.det_classes({"det_classes": body.det_classes})
            c.execute("UPDATE spaces SET det_classes=? WHERE id=?", (db.dumps(dc), sid))
        if body.weights is not None:
            c.execute("UPDATE spaces SET weights=? WHERE id=?",
                      (db.dumps(classify.weights_of({"weights": body.weights})), sid))
        return _current(c, sid)


class AddIn(BaseModel):
    list: str = "pos"
    term: str = Field(min_length=1, max_length=200)
    mode: str = "debut"
    group: str = Field(default="", max_length=60)
    color: str = ""


@app.post("/api/keywords/add")
def add_keyword(body: AddIn, sid: int = Depends(current_space)):
    """Ajoute un seul mot (proposition acceptée en un clic) ; rien ne change s'il existe déjà."""
    if body.list not in ("pos", "neg", "dir"):
        raise HTTPException(422, tr("Liste inconnue."))
    with db.tx() as c:
        kw = db.load_keywords(c, sid)
        lst = kw[body.list]
        if any(k["term"].strip().lower() == body.term.strip().lower() for k in lst):
            return {"added": False, **_current(c, sid)}
        color = body.color.upper() if HEX.match(body.color or "") else next(
            (k["color"] for k in kw["pos"] if body.group and k["group"] == body.group), "#FFFF00")
        new = {"term": body.term.strip(), "mode": body.mode if body.mode in MODES else "debut", "color": color,
               "group": body.group.strip()}
        if body.list == "pos":  # même classement que les autres mots du groupe
            same = next((k for k in kw["pos"] if body.group and k["group"] == body.group and (k["level"] or k["cat"])), None)
            new["level"], new["cat"] = (same["level"], same["cat"]) if same else ("", "")
        lst.append(new)
        db.save_keywords(c, sid, kw["pos"], kw["neg"], kw["dir"])
        return {"added": True, **_current(c, sid)}


class PosIn(BaseModel):
    pos: list[KeywordIn] | None = None


@app.post("/api/keywords/suggest-classes")
def suggest_classes(body: PosIn, sid: int = Depends(current_space)):
    """Classement proposé pour les mots qui n'en ont pas (d'après les jeux de mots-clés). Sans liste : celle
    enregistrée. L'ordre des mots est gardé."""
    if body.pos is None:
        with db.tx() as c:
            pos = db.load_keywords(c, sid)["pos"]
    else:
        pos = [k.model_dump() for k in body.pos]
    out = classify.suggest_classes(pos)
    return {"pos": out, "n": sum(1 for k in out if k.get("suggested"))}


@app.get("/api/classes")
def classes_catalog():
    return {"levels": [{"id": k, "label": tr(jobs.LEVEL_LABELS[k])} for k in ("faible", "moyen", "eleve")],
            "categories": [{"id": k, "label": tr(v), "short": tr(classify.CAT_SHORT[k])} for k, v in classify.CATEGORIES.items()],
            "weights": [{"id": k, "label": tr(v), "default": classify.WEIGHTS[k]} for k, v in classify.WEIGHT_LABELS.items()]}


@app.post("/api/keywords/reset")
def reset_keywords(sid: int = Depends(current_space)):
    from .seed import DEFAULT_NEG, DEFAULT_POS
    with db.tx() as c:
        db.save_keywords(c, sid, DEFAULT_POS, DEFAULT_NEG, db.load_keywords(c, sid)["dir"])  # dossiers exclus gardés
        return _current(c, sid)


class TestIn(BaseModel):
    path: str
    pos: list[KeywordIn] | None = None
    neg: list[KeywordIn] | None = None
    dir: list[KeywordIn] | None = None
    ignore_accents: bool | None = None
    detectors: list[str] | None = None
    variants: bool | None = None


@app.post("/api/keywords/test")
def test_path(body: TestIn, sid: int = Depends(current_space)):
    """Essaie un chemin avec les listes en cours d'édition (ou celles enregistrées)."""
    with db.tx() as c:
        kw = _current(c, sid)
    if body.pos is not None:
        kw["pos"] = _clean(body.pos)
    if body.neg is not None:
        kw["neg"] = _clean(body.neg)
    if body.dir is not None:
        kw["dir"] = _clean(body.dir)
    if body.ignore_accents is not None:
        kw["ignore_accents"] = body.ignore_accents
    if body.detectors is not None:
        kw["detectors"] = body.detectors
    if body.variants is not None:
        kw["variants"] = body.variants
    r = jobs.matcher_for(kw).check(body.path)
    return {"status": r.status, "keywords": r.keywords, "excluded_by": r.excluded_by,
            "spans": r.spans, "color": r.color}


@app.get("/api/keywords/export.csv")
def export_keywords(sid: int = Depends(current_space)):
    with db.tx() as c:
        kw = db.load_keywords(c, sid)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["liste", "mot", "mode", "couleur", "groupe"])
    for lst, name in (("pos", "positif"), ("neg", "negatif"), ("dir", "dossier")):
        for k in kw[lst]:
            w.writerow([name, k["term"], k["mode"], k["color"], k["group"]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="mots-cles.csv"'})


@app.post("/api/keywords/import")
async def import_keywords(file: UploadFile = File(...), replace: bool = Form(True), sid: int = Depends(current_space)):
    """Importe un CSV exporté par l'appli, ou le classeur Excel de la macro (.xlsm/.xlsx)."""
    raw = await file.read()
    name = (file.filename or "").lower()
    if name.endswith((".xlsm", ".xlsx")):
        pos, neg = _from_workbook(raw)
        dirs = []
    else:
        pos, neg, dirs = _from_csv(raw)
    if not pos and not neg and not dirs:
        raise HTTPException(422, tr("Aucun mot-clé trouvé dans ce fichier."))
    with db.tx() as c:
        cur = db.load_keywords(c, sid)
        if not replace:
            pos, neg, dirs = cur["pos"] + pos, cur["neg"] + neg, cur["dir"] + dirs
        elif not dirs:
            dirs = cur["dir"]  # le classeur de la macro n'a pas de dossiers exclus : on garde les nôtres
        pos = _clean([KeywordIn(**k) for k in pos])
        neg = _clean([KeywordIn(**k) for k in neg])
        dirs = _clean([KeywordIn(**k) for k in dirs])
        db.save_keywords(c, sid, pos, neg, dirs)
        return _current(c, sid)


def _from_csv(raw: bytes):
    headers, rows, _ = read_csv(raw)
    low = [h.lower() for h in headers]
    if "mot" not in low:
        raise HTTPException(422, tr("CSV attendu avec les colonnes : liste;mot;mode;couleur;groupe"))
    idx = {h: low.index(h) for h in ("liste", "mot", "mode", "couleur", "groupe") if h in low}
    pos, neg, dirs = [], [], []

    def get(r, h, d=""):
        i = idx.get(h)
        return r[i].strip() if i is not None and i < len(r) else d

    for r in rows:
        k = {"term": get(r, "mot"), "mode": get(r, "mode", "debut") or "debut",
             "color": get(r, "couleur", "#FFFF00") or "#FFFF00", "group": get(r, "groupe")}
        if k["mode"] not in MODES:
            k["mode"] = "debut"
        if not k["term"]:
            continue
        lst = get(r, "liste").lower()
        (dirs if lst.startswith("d") else neg if lst.startswith("n") else pos).append(k)
    return pos, neg, dirs


def _from_workbook(raw: bytes):
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    except Exception:
        raise HTTPException(422, tr("Classeur Excel illisible."))
    ws = wb.worksheets[0]
    pos_head = neg_head = None
    for row in ws.iter_rows(max_row=60, max_col=20):
        for cell in row:
            v = str(cell.value or "").lower()
            if v.startswith("mot") and "positif" in v:
                pos_head = pos_head or cell
            elif v.startswith("mot") and ("négatif" in v or "negatif" in v):
                neg_head = neg_head or cell
    pos_head = pos_head or ws["A14"]
    neg_head = neg_head or ws["D14"]

    def column(head, with_color):
        out, r = [], head.row + 1
        while True:
            v = ws.cell(r, head.column).value
            if v is None or str(v) == "":
                break
            text = str(v)
            color = "#FFFF00"
            if with_color:
                f = ws.cell(r, head.column + 1).fill
                rgb = f.fgColor.rgb if f is not None and f.fill_type == "solid" else None
                if isinstance(rgb, str) and len(rgb) == 8:
                    color = "#" + rgb[2:]
            out.append({"term": text.strip(), "mode": "debut" if text[:1].isspace() else "contient",
                        "color": color, "group": ""})
            r += 1
        return out

    return column(pos_head, True), column(neg_head, False)


# ---------------------------------------------------------------- analyses

@app.post("/api/analyses")
async def create_analysis(file: UploadFile = File(...), column: str = Form(""), groups_off: str = Form("[]"),
                          sid: int = Depends(current_space)):
    """Enregistre le fichier (en flux, sans le garder en mémoire) puis lance l'analyse en fond."""
    db.UPLOADS.mkdir(parents=True, exist_ok=True)
    tmp = db.UPLOADS / f"envoi-{uuid.uuid4().hex}.part"
    size = 0
    try:
        with open(tmp, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, tr("Fichier trop gros (95 Mo maximum)."))
                out.write(chunk)
        try:
            headers, delim = read_header(tmp)
        except ValueError as e:
            raise HTTPException(422, tr(str(e)))
        if column:
            if column not in headers:
                raise HTTPException(422, tr("Colonne « {column} » introuvable.", column=column))
            idx = headers.index(column)
        else:
            idx = guess_path_column(headers)
            if idx is None:
                return JSONResponse(status_code=409, content={
                    "detail": tr("Aucune colonne « Path (resource) » : choisissez la colonne qui contient les chemins."),
                    "headers": headers})
        filename = Path(file.filename or "fichier.csv").name[:200]
        try:
            off = [str(g) for g in json.loads(groups_off or "[]")]
        except (ValueError, TypeError):
            off = []
        with db.tx() as c:
            kw = _options(c, sid, off)
            if not kw["pos"] and not kw["detectors"]:
                raise HTTPException(422, tr("Aucun mot-clé à chercher : cochez au moins un groupe, ou ajoutez des "
                                            "mots-clés dans la page Mots-clés."))
            extra = guess_extra_columns(headers, headers[idx])
            aid = c.execute(
                "INSERT INTO analyses (space_id, filename, path_column, delimiter, headers, options, owner_column,"
                " access_column, date_column) VALUES (?,?,?,?,?,?,?,?,?) RETURNING id",
                (sid, filename, headers[idx], delim, db.dumps(headers), db.dumps(kw), extra["owner_column"],
                 extra["access_column"], extra["date_column"])).fetchone()[0]
        tmp.replace(db.UPLOADS / f"{aid}.csv")
    finally:
        tmp.unlink(missing_ok=True)
    jobs.submit(aid)
    return {"id": aid, "status": "running"}


@app.post("/api/analyses/{aid}/rerun")
def rerun(aid: int):
    """Relance l'analyse du même fichier avec les mots-clés actuels."""
    with db.tx() as c:
        a = _analysis(c, aid)
        if a["status"] == "running":
            raise HTTPException(409, tr("Cette analyse est déjà en cours."))
        if not (db.UPLOADS / f"{aid}.csv").exists():
            raise HTTPException(410, tr("Le fichier d'origine n'est plus disponible."))
        opts = _options(c, a["space_id"], json.loads(a["options"]).get("groups_off", []))
        c.execute("UPDATE analyses SET options=?, status='running', progress=0, xlsx='',"
                  " created=to_char(LOCALTIMESTAMP, 'YYYY-MM-DD HH24:MI:SS') WHERE id=?", (db.dumps(opts), aid))
    jobs.submit(aid)
    return {"id": aid, "status": "running"}


def _analysis(c, aid: int):
    a = c.execute("SELECT * FROM analyses WHERE id=?", (aid,)).fetchone()
    if not a:
        raise HTTPException(404, tr("Analyse introuvable."))
    return a


def _summary(a) -> dict:
    opts = json.loads(a["options"])
    return {"id": a["id"], "space_id": a["space_id"], "groups_off": opts.get("groups_off", []),
            "detectors": opts.get("detectors", []), "filename": a["filename"], "created": a["created"],
            "path_column": a["path_column"], "total": a["total"], "matched": a["matched"],
            "excluded": a["excluded"], "n_pos": len(opts.get("pos", [])), "n_neg": len(opts.get("neg", [])),
            "status": a["status"], "progress": a["progress"], "error": a["error"], "xlsx": a["xlsx"],
            "owner_column": a["owner_column"], "access_column": a["access_column"], "date_column": a["date_column"]}


@app.get("/api/analyses")
def list_analyses(sid: int = Depends(current_space)):
    with db.tx() as c:
        return [_summary(a) for a in c.execute("SELECT * FROM analyses WHERE space_id=? ORDER BY id DESC", (sid,))]


@app.delete("/api/analyses/{aid}")
def delete_analysis(aid: int):
    with db.tx() as c:
        _analysis(c, aid)
        c.execute("DELETE FROM analyses WHERE id=?", (aid,))  # un calcul en cours s'arrête au lot suivant
        db.delete_analysis_rows(c, aid)
        c.execute("DELETE FROM folder_levels WHERE analysis_id=?", (aid,))
        c.execute("UPDATE ai_runs SET analysis_id=NULL WHERE analysis_id=?", (aid,))  # le journal des coûts reste
    reclaim([aid])
    return {"ok": True}


def reclaim(aids: list[int]) -> None:
    """Rend la place au disque après suppression, et efface les fichiers envoyés."""
    # PostgreSQL rend la place tout seul (autovacuum) : il reste à effacer les fichiers.
    for aid in aids:
        for suffix in (".csv", ".xlsx", ".xlsx.part"):
            (db.UPLOADS / f"{aid}{suffix}").unlink(missing_ok=True)


@app.get("/api/analyses/{aid}")
def get_analysis(aid: int):
    """Résumé + statistiques (calculées une fois pendant l'analyse : réponse immédiate)."""
    with db.tx() as c:
        a = _analysis(c, aid)
        if classify.classify(c, aid):  # niveaux, catégories ou poids changés depuis : classement refait
            a = _analysis(c, aid)
        opts = json.loads(a["options"])
        now = _options(c, a["space_id"], opts.get("groups_off", []))
        sp = db.get_space(c, a["space_id"])
    keys = ("pos", "neg", "dir", "detectors", "ignore_accents", "variants")
    plain = ("term", "mode", "color", "group")  # le classement ne demande pas de relancer

    def det(k, v):
        if k in ("pos", "neg", "dir"):
            return [{f: x.get(f, "") for f in plain} for x in v]
        return v
    defaults = {"ignore_accents": True, "variants": False}
    return {
        **_summary(a),
        **json.loads(a["stats"] or "{}"),
        "headers": json.loads(a["headers"]),
        "space_name": sp["name"] if sp else "",
        "retention_years": sp["retention_years"] if sp else 5,
        "stale": any(det(k, opts.get(k, defaults.get(k, []))) != det(k, now[k]) for k in keys),
        "risk_info": json.loads(a["risk_info"] or "{}"),
    }


class Filters(BaseModel):
    status: str = "match"
    kw: str = ""
    q: str = ""
    group: str = ""
    folder: str = ""
    level: str = ""     # eleve | moyen | faible | aucun
    owner: str = ""
    review: str = ""    # a_traiter | vu | faux_positif | aucun
    age: str = ""       # ancien = non modifié depuis plus de N ans (réglage de l'espace)
    access_min: int = 0  # au moins N personnes ayant accès
    perso: str = ""     # 1 = au moins une donnée personnelle détectée
    cat: str = ""       # catégorie RGPD (ordinaire, financiere…) ou « aucune »


FILTER_KEYS = tuple(Filters.model_fields)


def _filters(**kw) -> Filters:
    """Filtres lus dans une requête (paramètres d'URL ou corps JSON) ; valeurs inconnues ignorées."""
    vals = {k: (str(v) if v is not None else "") for k, v in kw.items() if k in FILTER_KEYS}
    try:
        vals["access_min"] = max(0, int(vals.get("access_min") or 0))
    except ValueError:
        vals["access_min"] = 0
    return Filters(**vals)


def _qfilters(request: Request) -> Filters:
    return _filters(**dict(request.query_params))


def old_cutoff(years: int) -> str:
    """Mois limite « AAAA-MM » : modifié avant = ancien."""
    import datetime as _dt
    t = _dt.date.today()
    return f"{t.year - years:04d}-{t.month:02d}"


FROM_HITS = " FROM hits h LEFT JOIN reviews r ON r.space_id = ? AND r.path = h.path WHERE h.analysis_id=?"


def _where(aid: int, f: Filters) -> tuple[str, list]:
    """Filtres traduits en SQL (aucune lecture de toutes les lignes en Python)."""
    with db.tx() as c:
        sid = db.space_of(c, aid)
        sp = db.get_space(c, sid) if f.age else None
        classify.classify(c, aid)
    sql, args = FROM_HITS, [sid, aid]
    if f.status in ("match", "exclu"):
        sql += " AND h.status=?"
        args.append(f.status)
    if f.group:
        sql += " AND h.grp=?"
        args.append(f.group)
    if f.folder:
        sql += " AND h.folder=?"
        args.append(f.folder)
    if f.kw:  # recherche exacte du mot dans la liste JSON stockée
        needle = db.dumps(f.kw)
        sql += " AND (strpos(h.keywords, ?) > 0 OR strpos(h.excluded_by, ?) > 0)"
        args += [needle, needle]
    if f.q:
        sql += " AND h.path ILIKE ? ESCAPE '\\'"
        args.append("%" + f.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    if f.level == "aucun":
        sql += " AND h.level IS NULL"
    elif f.level:
        sql += " AND h.level=?"
        args.append(f.level)
    if f.owner:
        sql += " AND h.owner=?"
        args.append(f.owner)
    if f.review == "aucun":
        sql += " AND r.state IS NULL"
    elif f.review:
        sql += " AND r.state=?"
        args.append(f.review)
    if f.age == "ancien":
        sql += " AND h.modified IS NOT NULL AND h.modified < ?"
        args.append(old_cutoff(sp["retention_years"] if sp else 5))
    if f.access_min:
        sql += " AND h.access >= ?"
        args.append(f.access_min)
    if f.perso:
        sql += " AND h.perso = 1"
    if f.cat == "aucune":
        sql += " AND h.status='match' AND h.cats IS NULL"
    elif f.cat in classify.CATEGORIES:
        sql += " AND strpos(h.cats, ?) > 0"
        args.append("," + f.cat + ",")
    return sql, args


ORDERS = {"ligne": "h.rownum", "risque": "h.risk DESC NULLS LAST, h.rownum", "acces": "h.access DESC NULLS LAST, h.rownum"}  # NULL en dernier


@app.get("/api/analyses/{aid}/rows")
def rows(aid: int, request: Request, sort: str = "ligne", page: int = 1, size: int = 100):
    size = max(10, min(size, 500))
    page = max(page, 1)
    where, args = _where(aid, _qfilters(request))
    with db.tx() as c:
        a = _analysis(c, aid)
        total = c.execute("SELECT COUNT(*)" + where, args).fetchone()[0]
        found = c.execute("SELECT h.*, r.state AS review, r.note AS note" + where +
                          f" ORDER BY {ORDERS.get(sort, ORDERS['ligne'])} LIMIT ? OFFSET ?",
                          args + [size, (page - 1) * size]).fetchall()
    m = jobs.matcher_for(json.loads(a["options"]))  # surlignage recalculé pour les seules lignes affichées
    info = json.loads(a["risk_info"] or "{}")
    items = [{"cats": classify.cats_list(h["cats"]), "risk_detail": classify.explain(h, info) if h["status"] == "match" else [],
              "rownum": h["rownum"], "status": h["status"], "path": h["path"], "folder": h["folder"],
              "keywords": json.loads(h["keywords"]), "excluded_by": json.loads(h["excluded_by"]),
              "spans": m.check(h["path"]).spans, "color": h["color"], "group": h["grp"],
              "owner": h["owner"], "access": h["access"], "modified": h["modified"], "level": h["level"],
              "risk": h["risk"], "review": h["review"] or "", "note": h["note"] or ""} for h in found]
    return {"total": total, "page": page, "size": size, "items": items}


@app.get("/api/analyses/{aid}/export.csv")
def export_csv(aid: int, request: Request):
    """Lignes filtrées, contenu complet relu dans le fichier d'origine, envoyé au fil de l'eau."""
    with db.tx() as c:
        a = _analysis(c, aid)
    src_path = db.UPLOADS / f"{aid}.csv"
    if not src_path.exists():
        raise HTTPException(410, tr("Le fichier d'origine n'est plus disponible."))
    headers = json.loads(a["headers"])
    where, args = _where(aid, _qfilters(request))
    labels = {"eleve": tr("Élevée"), "moyen": tr("Moyenne"), "faible": tr("Faible")}
    states = {"a_traiter": tr("À traiter"), "vu": tr("Vu"), "faux_positif": tr("Faux positif")}
    detected, excluded = tr("Détecté"), tr("Exclu")

    def generate():
        conn = db.connect()
        try:
            cur = conn.stream("SELECT h.rownum, h.status, h.keywords, h.excluded_by, h.level, h.risk, r.state, r.note"
                               + where + " ORDER BY h.rownum", args)
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";")
            buf.write("\ufeff")
            w.writerow([tr("Ligne")] + headers + [tr("Statut"), tr("Mots-clés trouvés"), tr("Exclu par"),
                                                  tr("Sensibilité"), tr("Risque"), tr("Suivi"), tr("Note")])
            nxt = cur.fetchone()
            for n, row in CsvSource(src_path).rows():
                if nxt is None:
                    break
                if nxt["rownum"] != n:
                    continue
                w.writerow([n] + row + [detected if nxt["status"] == "match" else excluded,
                                        ", ".join(json.loads(nxt["keywords"])),
                                        ", ".join(json.loads(nxt["excluded_by"])),
                                        labels.get(nxt["level"] or "", ""), "" if nxt["risk"] is None else nxt["risk"],
                                        states.get(nxt["state"] or "", ""), nxt["note"] or ""])
                nxt = cur.fetchone()
                if buf.tell() > 256 * 1024:
                    yield buf.getvalue()
                    buf.seek(0)
                    buf.truncate()
            yield buf.getvalue()
        finally:
            conn.close()

    name = Path(a["filename"]).stem + "-resultats.csv"
    return StreamingResponse(generate(), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{_safe(name)}"'})


class ColumnsIn(BaseModel):
    owner_column: str = ""
    access_column: str = ""
    date_column: str = ""


@app.put("/api/analyses/{aid}/columns")
def set_columns(aid: int, body: ColumnsIn):
    """Change les colonnes utilisées pour le score de risque, puis relance l'analyse."""
    with db.tx() as c:
        a = _analysis(c, aid)
        headers = json.loads(a["headers"])
        for v in (body.owner_column, body.access_column, body.date_column):
            if v and v not in headers:
                raise HTTPException(422, tr("Colonne « {column} » introuvable.", column=v))
        if a["status"] == "running":
            raise HTTPException(409, tr("Cette analyse est déjà en cours."))
        c.execute("UPDATE analyses SET owner_column=?, access_column=?, date_column=?, status='running', progress=0,"
                  " xlsx='' WHERE id=?", (body.owner_column, body.access_column, body.date_column, aid))
    jobs.submit(aid)
    return {"id": aid, "status": "running"}


@app.get("/api/analyses/{aid}/export.xlsx")
def export_xlsx(aid: int):
    """Préparé en fond juste après l'analyse : le téléchargement est immédiat."""
    with db.tx() as c:
        a = _analysis(c, aid)
    f = db.UPLOADS / f"{aid}.xlsx"
    if a["xlsx"] != "ready" or not f.exists():
        msg = {"running": tr("L'export Excel est en préparation, réessayez dans quelques secondes."),
               "error": tr("La préparation de l'export Excel a échoué.")}.get(a["xlsx"], tr("Export Excel pas encore prêt."))
        raise HTTPException(409, msg)
    return FileResponse(f, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        filename=Path(a["filename"]).stem + "-colore.xlsx")


def _safe(name: str) -> str:
    return re.sub(r'[^\w.\- ]', "_", name)


# ---------------------------------------------------------------- interface

app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    lg = i18n.lang()
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    html = html.replace("__LANG__", lg).replace("__TITLE__", tr("Repérage mots-clés", lg))
    html = html.replace("__BRAND__", "Keyword <span>finder</span>" if lg == "en" else "Repérage <span>mots-clés</span>")
    return Response(html, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


class LangIn(BaseModel):
    lang: str


@app.get("/api/lang")
def get_lang():
    return {"lang": i18n.lang(), "langs": [{"id": k, "label": v} for k, v in i18n.LANGS.items()]}


@app.put("/api/lang")
def put_lang(body: LangIn):
    if body.lang not in i18n.LANGS:
        raise HTTPException(422, tr("Langue inconnue."))
    with db.tx() as c:
        db.set_setting(c, "lang", body.lang)
    i18n.set_lang(body.lang)
    return get_lang()
