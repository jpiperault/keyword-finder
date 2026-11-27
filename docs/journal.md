# Journal

## 1.9.0 — 2026-11-27 — Claude activable par compte
- Page Team : case **Claude** par compte, et case « Accès à Claude » à la création d'un compte (décochée par défaut). Le changement prend effet tout de suite, sans reconnexion.
- Sans accès : tout ce qui touche à Claude disparaît de l'interface (assistant, question en français, boutons « ✦ », synthèse dans le rapport, contexte et termes masqués des espaces, réglages et journal). Configuration ne montre plus que la langue. Le serveur refuse les appels correspondants (403).
- Un administrateur garde toujours la gestion de la clé, de la limite et du journal, même sans accès pour lui-même.
- Base : colonne `users.claude` (ajout ; les comptes existants gardent l'accès).
- Correctif d'affichage : l'attribut `hidden` l'emporte désormais sur les styles `.row` et des boutons.
- Tests : 36 pytest (dont `tests/test_v19.py`) ; navigateur `tests/e2e/e2e19.py` (compte sans Claude, puis activé), `e2e18.py` ajusté.

## 1.8.0 — 2026-11-26 — version Hangar
- **PostgreSQL** à la place de SQLite (base dédiée fournie par Hangar). Migrations au démarrage, uniquement des ajouts, rejouables. Les anciennes données SQLite ne sont pas reprises (départ à vide, choix de l'utilisateur).
- **Connexion obligatoire et équipe** : comptes administrateur / membre, page Team (Équipe), page My account (changer son mot de passe, se déconnecter). Les réglages Claude et la langue sont réservés à l'administrateur.
- La **clé Claude** est chiffrée en base (clé tirée de `SESSION_SECRET`).
- Configuration par variables d'environnement (`DATABASE_URL`, `SESSION_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`) : le démarrage s'arrête avec un message clair si l'une manque.
- `/health` vérifie la base (503 si elle ne répond pas). Port 8080, utilisateur 10001, image en deux étapes, arrêt propre en moins de 10 s (une analyse interrompue reprend au démarrage), plus de journal des requêtes.
- Fichier envoyé : 95 Mo au plus (limite Cloudflare).
- `DEPLOY.md`, `.github/workflows/docker.yml` (image `ghcr.io/jpiperault/keyword-finder:X.Y.Z` sur tag `vX.Y.Z`), `docker-compose.local.yml` avec PostgreSQL 17.
- Tests : 34 pytest sur PostgreSQL (dont `tests/test_v18.py`) ; navigateur : 5 parcours en français, `e2e17.py` en anglais, `e2e18.py` (connexion, équipe, membre).

## 1.7.0 — 2026-11-26 — version anglaise (par défaut)
- **Anglais par défaut**, français au choix : carte « Langue / Language » en haut de Configuration. Le choix vaut pour toute l'appli (interface, aide, messages d'erreur, rapport Word/PDF, exports Excel/CSV, zip par propriétaire, réponses de Claude).
- Les consignes envoyées à Claude restent en français ; en anglais, une phrase fixe lui demande de rédiger ses réponses en anglais (le cache des consignes n'est pas cassé).
- Ce qui reste en français : les mots-clés et jeux de mots-clés (ils cherchent des chemins français), les noms de groupes, l'export/import CSV des listes de mots-clés (format relu à l'import), les textes déjà enregistrés (anciennes réponses de Claude, notes).
- Tests : 30 pytest (dont `tests/test_i18n.py` : chaque texte a sa traduction, sans doublon contradictoire) ; navigateur en français 5 parcours, en anglais `tests/e2e/e2e17.py` (8 vérifications).

## 1.6.0 — 2026-11-25 — Claude : classement et coûts
- **Classer les mots-clés** avec Claude (mots sans classement seulement).
- **Trier les mots à ajouter** avec Claude (codes et noms de projets écartés, groupe proposé).
- **Classer les lignes ambiguës** : propositions à valider ligne par ligne ; classement gardé par chemin dans l'espace (table `line_levels`), prioritaire sur le dossier et les mots-clés.
- **Coûts** : consignes communes mises en cache ; mode économique en lot différé (-50 %) pour la sensibilité des dossiers et les lignes, avec reprise après redémarrage ; coût calculé avec les lectures du cache.
- Correctif : une action Claude interrompue par un redémarrage ne reste plus « en cours » indéfiniment.
- Tests : 27 pytest ; navigateur 25 + 26 + 17 + 4 + 6 (`tests/e2e/e2e16.py`).

## 1.5.0 — 2026-11-25 — termes masqués avant l'envoi à Claude
- Liste « Termes à ne jamais envoyer à Claude » dans Configuration (tous les espaces) et dans chaque espace ; option pour masquer aussi les noms de personnes et numéros repérés.
- Remplacement par `[[T1]]`, `[[T2]]`… dans tout ce qui part, réponse remise en clair sur le serveur ; aperçu de l'envoi déjà masqué.
- Base : colonne `spaces.mask_terms` (ajout, schéma inchangé).
- Tests : 24 pytest ; navigateur 25 + 26 + 17 + 4 (`tests/e2e/e2e15.py`).

## 1.4.0 — 2026-11-25 — détection et classement en local
- **Variantes des mots-clés** (option par espace) : pluriels, mots collés (« BulletinPaie », « paie2024 »), abréviations (« bull. », « CV », « NDF »…). Désactivées dans « Mon espace », activées pour les nouveaux espaces.
- **Nouveaux repérages** : nom de personne (prénoms Insee), SIREN/SIRET, passeport, date de naissance, plaque d'immatriculation.
- **Classement** : sensibilité et catégorie RGPD par mot-clé et par repérage, réglage par groupe, classement automatique d'après les jeux ; carte « Catégories RGPD », filtre par catégorie, catégories sur les lignes, dans le rapport et dans les fichiers par propriétaire.
- **Score de risque** à 5 critères pondérés (réglables par espace), détail au survol ; appliqué sans relancer l'analyse.
- **Propositions locales** : mots à ajouter (d'après les fichiers voisins non détectés) et exclusions (d'après les faux positifs), ajoutées en un clic.
- Le test d'un chemin passe par le serveur (le moteur JavaScript recopié est supprimé).
- Base : schéma 6 (ajouts seulement). Le score des analyses existantes est recalculé à leur ouverture avec la nouvelle formule.
- Tests : 22 pytest ; navigateur 25/25 (1.2) + 26/26 (1.3) + 18/18 (1.4, `tests/e2e/e2e14.py`).

## 1.3.0 — 2026-11-25 — espaces, livrables, numéros personnels
- **Espaces par client** : mots-clés, analyses, suivi, contexte Claude et durée « ancien » séparés ; sélecteur dans l'en-tête, page Espaces. L'existant est dans « Mon espace ».
- **Rapport client** Word (modifiable) ou PDF, avec plan d'action et graphiques.
- **Un fichier par propriétaire** (zip Excel ou CSV + sommaire + message type).
- **Numéros personnels** dans les noms (n° sécu, IBAN, carte bancaire validés par clé ; e-mail ; téléphone).
- **Jeux de mots-clés** prêts à l'emploi (7 thèmes) ; thèmes décochables avant chaque analyse (gardés à la relance).
- **Fichiers anciens** : carte, indicateur et filtre ; durée réglable depuis le tableau de bord.
- **Question en français** traduite en filtres par Claude ; nouveaux filtres ancien / accès minimum / numéro personnel.
- Base : schéma 5, migration sans perte (vérifiée sur une copie de la base réelle). Sauvegardes : `data/motscles-avant-1.3.0.db` et `/root/motscles-backups/motscles-avant-1.3.0.tgz`.
- Image : + python-docx, reportlab, matplotlib (347 Mo).
- Tests : 16 pytest ; navigateur 25/25 (1.2) + 26/26 (1.3, `tests/e2e/e2e13.py`).

## 1.2.0 — 2026-11-24 — assistant Claude, risque, suivi, comparaison
- **Configuration** : clé API Claude, modèle, effort, limite de dépense par jour, contexte de l'organisation, journal des appels et coûts.
- **Claude**, avec aperçu de l'envoi et estimation du coût avant chaque appel :
  1. suggestions de mots-clés, avec le nombre de lignes en plus calculé sur le fichier ;
  2. faux positifs : verdict par mot-clé et corrections, avec le nombre de lignes retirées ;
  3. sensibilité par dossier, corrigeable à la main ;
  4. synthèse en Markdown.
- **Risque** :
  - colonnes propriétaire, accès et date devinées ou choisies ;
  - score 0-100, tri par risque ;
  - graphiques propriétaires, accès, dates et score ;
  - les 10 fichiers les plus à risque.
- **Suivi des lignes** par chemin (À traiter / Vu / Faux positif + note), marquage en masse du filtre.
- **Dossiers exclus** (bouton « Exclure… » sur une ligne, liste dans Mots-clés).
- **Comparer** deux analyses (nouvelles / disparues, par mot-clé, par sensibilité).
- **Tableau de bord** : graphiques sans bibliothèque (barres, colonnes avec axe, barre segmentée, double série), infobulles, vue tableau de chaque graphique.
- Base : schéma 4. La migration depuis le schéma 3 garde analyses et mots-clés ; une sauvegarde `data/motscles-avant-1.2.0.db` a été faite avant la mise à jour.
- Tests :
  - 12 tests pytest (Claude simulé) ;
  - vérification de la requête réelle du SDK (chemin, en-tête beta, `fallbacks`, format) ;
  - parcours navigateur avec un faux serveur Anthropic (25 vérifications).
- **Aucun appel réel à Claude n'a été fait** : pas de clé sur le serveur de dev.

## 1.1.0 — 2026-11-24 — rapidité
- Analyse en tâche de fond avec barre de progression ; l'interface n'est plus bloquée pendant le calcul.
- Statistiques calculées une fois pendant l'analyse : tableau de bord en 4 ms au lieu de 4 s (200 000 lignes).
- Filtres et pages des lignes en SQL : 20 à 125 ms au lieu de 0,8 à 1,7 s.
- Export Excel préparé en fond juste après l'analyse (xlsxwriter, mode mémoire constante) : téléchargement immédiat au lieu de 2 min.
- Moteur plus rapide (repliage par `str.translate`, règles seulement sur les mots présents) : analyse en 10,7 s au lieu de 19,5 s.
- Stockage allégé :
  - contenu des lignes relu dans le fichier d'origine ;
  - positions de surlignage recalculées à l'affichage ;
  - place rendue au disque à la suppression.
- Test de chemin calculé dans le navigateur (copie JavaScript du moteur, 0 écart sur 1 026 chemins comparés au serveur).
- Réponses compressées, export CSV envoyé au fil de l'eau.
- Migration automatique : les analyses faites en 1.0.0 sont effacées au premier démarrage (les mots-clés sont gardés).

## 1.0.0 — 2026-11-24
- Première version : moteur repris de la macro `HighlightKeywords`, avec des corrections :
  - tous les mots trouvés sont listés ;
  - lecture jusqu'à la fin du fichier ;
  - plus de nom de classeur imposé ;
  - plus de plantage si la colonne ou une liste manque.
- Listes de départ : 51 positifs et 12 négatifs du classeur. Groupes ajoutés : Finance, RH, Direction, Juridique, Identifiants, Confidentiel, Autre.
- Tableau de bord, édition des mots-clés avec test en direct, import `.xlsm`/CSV, exports Excel coloré et CSV, historique.
- Testé : 7 tests pytest, parcours navigateur complet (Playwright), largeur mobile.
