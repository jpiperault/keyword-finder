"""Version 1.3 : espaces, jeux de mots-clés, données personnelles, fichiers anciens, rapport, export par
propriétaire, question en français (Claude simulé)."""
import io
import json
import os
import tempfile
import time
import zipfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402

from app import ai, db  # noqa: E402
from app.engine import Keyword, Matcher  # noqa: E402
from app.main import app  # noqa: E402

NIR = "1 85 05 78 006 084 91"  # clé juste
CSV = ("Owner;Path (resource);Users with access;Last modified\n"
       "alice;/Partage/RH/Paie/bulletin 2024.pdf;250;2025-03-14\n"
       f"alice;/Partage/RH/Dossiers/Dupont {NIR}.pdf;3;2012-02-01\n"
       "bob;/Partage/RH/Dossiers/Dupont 1 85 05 78 006 084 90.pdf;3;2012-02-01\n"
       "bob;/Partage/Compta/RIB FR76 3000 6000 0112 3456 7890 189.pdf;80;2015-06-01\n"
       "chloe;/Partage/Juridique/contentieux Martin.docx;12;2024-01-01\n"
       "chloe;/Partage/Divers/vacances.jpg;5;2025-06-01\n").encode()


def wait(c, aid):
    for _ in range(400):
        a = c.get(f"/api/analyses/{aid}").json()
        if a["status"] != "running" and a["xlsx"] != "running":
            return a
        time.sleep(0.05)
    raise AssertionError("trop long")


def upload(c, space, data=CSV, **form):
    r = c.post("/api/analyses", files={"file": ("export.csv", data, "text/csv")}, data=form,
               headers={"X-Espace": str(space)})
    assert r.status_code == 200, r.text
    return wait(c, r.json()["id"])


def test_detectors_engine():
    m = Matcher([Keyword("paie")], [], True, [], ["nir", "iban", "carte"])
    r = m.check(f"/RH/{NIR}.pdf")
    assert r.status == "match" and r.keywords == ["N° sécurité sociale"] and r.group == "Données personnelles"
    assert m.check("/RH/1 85 05 78 006 084 90.pdf").status == "rien"   # mauvaise clé
    assert m.check("/x/FR7630006000011234567890189.pdf").keywords == ["N° IBAN"]
    assert m.check("/x/4970101234567893.txt").keywords == ["N° carte bancaire"]
    assert m.check("/x/4970101234567894.txt").status == "rien"           # Luhn faux
    r = m.check(f"/Paie/{NIR}.pdf")
    assert r.keywords == ["paie", "N° sécurité sociale"] and r.color == "#FFFF00"  # couleur du mot-clé d'abord
    m2 = Matcher([Keyword("paie")], [Keyword("modele")], True, [], ["nir"])
    assert m2.check(f"/modele/{NIR}.pdf").status == "exclu"  # les négatifs l'emportent aussi


def test_spaces_isolation_and_packs():
    with TestClient(app) as c:
        packs = c.get("/api/packs").json()
        assert {p["id"] for p in packs} >= {"rh", "sante", "finance", "securite"}
        r = c.post("/api/spaces", json={"name": "Client A", "start": "vide", "packs": ["rh", "juridique"],
                                        "detectors": ["nir", "iban"], "retention_years": 5})
        assert r.status_code == 200, r.text
        a = r.json()
        assert c.post("/api/spaces", json={"name": "client a"}).status_code == 409
        kw = c.get("/api/keywords", headers={"X-Espace": str(a["id"])}).json()
        assert {k["group"] for k in kw["pos"]} == {"RH", "Juridique"} and kw["detectors"] == ["nir", "iban"]
        base = c.get("/api/keywords").json()          # espace par défaut inchangé
        assert all(k["group"] != "Juridique" or k["term"] != "huissier" for k in base["pos"])
        # analyse dans l'espace A ; invisible depuis l'espace 1
        an = upload(c, a["id"])
        assert an["space_id"] == a["id"] and an["status"] == "done"
        assert an["id"] not in [x["id"] for x in c.get("/api/analyses").json()]
        assert an["id"] in [x["id"] for x in c.get("/api/analyses", headers={"X-Espace": str(a["id"])}).json()]
        assert an["perso"] == 2   # NIR juste + IBAN (le NIR à mauvaise clé n'est pas compté)
        terms = {k["term"] for k in an["by_keyword"]}
        assert {"N° sécurité sociale", "N° IBAN"} <= terms
        # filtre « numéro personnel »
        rows = c.get(f"/api/analyses/{an['id']}/rows?perso=1").json()
        assert rows["total"] == 2 and rows["items"][0]["spans"]
        # suivi propre à l'espace
        p = rows["items"][0]["path"]
        assert c.put("/api/reviews", json={"paths": [p], "state": "vu", "aid": an["id"]}).json()["ok"]
        with db.tx() as conn:
            assert conn.execute("SELECT space_id FROM reviews WHERE path=?", (p,)).fetchone()[0] == a["id"]
        ins = c.get(f"/api/analyses/{an['id']}/insights").json()
        assert {x["name"]: x["n"] for x in ins["reviews"]}["vu"] == 1
        # groupes décochés au lancement, gardés à la relance
        an2 = upload(c, a["id"], groups_off=json.dumps(["Juridique"]))
        assert an2["groups_off"] == ["Juridique"]
        assert not c.get(f"/api/analyses/{an2['id']}/rows?q=contentieux").json()["total"]
        c.post(f"/api/analyses/{an2['id']}/rerun")
        assert wait(c, an2["id"])["groups_off"] == ["Juridique"] and not wait(c, an2["id"])["stale"]
        # suppression de l'espace : analyses et fichiers partis
        assert c.delete(f"/api/spaces/{a['id']}").json()["deleted_analyses"] == 2
        assert not (db.UPLOADS / f"{an['id']}.csv").exists()
        assert c.get(f"/api/analyses/{an['id']}").status_code == 404
        last = [s["id"] for s in c.get("/api/spaces").json()]
        for sid in last[1:]:
            c.delete(f"/api/spaces/{sid}")
        assert c.delete(f"/api/spaces/{last[0]}").status_code == 409  # jamais le dernier


def test_old_files_report_owners_and_ask(monkeypatch):
    with TestClient(app) as c:
        sp = c.post("/api/spaces", json={"name": "Client B", "start": "vide", "packs": ["rh", "juridique", "finance"],
                                         "detectors": ["nir", "iban"]}).json()
        an = upload(c, sp["id"])
        aid = an["id"]
        ins = c.get(f"/api/analyses/{aid}/insights").json()
        assert ins["old"]["n"] == 3 and ins["retention_years"] == 5   # les deux de 2012 et celui de 2015
        assert c.get(f"/api/analyses/{aid}/rows?age=ancien").json()["total"] == 3
        c.patch(f"/api/spaces/{sp['id']}/retention", json={"retention_years": 12})
        assert c.get(f"/api/analyses/{aid}/insights").json()["old"]["n"] == 2   # seuls ceux de 2012 ont plus de 12 ans
        assert c.get(f"/api/analyses/{aid}/rows?access_min=50").json()["total"] == 2

        # rapport Word et PDF
        r = c.get(f"/api/analyses/{aid}/report?format=docx&author=Audit")
        assert r.status_code == 200 and r.content[:2] == b"PK"
        from docx import Document
        text = "\n".join(p.text for p in Document(io.BytesIO(r.content)).paragraphs)
        assert "Client B" in text and "Plan d'action" in text and "numéro personnel" in text
        r = c.get(f"/api/analyses/{aid}/report?format=pdf")
        assert r.status_code == 200 and r.content[:5] == b"%PDF-" and len(r.content) > 20000

        # un fichier par propriétaire
        c.put("/api/reviews", json={"paths": ["/Partage/Juridique/contentieux Martin.docx"], "state": "faux_positif",
                                    "aid": aid})
        r = c.get(f"/api/analyses/{aid}/owners.zip")
        assert r.status_code == 200
        z = zipfile.ZipFile(io.BytesIO(r.content))
        names = set(z.namelist())
        assert {"alice.xlsx", "bob.xlsx", "_Sommaire.xlsx", "LISEZ-MOI - message type.txt"} <= names
        assert "chloe.xlsx" not in names   # sa seule ligne est un faux positif
        assert "chloe.xlsx" in zipfile.ZipFile(io.BytesIO(c.get(f"/api/analyses/{aid}/owners.zip?hide_fp=0").content)).namelist()
        r = c.get(f"/api/analyses/{aid}/owners.zip?format=csv")
        z = zipfile.ZipFile(io.BytesIO(r.content))
        bob = z.read("bob.csv").decode("utf-8-sig")
        assert "RIB" in bob and bob.splitlines()[0].startswith("Chemin;")
        assert not list(db.UPLOADS.glob("proprietaires-*"))  # fichier temporaire effacé

        # question en français (Claude simulé)
        with db.tx() as conn:
            db.set_setting(conn, "anthropic_key", "sk-ant-test")
            db.set_setting(conn, "ai_daily_limit", "100")  # un test précédent l'a peut-être baissée
        seen = {}

        def fake(key, model, effort, system, user, schema=None, max_tokens=0):
            seen["user"], seen["effort"] = user, effort
            return json.dumps({"status": "match", "keyword": "", "group": "RH", "level": "", "review": "",
                               "owner_text": "ALI", "path_text": "", "old": True, "access_min": 0, "perso": False,
                               "sort": "risque", "explanation": "Fichiers RH anciens d'Alice."}), \
                {"model": model, "input_tokens": 500, "output_tokens": 80, "cost": 0.004}
        monkeypatch.setattr(ai, "call_claude", fake)
        r = c.post(f"/api/analyses/{aid}/ask", json={"question": "les vieux fichiers RH d'alice"})
        assert r.status_code == 200, r.text
        f = r.json()["filters"]
        assert f["group"] == "RH" and f["owner"] == "alice" and f["age"] == "ancien" and f["sort"] == "risque"
        assert "alice" not in seen["user"].replace("d'alice", "") and "Dupont" not in seen["user"]  # aucune donnée
        assert seen["effort"] == "low"
        q = "&".join(f"{k}={v}" for k, v in f.items() if v and k != "sort")
        assert c.get(f"/api/analyses/{aid}/rows?{q}").json()["total"] == 1


def test_migration_from_v4(tmp_path):
    """Une base 1.2 (schéma 4) passe en 1.3 sans rien perdre : tout va dans l'espace n° 1."""
    import sqlite3
    src = os.path.join(os.path.dirname(__file__), "..", "data", "motscles-avant-1.3.0.db")
    if not os.path.exists(src):
        return
    dst = tmp_path / "motscles.db"
    dst.write_bytes(open(src, "rb").read())
    old = sqlite3.connect(dst)
    n_kw = old.execute("SELECT COUNT(*) FROM keywords").fetchone()[0]
    n_an = old.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
    n_rev = old.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
    old.close()
    saved = db.DB_PATH, db.UPLOADS
    db.DB_PATH, db.UPLOADS = dst, tmp_path / "fichiers"
    try:
        db.init()
        with db.tx() as c:
            assert db.get_setting(c, "schema") == "6"
            assert c.execute("SELECT COUNT(*) FROM keywords WHERE space_id=1").fetchone()[0] == n_kw
            assert c.execute("SELECT COUNT(*) FROM analyses WHERE space_id=1").fetchone()[0] == n_an
            assert c.execute("SELECT COUNT(*) FROM reviews WHERE space_id=1").fetchone()[0] == n_rev
            assert db.get_space(c, 1)["name"] == "Mon espace"
        db.init()  # deuxième démarrage : rien ne bouge
    finally:
        db.DB_PATH, db.UPLOADS = saved
