"""Version 1.6 : classement des mots-clés et des lignes ambiguës par Claude, tri des mots à ajouter,
consignes mises en cache, envoi en lot différé (Claude simulé)."""
import json
import os
import re
import tempfile
import time
from types import SimpleNamespace as NS

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402

from app import ai, db  # noqa: E402
from app.main import app  # noqa: E402

CSV = ("Owner;Path (resource);Users with access\n"
       "alice;/Partage/Projets/Jean DUPONT/notes.docx;250\n"
       "bob;/Partage/Projets/Marie DURAND/plan.pptx;10\n"
       "bob;/Partage/RH/Paie/bulletin.pdf;10\n").encode()


def setup(c, name):
    sp = c.post("/api/spaces", json={"name": name, "start": "vide", "packs": ["rh"], "detectors": ["nom"]}).json()
    cfg = c.get("/api/config/ai").json()
    cfg.update(key="sk-ant-test", daily_limit=100, mask_terms=["DURAND"], mask_personal=False)
    c.put("/api/config/ai", json=cfg)
    aid = c.post("/api/analyses", files={"file": ("e.csv", CSV, "text/csv")}, headers={"X-Espace": str(sp["id"])}).json()["id"]
    for _ in range(200):
        if c.get(f"/api/analyses/{aid}").json()["status"] == "done":
            break
        time.sleep(0.05)
    return sp, aid


def wait_run(c, rid):
    for _ in range(300):
        r = c.get(f"/api/ai/runs/{rid}").json()
        if r["status"] != "running":
            return r
        time.sleep(0.05)
    raise AssertionError("trop long")


def lines_answer(user):
    ids = [int(m) for m in re.findall(r"^(\d+) \|", user, re.M)]
    return {"lines": [{"i": i, "level": "eleve", "cat": "ordinaire", "reason": "Dossier nominatif."} for i in ids]}


def test_cost_with_cache():
    u = NS(input_tokens=1000, cache_read_input_tokens=10000, cache_creation_input_tokens=0, output_tokens=100)
    m = ai._meta("claude-opus-5-5", u)
    assert m["cache_read"] == 10000 and abs(m["cost"] - (1000 * 4 + 10000 * 4 * 0.05 + 100 * 20) / 1e6) < 1e-6
    assert ai._meta("claude-opus-5-5", u, 0.5)["cost"] == round(m["cost"] / 2, 5)
    blocks = ai._system_blocks("consignes", "partie commune")
    assert blocks[0]["cache_control"] == {"type": "ephemeral"} and "partie commune" in blocks[0]["text"]
    assert ai._system_blocks("consignes", "") == "consignes"


def test_lines_keywords_and_review(monkeypatch):
    with TestClient(app) as c:
        sp, aid = setup(c, "Client L")
        seen = []

        def fake(key, model, effort, system, user, schema=None, max_tokens=0, shared=""):
            seen.append((system, shared, user))
            props = schema["properties"]
            if "lines" in props:
                out = lines_answer(user)
            elif "keep" in json.dumps(schema):
                out = {"items": [{"term": "mutuelle", "keep": True, "group": "RH", "reason": "santé des salariés"},
                                 {"term": "trklcv", "keep": False, "group": "", "reason": "code"}]}
            else:
                out = {"items": [{"term": "zzz-paie", "level": "moyen", "cat": "financiere", "reason": "paie"}]}
            return json.dumps(out), {"model": model, "input_tokens": 10, "output_tokens": 5, "cost": 0.001}
        monkeypatch.setattr(ai, "call_claude", fake)

        # A1 : lignes ambiguës (repérées seulement par un nom de personne)
        pv = c.get(f"/api/analyses/{aid}/ai/lines/preview").json()
        assert pv["n_items"] == 2 and not any("DURAND" in s for s in pv["sample"])
        rid = c.post(f"/api/analyses/{aid}/ai/lines", json={"limit": 100}).json()["id"]
        run = wait_run(c, rid)
        assert run["status"] == "done", run
        items = run["result"]["items"]
        assert {x["path"] for x in items} == {"/Partage/Projets/Jean DUPONT/notes.docx", "/Partage/Projets/Marie DURAND/plan.pptx"}
        system, shared, user = seen[-1]
        assert "DURAND" not in user and "Recopie le numéro" in shared   # consignes communes à part (mises en cache)
        r = c.put(f"/api/analyses/{aid}/line-classes", json={"items": [{**items[0], "level": "eleve", "cat": "sensible"}]})
        assert r.json()["n"] == 1
        rows = {x["path"]: x for x in c.get(f"/api/analyses/{aid}/rows").json()["items"]}
        assert rows[items[0]["path"]]["level"] == "eleve" and "sensible" in rows[items[0]["path"]]["cats"]
        assert c.get(f"/api/analyses/{aid}/ai/lines/preview").json()["n_items"] == 1   # déjà classée : plus ambiguë
        # le classement d'une ligne l'emporte sur celui du dossier
        c.put(f"/api/analyses/{aid}/levels", json={"folder": "Partage/Projets/Jean DUPONT", "level": "faible"})
        rows = {x["path"]: x for x in c.get(f"/api/analyses/{aid}/rows").json()["items"]}
        assert rows[items[0]["path"]]["level"] == "eleve"
        assert c.delete(f"/api/analyses/{aid}/line-classes").json()["n"] == 1
        rows = {x["path"]: x for x in c.get(f"/api/analyses/{aid}/rows").json()["items"]}
        assert rows[items[0]["path"]]["level"] == "faible"

        # A2 : classement des mots-clés
        r = c.post("/api/keywords/classify-ai", json={"pos": [{"term": "zzz-paie"}, {"term": "salaire", "level": "moyen"}]},
                   headers={"X-Espace": str(sp["id"])}).json()
        assert r["items"] == [{"term": "zzz-paie", "level": "moyen", "cat": "financiere", "reason": "paie"}]
        assert "salaire" not in seen[-1][2]   # déjà classé : pas envoyé

        # A3 : tri des mots à ajouter
        r = c.post(f"/api/analyses/{aid}/suggest/terms/review", json={"items": [
            {"term": "mutuelle", "n": 5, "examples": ["/a/b/mutuelle 2024.pdf"]}, {"term": "trklcv", "n": 4, "examples": []}]}).json()
        assert {x["term"]: x["keep"] for x in r["items"]} == {"mutuelle": True, "trklcv": False}
        assert "/a/b/" not in seen[-1][2] and "mutuelle 2024.pdf" in seen[-1][2]   # nom du fichier seulement


class FakeBatches:
    def __init__(self):
        self.created, self.polls = [], 0

    def create(self, requests):
        self.created = requests
        return NS(id="msgbatch_1")

    def retrieve(self, bid):
        self.polls += 1
        return NS(processing_status="ended" if self.polls > 1 else "in_progress",
                  request_counts=NS(succeeded=0, errored=0))

    def results(self, bid):
        for r in self.created:
            p = r["params"]
            text = json.dumps(lines_answer(p["messages"][0]["content"]))
            yield NS(custom_id=r["custom_id"], result=NS(type="succeeded", message=NS(
                model=p["model"], stop_reason="end_turn", content=[NS(type="text", text=text)],
                usage=NS(input_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=0, output_tokens=50))))


def test_batch_mode_and_resume(monkeypatch):
    import anthropic
    fb = FakeBatches()
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: NS(messages=NS(batches=fb)))
    monkeypatch.setattr(ai, "BATCH_POLL", 0.01)
    with TestClient(app) as c:
        sp, aid = setup(c, "Client B6")
        rid = c.post(f"/api/analyses/{aid}/ai/lines", json={"batch": True}).json()["id"]
        run = wait_run(c, rid)
        assert run["status"] == "done", run
        assert run["batch"] == "msgbatch_1" and len(run["result"]["items"]) == 2
        p = fb.created[0]["params"]
        assert p["system"][0]["cache_control"] == {"type": "ephemeral"} and "fallbacks" not in p
        assert p["output_config"]["format"]["type"] == "json_schema"
        assert "DURAND" not in p["messages"][0]["content"]                  # masqué aussi en lot
        pin, pout = ai._price(p["model"])
        assert abs(run["cost"] - (100 * pin + 50 * pout) / 1e6 / 2) < 1e-5   # un envoi de 2 lignes, moitié prix
        # reprise au démarrage : un lot en cours reprend l'attente, une action ordinaire est marquée en échec
        with db.tx() as conn:
            r1 = conn.execute("INSERT INTO ai_runs (analysis_id, kind, model, batch, options) VALUES (?,?,?,?,?) RETURNING id",
                              (aid, "lines", "claude-opus-5-5", "msgbatch_1", '{"batch": true}')).fetchone()[0]
            r2 = conn.execute("INSERT INTO ai_runs (analysis_id, kind, model) VALUES (?,?,?) RETURNING id",
                              (aid, "summary", "claude-opus-5-5")).fetchone()[0]
        fb.polls = 0
        ai.resume_runs()
        assert wait_run(c, r1)["status"] == "done"
        r = wait_run(c, r2)
        assert r["status"] == "error" and "redémarrage" in r["error"]
