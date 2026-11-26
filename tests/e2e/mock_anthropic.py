"""Faux serveur Anthropic : répond en SSE comme /v1/messages, selon le schéma demandé."""
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def answer(body):
    fmt = (body.get("output_config") or {}).get("format")
    user = body["messages"][0]["content"]
    if not fmt:
        if "OK" in user and len(user) < 60:
            return "OK"
        return "## Synthèse\nL'audit relève **beaucoup** de documents RH.\n\n## Points d'attention\n- Paie accessible à trop de monde\n- Contrats signés dans Commun\n\n## Recommandations\n1. Restreindre RH/Bulletins\n2. Revoir les droits de Finance\n\n## Limites de l'analyse\nSeuls les noms sont analysés."
    k = next(iter(fmt["schema"]["properties"]))
    if k == "suggestions":
        return json.dumps({"suggestions": [
            {"term": "Visuels", "mode": "debut", "group": "Marketing", "reason": "Visuels non publiés", "examples": ["Visuels"]},
            {"term": "Modèles", "mode": "mot", "group": "Interne", "reason": "Modèles internes", "examples": ["Modèles"]},
            {"term": "budget", "mode": "debut", "group": "Finance", "reason": "déjà présent", "examples": []}]})
    if k == "keywords":
        return json.dumps({"keywords": [
            {"keyword": "RH", "verdict": "problematique", "false_positive_pct": 35, "comment": "Trouve « RH » au milieu de mots."},
            {"keyword": "facture", "verdict": "fiable", "false_positive_pct": 2, "comment": "Factures réelles."}],
            "suggestions": [{"action": "change_mode", "keyword": "RH", "value": "mot", "reason": "Éviter les mots qui contiennent rh"},
                            {"action": "add_negative", "keyword": "", "value": "Synchro", "reason": "Dossier technique"}]})
    if k == "status":  # question en français -> filtres
        import re as _re
        q = _re.search(r"<question>(.*?)</question>", user, _re.S).group(1).lower()
        return json.dumps({"status": "match", "keyword": "", "group": "RH" if "rh" in q else "", "level": "", "review": "",
                           "owner_text": "alice" if "alice" in q else "", "path_text": "", "old": "ans" in q,
                           "access_min": 51 if "50" in q else 0, "perso": "numéro" in q, "sort": "risque",
                           "explanation": "Fichiers RH anciens ouverts à plus de 50 personnes, du plus risqué au moins risqué."})
    if k == "lines":  # lignes ambiguës
        import re
        ids = [int(i) for i in re.findall(r"^(\d+) \| ", user, re.M)]
        return json.dumps({"lines": [{"i": i, "level": ["eleve", "moyen", "faible"][i % 3], "cat": "ordinaire" if i % 2 else "",
                                      "reason": "Classement simulé"} for i in ids]})
    if k == "items":
        import re
        if "keep" in json.dumps(fmt["schema"]):   # tri des mots à ajouter
            terms = re.findall(r"^- (.+?) \(\d+ fichiers", user, re.M)
            return json.dumps({"items": [{"term": t, "keep": i % 2 == 0, "group": "RH", "reason": "Tri simulé"} for i, t in enumerate(terms)]})
        terms = re.findall(r"^- (.+?)(?: \(groupe .*\))?$", user, re.M)   # classement des mots-clés
        return json.dumps({"items": [{"term": t, "level": "moyen", "cat": "ordinaire", "reason": "Simulé"} for t in terms]})
    if k == "folders":
        import re
        folders = re.findall(r"^(.+?) \| ", user, re.M)
        lv = ["eleve", "moyen", "faible"]
        return json.dumps({"folders": [{"folder": f, "level": ("eleve" if "RH" in f or "Finance" in f else lv[i % 3]), "reason": "Évaluation simulée"} for i, f in enumerate(folders)]})
    return "{}"

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "sk-ant-mock-1234" not in (self.headers.get("x-api-key") or "") + (self.headers.get("authorization") or ""):
            self.send_response(401); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}'); return
        text = answer(body)
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        def ev(name, data):
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode()); self.wfile.flush()
        ev("message_start", {"type": "message_start", "message": {"id": "msg_mock", "type": "message", "role": "assistant", "model": body["model"],
            "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1200, "output_tokens": 1}}})
        ev("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
        for i in range(0, len(text), 400):
            ev("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text[i:i + 400]}})
        ev("content_block_stop", {"type": "content_block_stop", "index": 0})
        ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 350}})
        ev("message_stop", {"type": "message_stop"})
    def log_message(self, *a): pass

ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
