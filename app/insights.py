"""Tableau de bord étendu (risque, propriétaires, dates), suivi des lignes et comparaison d'analyses."""
from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .i18n import tr
from .spaces import current_space

router = APIRouter()

ACCESS_BUCKETS = [(0, 0, "0"), (1, 5, "1–5"), (6, 20, "6–20"), (21, 50, "21–50"), (51, 100, "51–100"),
                  (101, 500, "101–500"), (501, None, "> 500")]
REVIEW_STATES = ("a_traiter", "vu", "faux_positif")


def _analysis(c, aid: int):
    a = c.execute("SELECT * FROM analyses WHERE id=?", (aid,)).fetchone()
    if not a:
        raise HTTPException(404, tr("Analyse introuvable."))
    return a


@router.get("/api/analyses/{aid}/insights")
def insights(aid: int):
    """Agrégats de la section « Risque ». Une seule lecture des lignes, puis mis en cache
    jusqu'au prochain changement (relance, sensibilité, suivi)."""
    from .classify import classify
    with db.tx() as c:
        a = _analysis(c, aid)
        if classify(c, aid):  # classement à refaire (niveaux, catégories ou poids changés) : cache vidé
            a = _analysis(c, aid)
        if a["insights"] and a["status"] == "done":
            data = json.loads(a["insights"])
        else:
            data = _compute(c, a)
            if a["status"] == "done":
                c.execute("UPDATE analyses SET insights=? WHERE id=?", (db.dumps(data), aid))
        # le suivi change souvent : compté à chaque fois (index couvrant, rapide)
        rev = dict(c.execute("SELECT COALESCE(r.state, 'aucun'), COUNT(*) FROM hits h LEFT JOIN reviews r"
                             " ON r.space_id = ? AND r.path = h.path WHERE h.analysis_id=? AND h.status='match'"
                             " GROUP BY 1", (a["space_id"], aid)).fetchall())
        # fichiers anciens : la durée se règle sans relancer l'analyse, donc compté à chaque fois
        sp = db.get_space(c, a["space_id"])
        years = sp["retention_years"] if sp else 5
        old = None
        if a["date_column"]:
            from .main import old_cutoff
            cut = old_cutoff(years)
            row = c.execute("SELECT COUNT(*), SUM(CASE WHEN level='eleve' THEN 1 ELSE 0 END), SUM(CASE WHEN access >= 50 THEN 1 ELSE 0 END) FROM hits WHERE analysis_id=?"
                            " AND status='match' AND modified IS NOT NULL AND modified < ?", (aid, cut)).fetchone()
            old = {"n": row[0], "eleve": row[1] or 0, "open50": row[2] or 0, "cutoff": cut}
    data["reviews"] = [{"name": k, "n": rev.get(k, 0)} for k in (*REVIEW_STATES, "aucun")]
    data["old"] = old
    data["retention_years"] = years
    return data


def warm(aid: int) -> None:
    """Prépare le cache (après une analyse ou une évaluation de sensibilité)."""
    try:
        insights(aid)
    except Exception:  # noqa: BLE001
        pass


_warm_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agregats")  # pas derrière l'export Excel


def warm_later(aid: int) -> None:
    _warm_pool.submit(warm, aid)


def _bucket(access: int) -> str:
    for lo, hi, lab in ACCESS_BUCKETS:
        if access >= lo and (hi is None or access <= hi):
            return lab
    return "inconnu"


def _compute(c, a) -> dict:
    aid = a["id"]
    has_owner, has_access, has_date = bool(a["owner_column"]), bool(a["access_column"]), bool(a["date_column"])
    levels: Counter = Counter()
    owners: dict[str, list] = {}
    access: Counter = Counter()
    months: Counter = Counter()
    risk = [0] * 10
    top: list = []
    cats: Counter = Counter()
    for level, owner, acc, mod, rk, path, rownum, cat in c.execute(
            "SELECT level, owner, access, modified, risk, path, rownum, cats FROM hits WHERE analysis_id=? AND status='match'",
            (aid,)):
        levels[level or "aucun"] += 1
        if cat:
            cats.update(cat.strip(",").split(","))
        else:
            cats["aucune"] += 1
        if rk is not None:
            risk[min(rk // 10, 9)] += 1
            top.append((rk, acc or 0, rownum))
        if has_owner and owner is not None:
            o = owners.setdefault(owner, [0, 0, 0])  # lignes, risque max, risque cumulé
            o[0] += 1
            o[1] = max(o[1], rk or 0)
            o[2] += rk or 0
        if has_access:
            access[_bucket(acc) if acc is not None else "inconnu"] += 1
        if has_date and mod:
            months[mod] += 1
    top.sort(key=lambda t: (-t[0], -t[1]))
    top_rows = []
    for _, _, rownum in top[:10]:
        r = c.execute("SELECT rownum, path, owner, access, level, risk, cats FROM hits WHERE analysis_id=? AND rownum=?",
                      (aid, rownum)).fetchone()
        top_rows.append({**dict(r), "cats": [x for x in (r["cats"] or "").strip(",").split(",") if x]})
    month_list = [{"name": m, "n": n} for m, n in sorted(months.items())]
    if len(month_list) > 36:  # trop de mois : regroupement par année
        years: Counter = Counter()
        for m in month_list:
            years[m["name"][:4]] += m["n"]
        month_list = [{"name": y, "n": n} for y, n in sorted(years.items())]
    access_list = [{"name": lab, "n": access.get(lab, 0)} for _, _, lab in ACCESS_BUCKETS] if has_access else []
    if has_access and access.get("inconnu"):
        access_list.append({"name": "inconnu", "n": access["inconnu"]})
    rated = c.execute("SELECT COUNT(*) FROM folder_levels WHERE analysis_id=?", (aid,)).fetchone()[0]
    return {
        "columns": {"owner": a["owner_column"], "access": a["access_column"], "date": a["date_column"]},
        "levels": [{"name": k, "n": levels.get(k, 0)} for k in ("eleve", "moyen", "faible", "aucun")],
        "categories": [{"name": k, "n": cats.get(k, 0)} for k in
                       ("sensible", "judiciaire", "identite", "financiere", "ordinaire", "acces", "aucune")],
        "folders_rated": rated,
        "owners": [{"name": n, "n": v[0], "risk_max": v[1], "risk_avg": round(v[2] / v[0]) if v[0] else 0}
                   for n, v in sorted(owners.items(), key=lambda kv: -kv[1][2])[:12]],
        "access": access_list,
        "months": month_list,
        "risk": [{"name": f"{lo}–{lo + 9 if lo < 90 else 100}", "n": risk[lo // 10]} for lo in range(0, 100, 10)],
        "top": top_rows,
    }


# ---------------------------------------------------------------- suivi des lignes

class ReviewIn(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=5000)
    state: str = ""          # vide = retirer le suivi
    note: str | None = Field(default=None, max_length=1000)
    aid: int | None = None   # analyse affichée : son espace prime sur l'espace courant


def _upsert(c, sid: int, paths, state: str, note: str | None) -> None:
    for p in paths:
        if not state:
            c.execute("DELETE FROM reviews WHERE space_id=? AND path=?", (sid, p))
        elif note is None:
            c.execute("INSERT INTO reviews (space_id, path, state) VALUES (?,?,?) ON CONFLICT(space_id, path) DO UPDATE"
                      " SET state=excluded.state, updated=to_char(LOCALTIMESTAMP, 'YYYY-MM-DD HH24:MI:SS')", (sid, p, state))
        else:
            c.execute("INSERT INTO reviews (space_id, path, state, note) VALUES (?,?,?,?) ON CONFLICT(space_id, path)"
                      " DO UPDATE SET state=excluded.state, note=excluded.note, updated=to_char(LOCALTIMESTAMP, 'YYYY-MM-DD HH24:MI:SS')",
                      (sid, p, state, note.strip()))


@router.put("/api/reviews")
def set_reviews(body: ReviewIn, sid: int = Depends(current_space)):
    """Suivi par chemin : il reste valable dans les analyses suivantes du même espace."""
    if body.state and body.state not in REVIEW_STATES:
        raise HTTPException(422, tr("État de suivi inconnu."))
    with db.tx() as c:
        if body.aid:
            sid = _analysis(c, body.aid)["space_id"]
        _upsert(c, sid, body.paths, body.state, body.note)
    return {"ok": True, "n": len(body.paths)}


@router.put("/api/analyses/{aid}/reviews")
def set_reviews_filtered(aid: int, body: dict):
    """Applique un état de suivi à toutes les lignes d'un filtre (bouton « tout marquer »)."""
    from .main import _filters, _where
    state = body.get("state", "")
    if state and state not in REVIEW_STATES:
        raise HTTPException(422, tr("État de suivi inconnu."))
    where, args = _where(aid, _filters(**body))
    with db.tx() as c:
        sid = _analysis(c, aid)["space_id"]
        paths = [r[0] for r in c.execute("SELECT h.path" + where, args)]
        _upsert(c, sid, paths, state, None)
    return {"ok": True, "n": len(paths)}


# ---------------------------------------------------------------- comparaison

def _compare_sql(kind: str) -> str:
    """Lignes détectées dans une analyse et pas dans l'autre (même chemin)."""
    return ("FROM hits x WHERE x.analysis_id=? AND x.status='match' AND NOT EXISTS ("
            "SELECT 1 FROM hits y WHERE y.analysis_id=? AND y.path=x.path AND y.status='match')")


@router.get("/api/compare")
def compare(a: int, b: int):
    """a = analyse de référence (ancienne), b = analyse récente."""
    if a == b:
        raise HTTPException(422, tr("Choisissez deux analyses différentes."))
    with db.tx() as c:
        A, B = _analysis(c, a), _analysis(c, b)
        if "running" in (A["status"], B["status"]):
            raise HTTPException(409, tr("Une des deux analyses est encore en cours."))
        sql = _compare_sql("")
        new = c.execute("SELECT COUNT(*) " + sql, (b, a)).fetchone()[0]
        gone = c.execute("SELECT COUNT(*) " + sql, (a, b)).fetchone()[0]
        kw_new: dict[str, int] = {}
        kw_gone: dict[str, int] = {}
        for target, (x, y) in ((kw_new, (b, a)), (kw_gone, (a, b))):
            for (k,) in c.execute("SELECT x.keywords " + sql, (x, y)):
                for t in json.loads(k):
                    target[t] = target.get(t, 0) + 1
        terms = sorted(set(kw_new) | set(kw_gone), key=lambda t: -(kw_new.get(t, 0) + kw_gone.get(t, 0)))[:20]
        lv = lambda aid: {r[0] or "aucun": r[1] for r in c.execute(  # noqa: E731
            "SELECT level, COUNT(*) FROM hits WHERE analysis_id=? AND status='match' GROUP BY level", (aid,))}
        la, lb = lv(a), lv(b)
    summary = lambda x: {"id": x["id"], "filename": x["filename"], "created": x["created"],  # noqa: E731
                         "total": x["total"], "matched": x["matched"], "excluded": x["excluded"]}
    return {
        "a": summary(A), "b": summary(B),
        "new": new, "gone": gone, "kept": B["matched"] - new,
        "by_keyword": [{"term": t, "new": kw_new.get(t, 0), "gone": kw_gone.get(t, 0)} for t in terms],
        "levels": [{"name": k, "a": la.get(k, 0), "b": lb.get(k, 0)} for k in ("eleve", "moyen", "faible", "aucun")],
    }


@router.get("/api/compare/rows")
def compare_rows(a: int, b: int, kind: str = "new", page: int = 1, size: int = 100):
    x, y = (b, a) if kind == "new" else (a, b)
    size = max(10, min(size, 500))
    sql = _compare_sql(kind)
    with db.tx() as c:
        total = c.execute("SELECT COUNT(*) " + sql, (x, y)).fetchone()[0]
        items = [{"rownum": r["rownum"], "path": r["path"], "keywords": json.loads(r["keywords"]),
                  "level": r["level"], "risk": r["risk"], "owner": r["owner"]}
                 for r in c.execute("SELECT x.* " + sql + " ORDER BY x.risk IS NULL, x.risk DESC, x.rownum"
                                    " LIMIT ? OFFSET ?", (x, y, size, (max(page, 1) - 1) * size))]
    return {"total": total, "page": page, "size": size, "items": items}
