# Repérage mots-clés

Interface web qui remplace la macro Excel `HighlightKeywords` (classeur *Macro mots clés.xlsm*).
On dépose un export CSV contenant une colonne de chemins (`Path (resource)`), et l'outil repère les
lignes dont le chemin contient un mot-clé sensible, sauf celles qui contiennent un mot-clé négatif.

## Lancer

En local (reproduit le serveur Hangar : PostgreSQL 17, `/data`, 384 Mo) :

```bash
docker compose -f docker-compose.local.yml up -d --build
```

Ouvrir ensuite http://127.0.0.1:8093 et se connecter avec `admin@example.test` / `dev-admin-password`
(valeurs de dev). Les données locales sont dans `.pgdata/` (base) et `.data/` (fichiers envoyés). Avant 1.8,
l'appli utilisait SQLite : l'ancienne base reste dans `data/`, elle n'est plus lue.

Mise en ligne sur Hangar : voir [DEPLOY.md](DEPLOY.md).

## Connexion et équipe (1.8, `app/auth.py`)

- Chaque personne a un compte (adresse e-mail + mot de passe). Un **administrateur** crée les comptes
  (page Team / Équipe), choisit le rôle, désactive un compte ou donne un nouveau mot de passe provisoire.
- Les **membres** voient tous les espaces et font tout le reste. Seul un administrateur change la clé et les
  réglages Claude, la langue, et gère l'équipe.
- Le premier administrateur est créé au premier démarrage avec `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
- Les mots de passe sont hachés (scrypt). Les sessions passent par un cookie signé valable 14 jours. Changer
  de mot de passe ou désactiver un compte ferme ses autres sessions. Après 10 essais ratés en 15 minutes, la
  connexion est bloquée pour cette adresse IP et pour ce compte.
- Les requêtes qui modifient quelque chose doivent venir de l'interface (en-tête `X-Requested-With`).
- **Accès à Claude (1.9)**, compte par compte : case « Claude » dans la page Team, et case « Accès à Claude »
  à la création (décochée par défaut). Sans cet accès, la personne ne voit ni l'assistant Claude du tableau
  de bord, ni la question en français, ni « Proposer avec Claude », ni « Trier avec Claude », ni la synthèse
  dans le rapport, ni le contexte et les termes masqués des espaces, ni les réglages et le journal de
  Claude. Le serveur refuse aussi ces appels (403), même envoyés à la main. Les résultats déjà appliqués
  (niveaux de dossiers, lignes classées) restent dans les chiffres de tout le monde. Un administrateur sans
  accès garde la page de réglages de Claude (clé, limite, journal), mais ne lance rien. Les comptes qui
  existaient avant la 1.9 gardent l'accès.

## Ce que fait l'interface

| Page | Rôle |
|---|---|
| Tableau de bord | Chiffres clés (dont numéros personnels et fichiers anciens), répartition des lignes, graphiques par mot-clé, groupe, dossier, type de fichier, exclusions ; section **Risque** (sensibilité, score, propriétaires, nombre d'accès, dates, suivi, 10 fichiers les plus à risque) ; **Assistant Claude** ; tableau des lignes filtrable, triable par risque, avec suivi et exclusion de dossier ; **question en français** traduite en filtres par Claude ; boutons **Rapport client…** (Word/PDF) et **Un fichier par propriétaire…** (zip) |
| Nouvelle analyse | Thèmes (groupes) à chercher, cochés par défaut ; dépôt du CSV (`;`, `,` ou tabulation, UTF-8 ou Windows-1252). Si la colonne Path manque, l'outil demande laquelle utiliser. Les colonnes propriétaire / accès / date sont devinées |
| Mots-clés | **Jeux prêts à l'emploi** (RH, santé, finance, juridique, mots de passe, pièces d'identité, direction) ; **numéros et noms de personnes** (n° sécu, IBAN, carte, SIREN/SIRET, passeport, date de naissance, plaque, e-mail, téléphone, nom de personne) ; **variantes** (pluriels, mots collés, abréviations) ; **classement** (sensibilité et catégorie RGPD par mot et par repérage, réglage par groupe, classement automatique) et **poids du score de risque** ; listes positives, négatives et **dossiers exclus** ; mode, groupe, couleur, ordre ; test d'un chemin en direct ; import/export CSV, import du classeur `.xlsm` |
| Comparer | Deux analyses : lignes sensibles nouvelles / disparues, évolution par mot-clé et par sensibilité |
| Historique | Analyses passées de l'espace, suppression |
| Espaces (menu en haut à droite) | Un espace par client : mots-clés, analyses, suivi, durée « fichier ancien » et contexte Claude séparés. Création (macro / copie / vide + jeux), renommage, suppression |
| Configuration | Clé API Claude, modèle, effort, limite de dépense par jour, contexte de l'organisation, journal des appels et coûts |
| Aide | Mode d'emploi pour l'utilisateur |

Chaque graphique a une infobulle au survol et un lien « Tableau » (mêmes chiffres en clair).

Exports : **Excel coloré** (fichier complet, lignes colorées comme avec la macro, plus Statut / Mots-clés
trouvés / Exclu par / Sensibilité / Risque), préparé en fond après l'analyse ; **CSV** des lignes filtrées
(avec suivi et note).

### Assistant Claude

| Action | Envoyé à Anthropic | Ce que l'appli calcule ensuite |
|---|---|---|
| Suggérer des mots-clés | ≤ 1 500 noms de dossiers/fichiers (sans extension) des lignes **non détectées**, avec leur fréquence, + les listes | Lignes en plus que chaque mot attraperait, avec de vrais exemples |
| Repérer les faux positifs | ≤ 12 chemins tirés au hasard par mot-clé + lignes marquées « faux positif » (et leur note) + les listes | Lignes retirées par chaque correction, avec exemples |
| Évaluer la sensibilité | Dossiers (3 niveaux) contenant des lignes détectées, nombre de lignes, 3 mots-clés principaux ; envois de 200 | Niveau copié sur les lignes, score de risque, export Excel refait |
| Rédiger la synthèse | Chiffres du tableau de bord seulement (option : noms des 10 dossiers les plus touchés) | — |

Jamais envoyé : propriétaires, droits, dates, autres colonnes. Rien n'est appliqué sans clic. Chaque action
montre un aperçu de l'envoi et un coût estimé ; une limite de dépense par jour bloque les excès (2 $ par défaut).

Appels : SDK `anthropic` (Python), streaming, sorties structurées (`output_config.format`), modèle par défaut
`claude-opus-5-5` (Sonnet 5.5 et Haiku 5.5 au choix), et pour Opus/Sonnet `fallbacks: "default"` (beta
`server-side-fallback-2026-07-01`) : si Claude refuse pour raison de sécurité, l'API relance sur un modèle de
repli. La clé est stockée chiffrée dans la base (table `settings`), jamais renvoyée au navigateur.

### Livrables (fabriqués sur le serveur, rien n'est envoyé à Claude)
- **Rapport client** Word ou PDF : chiffres clés, plan d'action déduit des chiffres, graphiques, numéros personnels, propriétaires les plus exposés, fichiers les plus à risque, méthode ; synthèse Claude si elle a été rédigée.
- **Un fichier par propriétaire** : zip avec un Excel (ou CSV) par propriétaire classé par risque, `_Sommaire.xlsx` et un message type. Faux positifs écartés par défaut ; filtre en cours facultatif.

### Numéros, noms de personnes et fichiers anciens
- Repérages dans `app/detect.py`. Les numéros sont validés par clé quand ils en ont une : NIR (clé 97), IBAN (modulo 97), carte et SIREN/SIRET (Luhn ; les horodatages type `20240314153012` sont écartés). Le **nom de personne** s'appuie sur `app/prenoms.txt` (prénoms donnés au moins 2 000 fois depuis 1900, fichier Insee, moins une liste de prénoms qui sont aussi des mots courants : Rose, France, Marine…) : « Jean DUPONT », « DUPONT Jean », « Jean Dupont », « Mme Durand ».
- Activés par espace : n° sécu, IBAN, carte, passeport et nom de personne par défaut pour un nouvel espace ; aucun pour « Mon espace » (rien ne change sans votre accord). Le SIREN/SIRET n'est pas compté comme donnée personnelle.
- Le cadre « Tester un chemin » interroge le serveur : mêmes règles que l'analyse, sans copie JavaScript à tenir à jour.
- « Ancien » = non modifié depuis plus de N ans (5 par défaut, réglable par espace, sans relancer l'analyse).

### Claude : classement et coûts (1.6)
- **Classer les mots-clés** (bouton « Proposer avec Claude » de Mots-clés) : seuls les mots sans classement et leur groupe sont envoyés ; les propositions remplissent la page, à vérifier puis enregistrer.
- **Trier les mots à ajouter** (fenêtre « Mots à ajouter ») : le mot, son nombre et le *nom* de 2 fichiers d'exemple. Les mots à écarter sont grisés en bas de liste.
- **Classer les lignes ambiguës** (assistant du tableau de bord) : lignes détectées sans sensibilité, ou trouvées seulement par un nom de personne, chaque chemin une fois, les plus exposées d'abord (200 à 5 000). Les lignes validées vont dans la table `line_levels` (par espace et par chemin) : elles comptent avant le niveau du dossier et celui des mots-clés, et restent valables pour les analyses suivantes. Bouton pour retirer les classements validés.
- **Mise en cache** : les consignes communes à plusieurs envois (sensibilité des dossiers, lignes) sont mises en cache (`cache_control`) ; les relectures coûtent 0,05 fois le prix normal sur Opus 5.5 et Sonnet 5.5. Le coût affiché en tient compte.
- **Mode économique** (sensibilité des dossiers, lignes) : envoi en lot différé (Message Batches), moitié prix, réponse en quelques minutes (24 h au plus). Le n° du lot est gardé dans `ai_runs.batch` : au redémarrage du serveur, l'attente reprend ; les autres actions interrompues sont marquées en échec au lieu de rester bloquées.

### Termes masqués avant l'envoi à Claude (`app/mask.py`)
- Liste commune (Configuration) + liste par espace (page Espaces), plus une option pour masquer aussi les noms de personnes et numéros repérés.
- Chaque terme est remplacé par un repère `[[T1]]`, `[[T2]]`… dans **tout** ce qui part : consignes, contexte, chemins, noms de dossiers, mots-clés, question. La recherche ignore majuscules, accents et séparateurs. Chaque forme rencontrée garde son propre repère, ce qui permet de la remettre exactement en clair.
- Toutes les actions passent par une seule fonction d'envoi (`ai._ask`), qui masque l'envoi et remet la réponse en clair sur le serveur : dossiers, chemins et mots-clés cités par Claude retrouvent leur vrai nom. L'aperçu avant envoi montre le texte déjà masqué.

### Question en français
Envoie seulement la question, les mots-clés/groupes et le nom des colonnes (effort « faible »). Le nom de propriétaire cité est cherché sur le serveur.

### Classement et score de risque (`app/classify.py`)

- Chaque mot positif a une **sensibilité** (faible, moyenne, élevée) et une **catégorie RGPD** (courantes, financières, identité, sensibles art. 9, judiciaires art. 10, codes d'accès) ; chaque repérage aussi (valeurs par défaut modifiables par espace). Les jeux de mots-clés arrivent classés ; « Classer automatiquement » propose un classement aux autres mots d'après les jeux.
- Une ligne prend la sensibilité **la plus élevée** des mots trouvés, sauf si son dossier a un niveau fixé (Claude ou à la main), et **toutes** leurs catégories.
- Score = somme de points, ramenée sur 100 : sensibilité (élevée 1, moyenne 0,6, faible 0,3, non évaluée 0,5) × 45, accès (ln(1 + personnes) / ln(1 + maximum), 0,5 si inconnu) × 30, numéro ou nom de personne × 10, données sensibles art. 9/10 × 10, fichier ancien × 5. Poids réglables par espace ; le détail s'affiche au survol du score.
- Le classement se refait sur les lignes stockées, sans relire le fichier : changer un niveau, une catégorie, un poids ou la durée « ancien » s'applique sans relancer (une empreinte des réglages est gardée avec l'analyse ; recalcul à l'ouverture si elle ne correspond plus).

### Propositions locales (`app/suggest.py`, rien n'est envoyé à Claude)

- **Mots à ajouter** : mots du nom des fichiers non détectés rangés dans des dossiers qui contiennent des fichiers détectés (dossier direct, au moins 20 % de ses fichiers détectés) ; seuls les mots du nom de fichier comptent ; présents au moins 3 fois, et au moins aussi fréquents là qu'ailleurs ; mots déjà couverts et mots vides (document, copie, mois…) écartés. Le fichier d'origine est relu deux fois.
- **Exclusions proposées** : mots présents dans au moins 2 lignes « Faux positif » et rares dans les autres lignes détectées (60 % au moins de faux positifs), plus les dossiers dont au moins 80 % des lignes détectées (et 3 au moins) sont des faux positifs.

### Suivi des lignes

À traiter / Vu / Faux positif + note, **par chemin** (table `reviews`) : il se retrouve dans les analyses
suivantes du même partage.

## Règles de détection

- Majuscules toujours ignorées, accents ignorés si l'option est cochée (c'est le cas par défaut).
- Les séparateurs `/ \ _ - .` valent un espace.
- Trois modes par mot :
  - **Début de mot** : équivalent de l'espace placé devant le mot dans la macro ;
  - **Mot entier** ;
  - **N'importe où**.
- **Variantes** (option par espace, activée pour les nouveaux espaces) : pluriel en mode « mot entier » (s, x, es) ; mot collé qui commence après une majuscule (« BulletinPaie »), un chiffre (« 2024paie ») ou un autre mot-clé (« bulletinpaie ») ; abréviations courantes (liste `ABBREVIATIONS` de `app/engine.py` : bull., CV, NDF, mdp, CDI…). Changer l'option demande de relancer l'analyse.
- Un mot négatif exclut la ligne, même si elle contient aussi un mot positif.
- Un dossier exclu (liste « dossiers ») exclut tout ce qui est dedans, sous-dossiers compris, si la ligne aurait été détectée.
- Le premier mot positif de la liste qui est trouvé donne la couleur et le groupe de la ligne. Tous les mots trouvés sont listés.

## Langue (`app/i18n.py`, 1.7)

Anglais par défaut, français au choix dans Configuration (réglage `lang` de la table `settings`, pour tout le
serveur). Les textes sont écrits en français dans le code et passent par `t("…")` (navigateur) ou `tr("…")`
(serveur) ; les traductions anglaises sont dans `app/static/i18n/en-*.js` et `app/locales/en_*.py`. Un texte
sans traduction s'affiche en français. Ajouter un texte = l'écrire dans `t()`/`tr()` et ajouter sa traduction :
`tests/test_i18n.py` signale tout oubli. Variable `DEFAULT_LANG=fr` pour démarrer en français une base neuve
(utilisée par les tests).

## Technique

FastAPI + PostgreSQL (psycopg 3, réservoir de connexions), interface HTML/JS sans build (`app/static/`).
Configuration par variables d'environnement uniquement (`app/config.py`, liste dans DEPLOY.md).

- **Base** (`app/db.py`) : le code écrit ses requêtes avec des `?`, traduits pour psycopg. Les gros
  résultats (exports, Excel) sont lus au fil de l'eau avec un curseur côté serveur. Les migrations ont lieu
  au démarrage ; elles ne font qu'ajouter (`CREATE … IF NOT EXISTS`, liste `ADDED_COLUMNS`) et se rejouent
  sans risque.
- **Analyse** (`app/jobs.py`) : travail de fond, un à la fois. Les statistiques du tableau de bord sont
  calculées pendant l'analyse et stockées. À l'arrêt du conteneur (SIGTERM), l'analyse en cours s'arrête au
  lot suivant et reprend au démarrage.
- **Stockage** : seules les lignes détectées ou exclues sont gardées. Le contenu complet des lignes est relu
  dans le fichier d'origine (`/data/fichiers/<id>.csv`) pour les exports. Ce fichier est écrit sous un nom
  provisoire, puis renommé.
- **Filtres** : traduits en SQL avec `LIMIT/OFFSET`.
- **Moteur** (`app/engine.py`) : repliage minuscules/accents, préfiltre, puis règles de mot. Le test de
  chemin de la page Mots-clés passe par le serveur.
- `/health` : 200 si la base répond, 503 sinon, sans connexion. Les logs ne gardent pas le journal des
  requêtes (pas d'adresse IP).

### Temps mesurés (200 000 lignes, 21 Mo, serveur de dev 2 processeurs)

| | 1.0.0 | 1.1.0 |
|---|---|---|
| Analyse | 19,5 s, interface bloquée | 10,7 s en fond, interface utilisable |
| Ouvrir le tableau de bord | 4,1 s | 4 ms |
| Page / filtre des lignes | 0,8 à 1,7 s | 20 à 125 ms |
| Export Excel | 2 min 03 à chaque clic | prêt 38 s après l'analyse, téléchargement immédiat |

En 1.2.0, à charge du serveur égale, l'analyse prend le même temps qu'en 1.1.0 (≈ 25 s quand le serveur est
chargé, contre 10,7 s au calme) ; la section Risque est préparée en fond et mise en cache (15 à 300 ms).
| Base de données pour cette analyse | ~55 Mo | 32 Mo |

Tests (moteur, API, connexion, assistant Claude avec réponses simulées). Il leur faut une base PostgreSQL
jetable, dont le schéma est effacé au départ :

```bash
docker network create kf-test
docker run -d --name kf-test-pg --network kf-test -e POSTGRES_USER=kf -e POSTGRES_PASSWORD=kf -e POSTGRES_DB=kf_test postgres:17
docker build -t keyword-finder:local . && docker run --rm --network kf-test -u 0 \
  -e TEST_DATABASE_URL=postgresql://kf:kf@kf-test-pg:5432/kf_test -v $PWD/tests:/srv/tests:ro keyword-finder:local \
  sh -c "pip install -q pytest==8.3.4 httpx==0.28.1 && python -m pytest -q tests"
```

Parcours navigateur complet (`tests/e2e/`) : une instance de test sur le port 8099 avec un **faux serveur
Anthropic** (`mock_anthropic.py`, répond en SSE comme `/v1/messages`) pour tester toute la chaîne Claude sans
clé ni envoi réel, puis Playwright (`e2e.py`, 25 vérifications). Les deux scripts attendent leurs fichiers dans
`/s` (voir l'en-tête de `e2e.py`).

Un fichier d'essai se trouve dans `docs/exemple/export-exemple.csv` (600 lignes fictives).
