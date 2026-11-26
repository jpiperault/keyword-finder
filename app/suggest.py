"""Propositions calculées sur le serveur, sans Claude : rien ne sort.

- Mots à ajouter : mots fréquents dans le NOM des fichiers non détectés rangés dans le même dossier
  (dossier direct) que des fichiers détectés, et rares ailleurs. Ex. « mutuelle » dans un dossier RH.
  Seul le nom du fichier compte : les mots du chemin (site, service…) sont communs à tout le dossier.
- Exclusions proposées : mots communs aux lignes marquées « faux positif » et rares dans les
  autres lignes détectées (« modele », « vierge »…), et dossiers presque entièrement faux positifs.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter

from fastapi import APIRouter, HTTPException

from . import db, jobs
from .i18n import tr
from .engine import CsvSource, fold

router = APIRouter()

STOP = set("""
le la les de du des un une et ou en au aux pour par sur avec sans dans sous chez vers entre plus moins tres
the and for with from into this that your our not all new old
document documents fichier fichiers dossier dossiers copie copy scan scans version final finale finaux definitif
definitive brouillon draft nouveau nouvelle ancien ancienne archive archives archiv divers autre autres general
generale partage partages commun commune communs public prive projet projets photo photos image images video
videos export exports import temp tmp test tests sauvegarde backup users user desktop bureau downloads
telechargements mes mon ma vos notre nos leur leurs annee annees mois semaine jour janvier fevrier mars avril mai
juin juillet aout septembre octobre novembre decembre jan fev avr juil sept oct nov dec premier deuxieme
travail service services direction pole equipe equipes groupe site sites liste listes tableau suivi modele
modeles template templates exemple exemples type fiche fiches note notes compte rendu point reunion
pdf doc docx xls xlsx xlsm ppt pptx txt csv jpg jpeg png gif msg eml zip rar odt ods tif tiff mp4 mov
shared drive sharepoint onedrive teams site sites documents partages
""".split())
# Pour les exclusions, ces mots sont justement les bons candidats (« modele », « brouillon »…).
STOP_EXCL = STOP - set("""modele modeles template templates exemple exemples brouillon draft test tests archive
archives ancien ancienne copie copy temp tmp type vierge sauvegarde backup""".split())
_SPLIT = re.compile(r"[\\/]+")


def parent_and_name(path: str) -> tuple[str, str]:
    segs = [s for s in _SPLIT.split(path or "") if s]
    if not segs:
        return "", ""
    return "/".join(segs[:-1]), segs[-1]


_TOKEN = re.compile(r"[A-ZÀ-Þ]{3,}(?![a-zà-ÿ])|[A-Za-zÀ-ÿ][a-zà-ÿ]{3,}")


def tokens(path: str, stop: set = STOP) -> set[str]:
    """Mots d'un chemin (minuscules, sans accents), mots collés séparés : « BulletinPaie » -> bulletin, paie."""
    out = set()
    for w in _TOKEN.findall(path or ""):
        f = fold(w, True)
        if len(f) >= 3 and f not in stop and f.isalpha():
            out.add(f)
    return out


def _load(c, aid: int):
    a = c.execute("SELECT * FROM analyses WHERE id=?", (aid,)).fetchone()
    if not a:
        raise HTTPException(404, tr("Analyse introuvable."))
    if a["status"] != "done":
        raise HTTPException(409, tr("L'analyse n'est pas terminée."))
    return a


def _covered(m, term: str) -> bool:
    """Le mot serait déjà trouvé (ou exclu) par les listes actuelles."""
    return m.check("/" + term).status != "rien"


@router.get("/api/analyses/{aid}/suggest/terms")
def suggest_terms(aid: int, limit: int = 25):
    t0 = time.time()
    with db.tx() as c:
        a = _load(c, aid)
        from .main import _current
        kw = _current(c, a["space_id"])
        matched = {}
        groups: dict[str, Counter] = {}
        hit_rows = set()
        for rownum, status, path, grp in c.execute(
                "SELECT rownum, status, path, grp FROM hits WHERE analysis_id=?", (aid,)):
            hit_rows.add(rownum)
            if status == "match":
                folder = parent_and_name(path)[0]
                matched[folder] = matched.get(folder, 0) + 1
                groups.setdefault(folder, Counter())[grp or ""] += 1
    f = db.UPLOADS / f"{aid}.csv"
    if not f.exists():
        raise HTTPException(410, tr("Le fichier d'origine n'est plus disponible."))
    headers = json.loads(a["headers"])
    col = headers.index(a["path_column"])
    src = CsvSource(f)
    totals: Counter = Counter()
    for n, row in src.rows():  # 1er passage : taille de chaque dossier
        totals[parent_and_name(row[col] if col < len(row) else "")[0]] += 1
    hot = {d for d, k in matched.items() if k / max(totals.get(d, k), 1) >= 0.2}
    top_group = {d: groups[d].most_common(1)[0][0] for d in hot}
    near: Counter = Counter()
    far: Counter = Counter()
    grp_of: dict[str, Counter] = {}
    examples: dict[str, list] = {}
    scanned = 0
    for n, row in src.rows():  # 2e passage : mots des lignes non détectées
        if n in hit_rows:
            continue
        path = row[col] if col < len(row) else ""
        scanned += 1
        d, name = parent_and_name(path)
        toks = tokens(name.rsplit(".", 1)[0] if "." in name else name)
        if d in hot:
            near.update(toks)
            for t in toks:
                grp_of.setdefault(t, Counter())[top_group[d]] += 1
                ex = examples.setdefault(t, [])
                if len(ex) < 3:
                    ex.append(path)
        else:
            far.update(toks)
    m = jobs.matcher_for(kw)
    items = []
    for t, k in near.most_common():
        if k < 3:
            break
        other = far.get(t, 0)
        purity = k / (k + other)
        if purity < 0.5 or _covered(m, t):
            continue
        items.append({"term": t, "n": k, "elsewhere": other, "score": round(k * purity, 1),
                      "group": grp_of[t].most_common(1)[0][0], "examples": examples.get(t, [])})
    items.sort(key=lambda x: -x["score"])
    return {"items": items[:max(5, min(limit, 100))], "scanned": scanned, "hot_folders": len(hot),
            "seconds": round(time.time() - t0, 1)}


@router.get("/api/analyses/{aid}/suggest/exclusions")
def suggest_exclusions(aid: int, limit: int = 20):
    with db.tx() as c:
        a = _load(c, aid)
        from .main import _current
        kw = _current(c, a["space_id"])
        rows = c.execute("SELECT h.path, h.folder, r.state FROM hits h LEFT JOIN reviews r ON r.space_id=? AND"
                         " r.path=h.path WHERE h.analysis_id=? AND h.status='match'", (a["space_id"], aid)).fetchall()
    fp_tok: Counter = Counter()
    ok_tok: Counter = Counter()
    fp_dir: Counter = Counter()
    all_dir: Counter = Counter()
    examples: dict[str, list] = {}
    n_fp = 0
    for path, folder, state in rows:
        toks = tokens(path, STOP_EXCL)
        all_dir[folder] += 1
        if state == "faux_positif":
            n_fp += 1
            fp_tok.update(toks)
            fp_dir[folder] += 1
            for t in toks:
                ex = examples.setdefault(t, [])
                if len(ex) < 3:
                    ex.append(path)
        else:
            ok_tok.update(toks)
    negs = {fold(k["term"]).strip() for k in kw["neg"]}
    poss = {fold(k["term"]).strip() for k in kw["pos"]}
    items = []
    for t, k in fp_tok.most_common():
        if k < 2:
            break
        other = ok_tok.get(t, 0)
        if k / (k + other) < 0.6 or t in negs or t in poss:
            continue
        items.append({"kind": "neg", "term": t, "fp": k, "others": other, "examples": examples.get(t, [])})
    items.sort(key=lambda x: (-(x["fp"] - 3 * x["others"]), -x["fp"]))
    items = items[:limit]
    dirs_now = {fold(k["term"]).strip(" /") for k in kw["dir"]}
    for d, k in fp_dir.most_common():
        if k >= 3 and k / all_dir[d] >= 0.8 and fold(d).strip(" /") not in dirs_now:
            items.append({"kind": "dir", "term": "/" + d + "/", "fp": k, "others": all_dir[d] - k,
                          "examples": [p for p, f, s in rows if f == d and s == "faux_positif"][:3]})
    return {"items": items, "n_fp": n_fp}
