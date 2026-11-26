import io
import os
import tempfile
import time

os.environ["DATA_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402

from app.engine import Keyword, Matcher  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import DEFAULT_NEG, DEFAULT_POS  # noqa: E402


def seed_matcher():
    return Matcher([Keyword(**k) for k in DEFAULT_POS], [Keyword(**k) for k in DEFAULT_NEG])


def test_debut_de_mot():
    m = Matcher([Keyword("paie")], [])
    assert m.check("/Partage/Paie 2024/a.xlsx").status == "match"
    assert m.check("/x/paiement.pdf").status == "match"
    assert m.check("/x/copaie.pdf").status == "rien"


def test_mot_entier_et_contient():
    m = Matcher([Keyword("PV", "mot")], [])
    assert m.check("/CA/PV CA.pdf").status == "match"
    assert m.check("/stock/PVC.pdf").status == "rien"
    assert Matcher([Keyword("rh", "contient")], []).check("/Marhaba/a.txt").status == "match"


def test_separateurs_et_accents():
    m = Matcher([Keyword("mot de passe")], [Keyword("rhone")])
    assert m.check("/it/mot_de_passe.txt").status == "match"
    assert m.check("/Rhône/mot-de-passe.txt").status == "exclu"


def test_negatif_l_emporte_et_tous_les_mots():
    r = seed_matcher().check("/Direction/Budget/facture christine.pdf")
    assert r.status == "exclu" and "christine" in r.excluded_by
    r = seed_matcher().check("/Direction/Budget/facture.pdf")
    assert r.status == "match"
    assert r.keywords[:3] == ["budget", "direction", "facture"]


def test_spans_dans_le_texte_d_origine():
    path = "/Équipe/Signé/contrat.pdf"
    r = Matcher([Keyword("signe"), Keyword("contrat", "contient")], []).check(path)
    assert [path[s:e] for s, e in r.spans] == ["Signé", "contrat"]


def wait(c, aid, xlsx=False):
    for _ in range(300):
        a = c.get(f"/api/analyses/{aid}").json()
        if a["status"] != "running" and (not xlsx or a["xlsx"] in ("ready", "error")):
            return a
        time.sleep(0.05)
    raise AssertionError("analyse trop longue")


def test_fold_rapide_identique():
    from app.engine import fold
    for t in ["/Partage/RH/Équipe_Paie-2024.PDF", "İstanbul/ŒUVRE", "Straße", "ÀÉÎÕÜ àéîõü ç Ç", "x" * 5]:
        lent = "".join(" " if ch in "/\\_-." else (
            (__import__("unicodedata").normalize("NFD", ch.lower())[0])) for ch in t)
        assert len(fold(t)) == len(t)
        assert fold(t) == lent or not t.isascii()
    assert fold("/RH/Équipe_Paie") == " rh equipe paie"
    assert fold("/RH/Équipe", ignore_accents=False) == " rh équipe"


def test_api_parcours_complet():
    with TestClient(app) as c:
        kw = c.get("/api/keywords").json()
        assert len(kw["pos"]) == 51 and len(kw["neg"]) == 12
        csv = ("Nom;Path (resource);Taille\n"
               "a;/Partage/RH/Bulletins de notes/2024.pdf;1\n"
               "b;/Partage/Christine/facture.pdf;2\n"
               "c;/Partage/Photos/vacances.jpg;3\n"
               "=cmd|' /C calc'!A0;/Finance/budget.xlsx;4\n").encode("cp1252")
        r = c.post("/api/analyses", files={"file": ("export.csv", csv)}, data={"column": ""}).json()
        assert r["status"] == "running"
        a = wait(c, r["id"], xlsx=True)
        assert (a["total"], a["matched"], a["excluded"], a["xlsx"]) == (4, 2, 1, "ready")
        assert a["by_keyword"] and a["by_negative"][0]["n"] == 1
        rows = c.get(f"/api/analyses/{r['id']}/rows?status=match").json()
        assert rows["items"][0]["rownum"] == 2
        assert c.get(f"/api/analyses/{r['id']}/rows?status=match&kw=facture").json()["total"] == 0
        assert c.get(f"/api/analyses/{r['id']}/rows?status=exclu&kw=facture").json()["total"] == 1
        assert c.get(f"/api/analyses/{r['id']}/rows?status=&q=Bulletins").json()["total"] == 1
        assert c.get(f"/api/analyses/{r['id']}/rows?status=&q=%25").json()["total"] == 0  # % pris au pied de la lettre
        assert c.get(f"/api/analyses/{r['id']}/rows?group=Finance").json()["total"] == 1
        e = c.get(f"/api/analyses/{r['id']}/export.csv?status=")
        lines = e.content.decode("utf-8-sig").splitlines()
        assert len(lines) == 4 and lines[1].startswith("2;a;/Partage/RH") and lines[2].startswith("3;b;")
        x = c.get(f"/api/analyses/{r['id']}/export.xlsx")
        assert x.status_code == 200
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(x.content)).active
        assert ws.cell(5, 1).value.startswith("=cmd") and ws.cell(5, 1).data_type == "s"
        assert ws.cell(2, 1).fill.fgColor.rgb.endswith("FFFF00")
        # colonne absente → choix demandé
        r2 = c.post("/api/analyses", files={"file": ("x.csv", b"Nom,Fichier\na,/RH/x\n")})
        assert r2.status_code == 409 and r2.json()["headers"] == ["Nom", "Fichier"]
        r3 = c.post("/api/analyses", files={"file": ("x.csv", b"Nom,Fichier\na,/RH/x\n")}, data={"column": "Fichier"})
        assert wait(c, r3.json()["id"])["matched"] == 1
        # modification des mots-clés puis relance
        kw["pos"] = [{"term": "vacances", "mode": "debut", "color": "#00FF00", "group": "Test"}]
        assert c.put("/api/keywords", json=kw).status_code == 200
        assert c.get(f"/api/analyses/{r['id']}").json()["stale"] is True
        assert c.post(f"/api/analyses/{r['id']}/rerun").json()["status"] == "running"
        assert wait(c, r["id"])["matched"] == 1
        assert c.delete(f"/api/analyses/{r3.json()['id']}").json()["ok"]
        assert c.get(f"/api/analyses/{r3.json()['id']}").status_code == 404
        t = c.post("/api/keywords/test", json={"path": "/a/Vacances.jpg"}).json()
        assert t["status"] == "match"


def test_import_classeur_macro():
    path = "/up/Macro_mots_cl_s.xlsm"
    if not os.path.exists(path):
        return
    with TestClient(app) as c, open(path, "rb") as f:
        r = c.post("/api/keywords/import", files={"file": ("m.xlsm", f.read())}, data={"replace": "true"}).json()
        assert len(r["pos"]) == 51 and len(r["neg"]) == 12
        assert {k["term"]: k for k in r["pos"]}["r&d"]["color"] == "#FFC000"


def test_dossier_et_extension_en_un_passage():
    from app.engine import extension_of, folder_and_ext, folder_of
    for p in ["/Partage/RH/Paie/a.PDF", "\\\\srv\\share\\x\\y\\z.docx", "fichier", "", "/a/b.tar.gz", "/a/b.verylongext", "/x/"]:
        assert folder_and_ext(p) == (folder_of(p), extension_of(p)), p
