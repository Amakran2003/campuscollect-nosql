# Etape 7 - Demonstration Redis

## Lancer

Depuis la racine du depot, avec Docker Desktop actif :

```bash
docker compose up -d --wait
docker compose exec redis redis-cli PING
python3 scripts/demo_redis.py
docker compose exec redis redis-cli
```

Le script utilise uniquement Python standard et redis-cli dans le conteneur.
Chaque execution cree un prefixe training:campuscollect:<execution>: affiche
dans le terminal. Remplacer <execution> dans les exemples ci-dessous par cet
identifiant. Aucun FLUSHDB, FLUSHALL ou nettoyage des files du cours.

## Organisation des donnees

| Suffixe apres le prefixe | Type | Proprietaire et usage |
| --- | --- | --- |
| catalogue:produit:prod-001 | String JSON | Produit original du catalogue |
| commande:commande:cmd-001 | String JSON | Commande et prix figes a l'achat |
| commande:replica:prod-001 | String JSON | Copie locale du produit |
| notification:replica:cmd-001 | String JSON | Copie partielle de la commande |
| notification:notification:notif-evt-003 | String JSON | Notification de creation |
| notification:notification:notif-evt-004 | String JSON | Notification de disponibilite |
| evenements | Stream | Journal conserve des cinq messages |
| statistique:replica:cmd-001 | String JSON | Commande retiree copiee localement |
| statistique:produit:2026-10-08:prod-001 | Hash | Quantite, recettes et nombre de commandes |
| statistique:classement:2026-10-08 | Sorted set | Produit classe par quantite vendue |
| statistique:commandes-traitees | Set | Commandes deja projetees |

SET/GET stockent et lisent les JSON complets. Aucun module RedisJSON requis.
HINCRBY cumule les indicateurs en entiers et ZINCRBY met a jour le classement.
XADD conserve un evenement; XRANGE permet de le lire sans le supprimer.

## Scenario

1. Stocker le produit a 450 centimes avec un stock de 25 et une commande de deux produits.
2. Publier ProduitCree, puis StockProduitModifie (stock 23).
3. Le service commande cree sa replique puis fusionne la mise a jour.
4. Publier CommandeCreee puis CommandePrete.
5. Le service notification cree sa replique, la met a jour et prepare deux notifications.
6. Publier CommandeRetiree avec les lignes et la date de retrait.
7. Le service statistique stocke une copie locale, puis transforme ses lignes.
8. Verifier 2 produits vendus, 900 centimes de recettes et 1 commande.

Le nombre de commandes est incremente une seule fois par produit distinct,
meme si plusieurs lignes concernent ce produit. La date du jeu d'exemple est
en UTC. Les statistiques sont limitees aux produits et aux jours.

## Commandes manuelles

Exemple independant d'ecriture et de lecture d'un agregat (dans redis-cli) :

```redis
SET training:campuscollect:manuel:catalogue:produit:prod-001 '{"produitId":"prod-001","nom":"Sandwich poulet","prixCentimes":450,"stockDisponible":25,"version":1}'
GET training:campuscollect:manuel:catalogue:produit:prod-001
XADD training:campuscollect:manuel:evenements * payload '{"evenementId":"evt-manuel-001","nom":"StockProduitModifie","serviceEmetteur":"catalogue-service","serviceRecepteur":"commande-service","agregatId":"prod-001","version":2,"donneesModifiees":["stockDisponible"],"nouvelleValeur":{"produitId":"prod-001","stockDisponible":23}}'
XRANGE training:campuscollect:manuel:evenements - +
```

Ces commandes illustrent le stockage. Publier un message seul ne met pas
automatiquement a jour une replique : le code du consommateur doit le lire
et l'appliquer, comme dans le script.

Apres la demonstration, consulter ses donnees en remplacant <execution> :

```redis
GET training:campuscollect:<execution>:commande:replica:prod-001
GET training:campuscollect:<execution>:notification:replica:cmd-001
XRANGE training:campuscollect:<execution>:evenements - +
HGETALL training:campuscollect:<execution>:statistique:produit:2026-10-08:prod-001
ZRANGE training:campuscollect:<execution>:statistique:classement:2026-10-08 0 4 REV WITHSCORES
SCAN 0 MATCH training:campuscollect:* COUNT 100
```

Continuer SCAN avec le curseur retourne jusqu'a 0.
Le classement doit contenir prod-001 avec le score 2.
Le script verifie aussi qu'une ancienne version n'ecrase pas une replique et
qu'une seconde projection sequentielle ne compte pas deux fois la commande.

Tests d'integration supplementaires, depuis le terminal normal :

```bash
python3 scripts/test_demo_redis.py
```

Ils verifient la creation obligatoire de la replique, la conservation de ses
champs, le rejet d'une version deja appliquee, le regroupement de plusieurs
lignes du meme produit et l'absence de double comptage lors d'une relecture.
Les tests utilisent des prefixes training:campuscollect:test- uniques.

## Limites explicites

Les services sont simules dans un seul processus. Les prefixes representent
leurs proprietes logiques, pas des permissions d'acces. Pas d'envoi reel de mail.
Les messages sont lus dans l'ordre; une version manquante bloque la mise a jour.
La replique permet la lecture locale mais peut etre en retard sur la source.
Le stock 23 est une modification explicite du scenario, pas un mecanisme
complet de reservation concurrente.

La demonstration ne garantit pas l'atomicite entre ecriture source et publication,
ni entre mise a jour des statistiques et marquage de traitement. Une panne au
milieu peut necessiter une reconstruction de la projection. Pour des consommateurs
concurrents, ajouter transactions/scripts atomiques, reprise, groupes de
consommateurs et acquittements. Le controle sequentiel des doublons n'est pas
une garantie de traitement exactement une fois.

Pour arreter le conteneur en conservant le volume :

```bash
docker compose stop
```
