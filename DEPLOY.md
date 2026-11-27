# Déployer Keyword finder sur Hangar

Keyword finder tourne dans un seul conteneur (FastAPI, port 8080). Il utilise une base PostgreSQL dédiée et
garde les fichiers envoyés dans `/data`. L'image est publiée sur `ghcr.io/jpiperault/keyword-finder` par
l'Action GitHub à chaque tag `vX.Y.Z`.

## 1. Première publication de l'image

```bash
git tag v1.8.0 && git push origin v1.8.0
```

Attendre la fin de l'Action « docker » dans l'onglet Actions du dépôt. Ensuite, sur GitHub, aller dans
**Packages → keyword-finder → Package settings → Change visibility**. Choisir **Public** : Hangar
télécharge l'image sans identifiant.

## 2. Nouvelle application dans Hangar

| Champ | Valeur |
|---|---|
| Type | Appli web |
| Nom | keyword-finder |
| Identifiant | keyword-finder |
| Adresse | Sous-domaine `keyword-finder` (https://keyword-finder.piperault.fr/) |
| Source | Image Docker `ghcr.io/jpiperault/keyword-finder` |
| Version | tag publié, par exemple `1.8.0` |
| Port interne | 8080 |
| Adresse de santé | `/health` |
| RAM max (Mo) | 384 |
| Base PostgreSQL | oui |

## 3. Variables d'environnement

| Clé | Obligatoire | Rôle | Comment l'obtenir |
|---|---|---|---|
| `DATABASE_URL` | oui | Base PostgreSQL | Fournie par Hangar, rien à saisir |
| `SESSION_SECRET` | oui | Signe les cookies de connexion et chiffre la clé Claude enregistrée en base | `openssl rand -hex 32` (64 caractères). À garder dans le gestionnaire de mots de passe. Si on le change, tout le monde doit se reconnecter et la clé Claude doit être ressaisie |
| `ADMIN_EMAIL` | oui | Adresse du premier administrateur | Votre adresse |
| `ADMIN_PASSWORD` | au 1er démarrage | Mot de passe de ce premier administrateur, utilisé seulement tant qu'aucun administrateur n'existe | `openssl rand -base64 18`, ou un mot de passe d'au moins 10 caractères. À changer ensuite dans « My account » ; la variable peut alors être retirée |
| `APP_TIMEZONE` | non | Fuseau des dates affichées (défaut `Europe/Paris`) | — |
| `DEFAULT_LANG` | non | Langue d'une base neuve, `en` (défaut) ou `fr`. Ensuite, la langue se change dans Settings | — |

Si une variable obligatoire manque, le conteneur s'arrête au démarrage avec un message
`ERREUR DE CONFIGURATION : …` dans les logs, et Hangar garde la version précédente.

La clé API Claude ne se met pas en variable. Elle se saisit dans **Settings**, par un administrateur. Elle est
gardée chiffrée en base.

## 4. Après le premier déploiement

1. Ouvrir https://keyword-finder.piperault.fr/ et se connecter avec `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
2. **My account** : changer le mot de passe.
3. **Team** : créer les comptes de l'équipe, avec un mot de passe provisoire à transmettre par un autre
   moyen. Chaque personne le change ensuite dans « My account ». Cocher **Claude access** pour les
   personnes qui peuvent utiliser Claude (décoché par défaut ; modifiable ensuite dans la colonne Claude).
4. **Settings** : choisir la langue, saisir la clé Claude et la limite de dépense par jour.

## 5. Mise à jour

```bash
git tag v1.8.1 && git push --tags
```

Attendre la fin de l'Action GitHub. Ensuite, dans Hangar, bloc **Version**, saisir `1.8.1` puis
**Déployer**. Si `/health` ne répond pas en moins de 90 s, Hangar remet la version précédente.

Les migrations de la base se font au démarrage. Elles ne font qu'ajouter des tables et des colonnes, et
peuvent être rejouées sans risque.

## 6. Sauvegardes et restauration

Hangar sauvegarde chaque nuit la base (`pg_dump`) et `/data`.

| Où | Contenu | S'il manque |
|---|---|---|
| Base PostgreSQL | Comptes, espaces, mots-clés, analyses (lignes trouvées, scores), suivi, classements, réglages, journal des appels à Claude, clé Claude chiffrée | Tout est perdu : restaurer la sauvegarde |
| `/data/fichiers/<n>.csv` | Fichier CSV d'origine de chaque analyse, relu pour l'export, le rapport et les relances | Le tableau de bord reste lisible. Les exports et les relances de cette analyse ne marchent plus : renvoyer le fichier |
| `/data/fichiers/<n>.xlsx` | Export Excel coloré | Se refait : relancer l'analyse |

Pendant une sauvegarde, une analyse en cours peut laisser un fichier `*.part` dans `/data/fichiers`. Il est
ignoré, puis remplacé au calcul suivant. Après une restauration, les analyses ou les exports Excel qui étaient
en cours repartent tout seuls au démarrage.

## 7. Limites à connaître

- Un fichier CSV envoyé fait **95 Mo au maximum**, à cause de la limite Cloudflare de 100 Mo par requête.
  C'est environ 1 million de lignes.
- 384 Mo de mémoire suffisent : pic de 252 Mo mesuré sur 200 000 lignes, export Excel et rapports compris.
- Les logs ne contiennent ni adresse IP ni mot de passe (pas de journal des requêtes).

## 8. Tester en local comme sur le serveur

```bash
docker compose -f docker-compose.local.yml up -d --build
```

Ouvrir http://127.0.0.1:8093 (le port 8080 du serveur de dev est déjà pris). Le compte est
`admin@example.test` / `dev-admin-password`. Ces valeurs servent uniquement au test local.
