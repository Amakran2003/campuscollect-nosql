"""Parcours HTTP reel, sans dependance Python externe ni suppression de donnees."""
import json
import os
import time
import urllib.request
import uuid

URLS = {name: os.getenv(name.upper() + "_URL", "http://127.0.0.1:" + str(port))
        for name, port in (("catalogue", 18081), ("commande", 18082),
                           ("notification", 18083), ("statistique", 18084))}


def api(service, path, body=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URLS[service] + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def wait_for(check, description, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            print("OK - " + description)
            return result
        time.sleep(0.25)
    raise AssertionError("Delai depasse : " + description)


def main():
    identifier = uuid.uuid4().hex[:12]
    product, order = "p-" + identifier, "c-" + identifier
    api("catalogue", "/produits", dict(produitId=product, nom="Repas demo",
                                      prixCentimes=450, stockDisponible=2))
    wait_for(lambda: any(p["produitId"] == product for p in api("commande", "/produits")),
             "Replique catalogue recue par le service commandes")
    request = dict(commandeId=order, utilisateurId="etudiant-demo",
                   creneauRetrait="2027-01-01T12:30:00Z",
                   lignes=[dict(produitId=product, quantite=2)])
    api("commande", "/commandes", request)
    wait_for(lambda: api("commande", "/commandes/" + order)["statut"] == "EN_PREPARATION",
             "Stock reserve et commande confirmee par evenement")
    current = next(p for p in api("catalogue", "/produits") if p["produitId"] == product)
    api("catalogue", "/produits/" + product,
        dict(versionAttendue=current["version"], prixCentimes=600), "PATCH")
    wait_for(lambda: any(p["produitId"] == product and p["prixCentimes"] == 600
                        for p in api("commande", "/produits")),
             "Nouveau prix propage dans la replique")
    assert api("commande", "/commandes/" + order)["montantTotalCentimes"] == 900
    print("OK - Le prix d'achat reste fige malgre la mise a jour du catalogue")
    api("commande", "/commandes", request)
    rejected = order + "-refus"
    api("commande", "/commandes", dict(request, commandeId=rejected))
    wait_for(lambda: api("commande", "/commandes/" + rejected)["statut"] == "REFUSEE",
             "Seconde commande refusee sans survente")
    api("commande", "/commandes/" + order + "/statut", {"statut": "PRETE"}, "PATCH")
    wait_for(lambda: any(n["commandeId"] == order and n["type"] == "CommandePrete"
                        for n in api("notification", "/notifications")),
             "Notification preparee dans un autre service")
    api("commande", "/commandes/" + order + "/statut", {"statut": "RETIREE"}, "PATCH")
    # La route top 5 peut exclure un produit si la base contient deja beaucoup de ventes.
    # Lire la projection cible via une requete filtree par produit.
    stats = wait_for(lambda: next((s for s in api("statistique", "/statistiques?produitId=" + product)
                                  if s["produitId"] == product), None),
                     "Projection statistique disponible")
    assert (stats["quantiteVendue"], stats["chiffreAffairesCentimes"], stats["nombreCommandes"]) == (2, 900, 1)
    for service in URLS:
        wait_for(lambda service=service: api(service, "/operations")["outboxPending"] == 0,
                 "Outbox vide : " + service)
    print("SUCCES : 2 produits, 900 centimes, 1 commande. Identifiant :", identifier)


if __name__ == "__main__":
    main()
