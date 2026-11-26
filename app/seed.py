"""Listes de départ, reprises telles quelles du classeur « Macro mots clés.xlsm ».

Dans la macro, un espace devant le mot voulait dire « début de mot » (après un / ou un espace) ;
sans espace, le mot était cherché n'importe où. Les modes ci-dessous reproduisent ce comportement.
Les groupes ont été ajoutés pour le tableau de bord ; on peut les changer dans l'interface.
"""

_POS = [
    # (mot, mode, groupe, couleur)
    ("achat", "debut", "Finance", "#FFFF00"),
    ("brevet", "debut", "Juridique", "#FFFF00"),
    ("budget", "debut", "Finance", "#FFFF00"),
    ("bulletin", "debut", "RH", "#FFFF00"),
    ("bulletin de notes", "debut", "RH", "#FFFF00"),
    ("bulletins de notes", "debut", "RH", "#FFFF00"),
    ("codir", "debut", "Direction", "#FFFF00"),
    ("COMDIR", "debut", "Direction", "#FFFF00"),
    ("Compte", "debut", "Finance", "#FFFF00"),
    ("confid", "debut", "Confidentiel", "#FFFF00"),
    ("confidentiel", "debut", "Confidentiel", "#FFFF00"),
    ("contentieux", "debut", "Juridique", "#FFFF00"),
    ("Contestation", "debut", "Juridique", "#FFFF00"),
    ("convention de stage", "debut", "RH", "#FFFF00"),
    ("conventions de stage", "debut", "RH", "#FFFF00"),
    ("Devis", "debut", "Finance", "#FFFF00"),
    ("direction", "debut", "Direction", "#FFFF00"),
    ("embauche", "debut", "RH", "#FFFF00"),
    ("entretien", "debut", "RH", "#FFFF00"),
    ("facture", "debut", "Finance", "#FFFF00"),
    ("finance", "debut", "Finance", "#FFFF00"),
    ("fusion", "debut", "Direction", "#FFFF00"),
    ("HR", "debut", "RH", "#FFFF00"),
    ("juridique", "debut", "Juridique", "#FFFF00"),
    ("legal", "debut", "Juridique", "#FFFF00"),
    ("login", "debut", "Identifiants", "#FFFF00"),
    ("mdp", "debut", "Identifiants", "#FFFF00"),
    ("medical", "debut", "RH", "#FFFF00"),
    ("merge", "debut", "Direction", "#FFFF00"),
    ("mot de passe", "debut", "Identifiants", "#FFFF00"),
    ("motdepasse", "debut", "Identifiants", "#FFFF00"),
    ("mots de passe", "debut", "Identifiants", "#FFFF00"),
    ("paie", "debut", "Finance", "#FFFF00"),
    ("password", "debut", "Identifiants", "#FFFF00"),
    ("patent", "debut", "Juridique", "#FFFF00"),
    ("personnel", "contient", "RH", "#FFFF00"),
    ("PV", "debut", "Juridique", "#FFFF00"),
    ("r&d", "debut", "Confidentiel", "#FFC000"),
    ("recrutement", "debut", "RH", "#FFFF00"),
    ("RH", "contient", "RH", "#FFFF00"),
    ("roadmap", "debut", "Direction", "#FFFF00"),
    ("secret", "debut", "Confidentiel", "#FFFF00"),
    ("signé", "debut", "Juridique", "#FFFF00"),
    ("strat", "debut", "Direction", "#FFFF00"),
    ("strateg", "debut", "Direction", "#FFFF00"),
    ("cabinet", "contient", "Direction", "#FFFF00"),
    ("Christine", "contient", "Autre", "#FFFF00"),
    ("contrat", "contient", "Juridique", "#FFFF00"),
    ("Maire", "contient", "Direction", "#FFFF00"),
    ("salaire", "contient", "Finance", "#FFFF00"),
    ("tarif", "contient", "Finance", "#FFFF00"),
]

_NEG = [
    ("christelle", "contient"),
    ("christele", "debut"),
    ("christophe", "debut"),
    ("christine", "debut"),
    ("chryslene", "debut"),
    ("chrystelle", "debut"),
    ("christian", "debut"),
    ("synchro", "debut"),
    ("apv", "debut"),
    ("rhone", "debut"),
    ("rhône", "debut"),
    ("chrome", "contient"),
]

DEFAULT_POS = [{"term": t, "mode": m, "group": g, "color": c} for t, m, g, c in _POS]
DEFAULT_NEG = [{"term": t, "mode": m, "group": "", "color": "#DDDDDD"} for t, m in _NEG]
