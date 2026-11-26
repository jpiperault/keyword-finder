"""Version 1.4 : variantes, nouveaux repérages (noms de personnes…), classement (sensibilité, catégories RGPD),
score réglable et expliqué, propositions locales (mots à ajouter, exclusions)."""
import os
import tempfile
import time

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.detect import Detector  # noqa: E402
from app.engine import Keyword, Matcher  # noqa: E402
from app.main import app  # noqa: E402

CSV = ("Owner;Path (resource);Users with access;Last modified\n"
       "alice;/Partage/RH/Paie/BulletinPaie 2024.pdf;250;2025-03-14\n"
       "alice;/Partage/RH/Paie/bulletin mars.pdf;10;2025-03-14\n"
       "alice;/Partage/RH/Mutuelle/mutuelle adhesion.pdf;10;2025-03-14\n"
       "alice;/Partage/RH/Mutuelle/mutuelle radiation.pdf;10;2025-03-14\n"
       "alice;/Partage/RH/Mutuelle/mutuelle tarifs.pdf;10;2025-03-14\n"
       "alice;/Partage/RH/Mutuelle/contrat salaire.pdf;10;2025-03-14\n"
       "alice;/Partage/RH/Mutuelle/fiche salaire.pdf;10;2025-03-14\n"
       "bob;/Partage/RH/Dossiers/Jean DUPONT/arret maladie.pdf;3;2012-02-01\n"
       "bob;/Partage/Modeles/salaire vierge.docx;400;2025-01-01\n"
       "bob;/Partage/Modeles/salaire exemple vierge.docx;400;2025-01-01\n"
       "bob;/Partage/Modeles/salaire vierge 2.docx;400;2025-01-01\n"
       "chloe;/Partage/Divers/vacances.jpg;5;2025-06-01\n").encode()


def wait(c, aid):
    for _ in range(400):
        a = c.get(f"/api/analyses/{aid}").json()
        if a["status"] != "running" and a["xlsx"] != "running":
            return a
        time.sleep(0.05)
    raise AssertionError("trop long")


def upload(c, space, data=CSV):
    r = c.post("/api/analyses", files={"file": ("export.csv", data, "text/csv")}, headers={"X-Espace": str(space)})
    assert r.status_code == 200, r.text
    return wait(c, r.json()["id"])


def test_variants():
    pos = [Keyword("bulletin"), Keyword("paie", "mot"), Keyword("salaire", "mot"), Keyword("curriculum vitae"),
           Keyword("RH", "mot"), Keyword("note de frais")]
    off = Matcher(pos, [], True, [], [], False)
    on = Matcher(pos, [Keyword("modele")], True, [], [], True)
    cases = {
        "/x/BulletinPaie.pdf": ["bulletin", "paie"],
        "/x/bulletinpaie2024.pdf": ["bulletin", "paie"],
        "/x/salaires 2024.xls": ["salaire"],
        "/x/CV Jean.pdf": ["curriculum vitae"],
        "/x/RHPaie.pdf": ["paie", "RH"],
        "/x/bull. mars.pdf": ["bulletin"],
        "/x/NDF janvier.pdf": ["note de frais"],
        "/x/paie2024.pdf": ["paie"],
    }
    for path, kws in cases.items():
        r = on.check(path)
        assert r.status == "match" and r.keywords == kws, (path, r)
    assert off.check("/x/salaires 2024.xls").status == "rien"      # sans variantes : comme avant
    assert off.check("/x/BulletinPaie.pdf").keywords == ["bulletin"]
    for path in ("/x/paiement.pdf", "/x/archives/rhum.pdf", "/x/cvs.txt"):
        assert on.check(path).status == "rien", path
    assert on.check("/x/modeles/paie.pdf").status == "exclu"        # les négatifs l'emportent toujours
    r = on.check("/x/BulletinPaie.pdf")
    assert r.spans == [(3, 15)]                                     # surlignage de tout le mot collé


def test_new_detectors():
    d = Detector(["nom", "siren", "passeport", "naissance", "plaque"])
    found = lambda p: [lab for lab, _, _ in d.find(p)]  # noqa: E731
    assert found("/RH/Jean DUPONT contrat.pdf") == ["Nom de personne"]
    assert found("/RH/DUPONT_Jean/CV.pdf") == ["Nom de personne"]
    assert found("/RH/Courrier Mme Durand.docx") == ["Nom de personne"]
    assert found("/RH/Marie Lefebvre.pdf") == ["Nom de personne"]
    for p in ("/RH/Bulletin Paie Mars.pdf", "/Projets/Rose BLANCHE.pdf", "/RH/Paul RH.pdf", "/Note RH PDF.pdf"):
        assert found(p) == [], p
    assert found("/F/SIREN 732 829 320.pdf") == ["N° SIREN / SIRET"]
    assert found("/F/export_20240314153012.csv") == []                # horodatage, pas un SIRET
    assert found("/A/12AB34567.pdf") == ["N° passeport"]
    assert found("/X/né le 12-03-1985.pdf") == ["Date de naissance"]
    assert found("/X/rapport 12-03-1985.pdf") == []
    assert found("/V/AB-123-CD carte grise.pdf") == ["Plaque d'immatriculation"]


def test_classes_score_and_filters():
    with TestClient(app) as c:
        sp = c.post("/api/spaces", json={"name": "Client C", "start": "vide", "packs": ["rh", "sante"],
                                         "detectors": ["nom"]}).json()
        h = {"X-Espace": str(sp["id"])}
        kw = c.get("/api/keywords", headers=h).json()
        assert kw["variants"] is True                               # activées pour un nouvel espace
        assert {(k["level"], k["cat"]) for k in kw["pos"] if k["group"] == "RH"} >= {("moyen", "ordinaire")}
        assert kw["det_classes"]["nom"] == {"level": "moyen", "cat": "ordinaire"}
        assert c.get("/api/keywords").json()["variants"] is False   # « Mon espace » : inchangé
        an = upload(c, sp["id"])
        aid = an["id"]
        rows = c.get(f"/api/analyses/{aid}/rows?sort=risque").json()["items"]
        by = {r["path"]: r for r in rows}
        arret = by["/Partage/RH/Dossiers/Jean DUPONT/arret maladie.pdf"]
        assert arret["level"] == "eleve" and "sensible" in arret["cats"]   # « arrêt maladie » : santé (art. 9)
        assert "Nom de personne" in arret["keywords"]
        assert {d["key"] for d in arret["risk_detail"]} >= {"sens", "perso", "sensible", "ancien"}
        assert sum(d["points"] for d in arret["risk_detail"]) in range(arret["risk"] - 2, arret["risk"] + 3)
        assert "paie" in by["/Partage/RH/Paie/BulletinPaie 2024.pdf"]["keywords"]   # mot collé (variantes)
        ins = c.get(f"/api/analyses/{aid}/insights").json()
        cats = {x["name"]: x["n"] for x in ins["categories"]}
        assert cats["sensible"] >= 1 and cats["ordinaire"] >= 1
        assert c.get(f"/api/analyses/{aid}/rows?cat=sensible").json()["total"] == cats["sensible"]
        assert c.get(f"/api/analyses/{aid}/rows?perso=1").json()["total"] == 1

        # changer le classement et les poids : appliqué sans relancer, l'analyse n'est pas « à relancer »
        before = arret["risk"]
        kw["weights"] = {"sens": 0, "acces": 0, "perso": 100, "sensible": 0, "ancien": 0}
        for k in kw["pos"]:
            if k["term"] == "arrêt maladie":
                k["level"] = "faible"
        assert c.put("/api/keywords", json=kw, headers=h).status_code == 200
        a2 = c.get(f"/api/analyses/{aid}").json()
        assert not a2["stale"] and a2["risk_info"]["weights"]["perso"] == 100
        rows = {r["path"]: r for r in c.get(f"/api/analyses/{aid}/rows").json()["items"]}
        arret = rows["/Partage/RH/Dossiers/Jean DUPONT/arret maladie.pdf"]
        assert arret["risk"] == 100 and arret["risk"] != before
        assert arret["level"] == "moyen"   # « arrêt maladie » passé en faible : reste « Nom de personne » (moyen)
        # le niveau d'un dossier fixé à la main l'emporte sur celui des mots
        r = c.put(f"/api/analyses/{aid}/levels", json={"folder": "Partage/RH/Dossiers", "level": "faible"})
        assert r.status_code == 200, r.text
        rows = {x["path"]: x for x in c.get(f"/api/analyses/{aid}/rows").json()["items"]}
        assert rows["/Partage/RH/Dossiers/Jean DUPONT/arret maladie.pdf"]["level"] == "faible"
        # les variantes, elles, demandent de relancer
        kw = c.get("/api/keywords", headers=h).json()
        kw["variants"] = False
        c.put("/api/keywords", json=kw, headers=h)
        assert c.get(f"/api/analyses/{aid}").json()["stale"]
        # rapport : catégories RGPD
        r = c.get(f"/api/analyses/{aid}/report?format=docx")
        assert r.status_code == 200


def test_level_follows_keywords_without_folder_level():
    with TestClient(app) as c:
        sp = c.post("/api/spaces", json={"name": "Client D", "start": "vide", "packs": ["rh", "sante"],
                                         "detectors": []}).json()
        h = {"X-Espace": str(sp["id"])}
        aid = upload(c, sp["id"])["id"]
        path = "/Partage/RH/Dossiers/Jean DUPONT/arret maladie.pdf"
        get = lambda: {x["path"]: x for x in c.get(f"/api/analyses/{aid}/rows").json()["items"]}[path]  # noqa: E731
        assert get()["level"] == "eleve"
        kw = c.get("/api/keywords", headers=h).json()
        for k in kw["pos"]:
            if k["term"] == "arrêt maladie":
                k["level"], k["cat"] = "faible", ""
        c.put("/api/keywords", json=kw, headers=h)
        r = get()
        assert r["level"] == "moyen" and r["cats"] == ["ordinaire"]   # reste le mot « RH » (moyen, courantes)


def test_suggestions_and_add():
    with TestClient(app) as c:
        sp = c.post("/api/spaces", json={"name": "Client E", "start": "vide", "packs": ["rh"], "detectors": []}).json()
        h = {"X-Espace": str(sp["id"])}
        # mots à ajouter : « mutuelle » est un mot du jeu RH… on le retire (et « RH », « ressources humaines » qui
        # dossier) pour qu'il soit proposé
        kw = c.get("/api/keywords", headers=h).json()
        kw["pos"] = [k for k in kw["pos"] if k["term"] not in ("mutuelle", "RH", "ressources humaines")]
        c.put("/api/keywords", json=kw, headers=h)
        aid = upload(c, sp["id"])["id"]
        r = c.get(f"/api/analyses/{aid}/suggest/terms").json()
        terms = {x["term"]: x for x in r["items"]}
        assert "mutuelle" in terms and terms["mutuelle"]["group"] == "RH" and terms["mutuelle"]["n"] == 3
        assert "vacances" not in terms
        # ajout en un clic : même groupe, même classement que le groupe
        res = c.post("/api/keywords/add", json={"list": "pos", "term": "mutuelle", "group": "RH"}, headers=h).json()
        assert res["added"] and any(k["term"] == "mutuelle" and k["level"] == "moyen" for k in res["pos"])
        assert not c.post("/api/keywords/add", json={"list": "pos", "term": "Mutuelle"}, headers=h).json()["added"]
        # exclusions : les modèles vierges marqués faux positifs
        paths = [p for p in ("/Partage/Modeles/salaire vierge.docx", "/Partage/Modeles/salaire exemple vierge.docx",
                             "/Partage/Modeles/salaire vierge 2.docx")]
        assert c.put("/api/reviews", json={"paths": paths, "state": "faux_positif", "aid": aid}).json()["ok"]
        r = c.get(f"/api/analyses/{aid}/suggest/exclusions").json()
        assert r["n_fp"] == 3
        props = {(x["kind"], x["term"]): x for x in r["items"]}
        assert ("neg", "vierge") in props and props[("neg", "vierge")]["others"] == 0
        assert ("dir", "/Partage/Modeles/") in props
        assert ("neg", "salaire") not in props                       # mot-clé positif : jamais proposé
        # classement automatique d'après les jeux
        out = c.post("/api/keywords/suggest-classes", json={"pos": [{"term": "salaires"}, {"term": "zzz"},
                                                                    {"term": "ordonnance", "level": "faible"}]}).json()
        assert out["pos"][0]["level"] == "moyen" and out["pos"][0].get("suggested")
        assert not out["pos"][1].get("suggested") and out["pos"][2]["level"] == "faible"


def test_migration_keeps_levels_empty():
    with db.tx() as c:
        cols = {r[0] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='keywords'")}
        assert {"level", "cat"} <= cols
        assert db.get_setting(c, "schema") == db.SCHEMA_VERSION
