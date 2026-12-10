# CampusCollect

Mini-rapport du projet NoSQL · Oussama Tarfaoui, Abderrazaq Makran, Chahed Loussayef et Khaled Djait

CampusCollect permet de commander un repas sur le campus et de le récupérer à un créneau choisi. Le catalogue, la commande, la notification et les statistiques ont chacun leur service. Chaque service garde ses documents JSON dans sa propre base SQLite. Redis Streams transporte les événements entre les services.

## Réplication du catalogue

Le service catalogue publie les créations et les modifications de produits. Le service commande maintient une copie locale du produit. Les deux réponses affichent le prix courant de 6 € et le même stock.

![Réponses HTTP du catalogue et de la réplique](captures/replique-catalogue.png)

## Commande et statistiques

Deux repas sont achetés à 4,50 € chacun. La commande conserve ce prix après sa hausse au catalogue. Après le retrait, les statistiques affichent 2 repas, 9 € et 1 commande. Le renvoi de la même demande laisse le stock à 2 repas et les statistiques au même total.

![Sortie de la vérification du parcours et du renvoi de commande](captures/commande-statistiques.png)

## Panne Redis et reprise

Pendant l’arrêt de Redis, le catalogue enregistre le produit et son événement dans la même transaction SQLite. L’événement attend dans l’Outbox. Au redémarrage, il est publié et le service commande crée la réplique. L’Inbox mémorise les événements traités pour éviter de les appliquer deux fois.

![Sortie de la vérification de la panne et de la reprise](captures/reprise-redis.png)

## Vérification de l’API

Les 18 tests passent en local. Le test ajouté vérifie qu’un changement de statut invalide renvoie `400` et laisse la commande retirée et l’Outbox intactes.

[Dépôt Git de CampusCollect](https://github.com/oussamatarfaoui14-dev/campuscollect-nosql)
