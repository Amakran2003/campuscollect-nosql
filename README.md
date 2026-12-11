# Projet NoSQL - CampusCollect

Version actuelle : quatre services HTTP independants, reservation et annulation
avec restitution de stock, JWT par role, Transactional Outbox, inbox idempotente
et transport Redis Streams.
Le [guide des services](docs/services.md) contient les API, diagrammes,
commandes de demonstration et limites.
Le [bilan de verification](docs/validation.md) relie les consignes aux livrables
et indique les tests effectivement executes.

```bash
docker compose -f compose.services.yaml build catalogue
docker compose -f compose.services.yaml up -d --wait --no-build
python3 scripts/verify_services.py
```

## Equipe

- Etudiant 1 : Oussama Tarfaoui
- Etudiant 2 : Abderrazaq MAKRAN
- Etudiant 3 : Chahed LOUSSAYEF
- Etudiant 4 : Khaled DJAIT

## Idee generale

CampusCollect est une application de click & collect pour un campus universitaire.
Elle permet aux etudiants de commander des repas ou produits disponibles dans
plusieurs points de vente du campus, puis de les recuperer a un creneau donne.

L'application est composee de trois services autonomes qui echangent par
evenements :

- `catalogue-service` : gere les produits, les prix et les stocks disponibles.
- `commande-service` : gere les commandes et leur statut.
- `notification-service` : prepare les messages envoyes aux utilisateurs.

## Objectif NoSQL

Chaque service possede ses propres donnees sous forme d'agregats JSON. Pour
eviter un couplage direct entre services, les changements importants sont
diffuses sous forme d'evenements. Les services recepteurs peuvent alors creer ou
mettre a jour des repliques locales des donnees necessaires a leur autonomie.

## Documents du projet

- `docs/services-commandes.json` : services et commandes associees.
- `docs/agregats-services.json` : agregats principaux de chaque service.
- `docs/evenements-replication.json` : evenements entre services et repliques.
- `docs/projection-nouveau-service.json` : projection vers un nouveau service.
- [Demonstration Redis](docs/redis.md) : commandes, scenario et verification.

## Avancement par etape

### Etape 1 : initier le projet

- Depot Git cree.
- Collaborateur `charroux` invite.
- Description du projet redigee dans ce README.
- Equipe indiquee dans la section `Equipe`.

### Etape 2 : definir les services

Les services et les commandes associees sont definis dans
`docs/services-commandes.json`.

### Etape 3 : definir les agregats

Les agregats principaux de chaque service sont definis dans
`docs/agregats-services.json`.

### Etape 4 : decoupler les services

Les evenements entre services et les repliques locales sont definis dans
`docs/evenements-replication.json`.

Le fichier contient au moins :

- un evenement de creation de replique : `ProduitCree`.
- un evenement de mise a jour de replique : `StockProduitModifie`.

### Etape 6 : projection vers un nouveau service

La projection vers le nouveau `statistique-service` est definie dans
`docs/projection-nouveau-service.json`.

### Etape 7 : stocker les agregats et les evenements dans Redis

Prerequis : Docker Desktop demarre et Python 3. Depuis la racine du depot :

```bash
docker compose up -d --wait
docker compose exec redis redis-cli PING
python3 scripts/demo_redis.py
```

Le script affiche les verifications et un prefixe unique par execution.
Il ne supprime aucune cle existante. Redis conserve les donnees dans un volume.
Le conteneur du projet est independant de celui du cours, sans port hote expose.

Les trois services initiaux sont completes par le service statistique a l'etape 6.
Cette premiere demonstration sequentielle reste disponible pour les etapes
initiales. La version services independants utilise compose.services.yaml
et ajoute l'outbox demandee ensuite par le professeur.

### Complement : services et Outbox

- Chaque service execute sa propre API et possede son volume SQLite.
- Agregat et evenement sont ecrits dans une seule transaction locale.
- Le relais publie vers Redis; les consommateurs dedupliquent via leur inbox.
- Reservation de stock atomique, notifications et projection statistiques.
- Tests de panne et verification HTTP automatises dans GitHub Actions.
- [Architecture et demonstration](docs/services.md).
- Les anciens JSON et scripts de l'etape 7 decrivent le scenario pedagogique
  initial; [les contrats des services](docs/contrats-services-v2.json) decrivent
  la version executable actuelle.

## Depot Git

Le depot distant est disponible sur GitHub :

https://github.com/oussamatarfaoui14-dev/campuscollect-nosql
