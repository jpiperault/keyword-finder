"""Livrables pour le client : rapport Word / PDF (point 1) et un fichier par propriétaire (point 2)."""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import tempfile
import zipfile
from collections import Counter

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.background import BackgroundTask

from . import db
from .detect import LABELS as DET_LABELS
from .i18n import lang, num, tr
from .jobs import LEVEL_LABELS

router = APIRouter()

# Couleurs des graphiques (mêmes que l'interface)
S1 = "#2a78d6"
LEVEL_COLORS = {"eleve": "#d03b3b", "moyen": "#ec835a", "faible": "#0ca30c", "aucun": "#c9ccd2"}
INK, MUTED, LINE = "#1c2230", "#667085", "#e3e6eb"
STATES = {"a_traiter": "À traiter", "vu": "Vu", "faux_positif": "Faux positif"}


def _fmt(n) -> str:
    if lang() == "en":
        return num(int(n or 0))
    return f"{int(n or 0):,}".replace(",", " ")


def _pct(a, b) -> str:
    if not b:
        return "–"
    if lang() == "en":
        return num(100 * a / b, 1) + "%"
    return f"{100 * a / b:.1f}".replace(".", ",") + " %"


def _lvl(level, default: str = "") -> str:
    """Libellé du niveau de sensibilité, dans la langue choisie."""
    v = LEVEL_LABELS.get(level or "")
    return tr(v) if v else default


# ---------------------------------------------------------------- données du rapport

def report_data(aid: int, with_summary: bool = True, with_owners: bool = True, top_n: int = 20) -> dict:
    from .insights import insights
    from .main import old_cutoff
    with db.tx() as c:
        a = c.execute("SELECT * FROM analyses WHERE id=?", (aid,)).fetchone()
        if not a:
            raise HTTPException(404, tr("Analyse introuvable."))
        if a["status"] != "done":
            raise HTTPException(409, tr("L'analyse n'est pas terminée."))
        sp = db.get_space(c, a["space_id"])
        summary = None
        if with_summary:
            r = c.execute("SELECT result FROM ai_runs WHERE analysis_id=? AND kind='summary' AND status='done'"
                          " ORDER BY id DESC LIMIT 1", (aid,)).fetchone()
            if r and r["result"]:
                summary = (json.loads(r["result"]) or {}).get("markdown")
        top = [dict(r) for r in c.execute(
            "SELECT path, keywords, level, access, modified, owner, risk FROM hits WHERE analysis_id=? AND"
            " status='match' ORDER BY risk IS NULL, risk DESC, access DESC NULLS LAST, rownum LIMIT ?", (aid, top_n))]
        open50 = c.execute("SELECT COUNT(*) FROM hits WHERE analysis_id=? AND status='match' AND access >= 50",
                           (aid,)).fetchone()[0]
        n_owners = c.execute("SELECT COUNT(DISTINCT owner) FROM hits WHERE analysis_id=? AND status='match'"
                             " AND owner IS NOT NULL", (aid,)).fetchone()[0]
        years = {}
        for m, n in c.execute("SELECT substr(modified,1,4), COUNT(*) FROM hits WHERE analysis_id=? AND"
                              " status='match' AND modified IS NOT NULL GROUP BY 1 ORDER BY 1", (aid,)):
            years[m] = n
    st = json.loads(a["stats"] or "{}")
    ins = insights(aid)
    opts = json.loads(a["options"])
    lv = {x["name"]: x["n"] for x in ins["levels"]}
    rv = {x["name"]: x["n"] for x in ins["reviews"]}
    cats = {x["name"]: x["n"] for x in ins.get("categories", [])}
    with db.tx() as c:
        info = json.loads(c.execute("SELECT risk_info FROM analyses WHERE id=?", (aid,)).fetchone()[0] or "{}")
    high_risk = sum(b["n"] for b in ins["risk"][7:])
    old = ins.get("old")
    data = {
        "client": sp["name"] if sp else "", "filename": a["filename"], "analysed": a["created"],
        "today": dt.date.today().strftime("%Y-%m-%d" if lang() == "en" else "%d/%m/%Y"), "total": a["total"], "matched": a["matched"],
        "excluded": a["excluded"], "levels": lv, "rated": ins["folders_rated"], "high_risk": high_risk,
        "has_levels": any(lv.get(k) for k in ("eleve", "moyen", "faible")), "categories": cats,
        "art9": cats.get("sensible", 0) + cats.get("judiciaire", 0), "weights": info.get("weights") or {},
        "reviews": rv, "old": old, "retention": ins.get("retention_years", 5), "perso": st.get("perso", 0),
        "by_detector": [{**d, "term": tr(d["term"])} for d in st.get("by_detector", []) if d["n"]],
        "by_keyword": [k for k in st.get("by_keyword", []) if not k.get("detector")][:12],
        "by_group": [{**g, "name": tr(g["name"]) if g["name"] else g["name"]} for g in st.get("by_group", [])[:10]], "by_folder": st.get("by_folder", [])[:10],
        "access": ins["access"], "years": years, "open50": open50, "n_owners": n_owners,
        "owners": ins["owners"][:10] if with_owners else [], "with_owners": with_owners,
        "columns": ins["columns"], "summary": summary, "top": top,
        "n_pos": len(opts.get("pos", [])), "n_neg": len(opts.get("neg", [])), "n_dir": len(opts.get("dir", [])),
        "detectors": [tr(DET_LABELS[d]) for d in opts.get("detectors", []) if d in DET_LABELS],
        "groups_off": opts.get("groups_off", []), "cutoff": old_cutoff(ins.get("retention_years", 5)),
    }
    data["actions"] = _actions(data)
    return data


def _actions(d: dict) -> list[tuple[str, str]]:
    """Plan d'action déduit des chiffres : (titre, détail), du plus urgent au moins urgent."""
    out = []
    if d["high_risk"]:
        out.append((tr("Restreindre les droits des fichiers les plus exposés"),
                    tr("{n} fichiers sensibles ont un score de risque de 70 ou plus (sensibles et "
                       "ouverts à beaucoup de monde). Commencer par la liste « Fichiers les plus à risque ».",
                       n=_fmt(d['high_risk']))))
    if d["art9"]:
        out.append((tr("Protéger en priorité les données sensibles (articles 9 et 10 du RGPD)"),
                    tr("{n} fichiers touchent à la santé, à la vie privée ou à des infractions. Leur accès "
                       "doit être limité aux seules personnes qui en ont besoin.", n=_fmt(d['art9']))))
    if d["perso"]:
        kinds = ", ".join(f"{x['term']} ({_fmt(x['n'])})" for x in d["by_detector"])
        out.append((tr("Protéger les fichiers qui portent un numéro personnel dans leur nom"),
                    tr("{n} fichiers : {kinds}. Les renommer et les déplacer dans un espace à accès "
                       "restreint.", n=_fmt(d['perso']), kinds=kinds)))
    if d["columns"]["access"] and d["open50"]:
        out.append((tr("Revoir les partages trop larges"),
                    tr("{n} fichiers sensibles sont accessibles à 50 personnes ou plus.", n=_fmt(d['open50']))))
    if d["old"] and d["old"]["n"]:
        out.append((tr("Archiver ou supprimer les fichiers sensibles de plus de {y} ans", y=d['retention']),
                    tr("{n} fichiers n'ont pas été modifiés depuis plus de {y} ans, dont "
                       "{high} de sensibilité élevée. Le RGPD impose de ne garder les données "
                       "personnelles que le temps nécessaire.",
                       n=_fmt(d['old']['n']), y=d['retention'], high=_fmt(d['old']['eleve']))))
    if d["columns"]["owner"] and d["n_owners"]:
        out.append((tr("Faire trier chaque propriétaire"),
                    tr("Envoyer à chacun des {n} propriétaires la liste de ses fichiers sensibles "
                       "(export « un fichier par propriétaire »).", n=_fmt(d['n_owners']))))
    if not d["has_levels"]:
        out.append((tr("Classer les mots-clés par sensibilité"),
                    tr("Ni les mots-clés ni les dossiers n'ont encore de niveau (élevée, moyenne, faible) : le score de "
                       "risque utilise pour l'instant une sensibilité moyenne par défaut.")))
    if d["reviews"].get("a_traiter"):
        out.append((tr("Terminer le suivi"), tr("{n} lignes restent marquées « à traiter ».",
                                                n=_fmt(d['reviews']['a_traiter']))))
    if not out:
        out.append((tr("Maintenir la surveillance"),
                    tr("Relancer une analyse à intervalle régulier et comparer les résultats.")))
    return out


# ---------------------------------------------------------------- graphiques (images pour Word et PDF)

def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5, "text.color": INK,
                         "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": INK,
                         "axes.edgecolor": LINE, "svg.fonttype": "none"})
    return plt


def _png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight", facecolor="white")
    _plt().close(fig)
    return buf.getvalue()


def chart_hbars(items: list[tuple[str, int]], colors=None, width=6.2) -> bytes | None:
    """Barres horizontales fines, valeur écrite au bout (pas d'axe des valeurs)."""
    items = [i for i in items if i[1]]
    if not items:
        return None
    plt = _plt()
    labels = [(t if len(t) <= 42 else t[:40] + "…") for t, _ in items][::-1]
    vals = [n for _, n in items][::-1]
    cols = (colors or [S1] * len(items))[::-1]
    fig, ax = plt.subplots(figsize=(width, 0.28 * len(items) + 0.35))
    ax.barh(range(len(vals)), vals, height=0.5, color=cols)
    m = max(vals)
    for i, v in enumerate(vals):
        ax.text(v + m * 0.012, i, _fmt(v), va="center", fontsize=8, color=MUTED)
    ax.set_yticks(range(len(vals)), labels)
    ax.set_xlim(0, m * 1.14)
    ax.xaxis.set_visible(False)
    for s in ("top", "right", "bottom"):
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)
    return _png(fig)


def chart_columns(items: list[tuple[str, int]], color=S1, width=6.2) -> bytes | None:
    if not items or not any(n for _, n in items):
        return None
    plt = _plt()
    fig, ax = plt.subplots(figsize=(width, 1.9))
    xs = range(len(items))
    ax.bar(xs, [n for _, n in items], width=0.55, color=color)
    every = max(1, -(-len(items) // 12))
    ax.set_xticks(list(xs)[::every], [t for t, _ in items][::every], fontsize=7.5)
    ax.yaxis.grid(True, color=LINE, linewidth=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(length=0)
    ax.yaxis.set_major_formatter(lambda v, _: _fmt(v))
    return _png(fig)


def charts(d: dict) -> list[tuple[str, str, bytes]]:
    """(titre, phrase d'explication, image)."""
    out = []
    lv = d["levels"]
    if d["has_levels"]:
        img = chart_hbars([(_lvl(k, tr("Non évaluée")), lv.get(k, 0)) for k in ("eleve", "moyen", "faible", "aucun")],
                          [LEVEL_COLORS[k] for k in ("eleve", "moyen", "faible", "aucun")])
        if img:
            out.append((tr("Sensibilité des fichiers détectés"),
                        tr("Nombre de fichiers par niveau : celui du dossier s'il est "
                           "fixé, sinon le plus élevé des mots-clés trouvés."), img))
    from .classify import CAT_SHORT
    cat_rows = [(tr(CAT_SHORT[k]), n) for k, n in d["categories"].items() if k in CAT_SHORT and n]
    if cat_rows:
        img = chart_hbars(cat_rows)
        if img:
            out.append((tr("Catégories de données (RGPD)"), tr("Nombre de fichiers par catégorie ; un fichier peut relever de "
                                                            "plusieurs catégories."), img))
    img = chart_hbars([(k["term"], k["n"]) for k in d["by_keyword"]])
    if img:
        out.append((tr("Mots-clés qui détectent le plus"), tr("Nombre de fichiers détectés par mot-clé (un fichier peut en "
                                                               "contenir plusieurs)."), img))
    img = chart_hbars([(g["name"], g["n"]) for g in d["by_group"]])
    if img:
        out.append((tr("Répartition par thème"), tr("Groupe du premier mot-clé trouvé."), img))
    if d["columns"]["access"]:
        img = chart_columns([(tr(x["name"]) if x["name"] == "inconnu" else x["name"], x["n"]) for x in d["access"]])
        if img:
            out.append((tr("Nombre de personnes ayant accès"), tr("Fichiers sensibles par tranche de nombre de personnes "
                                                                  "qui peuvent les ouvrir."), img))
    if d["years"]:
        img = chart_columns(list(d["years"].items()))
        if img:
            out.append((tr("Année de dernière modification"),
                            tr("Fichiers sensibles par année de dernière modification."), img))
    img = chart_hbars([(f["name"], f["n"]) for f in d["by_folder"]])
    if img:
        out.append((tr("Dossiers les plus concernés"), tr("Trois premiers niveaux du chemin."), img))
    return out


def _kpis(d: dict) -> list[tuple[str, str]]:
    k = [(tr("Fichiers analysés"), _fmt(d["total"])),
         (tr("Fichiers sensibles détectés"), f"{_fmt(d['matched'])} ({_pct(d['matched'], d['total'])})")]
    if d["has_levels"]:
        k.append((tr("Dont sensibilité élevée"), _fmt(d["levels"].get("eleve", 0))))
    if d["art9"]:
        k.append((tr("Données sensibles (art. 9 et 10 du RGPD)"), _fmt(d["art9"])))
    k.append((tr("Score de risque de 70 ou plus"), _fmt(d["high_risk"])))
    if d["detectors"]:
        k.append((tr("Avec un numéro personnel dans le nom"), _fmt(d["perso"])))
    if d["columns"]["access"]:
        k.append((tr("Ouverts à 50 personnes ou plus"), _fmt(d["open50"])))
    if d["old"]:
        k.append((tr("Non modifiés depuis plus de {y} ans", y=d['retention']), _fmt(d["old"]["n"])))
    if d["columns"]["owner"]:
        k.append((tr("Propriétaires concernés"), _fmt(d["n_owners"])))
    return k


def _method(d: dict) -> list[str]:
    lines = [tr("Fichier analysé : {file} (analyse du {date}).", file=d['filename'], date=d['analysed']),
             (tr("{pos} mots-clés positifs, {neg} mots-clés négatifs (exclusions), {dirs} dossiers exclus.",
                 pos=d['n_pos'], neg=d['n_neg'], dirs=d['n_dir']) if d["n_dir"] else
              tr("{pos} mots-clés positifs, {neg} mots-clés négatifs (exclusions).", pos=d['n_pos'], neg=d['n_neg'])),
             tr("Un fichier est détecté si son chemin contient un mot-clé positif et aucun mot-clé négatif. Seuls les "
                "noms de dossiers et de fichiers sont examinés, pas leur contenu.")]
    if d["detectors"]:
        lines.append(tr("Numéros personnels recherchés dans les noms : {list} (vérifiés par leur clé de contrôle).",
                        list=", ".join(d["detectors"])))
    if d["groups_off"]:
        lines.append(tr("Thèmes non recherchés pour cette analyse : {list}.",
                        list=", ".join(g or tr("(sans groupe)") for g in d["groups_off"])))
    from .classify import WEIGHT_LABELS, WEIGHTS
    w = {**WEIGHTS, **d["weights"]}
    tot = sum(w.values()) or 1
    parts = ", ".join(f"{tr(WEIGHT_LABELS[k]).lower()} {round(100 * v / tot)}" for k, v in w.items() if v)
    lines.append(tr("Score de risque (0 à 100), points au maximum par critère : {parts}.", parts=parts))
    return lines


def _md_blocks(md: str) -> list[tuple[str, str]]:
    """Markdown simple -> [(type, texte)] : h, li, p."""
    out = []
    for raw in (md or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if m := re.match(r"^#{1,4}\s+(.*)$", line):
            out.append(("h", m.group(1)))
        elif m := re.match(r"^(?:[-*]|\d+[.)])\s+(.*)$", line):
            out.append(("li", m.group(1)))
        else:
            out.append(("p", line))
    return out


def _bold_parts(text: str) -> list[tuple[str, bool]]:
    parts = re.split(r"\*\*(.+?)\*\*", text)
    return [(p.replace("*", ""), i % 2 == 1) for i, p in enumerate(parts) if p]


# ---------------------------------------------------------------- Word

def build_docx(d: dict, author: str = "") -> bytes:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21)
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin = sec.bottom_margin = Cm(1.8)
    base = doc.styles["Normal"]
    base.font.name = "Calibri"
    base.font.size = Pt(10.5)
    for name, size in (("Title", 24), ("Heading 1", 15), ("Heading 2", 12)):
        doc.styles[name].font.color.rgb = RGBColor(0x1C, 0x22, 0x30)
        doc.styles[name].font.size = Pt(size)

    def shade(cell, hex_color):
        tcpr = cell._tc.get_or_add_tcPr()
        sh = OxmlElement("w:shd")
        sh.set(qn("w:val"), "clear")
        sh.set(qn("w:fill"), hex_color)
        tcpr.append(sh)

    def para(text, style=None, muted=False, size=None):
        p = doc.add_paragraph(style=style)
        for t, b in _bold_parts(text):
            r = p.add_run(t)
            r.bold = b
            if muted:
                r.font.color.rgb = RGBColor(0x66, 0x70, 0x85)
            if size:
                r.font.size = Pt(size)
        return p

    def table(head, rows, widths=None, small=False):
        t = doc.add_table(rows=1, cols=len(head))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(head):
            cell = t.rows[0].cells[i]
            cell.text = ""
            r = cell.paragraphs[0].add_run(h)
            r.bold = True
            r.font.size = Pt(9)
            shade(cell, "EEF2FF")
        for row in rows:
            cells = t.add_row().cells
            for i, v in enumerate(row):
                cells[i].text = ""
                r = cells[i].paragraphs[0].add_run(str(v))
                r.font.size = Pt(8.5 if small else 9.5)
        if widths:
            for row in t.rows:
                for i, w in enumerate(widths):
                    row.cells[i].width = Cm(w)
        return t

    doc.add_paragraph(tr("Audit des fichiers sensibles"), style="Title")
    para(f"**{d['client']}**" if d["client"] else "")
    para(tr("Rapport du {date}", date=d['today']) + (f" · {author}" if author else "")
         + tr(" · source : {file}", file=d['filename']), muted=True)

    doc.add_heading(tr("Chiffres clés"), level=1)
    table([tr("Indicateur"), tr("Valeur")], _kpis(d), widths=[11, 6])

    doc.add_heading(tr("Plan d'action"), level=1)
    for i, (title, detail) in enumerate(d["actions"], 1):
        p = doc.add_paragraph(style="List Number")
        p.add_run(title + ". ").bold = True
        p.add_run(detail)

    if d["summary"]:
        doc.add_heading(tr("Synthèse"), level=1)
        for kind, text in _md_blocks(d["summary"]):
            if kind == "h":
                doc.add_heading(text, level=2)
            elif kind == "li":
                para(text, style="List Bullet")
            else:
                para(text)
        para(tr("Synthèse rédigée avec l'assistant Claude à partir des chiffres de l'analyse."), muted=True, size=8.5)

    doc.add_heading(tr("Résultats en graphiques"), level=1)
    for title, sub, img in charts(d):
        doc.add_heading(title, level=2)
        para(sub, muted=True, size=9)
        doc.add_picture(io.BytesIO(img), width=Cm(16.5))

    if d["by_detector"]:
        doc.add_heading(tr("Numéros personnels dans les noms de fichiers"), level=1)
        table([tr("Type"), tr("Fichiers")], [(x["term"], _fmt(x["n"])) for x in d["by_detector"]], widths=[11, 6])

    if d["owners"]:
        doc.add_heading(tr("Propriétaires les plus exposés"), level=1)
        table([tr("Propriétaire"), tr("Fichiers"), tr("Risque max"), tr("Risque moyen")],
              [(o["name"], _fmt(o["n"]), o["risk_max"], o["risk_avg"]) for o in d["owners"]], widths=[8, 3, 3, 3])

    if d["top"]:
        doc.add_heading(tr("Fichiers les plus à risque"), level=1)
        head = [tr("Risque"), tr("Chemin"), tr("Mots-clés"), tr("Sensibilité")] + ([tr("Accès")] if d["columns"]["access"] else [])
        rows = [[t["risk"] if t["risk"] is not None else "", t["path"], ", ".join(json.loads(t["keywords"])),
                 _lvl(t["level"], tr("Non évaluée"))] + ([t["access"] if t["access"] is not None else ""]
                                                                       if d["columns"]["access"] else [])
                for t in d["top"]]
        table(head, rows, widths=[1.6, 8.8, 3.0, 2.2] + ([1.6] if d["columns"]["access"] else []), small=True)

    doc.add_heading(tr("Méthode"), level=1)
    for line in _method(d):
        para(line, style="List Bullet")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- PDF

def build_pdf(d: dict, author: str = "") -> bytes:
    import os

    import matplotlib
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (Image, KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)

    ttf = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
    if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", os.path.join(ttf, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", os.path.join(ttf, "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold", italic="DejaVu",
                                      boldItalic="DejaVu-Bold")
    ink, muted = colors.HexColor(INK), colors.HexColor(MUTED)
    P = ParagraphStyle("p", fontName="DejaVu", fontSize=9.5, leading=13.5, textColor=ink, alignment=TA_LEFT)
    small = ParagraphStyle("s", parent=P, fontSize=7.5, leading=9.5)
    mut = ParagraphStyle("m", parent=P, fontSize=8.5, textColor=muted)
    title = ParagraphStyle("t", parent=P, fontName="DejaVu-Bold", fontSize=22, leading=27, spaceAfter=6)
    h1 = ParagraphStyle("h1", parent=P, fontName="DejaVu-Bold", fontSize=13.5, leading=17, spaceBefore=14, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=P, fontName="DejaVu-Bold", fontSize=10.5, leading=14, spaceBefore=8, spaceAfter=2)

    def x(text):  # texte -> Paragraph (échappement + gras Markdown)
        return "".join(f"<b>{_esc(t)}</b>" if b else _esc(t) for t, b in _bold_parts(text))

    def path_text(p):  # coupures possibles après chaque séparateur
        return _esc(p).replace("/", "/​").replace("\\", "\\​")

    def tbl(head, rows, widths, font=8.5):
        st = ParagraphStyle("c", parent=P, fontSize=font, leading=font + 2.5)
        hs = ParagraphStyle("ch", parent=st, fontName="DejaVu-Bold")
        data = [[Paragraph(_esc(h), hs) for h in head]] + [[Paragraph(v if isinstance(v, str) else _esc(str(v)), st)
                                                            for v in r] for r in rows]
        t = Table(data, colWidths=[w * cm for w in widths], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2FF")),
                               ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(LINE)),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t

    story = [Paragraph(_esc(tr("Audit des fichiers sensibles")), title)]
    if d["client"]:
        story.append(Paragraph(f"<b>{_esc(d['client'])}</b>", ParagraphStyle("c", parent=P, fontSize=13, leading=17)))
    story.append(Paragraph(_esc(tr("Rapport du {date}", date=d['today']) + (f" · {author}" if author else "")
                                + tr(" · source : {file}", file=d['filename'])), mut))
    story += [Paragraph(_esc(tr("Chiffres clés")), h1),
              tbl([tr("Indicateur"), tr("Valeur")], [(_esc(a), _esc(b)) for a, b in _kpis(d)], [11, 6], 9.5),
              Paragraph(_esc(tr("Plan d'action")), h1),
              ListFlowable([ListItem(Paragraph(f"<b>{_esc(t)}.</b> {_esc(det)}", P), value=i)
                            for i, (t, det) in enumerate(d["actions"], 1)], bulletType="1", bulletFontName="DejaVu",
                           bulletFontSize=9.5, leftIndent=16)]
    if d["summary"]:
        story.append(Paragraph(_esc(tr("Synthèse")), h1))
        bullets = []
        for kind, text in _md_blocks(d["summary"]):
            if kind != "li" and bullets:
                story.append(ListFlowable(bullets, bulletType="bullet", start="•", leftIndent=14, bulletFontName="DejaVu"))
                bullets = []
            if kind == "h":
                story.append(Paragraph(x(text), h2))
            elif kind == "li":
                bullets.append(ListItem(Paragraph(x(text), P)))
            else:
                story.append(Paragraph(x(text), P))
        if bullets:
            story.append(ListFlowable(bullets, bulletType="bullet", start="•", leftIndent=14, bulletFontName="DejaVu"))
        story.append(Paragraph(_esc(tr("Synthèse rédigée avec l'assistant Claude à partir des chiffres de l'analyse.")), mut))
    story.append(Paragraph(_esc(tr("Résultats en graphiques")), h1))
    for t, sub, img in charts(d):
        im = Image(io.BytesIO(img))
        ratio = im.imageHeight / im.imageWidth
        im.drawWidth, im.drawHeight = 16.5 * cm, 16.5 * cm * ratio
        story.append(KeepTogether([Paragraph(_esc(t), h2), Paragraph(_esc(sub), mut), Spacer(1, 3), im]))
    if d["by_detector"]:
        story += [Paragraph(_esc(tr("Numéros personnels dans les noms de fichiers")), h1),
                  tbl([tr("Type"), tr("Fichiers")], [(x["term"], _fmt(x["n"])) for x in d["by_detector"]], [11, 6])]
    if d["owners"]:
        story += [Paragraph(_esc(tr("Propriétaires les plus exposés")), h1),
                  tbl([tr("Propriétaire"), tr("Fichiers"), tr("Risque max"), tr("Risque moyen")],
                      [(o["name"], _fmt(o["n"]), o["risk_max"], o["risk_avg"]) for o in d["owners"]], [8, 3, 3, 3])]
    if d["top"]:
        acc = bool(d["columns"]["access"])
        rows = [[_esc(str(t["risk"] if t["risk"] is not None else "")), path_text(t["path"]),
                 _esc(", ".join(json.loads(t["keywords"]))), _esc(_lvl(t["level"], tr("Non évaluée")))]
                + ([_esc(str(t["access"] if t["access"] is not None else ""))] if acc else []) for t in d["top"]]
        story += [Paragraph(_esc(tr("Fichiers les plus à risque")), h1),
                  tbl([tr("Risque"), tr("Chemin"), tr("Mots-clés"), tr("Sensibilité")] + ([tr("Accès")] if acc else []), rows,
                      [1.6, 8.6, 3.0, 2.2, 1.6] if acc else [1.6, 10.0, 3.2, 2.2], 7.5)]
    story.append(Paragraph(_esc(tr("Méthode")), h1))
    story.append(ListFlowable([ListItem(Paragraph(_esc(m), P)) for m in _method(d)], bulletType="bullet", start="•",
                              leftIndent=14, bulletFontName="DejaVu"))

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("DejaVu", 7.5)
        canvas.setFillColor(muted)
        canvas.drawString(2 * cm, 1.1 * cm, (tr("Audit des fichiers sensibles") + f" · {d['client']}")[:110])
        canvas.drawRightString(A4[0] - 2 * cm, 1.1 * cm, tr("Page {n}", n=doc_.page))
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                      title=tr("Audit des fichiers sensibles") + f" – {d['client']}", author=author or tr("Repérage mots-clés")
                      ).build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _safe_name(s: str, n: int = 80) -> str:
    s = re.sub(r"[^\w.\- @]", "_", s or "").strip(" ._") or tr("sans-nom")
    return s[:n]


@router.get("/api/analyses/{aid}/report")
def report(request: Request, aid: int, format: str = "docx", summary: int = 1, owners: int = 1, top: int = 20,
           author: str = ""):
    user = getattr(request.state, "user", None)
    if user and not user["claude"]:
        summary = 0   # la synthèse de Claude n'est jointe que pour les comptes qui ont accès à Claude
    if format not in ("docx", "pdf"):
        raise HTTPException(422, tr("Format attendu : docx ou pdf."))
    d = report_data(aid, bool(summary), bool(owners), max(0, min(top, 100)))
    author = author.strip()[:80]
    data = build_docx(d, author) if format == "docx" else build_pdf(d, author)
    from urllib.parse import quote
    import unicodedata
    name = tr("Rapport {client} {date}", client=_safe_name(d['client'], 40), date=f"{dt.date.today():%Y-%m-%d}") + f".{format}"
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode() or tr("rapport") + f".{format}"
    media = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document" if format == "docx"
             else "application/pdf")
    return Response(data, media_type=media, headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=utf-8''{quote(name)}"})


# ---------------------------------------------------------------- un fichier par propriétaire

README = """Bonjour,

Dans le cadre de l'audit des fichiers sensibles, voici la liste des fichiers dont vous êtes propriétaire
et dont le nom ou le dossier laisse penser qu'ils contiennent des informations sensibles
(ressources humaines, finances, santé, données personnelles…).

Merci de les passer en revue :
  1. supprimer ceux qui ne sont plus utiles ;
  2. déplacer les autres dans un dossier à accès restreint, ou réduire les personnes qui y ont accès ;
  3. signaler ceux qui ont été repérés à tort (colonne « Suivi »).

Les lignes sont classées par score de risque (0 à 100), du plus urgent au moins urgent.
Le score combine la sensibilité du dossier et le nombre de personnes qui peuvent ouvrir le fichier.

Merci,
"""

COLS = ["Chemin", "Mots-clés trouvés", "Sensibilité", "Catégories RGPD", "Risque", "Personnes ayant accès", "Dernière modification",
        "Plus de {y} ans", "Suivi", "Note"]


@router.get("/api/analyses/{aid}/owners.zip")
def owners_zip(aid: int, request: Request, format: str = "xlsx", hide_fp: int = 1):
    """Un fichier Excel (ou CSV) par propriétaire avec ses lignes détectées, plus un sommaire."""
    from .main import _filters, _where, old_cutoff
    if format not in ("xlsx", "csv"):
        raise HTTPException(422, tr("Format attendu : xlsx ou csv."))
    with db.tx() as c:
        a = c.execute("SELECT * FROM analyses WHERE id=?", (aid,)).fetchone()
        if not a:
            raise HTTPException(404, tr("Analyse introuvable."))
        if not a["owner_column"]:
            raise HTTPException(409, tr("Aucune colonne « propriétaire » : choisissez-la dans « Colonnes utilisées »."))
        sp = db.get_space(c, a["space_id"])
    years = sp["retention_years"] if sp else 5
    cut = old_cutoff(years)
    params = dict(request.query_params)
    params["status"] = "match"
    where, args = _where(aid, _filters(**params))
    if hide_fp and not params.get("review"):
        where += " AND (r.state IS NULL OR r.state <> 'faux_positif')"
    cols = [tr(h, y=years) for h in COLS]
    tmp = tempfile.NamedTemporaryFile(dir=db.UPLOADS, prefix="proprietaires-", suffix=".zip", delete=False)
    tmp.close()
    summary: list[list] = []
    used: Counter = Counter()

    def file_name(owner: str) -> str:
        base = _safe_name(owner)
        used[base] += 1
        return base if used[base] == 1 else f"{base} ({used[base]})"

    def write_owner(z, owner, rows):
        name = file_name(owner)
        from .classify import CAT_SHORT, cats_list
        lines = [[r["path"], ", ".join(json.loads(r["keywords"])), _lvl(r["level"]),
                  ", ".join(tr(CAT_SHORT[x]) if x in CAT_SHORT else x for x in cats_list(r["cats"])),
                  r["risk"] if r["risk"] is not None else "", r["access"] if r["access"] is not None else "",
                  r["modified"] or "", tr("oui") if (r["modified"] and r["modified"] < cut) else "",
                  tr(STATES[r["state"]]) if r["state"] in STATES else "", r["note"] or ""] for r in rows]
        if format == "csv":
            import csv
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";")
            w.writerow(cols)
            w.writerows(lines)
            z.writestr(f"{name}.csv", "﻿" + buf.getvalue())
        else:
            z.writestr(f"{name}.xlsx", _xlsx(owner, cols, lines))
        summary.append([owner, f"{name}.{format}", len(rows), max((r["risk"] or 0) for r in rows),
                        sum(r["level"] == "eleve" for r in rows),
                        sum(bool(r["modified"] and r["modified"] < cut) for r in rows),
                        sum((r["access"] or 0) >= 50 for r in rows)])

    conn = db.connect()
    try:
        cur = conn.stream("SELECT COALESCE(h.owner, ?) AS owner, h.path, h.keywords, h.level,"
                           " h.risk, h.access, h.modified, h.cats, r.state, r.note" + where +
                           " ORDER BY owner, h.risk IS NULL, h.risk DESC, h.rownum", [tr("(sans propriétaire)"), *args])
        with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as z:
            owner, rows = None, []
            for r in cur:
                if r["owner"] != owner:
                    if rows:
                        write_owner(z, owner, rows)
                    owner, rows = r["owner"], []
                rows.append(r)
            if rows:
                write_owner(z, owner, rows)
            if not summary:
                raise HTTPException(404, tr("Aucune ligne à exporter avec ces filtres."))
            summary.sort(key=lambda s: (-s[3], -s[2]))
            head = [tr("Propriétaire"), tr("Fichier"), tr("Lignes"), tr("Risque max"), tr("Sensibilité élevée"),
                    tr("Plus de {y} ans", y=years), tr("Ouverts à 50 personnes ou plus")]
            z.writestr(tr("_Sommaire.xlsx"), _xlsx(tr("Sommaire"), head, summary))
            z.writestr(tr("LISEZ-MOI - message type.txt"), tr(README))
    except BaseException:
        import os
        os.unlink(tmp.name)
        raise
    finally:
        conn.close()
    import os
    name = _safe_name(a['filename'].rsplit('.', 1)[0], 60) + tr(" - par proprietaire.zip")
    return FileResponse(tmp.name, media_type="application/zip", filename=name,
                        background=BackgroundTask(os.unlink, tmp.name))


def _xlsx(title: str, head: list[str], rows: list[list]) -> bytes:
    import xlsxwriter
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    ws = wb.add_worksheet(_safe_name(title, 31).replace("@", "_")[:31] or tr("Feuille"))
    bold = wb.add_format({"bold": True, "bg_color": "#EEF2FF", "border": 1, "border_color": "#E3E6EB"})
    ws.write_row(0, 0, head, bold)
    for i, r in enumerate(rows, 1):
        for j, v in enumerate(r):
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                ws.write_number(i, j, v)
            else:
                ws.write_string(i, j, re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v)))
    widths = [min(90, max(len(h), *(len(str(r[j])) for r in rows[:500]), 8) + 2) if rows else len(h) + 2
              for j, h in enumerate(head)]
    for j, w in enumerate(widths):
        ws.set_column(j, j, w)
    ws.freeze_panes(1, 0)
    ws.autofilter(0, 0, max(1, len(rows)), len(head) - 1)
    wb.close()
    return buf.getvalue()
