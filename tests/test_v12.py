"""Version 1.2 : dossiers exclus, colonnes de risque, suivi, comparaison, assistant Claude (simulé)."""
import json
import os
import tempfile
import time

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402

from app import ai  # noqa: E402
from app.engine import Keyword, Matcher, parse_access, parse_month  # noqa: E402
from app.main import app  # noqa: E402

CSV1 = ("Owner;Path (resource);Users with access;Last modified\n"
        "alice;/Partage/RH/Paie/bulletin 2024.pdf;250;2025-03-14\n"
        "bob;/Partage/RH/Paie/bulletin 2023.pdf;3;14/02/2024\n"
        "chloe;/Partage/Commun/Photos/facture resto.jpg;40;2025-01-02\n"
        "david;/Partage/Projets/Marhaba/notes.txt;1;2025-05-05\n"
        "alice;/Partage/Compta/Invoices/invoice-42.pdf;12;2025-06-01\n"
        "bob;/Partage/Divers/vacances.jpg;5;2025-06-01\n").encode()
CSV2 = CSV1.replace(b"bob;/Partage/RH/Paie/bulletin 2023.pdf;3;14/02/2024\n", b"") + \
    b"eve;/Partage/Direction/CODIR/budget 2026.xlsx;80;2025-09-09\n"


def wait(c, aid):
    for _ in range(400):
        a = c.get(f"/api/analyses/{aid}").json()
        if a["status"] != "running" and a["xlsx"] != "running":
            return a
        time.sleep(0.05)
    raise AssertionError("trop long")


def wait_run(c, rid):
    for _ in range(400):
        r = c.get(f"/api/ai/runs/{rid}").json()
        if r["status"] != "running":
            return r
        time.sleep(0.05)
    raise AssertionError("trop long")


def test_parse_colonnes():
    assert parse_access("1 234 utilisateurs") == 1234 and parse_access("") is None
    assert parse_month("2025-03-14T10:00") == "2025-03" and parse_month("14/02/2024") == "2024-02"
    assert parse_month("n/a") is None and parse_month("2025-13-01") is None


def test_dossier_exclu():
    m = Matcher([Keyword("facture")], [], True, [Keyword("/Partage/Commun/Photos")])
    assert m.check("/Partage/Commun/Photos/facture.jpg").excluded_by == ["dossier : /Partage/Commun/Photos"]
    assert m.check("/Partage/Commun/Photos/vacances.jpg").status == "rien"  # pas de mot-clé : rien, pas « exclu »
    assert m.check("/Partage/Commun/Photos2/facture.jpg").status == "match"  # préfixe de dossier, pas de texte
    assert m.check("\\\\srv\\Partage\\COMMUN\\photos\\facture.pdf").status == "match"  # autre racine


def fake_claude(answers):
    """Remplace l'appel réel : renvoie la réponse prévue selon le type de demande."""
    calls = []

    def call(key, model, effort, system, user, schema=None, max_tokens=0, shared=""):
        calls.append({"user": (shared + "\n" + user) if shared else user, "schema": schema, "model": model})
        if schema is None:
            text = answers["summary"]
        else:
            k = next(iter(schema["properties"]))
            text = json.dumps(answers[k])
        return text, {"model": model, "input_tokens": 1000, "output_tokens": 200, "cost": 0.008}
    return call, calls


def test_parcours_v12(monkeypatch):
    with TestClient(app) as c:
        c.post("/api/keywords/reset")
        kw = c.get("/api/keywords").json()
        kw["dir"] = []
        c.put("/api/keywords", json=kw)
        a1 = c.post("/api/analyses", files={"file": ("e1.csv", CSV1)}).json()["id"]
        A = wait(c, a1)
        assert (A["owner_column"], A["access_column"], A["date_column"]) == ("Owner", "Users with access", "Last modified")
        assert A["matched"] == 4  # 2 bulletins, facture, Marhaba (RH n'importe où)
        ins = c.get(f"/api/analyses/{a1}/insights").json()
        assert {o["name"] for o in ins["owners"]} >= {"alice", "bob"}
        assert sum(x["n"] for x in ins["access"]) == 4 and ins["months"][0]["name"] == "2024-02"
        rows = c.get(f"/api/analyses/{a1}/rows?sort=risque").json()["items"]
        assert rows[0]["access"] == 250 and rows[0]["risk"] >= rows[-1]["risk"]

        # suivi : faux positif sur Marhaba, valable dans les analyses suivantes
        marhaba = next(r["path"] for r in rows if "Marhaba" in r["path"])
        assert c.put("/api/reviews", json={"paths": [marhaba], "state": "faux_positif", "note": "prénom"}).json()["ok"]
        assert c.get(f"/api/analyses/{a1}/rows?review=faux_positif").json()["total"] == 1
        assert c.put(f"/api/analyses/{a1}/reviews", json={"state": "vu", "review": "aucun"}).json()["n"] == 3

        # dossier exclu
        kw = c.get("/api/keywords").json()
        kw["dir"] = [{"term": "/Partage/Commun/Photos"}]
        assert c.put("/api/keywords", json=kw).json()["dir"][0]["term"] == "/Partage/Commun/Photos"
        a2 = c.post("/api/analyses", files={"file": ("e2.csv", CSV2)}).json()["id"]
        B = wait(c, a2)
        assert B["excluded"] >= 1 and any(n["term"].startswith("dossier") for n in B["by_negative"])
        assert c.get(f"/api/analyses/{a2}/rows?review=faux_positif").json()["total"] == 1  # suivi retrouvé

        # comparaison
        cmp = c.get(f"/api/compare?a={a1}&b={a2}").json()
        assert cmp["new"] == 1 and cmp["gone"] == 2  # + budget CODIR ; - bulletin 2023, - facture (dossier exclu)
        new = c.get(f"/api/compare/rows?a={a1}&b={a2}&kind=new").json()["items"]
        assert "CODIR" in new[0]["path"]

        # colonnes changées -> relance
        assert c.put(f"/api/analyses/{a2}/columns", json={"owner_column": "", "access_column": "", "date_column": ""}).status_code == 200
        B = wait(c, a2)
        assert c.get(f"/api/analyses/{a2}/insights").json()["owners"] == []

        # assistant Claude, réponses simulées
        assert c.post(f"/api/analyses/{a1}/ai/keywords").status_code == 422  # pas de clé
        assert c.put("/api/config/ai", json={"key": "abc"}).status_code == 422
        cfg = c.put("/api/config/ai", json={"key": "sk-ant-test-1234", "model": "claude-haiku-5-5", "effort": "low",
                                            "daily_limit": 1, "context": "Mairie de 40 agents"}).json()
        assert cfg["has_key"] and cfg["key_hint"] == "…1234" and "sk-ant" not in json.dumps(cfg)
        call, calls = fake_claude({
            "suggestions": {"suggestions": [
                {"term": "invoice", "mode": "debut", "group": "Finance", "reason": "anglais", "examples": ["invoice-42"]},
                {"term": "facture", "mode": "debut", "group": "Finance", "reason": "déjà là", "examples": []}]},
            "keywords": {"keywords": [{"keyword": "RH", "verdict": "problematique", "false_positive_pct": 40,
                                       "comment": "trouve Marhaba"}],
                         "suggestions": [{"action": "change_mode", "keyword": "RH", "value": "mot", "reason": "x"},
                                         {"action": "add_negative", "keyword": "", "value": "marhaba", "reason": "y"}, {"action": "add_negative", "keyword": "", "value": "Synchro", "reason": "déjà là"}]},
            "folders": {"folders": [{"folder": "Partage/RH/Paie", "level": "eleve", "reason": "paie"},
                                    {"folder": "Partage/Projets/Marhaba", "level": "faible", "reason": "prénom"},
                                    {"folder": "inventé", "level": "eleve", "reason": "?"}]},
            "summary": "## Synthèse\nTout va bien.",
        })
        monkeypatch.setattr(ai, "call_claude", call)

        pv = c.get(f"/api/analyses/{a1}/ai/keywords/preview").json()
        assert pv["n_items"] > 0 and "Owner" not in json.dumps(pv) and "alice" not in json.dumps(pv)
        r = wait_run(c, c.post(f"/api/analyses/{a1}/ai/keywords").json()["id"])
        assert r["status"] == "done", r["error"]
        s = r["result"]["suggestions"]
        assert [x["term"] for x in s] == ["invoice"] and s[0]["would_detect"] == 1  # « facture » déjà là : écarté
        assert "Mairie de 40 agents" not in calls[-1]["user"] and calls[-1]["model"] == "claude-haiku-5-5"
        assert "alice" not in calls[-1]["user"]  # aucune autre colonne envoyée

        r = wait_run(c, c.post(f"/api/analyses/{a1}/ai/false_pos").json()["id"])
        assert r["status"] == "done", r["error"]
        assert not any(x["value"] == "Synchro" for x in r["result"]["suggestions"])  # déjà négatif : écarté
        fp = {x["action"]: x for x in r["result"]["suggestions"]}
        assert fp["change_mode"]["would_remove"] == 1 and "Marhaba" in fp["change_mode"]["examples"][0]
        assert "prénom" in calls[-1]["user"]  # la note du faux positif est transmise

        r = wait_run(c, c.post(f"/api/analyses/{a1}/ai/levels").json()["id"])
        assert r["status"] == "done", r["error"]
        assert r["result"]["rated"] == 2  # le dossier inventé est ignoré
        rows = c.get(f"/api/analyses/{a1}/rows?level=eleve").json()["items"]
        assert len(rows) == 2 and all(x["risk"] for x in rows)
        assert c.get(f"/api/analyses/{a1}/insights").json()["levels"][0]["n"] == 2
        assert c.put(f"/api/analyses/{a1}/levels", json={"folder": "Partage/Projets/Marhaba", "level": "moyen"}).json()["ok"]

        pv = c.get(f"/api/analyses/{a1}/ai/summary/preview").json()
        assert "Partage" not in json.dumps(pv["sample"])  # sans noms de dossiers par défaut
        r = wait_run(c, c.post(f"/api/analyses/{a1}/ai/summary", json={"include_folders": False}).json()["id"])
        assert r["result"]["markdown"].startswith("## Synthèse")
        latest = c.get(f"/api/analyses/{a1}/ai").json()
        assert set(latest) == {"keywords", "false_pos", "levels", "summary"}

        # journal et limite de dépense
        runs = c.get("/api/ai/runs").json()
        assert len(runs) >= 4 and runs[0]["cost"] > 0
        c.put("/api/config/ai", json={"model": "claude-haiku-5-5", "effort": "low", "daily_limit": 0.01})
        assert c.post(f"/api/analyses/{a1}/ai/summary").status_code == 429
        wait(c, a1)
        x = c.get(f"/api/analyses/{a1}/export.xlsx")
        assert x.status_code == 200
        import io
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(x.content)).active
        assert ws.cell(1, ws.max_column).value == "Risque" and ws.cell(2, ws.max_column - 1).value == "Élevée"
