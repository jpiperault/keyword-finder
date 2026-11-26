"""Traductions anglaises : rapport client (Word/PDF), exports par propriétaire, agrégats (outputs.py, insights.py)."""

# Message type joint au zip « un fichier par propriétaire » (doit rester identique à outputs.README).
README_FR = """Bonjour,

Dans le cadre de l'audit des fichiers sensibles, voici la liste des fichiers dont vous êtes propriétaire
et dont le nom ou le dossier laisse penser qu'ils contiennent des informations sensibles
(ressources humaines, finances, santé, données personnelles…).

Merci de les passer en revue :
  1. supprimer ceux qui ne sont plus utiles ;
  2. déplacer les autres dans un dossier à accès restreint, ou réduire les personnes qui y ont accès ;
  3. signaler ceux qui ont été repérés à tort (colonne « Suivi »).

Les lignes sont classées par score de risque (0 à 100), du plus urgent au moins urgent.
Le score combine la sensibilité du dossier et le nombre de personnes qui peuvent ouvrir le fichier.

Merci,
"""

README_EN = """Hello,

As part of the sensitive files audit, here is the list of files you own
whose name or folder suggests that they contain sensitive information
(human resources, finance, health, personal data…).

Please review them:
  1. delete those that are no longer needed;
  2. move the others to a restricted-access folder, or reduce the number of people who can access them;
  3. report those that were flagged by mistake ("Review" column).

The lines are sorted by risk score (0 to 100), from most to least urgent.
The score combines the sensitivity of the folder and the number of people who can open the file.

Thank you,
"""

EN = {
    # erreurs
    "Analyse introuvable.": "Analysis not found.",
    "L'analyse n'est pas terminée.": "The analysis has not finished.",
    "Format attendu : docx ou pdf.": "Expected format: docx or pdf.",
    "Format attendu : xlsx ou csv.": "Expected format: xlsx or csv.",
    "Aucune colonne « propriétaire » : choisissez-la dans « Colonnes utilisées ».":
        "No \"owner\" column: choose it in \"Columns used\".",
    "Aucune ligne à exporter avec ces filtres.": "No lines to export with these filters.",
    "État de suivi inconnu.": "Unknown review state.",
    "Choisissez deux analyses différentes.": "Choose two different analyses.",
    "Une des deux analyses est encore en cours.": "One of the two analyses is still running.",
    # plan d'action
    "Restreindre les droits des fichiers les plus exposés": "Restrict permissions on the most exposed files",
    "{n} fichiers sensibles ont un score de risque de 70 ou plus (sensibles et ouverts à beaucoup de monde). "
    "Commencer par la liste « Fichiers les plus à risque ».":
        "{n} sensitive files have a risk score of 70 or more (sensitive and open to many people). "
        "Start with the \"Highest-risk files\" list.",
    "Protéger en priorité les données sensibles (articles 9 et 10 du RGPD)":
        "Protect sensitive data first (GDPR articles 9 and 10)",
    "{n} fichiers touchent à la santé, à la vie privée ou à des infractions. Leur accès doit être limité aux "
    "seules personnes qui en ont besoin.":
        "{n} files relate to health, private life or criminal offences. Access to them must be limited to "
        "the people who need it.",
    "Protéger les fichiers qui portent un numéro personnel dans leur nom":
        "Protect files with a personal number in their name",
    "{n} fichiers : {kinds}. Les renommer et les déplacer dans un espace à accès restreint.":
        "{n} files: {kinds}. Rename them and move them to a restricted-access location.",
    "Revoir les partages trop larges": "Review overly broad sharing",
    "{n} fichiers sensibles sont accessibles à 50 personnes ou plus.":
        "{n} sensitive files are accessible to 50 or more people.",
    "Archiver ou supprimer les fichiers sensibles de plus de {y} ans":
        "Archive or delete sensitive files older than {y} years",
    "{n} fichiers n'ont pas été modifiés depuis plus de {y} ans, dont {high} de sensibilité élevée. Le RGPD "
    "impose de ne garder les données personnelles que le temps nécessaire.":
        "{n} files have not been modified for more than {y} years, including {high} of high sensitivity. "
        "The GDPR requires personal data to be kept only for as long as necessary.",
    "Faire trier chaque propriétaire": "Have each owner sort their files",
    "Envoyer à chacun des {n} propriétaires la liste de ses fichiers sensibles (export « un fichier par "
    "propriétaire »).":
        "Send each of the {n} owners the list of their sensitive files (\"one file per owner\" export).",
    "Classer les mots-clés par sensibilité": "Rate keywords by sensitivity",
    "Ni les mots-clés ni les dossiers n'ont encore de niveau (élevée, moyenne, faible) : le score de risque "
    "utilise pour l'instant une sensibilité moyenne par défaut.":
        "Neither keywords nor folders have a level yet (high, medium, low): for now the risk score uses a "
        "default medium sensitivity.",
    "Terminer le suivi": "Finish the review",
    "{n} lignes restent marquées « à traiter ».": "{n} lines are still marked \"to do\".",
    "Maintenir la surveillance": "Keep monitoring",
    "Relancer une analyse à intervalle régulier et comparer les résultats.":
        "Run a new analysis at regular intervals and compare the results.",
    # graphiques
    "Non évaluée": "Not rated",
    "Sensibilité des fichiers détectés": "Sensitivity of detected files",
    "Nombre de fichiers par niveau : celui du dossier s'il est fixé, sinon le plus élevé des mots-clés trouvés.":
        "Number of files per level: the folder's level if set, otherwise the highest of the keywords found.",
    "Catégories de données (RGPD)": "Data categories (GDPR)",
    "Nombre de fichiers par catégorie ; un fichier peut relever de plusieurs catégories.":
        "Number of files per category; a file can fall into several categories.",
    "Mots-clés qui détectent le plus": "Keywords with the most detections",
    "Nombre de fichiers détectés par mot-clé (un fichier peut en contenir plusieurs).":
        "Number of files detected per keyword (a file can contain several).",
    "Répartition par thème": "Breakdown by theme",
    "Groupe du premier mot-clé trouvé.": "Group of the first keyword found.",
    "Nombre de personnes ayant accès": "Number of people with access",
    "Fichiers sensibles par tranche de nombre de personnes qui peuvent les ouvrir.":
        "Sensitive files by range of the number of people who can open them.",
    "Année de dernière modification": "Year of last modification",
    "Fichiers sensibles par année de dernière modification.": "Sensitive files by year of last modification.",
    "Dossiers les plus concernés": "Most affected folders",
    "Trois premiers niveaux du chemin.": "First three levels of the path.",
    "inconnu": "unknown",
    # chiffres clés
    "Fichiers analysés": "Files analysed",
    "Fichiers sensibles détectés": "Sensitive files detected",
    "Dont sensibilité élevée": "Of which high sensitivity",
    "Données sensibles (art. 9 et 10 du RGPD)": "Sensitive data (GDPR art. 9 and 10)",
    "Score de risque de 70 ou plus": "Risk score of 70 or more",
    "Avec un numéro personnel dans le nom": "With a personal number in the name",
    "Ouverts à 50 personnes ou plus": "Open to 50 or more people",
    "Non modifiés depuis plus de {y} ans": "Not modified for more than {y} years",
    "Propriétaires concernés": "Owners concerned",
    # méthode
    "Fichier analysé : {file} (analyse du {date}).": "File analysed: {file} (analysis of {date}).",
    "{pos} mots-clés positifs, {neg} mots-clés négatifs (exclusions), {dirs} dossiers exclus.":
        "{pos} positive keywords, {neg} negative keywords (exclusions), {dirs} excluded folders.",
    "{pos} mots-clés positifs, {neg} mots-clés négatifs (exclusions).":
        "{pos} positive keywords, {neg} negative keywords (exclusions).",
    "Un fichier est détecté si son chemin contient un mot-clé positif et aucun mot-clé négatif. Seuls les noms "
    "de dossiers et de fichiers sont examinés, pas leur contenu.":
        "A file is detected if its path contains a positive keyword and no negative keyword. Only folder and "
        "file names are examined, not their content.",
    "Numéros personnels recherchés dans les noms : {list} (vérifiés par leur clé de contrôle).":
        "Personal numbers searched for in names: {list} (verified by their check digits).",
    "Thèmes non recherchés pour cette analyse : {list}.": "Themes not searched for in this analysis: {list}.",
    "(sans groupe)": "(no group)",
    "Score de risque (0 à 100), points au maximum par critère : {parts}.":
        "Risk score (0 to 100), maximum points per criterion: {parts}.",
    # rapport
    "Audit des fichiers sensibles": "Sensitive files audit",
    "Rapport du {date}": "Report of {date}",
    " · source : {file}": " · source: {file}",
    "Chiffres clés": "Key figures",
    "Indicateur": "Indicator",
    "Valeur": "Value",
    "Plan d'action": "Action plan",
    "Synthèse": "Summary",
    "Synthèse rédigée avec l'assistant Claude à partir des chiffres de l'analyse.":
        "Summary written with the Claude assistant from the analysis figures.",
    "Résultats en graphiques": "Results in charts",
    "Numéros personnels dans les noms de fichiers": "Personal numbers in file names",
    "Type": "Type",
    "Fichiers": "Files",
    "Propriétaires les plus exposés": "Most exposed owners",
    "Propriétaire": "Owner",
    "Risque max": "Max risk",
    "Risque moyen": "Average risk",
    "Fichiers les plus à risque": "Highest-risk files",
    "Risque": "Risk",
    "Chemin": "Path",
    "Mots-clés": "Keywords",
    "Sensibilité": "Sensitivity",
    "Accès": "Access",
    "Méthode": "Method",
    "Page {n}": "Page {n}",
    "Repérage mots-clés": "Keyword finder",
    "Rapport {client} {date}": "Report {client} {date}",
    "rapport": "report",
    "sans-nom": "no-name",
    # un fichier par propriétaire
    "Mots-clés trouvés": "Keywords found",
    "Catégories RGPD": "GDPR categories",
    "Personnes ayant accès": "People with access",
    "Dernière modification": "Last modified",
    "Plus de {y} ans": "Over {y} years",
    "Suivi": "Review",
    "Note": "Note",
    "oui": "yes",
    "À traiter": "To do",
    "Vu": "Seen",
    "Faux positif": "False positive",
    "(sans propriétaire)": "(no owner)",
    "Fichier": "File",
    "Lignes": "Lines",
    "Sensibilité élevée": "High sensitivity",
    "_Sommaire.xlsx": "_Summary.xlsx",
    "Sommaire": "Summary",
    "LISEZ-MOI - message type.txt": "README - template message.txt",
    " - par proprietaire.zip": " - by owner.zip",
    "Feuille": "Sheet",
    README_FR: README_EN,
    # libellés définis dans d'autres fichiers (jobs, classify, detect), traduits à l'affichage dans les exports
    "Élevée": "High",
    "Moyenne": "Medium",
    "Faible": "Low",
    "Courantes": "Ordinary",
    "Financières": "Financial",
    "Identité": "Identity",
    "Sensibles (art. 9)": "Sensitive (art. 9)",
    "Judiciaires (art. 10)": "Criminal (art. 10)",
    "Codes d'accès": "Access codes",
    "Numéro ou nom de personne": "Number or person's name",
    "Données sensibles (art. 9 ou 10)": "Sensitive data (art. 9 or 10)",
    "Fichier ancien": "Old file",
    "N° sécurité sociale": "Social security no.",
    "N° IBAN": "IBAN",
    "N° carte bancaire": "Bank card no.",
    "N° passeport": "Passport no.",
    "Date de naissance": "Date of birth",
    "Nom de personne": "Person's name",
    "Adresse e-mail": "Email address",
    "N° téléphone": "Phone no.",
    "Plaque d'immatriculation": "Licence plate",
    "N° SIREN / SIRET": "SIREN / SIRET no.",
    "Données personnelles": "Personal data",
}
