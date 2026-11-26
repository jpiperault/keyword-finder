"""Traductions anglaises du cœur du serveur : erreurs de l'API, catalogues (repérages, jeux, classement), exports."""
EN = {
    # ---- detect.py : repérages
    "N° sécurité sociale": "Social security no.",
    "15 chiffres dont la clé de contrôle est juste, par ex. 1 85 05 78 006 084 91.":
        "15 digits with a valid check key, e.g. 1 85 05 78 006 084 91.",
    "N° IBAN": "IBAN",
    "IBAN dont le contrôle modulo 97 est juste, par ex. FR76 3000 6000 0112 3456 7890 189.":
        "IBAN with a valid modulo 97 check, e.g. FR76 3000 6000 0112 3456 7890 189.",
    "N° carte bancaire": "Bank card no.",
    "16 chiffres commençant par 3 à 6, validés par la formule de Luhn.":
        "16 digits starting with 3 to 6, validated by the Luhn formula.",
    "N° passeport": "Passport no.",
    "Format français : 2 chiffres, 2 lettres majuscules, 5 chiffres (ex. 12AB34567).":
        "French format: 2 digits, 2 capital letters, 5 digits (e.g. 12AB34567).",
    "Date de naissance": "Date of birth",
    "Une date précédée de « né le », « née », « naissance » ou « DDN ».":
        "A date preceded by “né le”, “née”, “naissance” or “DDN” (French for born / date of birth).",
    "Nom de personne": "Person's name",
    "Prénom de la liste Insee suivi d'un nom (« Jean DUPONT », « DUPONT Jean », « Jean Dupont ») ou « M. / Mme » suivi d'un nom.":
        "First name from the Insee list followed by a surname (“Jean DUPONT”, “DUPONT Jean”, “Jean Dupont”) "
        "or “M. / Mme” followed by a name.",
    "Adresse e-mail": "Email address",
    "Forme nom@domaine.fr.": "Format name@domain.com.",
    "N° téléphone": "Phone no.",
    "Numéro français à 10 chiffres (01 à 09) ou +33.": "French 10-digit number (01 to 09) or +33.",
    "Plaque d'immatriculation": "Licence plate",
    "Format actuel AB-123-CD (tirets ou espaces).": "Current format AB-123-CD (hyphens or spaces).",
    "N° SIREN / SIRET": "SIREN / SIRET no.",
    "Numéro d'entreprise (9 ou 14 chiffres, formule de Luhn), précédé de « SIREN » ou écrit par groupes de 3. Ce n'est pas une donnée personnelle.":
        "French company number (9 or 14 digits, Luhn formula), preceded by “SIREN” or written in groups of 3. "
        "This is not personal data.",
    # ---- packs.py : jeux prêts à l'emploi (titres et descriptions seulement, pas les mots)
    "Ressources humaines": "Human resources",
    "Paie, contrats, carrière, absences, discipline.": "Payroll, contracts, careers, absences, discipline.",
    "Santé": "Health",
    "Données de santé : dossiers médicaux, certificats, handicap.": "Health data: medical records, certificates, disability.",
    "Finance": "Finance",
    "Comptabilité, banque, fiscalité, budgets.": "Accounting, banking, tax, budgets.",
    "Juridique": "Legal",
    "Contrats, litiges, contentieux, conformité.": "Contracts, disputes, litigation, compliance.",
    "Mots de passe et sécurité": "Passwords and security",
    "Identifiants, mots de passe, clés et certificats.": "Logins, passwords, keys and certificates.",
    "Pièces d'identité": "Identity documents",
    "Documents d'état civil et justificatifs personnels.": "Civil status documents and personal proofs.",
    "Direction et stratégie": "Management and strategy",
    "Instances de direction, projets stratégiques, restructurations.":
        "Management bodies, strategic projects, restructurings.",
    # ---- classify.py / jobs.py : classement
    "Données personnelles courantes": "Ordinary personal data",
    "Données financières": "Financial data",
    "Identité et numéros officiels": "Identity and official numbers",
    "Données sensibles (art. 9 RGPD)": "Sensitive data (GDPR art. 9)",
    "Infractions et condamnations (art. 10)": "Offences and convictions (art. 10)",
    "Codes et mots de passe": "Codes and passwords",
    "Courantes": "Ordinary",
    "Financières": "Financial",
    "Identité": "Identity",
    "Sensibles (art. 9)": "Sensitive (art. 9)",
    "Judiciaires (art. 10)": "Criminal (art. 10)",
    "Codes d'accès": "Access codes",
    "Sensibilité": "Sensitivity",
    "Nombre de personnes ayant accès": "Number of people with access",
    "Numéro ou nom de personne": "Number or person's name",
    "Données sensibles (art. 9 ou 10)": "Sensitive data (art. 9 or 10)",
    "Fichier ancien": "Old file",
    "Élevée": "High",
    "Moyenne": "Medium",
    "Faible": "Low",
    # ---- exports (CSV et Excel des résultats)
    "Résultat": "Result",
    "Ligne": "Line",
    "Statut": "Status",
    "Mots-clés trouvés": "Keywords found",
    "Exclu par": "Excluded by",
    "Risque": "Risk",
    "Suivi": "Review",
    "Note": "Note",
    "Détecté": "Detected",
    "Exclu": "Excluded",
    "À traiter": "To do",
    "Vu": "Seen",
    "Faux positif": "False positive",
    # ---- noms créés pour l'utilisateur
    "Mon espace": "My workspace",
    # ---- erreurs renvoyées au navigateur
    "Mode inconnu pour « {term} »": "Unknown mode for “{term}”",
    "Liste inconnue.": "Unknown list.",
    "Aucun mot-clé trouvé dans ce fichier.": "No keywords found in this file.",
    "CSV attendu avec les colonnes : liste;mot;mode;couleur;groupe":
        "Expected a CSV with the columns: liste;mot;mode;couleur;groupe",
    "Classeur Excel illisible.": "Unreadable Excel workbook.",
    "Fichier trop gros (200 Mo maximum).": "File too large (200 MB maximum).",
    "Le fichier est vide.": "The file is empty.",
    "Colonne « {column} » introuvable.": "Column “{column}” not found.",
    "Aucune colonne « Path (resource) » : choisissez la colonne qui contient les chemins.":
        "No “Path (resource)” column: choose the column that contains the paths.",
    "Aucun mot-clé à chercher : cochez au moins un groupe, ou ajoutez des mots-clés dans la page Mots-clés.":
        "No keywords to search for: tick at least one group, or add keywords on the Keywords page.",
    "Cette analyse est déjà en cours.": "This analysis is already running.",
    "Le fichier d'origine n'est plus disponible.": "The original file is no longer available.",
    "Analyse introuvable.": "Analysis not found.",
    "L'export Excel est en préparation, réessayez dans quelques secondes.":
        "The Excel export is being prepared, try again in a few seconds.",
    "La préparation de l'export Excel a échoué.": "Preparing the Excel export failed.",
    "Export Excel pas encore prêt.": "Excel export not ready yet.",
    "L'analyse n'est pas terminée.": "The analysis has not finished.",
    "Un espace « {name} » existe déjà.": "A workspace “{name}” already exists.",
    "Espace à copier introuvable.": "Workspace to copy not found.",
    "Espace introuvable.": "Workspace not found.",
    "Durée invalide.": "Invalid duration.",
    "Durée entre 1 et 50 ans.": "Duration must be between 1 and 50 years.",
    "Impossible de supprimer le dernier espace.": "The last workspace cannot be deleted.",
    "Une analyse de cet espace est en cours : attendez la fin.":
        "An analysis is running in this workspace: wait until it finishes.",
}
