# Bilan de verification du 10 decembre 2026

Verification locale sur Docker Desktop, Redis 7.4 et Python 3.12 en conteneur.
Ce bilan rapporte les executions locales, pas un resultat GitHub Actions.

## Resultats

- 17 tests executes avec RUN_REDIS_TESTS=1 : tous reussis, aucun ignore.
- Parcours HTTP entre quatre processus independants : reussi.
- Changement de prix catalogue : nouvelle replique a 600 centimes, achat conserve a 450.
- Reservation de deux unites : stock epuise, seconde commande refusee.
- Notification CommandePrete creee dans le service destinataire.
- Projection : 2 unites, 900 centimes, 1 commande.
- Outbox sans evenement en attente a la fin du parcours.
- Redis temporairement arrete : agregat et evenement enregistres localement.
- Redis redemarre : evenement publie et replique creee.
- Panne apres commit avant XACK : un pending Redis repris et un seul effet local.

Les scripts generent leurs propres identifiants : ces preuves sont
reproductibles sans supprimer les donnees des autres executions.

## Couverture des consignes connues

| Demande | Livraison |
| --- | --- |
| Equipe et descriptif | README |
| Services et commandes JSON | docs/services-commandes.json et docs/contrats-services-v2.json |
| Agregats JSON | docs/agregats-services.json et contrats v2 |
| Evenements et repliques | docs/evenements-replication.json et services/domain.py |
| Projection et requete | docs/projection-nouveau-service.json et API statistiques |
| Stocker agregats et evenements Redis | scripts/demo_redis.py, conserve pour l'etape 7 |
| Programmer les services | services/, Dockerfile, compose.services.yaml |
| Transactional Outbox | services/store.py et services/messaging.py |
| Pannes et doublons | tests/ et scripts/verify_outage.py |

L'invitation du professeur a ete declaree effectuee par l'equipe;
son acceptation n'est pas verifiee par ces tests.
La nouvelle version du Word, si elle comporte d'autres exigences,
doit encore etre comparee a ce bilan.

## Ce qui reste hors perimetre

Pas de paiement, d'annulation, d'envoi reel de mail ou d'interface graphique.
Pas de haute disponibilite ni de verification d'une perte totale de volumes.
Le devoir 08b+ base sur Spring et Redis Lists est distinct de ce projet.
La version executable utilise SQLite localement; elle ne pretend pas
implementer PostgreSQL ou MongoDB. Voir docs/services.md pour les garanties.
