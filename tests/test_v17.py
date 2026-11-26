"""Version 1.7 : anglais par défaut, français au choix (réglage « lang »)."""
import io
import os
import tempfile
import time
import zipfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402

from app import ai, i18n  # noqa: E402
from app.main import app  # noqa: E402

CSV = ("Owner;Path (resource);Users with access;Last modified\n"
       "alice;/Partage/RH/Paie/bulletin 2024.pdf;250;2025-03-14\n"
       "bob;/Partage/RH/Jean DUPONT/contrat.pdf;3;14/02/2024\n"
       "chloe;/Partage/Commun/Photos/vacances.jpg;40;2025-01-02\n").encode()


def wait(c, aid):
    for _ in range(400):
        a = c.get(f"/api/analyses/{aid}").json()
        if a["status"] != "running" and a["xlsx"] != "running":
            return a
        time.sleep(0.05)
    raise AssertionError("trop long")


def test_language_switch_and_english_texts():
    with TestClient(app) as c:
        try:
            assert c.put("/api/lang", json={"lang": "xx"}).status_code == 422
            assert c.put("/api/lang", json={"lang": "en"}).json()["lang"] == "en"
            html = c.get("/").text
            assert 'lang="en"' in html and "Keyword" in html
            assert c.get("/api/analyses/999999").json()["detail"] == "Analysis not found."
            cls = c.get("/api/classes").json()
            assert {l["label"] for l in cls["levels"]} >= {"High", "Medium", "Low"}
            dets = {d["id"]: d for d in c.get("/api/detectors").json()}
            assert dets["nom"]["fr"] == "Nom de personne" and dets["nom"]["label"] != "Nom de personne"

            r = c.post("/api/analyses", files={"file": ("e.csv", CSV, "text/csv")})
            aid = r.json()["id"]
            wait(c, aid)
            head = c.get(f"/api/analyses/{aid}/export.csv").text.splitlines()[0]
            assert "Statut" not in head and "Sensibilité" not in head
            r = c.get(f"/api/analyses/{aid}/report?format=docx")
            if r.status_code == 200:
                xml = zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode()
                assert "Key figures" in xml or "Method" in xml or "Action" in xml

            # Claude répond en anglais : consigne ajoutée seulement en anglais
            assert "en anglais" in ai._system({"lang": "en"}) and "en anglais" not in ai._system({"lang": "fr"})

            c.put("/api/lang", json={"lang": "fr"})
            assert 'lang="fr"' in c.get("/").text
            assert c.get("/api/analyses/999999").json()["detail"] == "Analyse introuvable."
        finally:
            c.put("/api/lang", json={"lang": "fr"})
            i18n.set_lang("fr")
