"""Version 1.5 : termes masqués avant tout envoi à Claude, remis en clair dans la réponse."""
import json
import os
import tempfile
import time

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402

from app import ai, db  # noqa: E402
from app.main import app  # noqa: E402
from app.mask import Masker  # noqa: E402

CSV = ("Owner;Path (resource);Users with access\n"
       "alice;/sites/CHU_Nice/RH/Paie/bulletin Jean DURAND.pdf;250\n"
       "bob;/sites/CHU_Nice/RH/Paie/salaire 2024.pdf;10\n"
       "bob;/sites/Projet Hermes/RH/contrat.pdf;10\n").encode()


def test_masker_roundtrip():
    m = Masker(["CHU Nice", "Projet Hermès"], personal=True)
    t = "/sites/CHU_Nice/RH/bulletin Jean DURAND.pdf\n/sites/projet hermes/x.pdf\nIBAN FR76 3000 6000 0112 3456 7890 189"
    s = m.mask(t)
    for secret in ("CHU", "Nice", "DURAND", "hermes", "FR76"):
        assert secret.lower() not in s.lower(), secret
    assert "[[T1]]" in s and m.unmask(s) == t
    assert m.unmask_obj({"a": ["[[t1]]/RH"]}) == {"a": ["CHU_Nice/RH"]}   # repère recopié en minuscules
    assert Masker([]).mask(t) == t and not Masker([" ", "x"])           # termes trop courts ignorés


def test_masked_send_and_unmasked_answer(monkeypatch):
    with TestClient(app) as c:
        sp = c.post("/api/spaces", json={"name": "Client M", "start": "vide", "packs": ["rh"], "detectors": []}).json()
        h = {"X-Espace": str(sp["id"])}
        c.put(f"/api/spaces/{sp['id']}", json={"name": "Client M", "mask_terms": ["Projet Hermès", " ", "projet hermes"]})
        assert db.get_space(db.connect(), sp["id"])["mask_terms"] == ["Projet Hermès"]
        cfg = c.get("/api/config/ai").json()
        cfg.update(key="sk-ant-test", mask_terms=["CHU Nice"], mask_personal=True, daily_limit=100,
                   context="Hôpital CHU Nice")
        assert c.put("/api/config/ai", json=cfg).status_code == 200
        r = c.post("/api/analyses", files={"file": ("e.csv", CSV, "text/csv")}, headers=h)
        aid = r.json()["id"]
        for _ in range(200):
            if c.get(f"/api/analyses/{aid}").json()["status"] == "done":
                break
            time.sleep(0.05)
        # aperçu : déjà masqué
        pv = c.get(f"/api/analyses/{aid}/ai/levels/preview").json()
        assert pv["mask"]["terms"] == 2 and pv["mask"]["personal"] and pv["mask"]["in_sample"] >= 1
        assert not any("CHU" in s or "Hermes" in s for s in pv["sample"])
        # envoi réel (Claude simulé) : rien de masqué ne part, la réponse est remise en clair
        seen = {}

        def fake(key, model, effort, system, user, schema=None, max_tokens=0):
            seen["text"] = system + "\n" + user
            return json.dumps({"status": "match", "keyword": "", "group": "", "level": "", "review": "",
                               "owner_text": "", "path_text": "[[T1]]", "old": False, "access_min": 0,
                               "perso": False, "sort": "ligne", "explanation": "Fichiers de [[T1]]."}), \
                {"model": model, "input_tokens": 1, "output_tokens": 1, "cost": 0.0}
        monkeypatch.setattr(ai, "call_claude", fake)
        r = c.post(f"/api/analyses/{aid}/ask", json={"question": "les fichiers du CHU Nice et de Jean DURAND"})
        assert r.status_code == 200, r.text
        sent = seen["text"]
        for secret in ("CHU", "DURAND", "Nice"):
            assert secret not in sent, secret
        assert "[[T1]]" in sent and "Recopie ces repères" in sent
        body = r.json()
        assert body["filters"]["q"] == "CHU Nice" and "CHU Nice" in body["explanation"]
