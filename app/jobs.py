"""Travaux de fond : analyse d'un fichier, puis préparation de l'export Excel.

Un seul travail à la fois (le serveur n'a que 2 processeurs) ; l'interface reste
utilisable pendant ce temps et affiche la progression.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from . import db
from .i18n import tr
from .engine import CsvSource, Keyword, Matcher, folder_and_ext, parse_access, parse_month

log = logging.getLogger("motscles.jobs")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analyse")
STOP = threading.Event()   # arrêt du conteneur (SIGTERM) : les calculs s'arrêtent, ils reprendront au démarrage
BATCH = 20000
_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # caractères interdits dans un .xlsx
NO_GROUP = "(sans groupe)"


_KW_FIELDS = ("term", "mode", "color", "group", "level", "cat")


def _kw(k: dict) -> Keyword:
    return Keyword(**{f: k[f] for f in _KW_FIELDS if f in k})


def matcher_for(kw: dict) -> Matcher:
    return Matcher([_kw(k) for k in kw["pos"]], [_kw(k) for k in kw["neg"]],
                   kw.get("ignore_accents", True), [_kw(k) for k in kw.get("dir", [])],
                   kw.get("detectors", []), kw.get("variants", False))


LEVEL_LABELS = {"eleve": "Élevée", "moyen": "Moyenne", "faible": "Faible"}


def apply_levels(conn, aid: int) -> None:
    """Niveau d'un dossier changé (à la main ou par Claude) : sensibilité des lignes et score recalculés."""
    from .classify import apply_levels as _apply
    _apply(conn, aid)


_futures: set = set()


def _track(f) -> None:
    _futures.add(f)
    f.add_done_callback(_futures.discard)


def busy() -> bool:
    return any(not f.done() for f in list(_futures))


def submit(aid: int) -> None:
    _track(_pool.submit(_safe_run, aid))


def resume_pending() -> None:
    """Au démarrage : relancer les analyses interrompues (arrêt du conteneur…)."""
    with db.tx() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM analyses WHERE status='running'")]
        pending_xlsx = [r["id"] for r in c.execute("SELECT id FROM analyses WHERE status='done' AND xlsx='running'")]
    for aid in ids:
        submit(aid)
    for aid in pending_xlsx:
        _track(_pool.submit(_safe_xlsx, aid))


def _exists(c, aid: int) -> bool:
    return c.execute("SELECT 1 FROM analyses WHERE id=?", (aid,)).fetchone() is not None


def _safe_run(aid: int) -> None:
    try:
        if run_analysis(aid):
            from .insights import warm
            warm(aid)  # section « Risque » prête avant la première ouverture
            _safe_xlsx(aid)
    except Exception as e:  # noqa: BLE001
        log.exception("analyse %s", aid)
        with db.tx() as c:
            c.execute("UPDATE analyses SET status='error', error=? WHERE id=?", (str(e)[:500], aid))


def run_analysis(aid: int) -> bool:
    t0 = time.time()
    conn = db.connect()
    try:
        a = conn.execute("SELECT * FROM analyses WHERE id=?", (aid,)).fetchone()
        if not a:
            return False
        kw = json.loads(a["options"])
        headers = json.loads(a["headers"])
        col = headers.index(a["path_column"])
        idx = {k: (headers.index(a[k]) if a[k] and a[k] in headers else None) for k in ("owner_column", "access_column", "date_column")}
        oc, ac, dc = idx["owner_column"], idx["access_column"], idx["date_column"]
        db.delete_analysis_rows(conn, aid)
        conn.execute("UPDATE analyses SET status='running', progress=0, error='', xlsx='', insights='' WHERE id=?", (aid,))
        levels = dict(conn.execute("SELECT folder, level FROM folder_levels WHERE analysis_id=?", (aid,)).fetchall())
        conn.commit()
        (db.UPLOADS / f"{aid}.xlsx").unlink(missing_ok=True)

        src = CsvSource(db.UPLOADS / f"{aid}.csv")
        m = matcher_for(kw)
        from .detect import PERSONAL_LABELS
        det_labels = set(PERSONAL_LABELS)
        total = matched = excluded = multi = perso = 0
        by_kw, by_group, by_folder, by_ext, by_neg = Counter(), Counter(), Counter(), Counter(), Counter()
        hits = []
        enc_cache: dict[tuple, str] = {}  # peu de combinaisons de mots différentes : on encode une fois

        def enc(t: list[str]) -> str:
            key = tuple(t)
            v = enc_cache.get(key)
            if v is None:
                v = enc_cache[key] = db.dumps(t)
            return v

        def flush() -> bool:
            conn.executemany("INSERT INTO hits (analysis_id, rownum, status, path, folder, ext, grp, color, keywords,"
                             " excluded_by, owner, access, modified, level) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", hits)
            hits.clear()
            conn.execute("UPDATE analyses SET progress=?, total=?, matched=?, excluded=? WHERE id=?",
                         (min(0.99, total / src.estimate), total, matched, excluded, aid))
            conn.commit()  # chaque lot est écrit : les lecteurs ne sont jamais bloqués longtemps
            return not STOP.is_set() and _exists(conn, aid)  # analyse supprimée pendant le calcul -> on arrête

        for n, row in src.rows():
            total += 1
            path = row[col] if col < len(row) else ""
            r = m.check(path, want_spans=False)
            if r.status != "rien":
                folder, ext = folder_and_ext(path)
                if r.status == "match":
                    matched += 1
                    grp = r.group or NO_GROUP
                    by_kw.update(r.keywords)
                    multi += len(r.keywords) > 1
                    perso += not det_labels.isdisjoint(r.keywords)
                    by_group[grp] += 1
                    by_folder[folder] += 1
                    by_ext[ext] += 1
                else:
                    excluded += 1
                    grp = None
                    by_neg.update(r.excluded_by)
                owner = (row[oc].strip() or None) if oc is not None and oc < len(row) else None
                access = parse_access(row[ac]) if ac is not None and ac < len(row) else None
                month = parse_month(row[dc]) if dc is not None and dc < len(row) else None
                hits.append((aid, n, r.status, path, folder, ext, grp, r.color, enc(r.keywords), enc(r.excluded_by),
                             owner, access, month, levels.get(folder) if r.status == "match" else None))
            if total % BATCH == 0 and not flush():
                return False
        if not flush():
            return False

        from .detect import DETECTORS, GROUP
        dets = [{"term": DETECTORS[d]["label"], "color": DETECTORS[d]["color"], "group": GROUP, "detector": True}
                for d in DETECTORS if d in kw.get("detectors", [])]
        stats = {
            "multi": multi,
            "perso": perso,
            "by_keyword": [{"term": k["term"], "n": by_kw[k["term"]], "color": k["color"], "group": k.get("group", ""),
                            **({"detector": True} if k.get("detector") else {})}
                           for k in sorted(kw["pos"] + dets, key=lambda k: -by_kw[k["term"]]) if by_kw[k["term"]]],
            "by_detector": [{"term": d["term"], "n": by_kw[d["term"]]} for d in dets],
            "by_group": [{"name": g, "n": n} for g, n in by_group.most_common()],
            "by_folder": [{"name": f, "n": n} for f, n in by_folder.most_common(15)],
            "by_ext": [{"name": e, "n": n} for e, n in by_ext.most_common(10)],
            "by_negative": [{"term": t, "n": n} for t, n in by_neg.most_common()],
            "unused": [k["term"] for k in kw["pos"] if not by_kw[k["term"]]],
            "seconds": round(time.time() - t0, 1),
        }
        from .classify import classify
        classify(conn, aid, force=True)  # sensibilité, catégories RGPD et score (niveaux des dossiers gardés)
        conn.execute("UPDATE analyses SET status='done', progress=1, total=?, matched=?, excluded=?, stats=?,"
                     " xlsx='running' WHERE id=?", (total, matched, excluded, db.dumps(stats), aid))
        conn.commit()
        log.info("analyse %s : %s lignes en %.1f s", aid, total, time.time() - t0)
        return True
    finally:
        conn.close()


# ---------------------------------------------------------------- export Excel

def _safe_xlsx(aid: int) -> None:
    try:
        build_xlsx(aid)
    except Exception:  # noqa: BLE001
        log.exception("excel %s", aid)
        with db.tx() as c:
            c.execute("UPDATE analyses SET xlsx='error' WHERE id=?", (aid,))


def build_xlsx(aid: int) -> None:
    """Le fichier complet, lignes détectées colorées comme le faisait la macro.

    xlsxwriter en mode « constant_memory » écrit ligne par ligne : rapide et peu gourmand.
    """
    import xlsxwriter

    t0 = time.time()
    final = db.UPLOADS / f"{aid}.xlsx"
    tmp = db.UPLOADS / f"{aid}.xlsx.part"
    conn = db.connect()
    try:
        a = conn.execute("SELECT headers FROM analyses WHERE id=?", (aid,)).fetchone()
        if not a:
            return
        headers = json.loads(a["headers"])
        hits = conn.stream("SELECT rownum, status, keywords, excluded_by, color, level, risk FROM hits"
                            " WHERE analysis_id=? ORDER BY rownum", (aid,))
        wb = xlsxwriter.Workbook(str(tmp), {"constant_memory": True, "strings_to_formulas": False,
                                           "strings_to_numbers": False, "strings_to_urls": False})
        ws = wb.add_worksheet(tr("Résultat"))
        bold = wb.add_format({"bold": True})
        fmts: dict[str, object] = {}
        levels = {k: tr(v) for k, v in LEVEL_LABELS.items()}
        detected, excluded = tr("Détecté"), tr("Exclu")
        for j, h in enumerate(headers + [tr("Statut"), tr("Mots-clés trouvés"), tr("Exclu par"), tr("Sensibilité"),
                                         tr("Risque")]):
            ws.write_string(0, j, h, bold)
        ws.freeze_panes(1, 0)
        nxt = hits.fetchone()
        i = 0
        for n, row in CsvSource(db.UPLOADS / f"{aid}.csv").rows():
            i += 1
            if i % 5000 == 0 and STOP.is_set():   # reprise au prochain démarrage (xlsx reste « running »)
                wb.close()
                tmp.unlink(missing_ok=True)
                return
            fmt = None
            extra = ("", "", "", "", "")
            if nxt is not None and nxt["rownum"] == n:
                extra = (detected if nxt["status"] == "match" else excluded,
                         ", ".join(json.loads(nxt["keywords"])), ", ".join(json.loads(nxt["excluded_by"])),
                         levels.get(nxt["level"] or "", ""), "" if nxt["risk"] is None else str(nxt["risk"]))
                if nxt["status"] == "match" and nxt["color"]:
                    fmt = fmts.get(nxt["color"]) or fmts.setdefault(nxt["color"], wb.add_format({"bg_color": nxt["color"]}))
                nxt = hits.fetchone()
            for j, v in enumerate((*row, *extra)):
                v = _ILLEGAL.sub("", v)
                if fmt is not None:
                    ws.write_string(i, j, v, fmt)
                elif v:
                    ws.write_string(i, j, v)
        wb.close()
        if not _exists(conn, aid):
            tmp.unlink(missing_ok=True)
            return
        tmp.replace(final)
        conn.execute("UPDATE analyses SET xlsx='ready' WHERE id=?", (aid,))
        conn.commit()
        log.info("excel %s prêt en %.1f s", aid, time.time() - t0)
    finally:
        conn.close()
