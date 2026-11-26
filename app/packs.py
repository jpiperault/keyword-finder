"""Jeux de mots-clés prêts à l'emploi (point 5).

Chaque jeu ajoute ses mots avec son groupe et sa couleur ; les mots déjà présents ne sont pas
dupliqués. Avant une analyse, on peut décocher des groupes pour ne pas les chercher.
Modes : « debut » par défaut (le mot commence un mot : « salaire » trouve « salaires ») ;
« mot » pour les sigles courts qui seraient sinon trouvés au milieu d'autres mots.
"""
from __future__ import annotations

PACKS: dict[str, dict] = {
    "rh": {
        "label": "Ressources humaines", "group": "RH", "color": "#FFEB9C", "level": "moyen", "cat": "ordinaire",
        "description": "Paie, contrats, carrière, absences, discipline.",
        "terms": [("RH", "mot"), "ressources humaines", "salaire", "paie", "bulletin de paie", "fiche de paie", "contrat de travail", "avenant",
                  "licenciement", "rupture conventionnelle", "démission", "arrêt maladie", "arrêt de travail",
                  "mutuelle", "prévoyance", "entretien annuel", "entretien professionnel", "évaluation",
                  "recrutement", "candidature", ("CV", "mot"), "sanction", "disciplinaire", "dossier du personnel",
                  "dossier individuel", "médecine du travail", "visite médicale", "congé maternité", "prud'hom",
                  "avancement", "rémunération", ("RQTH", "mot"), "mutation", "titularisation"],
    },
    "sante": {
        "label": "Santé", "group": "Santé", "color": "#FFC7CE", "level": "eleve", "cat": "sensible",
        "description": "Données de santé : dossiers médicaux, certificats, handicap.",
        "terms": ["santé", "médical", "certificat médical", "dossier médical", "ordonnance", "patient",
                  "pathologie", "diagnostic", "hospitalisation", "compte rendu opératoire", "radiolog", ("IRM", "mot"),
                  "vaccin", "allergie", "handicap", ("MDPH", "mot"), "psychiatr", "psycholog", "addiction",
                  "accident du travail", "maladie professionnelle", "inaptitude"],
    },
    "finance": {
        "label": "Finance", "group": "Finance", "color": "#C6EFCE", "level": "moyen", "cat": "financiere",
        "description": "Comptabilité, banque, fiscalité, budgets.",
        "terms": ["facture", "devis", "budget", "bilan", "compte de résultat", "comptab", ("compta", "mot"),
                  "trésorerie", ("RIB", "mot"), "relevé bancaire", "relevé de compte", "banque", "virement", "fiscal",
                  "impôt", ("TVA", "mot"), "liasse", "grand livre", "note de frais", "prévisionnel",
                  "rapport financier", "subvention", "marché public"],
    },
    "juridique": {
        "label": "Juridique", "group": "Juridique", "color": "#DDEBF7", "level": "moyen", "cat": "",
        "description": "Contrats, litiges, contentieux, conformité.",
        "terms": ["contrat", "contentieux", "litige", "avocat", "plainte", "procès-verbal", ("PV", "mot"),
                  "jugement", "tribunal", "assignation", "mise en demeure", "protocole d'accord", "transaction",
                  "accord de confidentialité", ("NDA", "mot"), "statuts", ("kbis", "mot"), "pacte d'associés",
                  "brevet", "propriété intellectuelle", ("CNIL", "mot"), ("RGPD", "mot"), "huissier"],
    },
    "securite": {
        "label": "Mots de passe et sécurité", "group": "Sécurité", "color": "#F4B084", "level": "eleve", "cat": "acces",
        "description": "Identifiants, mots de passe, clés et certificats.",
        "terms": ["mot de passe", "mots de passe", ("mdp", "mot"), "password", "passwd", "identifiant",
                  ("login", "mot"), "credential", "secret", "token", "clé privée", "private key", ("id_rsa", "mot"),
                  ("pem", "mot"), ("pfx", "mot"), ("kdbx", "mot"), "keepass", ("VPN", "mot"), "habilitation"],
    },
    "identite": {
        "label": "Pièces d'identité", "group": "Identité", "color": "#E4DFEC", "level": "eleve", "cat": "identite",
        "description": "Documents d'état civil et justificatifs personnels.",
        "terms": ["carte d'identité", ("CNI", "mot"), "passeport", "permis de conduire", "titre de séjour",
                  "carte vitale", "sécurité sociale", "justificatif de domicile", "avis d'imposition",
                  "livret de famille", "acte de naissance", "casier judiciaire", "état civil", "photo d'identité"],
    },
    "direction": {
        "label": "Direction et stratégie", "group": "Direction", "color": "#FCE4D6", "level": "moyen", "cat": "",
        "description": "Instances de direction, projets stratégiques, restructurations.",
        "terms": [("CODIR", "mot"), ("COMEX", "mot"), "comité de direction", "conseil d'administration",
                  "stratégi", "confidentiel", "restructuration", "fusion", "acquisition", "plan social",
                  ("PSE", "mot"), "plan de sauvegarde", "rémunération des dirigeants", "séminaire de direction"],
    },
}


# Mots dont la catégorie RGPD diffère de celle de leur jeu.
TERM_CAT = {"casier judiciaire": "judiciaire", "plainte": "judiciaire", "huissier": "", "handicap": "sensible",
            ("RQTH"): "sensible", "médecine du travail": "sensible", "visite médicale": "sensible",
            "arrêt maladie": "sensible", "congé maternité": "sensible", "avis d'imposition": "financiere",
            "rémunération des dirigeants": "financiere"}


def pack_keywords(pid: str) -> list[dict]:
    p = PACKS[pid]
    out = []
    for t in p["terms"]:
        term, mode = (t, "debut") if isinstance(t, str) else t
        cat = TERM_CAT.get(term, p.get("cat", ""))
        level = "eleve" if cat in ("sensible", "judiciaire") else p.get("level", "")  # art. 9 et 10 : toujours élevée
        out.append({"term": term, "mode": mode, "color": p["color"], "group": p["group"], "level": level, "cat": cat})
    return out


def catalog() -> list[dict]:
    from .i18n import tr
    return [{"id": k, "label": tr(v["label"]), "group": v["group"], "color": v["color"],
             "description": tr(v["description"]), "level": v.get("level", ""), "cat": v.get("cat", ""),
             "keywords": pack_keywords(k)} for k, v in PACKS.items()]
