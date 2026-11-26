"""Classement des lignes détectées : sensibilité, catégorie RGPD et score de risque expliqué.

- Chaque mot-clé positif peut avoir un niveau (faible, moyen, élevé) et une catégorie RGPD ;
  chaque repérage (n° sécu, IBAN, nom de personne…) a les siens, modifiables par espace.
- Une ligne prend le niveau le plus élevé parmi ce qui a été trouvé, et toutes les catégories.
  Si le dossier a un niveau fixé (à la main ou par Claude), c'est lui qui compte.
- Le score de risque (0 à 100) additionne des points selon des poids réglables par espace.

Le classement se fait sur les lignes déjà stockées, sans relire le fichier : changer un niveau,
une catégorie ou un poids s'applique tout de suite, sans relancer l'analyse. Une empreinte des
réglages est gardée avec l'analyse ; si elle ne correspond plus, le classement est refait à
l'ouverture (quelques secondes au plus).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math

from . import db
from .detect import DETECTORS
from .engine import fold
from .i18n import tr

LEVELS = ("faible", "moyen", "eleve")
LEVEL_RANK = {"faible": 1, "moyen": 2, "eleve": 3}
LEVEL_FACTOR = {"eleve": 1.0, "moyen": 0.6, "faible": 0.3, None: 0.5}  # non évaluée : à mi-chemin
CATEGORIES = {
    "ordinaire": "Données personnelles courantes",
    "financiere": "Données financières",
    "identite": "Identité et numéros officiels",
    "sensible": "Données sensibles (art. 9 RGPD)",
    "judiciaire": "Infractions et condamnations (art. 10)",
    "acces": "Codes et mots de passe",
}
CAT_SHORT = {"ordinaire": "Courantes", "financiere": "Financières", "identite": "Identité",
             "sensible": "Sensibles (art. 9)", "judiciaire": "Judiciaires (art. 10)", "acces": "Codes d'accès"}
# Poids par défaut du score (points sur 100).
WEIGHTS = {"sens": 45, "acces": 30, "perso": 10, "sensible": 10, "ancien": 5}
WEIGHT_LABELS = {"sens": "Sensibilité", "acces": "Nombre de personnes ayant accès", "perso": "Numéro ou nom de personne",
                 "sensible": "Données sensibles (art. 9 ou 10)", "ancien": "Fichier ancien"}


def weights_of(sp: dict | None) -> dict:
    w = dict(WEIGHTS)
    for k, v in ((sp or {}).get("weights") or {}).items():
        if k in w:
            try:
                w[k] = max(0, min(100, int(v)))
            except (TypeError, ValueError):
                pass
    return w


def det_classes(sp: dict | None) -> dict:
    """{id: {level, cat}} : valeurs par défaut des repérages, remplacées par celles de l'espace."""
    own = (sp or {}).get("det_classes") or {}
    out = {}
    for d, v in DETECTORS.items():
        o = own.get(d) or {}
        out[d] = {"level": o.get("level", v["level"]) if o.get("level", v["level"]) in LEVELS + ("",) else v["level"],
                  "cat": o.get("cat", v["cat"]) if o.get("cat", v["cat"]) in tuple(CATEGORIES) + ("",) else v["cat"]}
    return out


def old_cutoff(years: int) -> str:
    t = _dt.date.today()
    return f"{t.year - years:04d}-{t.month:02d}"


def _settings(c, aid: int) -> dict | None:
    a = c.execute("SELECT space_id, options FROM analyses WHERE id=?", (aid,)).fetchone()
    if not a:
        return None
    sp = db.get_space(c, a["space_id"]) or {}
    opts = json.loads(a["options"] or "{}")
    terms: dict[str, tuple[str, str]] = {}
    for k in opts.get("pos", []):  # mots de l'analyse, puis classement actuel de l'espace (prioritaire)
        terms[k["term"].strip()] = (k.get("level", ""), k.get("cat", ""))
    for k in db.load_keywords(c, a["space_id"])["pos"]:
        if k["term"].strip() in terms:
            terms[k["term"].strip()] = (k.get("level", ""), k.get("cat", ""))
    dc = det_classes(sp)
    for d, v in DETECTORS.items():
        terms[v["label"]] = (dc[d]["level"], dc[d]["cat"])
    personal = {v["label"] for v in DETECTORS.values() if v["personal"]}
    w = weights_of(sp)
    years = sp.get("retention_years", 5)
    cutoff = old_cutoff(years)
    lines = tuple(c.execute("SELECT COUNT(*), COALESCE(MAX(updated), ''), COALESCE(SUM(length(level) + length(cat)), 0)"
                            " FROM line_levels WHERE space_id=?", (a["space_id"],)).fetchone())
    sig = hashlib.sha1(json.dumps([sorted(terms.items()), w, cutoff, lines], ensure_ascii=False).encode()).hexdigest()[:16]
    return {"terms": terms, "personal": personal, "weights": w, "cutoff": cutoff, "sig": sig, "space_id": a["space_id"]}


def classify(conn, aid: int, force: bool = False) -> bool:
    """Calcule sensibilité, catégories, présence d'un numéro personnel et score. Renvoie True si refait."""
    st = _settings(conn, aid)
    if st is None:
        return False
    info = conn.execute("SELECT risk_info, status FROM analyses WHERE id=?", (aid,)).fetchone()
    if not force:
        if info["status"] != "done":
            return False
        try:
            if json.loads(info["risk_info"] or "{}").get("sig") == st["sig"]:
                return False
        except ValueError:
            pass
    combos = [r[0] for r in conn.execute(
        "SELECT DISTINCT keywords FROM hits WHERE analysis_id=? AND status='match'", (aid,))]
    rows = []
    for enc in combos:
        found = json.loads(enc)
        lvl, cats, perso = None, set(), 0
        for t in found:
            lv, cat = st["terms"].get(t, ("", ""))
            if lv and (lvl is None or LEVEL_RANK[lv] > LEVEL_RANK[lvl]):
                lvl = lv
            if cat:
                cats.add(cat)
            if t in st["personal"]:
                perso = 1
        rows.append((enc, lvl, ("," + ",".join(sorted(cats)) + ",") if cats else None, perso))
    conn.execute("DROP TABLE IF EXISTS temp.cls")
    conn.execute("CREATE TEMP TABLE cls (keywords TEXT PRIMARY KEY, klevel TEXT, cats TEXT, perso INTEGER)")
    conn.executemany("INSERT INTO temp.cls VALUES (?,?,?,?)", rows)
    conn.execute("UPDATE hits SET klevel = c.klevel, cats = c.cats, perso = c.perso FROM temp.cls c"
                 " WHERE hits.analysis_id=? AND hits.status='match' AND hits.keywords = c.keywords", (aid,))
    conn.execute("UPDATE hits SET klevel=NULL, cats=NULL, perso=0 WHERE analysis_id=? AND status='exclu'", (aid,))
    conn.execute("DROP TABLE temp.cls")
    # catégorie d'une ligne classée à la main (proposition de Claude validée) : ajoutée aux autres
    conn.execute("UPDATE hits SET cats = COALESCE(hits.cats, ',') || l.cat || ',' FROM line_levels l"
                 " WHERE l.space_id=? AND l.path=hits.path AND l.cat<>'' AND hits.analysis_id=? AND hits.status='match'"
                 " AND instr(COALESCE(hits.cats, ''), ',' || l.cat || ',') = 0", (st["space_id"], aid))
    apply_levels(conn, aid, st)
    return True


def apply_levels(conn, aid: int, st: dict | None = None) -> None:
    """Sensibilité retenue = celle de la ligne si elle a été classée (proposition de Claude validée), sinon celle
    du dossier si elle est fixée, sinon celle des mots trouvés ; puis le score."""
    sid = conn.execute("SELECT space_id FROM analyses WHERE id=?", (aid,)).fetchone()
    conn.execute("UPDATE hits SET level = COALESCE((SELECT l.level FROM line_levels l WHERE l.space_id=? AND l.path=hits.path"
                 " AND l.level<>''), (SELECT f.level FROM folder_levels f WHERE f.analysis_id = hits.analysis_id"
                 " AND f.folder = hits.folder), klevel) WHERE analysis_id=? AND status='match'", (sid[0] if sid else 0, aid))
    recompute_risk(conn, aid, st)


def recompute_risk(conn, aid: int, st: dict | None = None) -> None:
    """Score 0-100 = somme des points, chaque critère valant (poids × facteur entre 0 et 1) :
    sensibilité (élevée 1, moyenne 0,6, faible 0,3, non évaluée 0,5) ; accès = ln(1+accès)/ln(1+accès max)
    (0,5 si inconnu) ; numéro ou nom de personne (0 ou 1) ; données sensibles art. 9/10 (0 ou 1) ;
    fichier ancien (0 ou 1). Le total est ramené sur 100 selon la somme des poids."""
    st = st or _settings(conn, aid)
    if st is None:
        return
    w = st["weights"]
    total_w = sum(w.values()) or 1
    mx = conn.execute("SELECT MAX(access) FROM hits WHERE analysis_id=? AND status='match'", (aid,)).fetchone()[0]
    lmax = math.log1p(mx) if mx else 0.0
    conn.execute(
        "UPDATE hits SET risk = CAST(ROUND(100.0 * ("
        " ? * (CASE level WHEN 'eleve' THEN 1.0 WHEN 'moyen' THEN 0.6 WHEN 'faible' THEN 0.3 ELSE 0.5 END)"
        " + ? * (CASE WHEN access IS NULL OR ? = 0 THEN 0.5 ELSE ln(1 + MAX(access, 0)) / ? END)"
        " + ? * COALESCE(perso, 0)"
        " + ? * (CASE WHEN instr(COALESCE(cats, ''), ',sensible,') OR instr(COALESCE(cats, ''), ',judiciaire,') THEN 1 ELSE 0 END)"
        " + ? * (CASE WHEN modified IS NOT NULL AND modified < ? THEN 1 ELSE 0 END)"
        ") / ?) AS INTEGER) WHERE analysis_id=? AND status='match'",
        (w["sens"], w["acces"], lmax, lmax or 1.0, w["perso"], w["sensible"], w["ancien"], st["cutoff"], total_w, aid))
    conn.execute("UPDATE analyses SET insights='', risk_info=? WHERE id=?",
                 (db.dumps({"sig": st["sig"], "lmax": lmax, "weights": w, "cutoff": st["cutoff"]}), aid))


def explain(h, info: dict) -> list[dict]:
    """Détail du score d'une ligne : [{label, points}] (mêmes calculs que recompute_risk)."""
    w = info.get("weights") or WEIGHTS
    total_w = sum(w.values()) or 1
    lmax = info.get("lmax") or 0.0
    acc = h["access"]
    fac = {
        "sens": LEVEL_FACTOR.get(h["level"], 0.5),
        "acces": 0.5 if acc is None or not lmax else math.log1p(max(acc, 0)) / lmax,
        "perso": 1.0 if h["perso"] else 0.0,
        "sensible": 1.0 if any(x in (h["cats"] or "") for x in (",sensible,", ",judiciaire,")) else 0.0,
        "ancien": 1.0 if h["modified"] and h["modified"] < info.get("cutoff", "") else 0.0,
    }
    out = []
    for k, f in fac.items():
        pts = 100.0 * w[k] * f / total_w
        if w[k] and pts >= 0.5:
            out.append({"key": k, "label": tr(WEIGHT_LABELS[k]), "points": round(pts)})
    return out


def cats_list(v: str | None) -> list[str]:
    return [c for c in (v or "").strip(",").split(",") if c]


# ---------------------------------------------------------------- classement proposé

def suggest_classes(pos: list[dict]) -> list[dict]:
    """Propose un niveau et une catégorie aux mots-clés qui n'en ont pas, d'après les jeux de mots-clés
    (même mot ou mot proche) et le nom du groupe. Rien n'est envoyé à l'extérieur."""
    from .packs import PACKS
    by_term: dict[str, tuple[str, str]] = {}
    by_group: dict[str, tuple[str, str]] = {}
    for p in PACKS.values():
        lv, cat = p.get("level", ""), p.get("cat", "")
        by_group[fold(p["group"])] = (lv, cat)
        by_group[fold(p["label"])] = (lv, cat)
        for t in p["terms"]:
            term = t if isinstance(t, str) else t[0]
            by_term[fold(term).strip()] = (lv, cat)
    out = []
    for k in pos:
        k = dict(k)
        if not k.get("level") and not k.get("cat"):
            n = fold(k["term"]).strip()
            hit = by_term.get(n) or by_group.get(fold(k.get("group", "")).strip())
            if not hit:  # mot proche : l'un commence par l'autre (« salaires » / « salaire »)
                hit = next((v for t, v in by_term.items() if len(t) >= 4 and len(n) >= 4
                            and (n.startswith(t) or t.startswith(n))), None)
            if hit:
                k["level"], k["cat"] = hit
                k["suggested"] = True
        out.append(k)
    return out
