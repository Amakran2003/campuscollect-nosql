# Services independants et Transactional Outbox

## Demarrage

Cette version complete la demonstration sequentielle conservee dans docs/redis.md.
Prerequis : Docker Desktop et Python 3. Depuis la racine du depot :

```bash
docker compose -f compose.services.yaml build catalogue
docker compose -f compose.services.yaml up -d --wait --no-build
python3 scripts/verify_services.py
```

Le parcours cree des identifiants uniques a chaque execution et ne supprime
aucune donnee existante. Les quatre services partagent le code de l'image,
mais pas leurs processus ni leurs bases. Aucun service ne lit la base d'un autre.

| Service | API locale | Donnees propres |
| --- | --- | --- |
| catalogue | http://127.0.0.1:18081 | Produits et reservations |
| commande | http://127.0.0.1:18082 | Commandes et repliques produits |
| notification | http://127.0.0.1:18083 | Repliques commandes et notifications |
| statistique | http://127.0.0.1:18084 | Copies des commandes retirees et indicateurs |

Si un port est occupe, definir CATALOGUE_PORT, COMMANDE_PORT,
NOTIFICATION_PORT ou STATISTIQUE_PORT avant le lancement. Pour les scripts
de verification, definir les URL correspondantes, par exemple
CATALOGUE_URL=http://127.0.0.1:19081.

## API et commandes

Toutes les requetes d'ecriture utilisent Content-Type: application/json.
Les ecritures utilisent aussi `Authorization: Bearer <token>`. Les comptes de
demonstration sont `etudiant-demo/etudiant`, `vendeur-demo/vendeur` et
`admin-demo/admin`. En production, definir `JWT_SECRET` et `AUTH_USERS` (JSON).

Le role `vendeur` ou `administrateur` est requis pour modifier le catalogue et
faire avancer une commande. Un `etudiant` peut creer une commande et annuler
ses propres commandes.

Pour obtenir un token de demonstration :

```bash
TOKEN=$(curl -sS http://127.0.0.1:18082/auth/token -H 'Content-Type: application/json' \
  -d '{"utilisateurId":"etudiant-demo","motDePasse":"etudiant"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
VENDEUR_TOKEN=$(curl -sS http://127.0.0.1:18081/auth/token -H 'Content-Type: application/json' \
  -d '{"utilisateurId":"vendeur-demo","motDePasse":"vendeur"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
```
Les exemples ci-dessous utilisent des identifiants fixes : changer ces
identifiants pour refaire manuellement le scenario sans conflit.

```bash
curl -sS http://127.0.0.1:18081/produits -H "Authorization: Bearer $VENDEUR_TOKEN" -H 'Content-Type: application/json' -d '{"produitId":"sandwich-1","nom":"Sandwich poulet","prixCentimes":450,"stockDisponible":10}'
curl -sS http://127.0.0.1:18082/commandes -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"commandeId":"commande-1","utilisateurId":"etudiant-demo","creneauRetrait":"2027-01-01T12:30:00Z","lignes":[{"produitId":"sandwich-1","quantite":2}]}'
curl -sS http://127.0.0.1:18082/commandes/commande-1
curl -sS -X PATCH http://127.0.0.1:18082/commandes/commande-1/statut -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"statut":"ANNULEE"}'
```

POST /commandes renvoie 202 et EN_ATTENTE_STOCK. Attendre EN_PREPARATION
avant les changements de statut suivants :

```bash
curl -sS -X PATCH http://127.0.0.1:18082/commandes/commande-1/statut -H "Authorization: Bearer $VENDEUR_TOKEN" -H 'Content-Type: application/json' -d '{"statut":"PRETE"}'
curl -sS http://127.0.0.1:18083/notifications
curl -sS -X PATCH http://127.0.0.1:18082/commandes/commande-1/statut -H "Authorization: Bearer $VENDEUR_TOKEN" -H 'Content-Type: application/json' -d '{"statut":"RETIREE"}'
curl -sS 'http://127.0.0.1:18084/statistiques?produitId=sandwich-1'
```

La projection est asynchrone : elle peut apparaitre un peu apres la reponse HTTP.
GET /statistiques accepte date=YYYY-MM-DD et produitId; il retourne les cinq
produits les plus vendus parmi les resultats filtres.

PATCH /produits/<id> accepte prixCentimes et/ou stockDisponible, avec
versionAttendue obligatoire. GET /produits du catalogue fournit cette version.
Une version obsolete renvoie 409 pour eviter d'ecraser une reservation recente.
GET /produits du service commande lit uniquement sa replique.

Une commande peut passer a `ANNULEE` avant le retrait, tant qu'elle est en
attente de stock, en preparation ou prete. Le catalogue restitue alors les
quantites reservees dans une transaction atomique, marque la reservation comme
`remboursee` et publie `StockRestitue`. Une seconde livraison est sans effet.

Reenvoyer POST /commandes avec le meme commandeId et le meme contenu
retourne la commande existante sans nouvel effet. Un contenu different renvoie 409.
Les prix sont lus au catalogue au moment de la reservation, jamais imposes
par le client. Les anciennes commandes conservent leur prix d'achat.

## Outbox et inbox

Chaque service dispose d'un fichier SQLite sur son propre volume persistant :

- documents : agregats et repliques JSON;
- outbox : event_id unique, payload, sequence, sent_at;
- inbox : event_id traite et date de traitement;
- dead_letters : message invalide, cause et date.

L'ecriture de l'agregat et l'insertion de son evenement partagent la meme
transaction BEGIN IMMEDIATE. Un echec avant COMMIT annule les deux.
Un relais lit l'outbox dans l'ordre, publie avec XADD, puis renseigne sent_at.
Si Redis est indisponible, l'evenement reste en attente.

Le consommateur utilise un groupe Redis distinct par service. Il modifie
ses donnees, ses eventuels nouveaux evenements et son inbox dans une seule
transaction locale, puis execute XACK. Un doublon eventId est acquitte sans
reappliquer son effet. XAUTOCLAIM reprend les pending de plus de cinq secondes.
Les messages invalides sont conserves en quarantaine avant acquittement.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API commandes
    participant DB as Base commandes
    participant R as Relais outbox
    participant S as Redis Streams
    participant K as Catalogue
    C->>A: POST commande
    A->>DB: BEGIN, commande en attente + evenement outbox, COMMIT
    A-->>C: 202
    R->>DB: Lire evenement non envoye
    R->>S: XADD CommandeDemandee
    R->>DB: Marquer envoye
    S->>K: XREADGROUP
    K->>K: Transaction stock + reservation + inbox + outbox
    K->>S: XACK
    Note over K,S: StockReserve repart via l'outbox du catalogue
```

```mermaid
sequenceDiagram
    participant R as Relais
    participant DB as Outbox
    participant S as Redis
    participant N as Consommateur
    R->>S: XADD evenement E
    Note over R,DB: Panne avant marquage : E reste non envoye
    R->>S: Redemarrage, nouvel XADD avec le meme eventId E
    S->>N: Premiere livraison E
    N->>N: COMMIT effet + inbox E
    Note over N,S: Panne avant XACK : message pending
    S->>N: XAUTOCLAIM puis nouvelle livraison
    N->>N: Inbox contient E : pas de second effet
    N->>S: XACK
```

## Garanties et limites

| Situation | Comportement |
| --- | --- |
| Panne avant commit local | Ni agregat modifie ni nouvel evenement |
| Redis arrete | API peut ecrire; outbox conservee; propagation differee |
| Panne apres publication avant marquage | Nouvelle livraison possible avec le meme eventId |
| Panne apres effet avant XACK | Inbox durable empeche un second effet; reprise pending |
| Deux commandes pour le dernier produit | Transaction catalogue serialise les reservations |
| Changement de prix | Le prix deja reserve reste fige dans la commande |
| Evenement invalide | Quarantaine locale visible dans /operations |

Le transport est au moins une fois sous reserve de la disponibilite et de la
conservation des volumes. L'effet local est deduplique transactionnellement;
cela n'est pas une transaction distribuee ni une garantie universelle
exactement une fois. Le relais peut conserver le verrou SQLite pendant un
appel Redis borne par des timeouts : choix simple adapte a une demonstration,
pas a un service a haut debit.

SQLite a ete choisi pour montrer une vraie transaction locale sans quatre
serveurs SQL supplementaires. Redis fournit le transport NoSQL; la premiere
demonstration conserve aussi les agregats dans Redis pour l'etape 7.
Si PostgreSQL ou Spring Boot sont imposes, une migration reste necessaire.
Ce projet ne remplace pas le devoir 08b+ imposant Redis Lists et le code du prof.

Une seule instance par service est prevue. Pas de paiement,
de mail reel, d'annulation/remboursement, de TLS ou de deploiement Internet.
Les ports sont limites a la machine locale. Les listes et statistiques sont
simples, sans pagination ni index analytique adapte aux grandes bases.
Les volumes ne sont pas des sauvegardes. Une perte du Redis persistant peut
perdre les messages deja marques envoyes : les outbox gardent leur historique,
mais une reconstruction complete exige une procedure de replay supplementaire.
Pas de purge automatique des historiques dans ce rendu.

## Verification et preuves

```bash
docker compose -f compose.services.yaml run --rm --no-deps -e RUN_REDIS_TESTS=1 catalogue python -m unittest discover -s tests -v
python3 scripts/verify_services.py
python3 scripts/verify_outage.py
docker compose -f compose.services.yaml exec redis redis-cli XLEN campuscollect:v2:events
docker compose -f compose.services.yaml exec redis redis-cli XINFO GROUPS campuscollect:v2:events
curl -sS http://127.0.0.1:18081/operations
```

verify_outage.py arrete temporairement uniquement le Redis de cette version,
cree un produit, verifie l'outbox et redemarre Redis dans un bloc finally.
Ne pas le lancer pendant une autre demonstration sur ce meme environnement.
Les tests de panne du relais et du consommateur utilisent des points d'injection
deterministes; un test d'integration verifie aussi de vrais pending et XAUTOCLAIM.
Le workflow GitHub Actions execute ces verifications a chaque push.

Pour arreter sans effacer les volumes :

```bash
docker compose -f compose.services.yaml stop
```
