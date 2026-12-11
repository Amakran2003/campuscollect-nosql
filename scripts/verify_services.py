"""Parcours HTTP reel, sans dependance Python externe ni suppression de donnees."""
import json
import os
import time
import urllib.request
import uuid

URLS = {name: os.getenv(name.upper() + "_URL", "http://127.0.0.1:" + str(port))
        for name, port in (("catalogue", 18081), ("commande", 18082),
                           ("notification", 18083), ("statistique", 18084))}


def api(service, path, body=None, method=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(URLS[service] + path, data=data,
        headers=headers, method=method)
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
    student = api("commande", "/auth/token", {"utilisateurId": "etudiant-demo", "motDePasse": "etudiant"})["token"]
    seller = api("catalogue", "/auth/token", {"utilisateurId": "vendeur-demo", "motDePasse": "vendeur"})["token"]
    order_path = "/commandes/" + order
    stats_path = "/statistiques?produitId=" + product
    api("catalogue", "/produits", dict(produitId=product, nom="Repas demo",
                                      prixCentimes=450, stockDisponible=4), token=seller)
    wait_for(lambda: any(p["produitId"] == product for p in api("commande", "/produits")),
             "Replique catalogue recue par le service commandes")
    request = dict(commandeId=order, utilisateurId="etudiant-demo",
                   creneauRetrait="2027-01-01T12:30:00Z",
                   lignes=[dict(produitId=product, quantite=2)])
    api("commande", "/commandes", request, token=student)
    wait_for(lambda: api("commande", order_path)["statut"] == "EN_PREPARATION",
             "Stock reserve et commande confirmee par evenement")
    current = next(p for p in api("catalogue", "/produits") if p["produitId"] == product)
    assert current["stockDisponible"] == 2
    api("catalogue", "/produits/" + product,
        dict(versionAttendue=current["version"], prixCentimes=600), "PATCH", seller)
    wait_for(lambda: any(p["produitId"] == product and p["prixCentimes"] == 600
                        for p in api("commande", "/produits")),
             "Nouveau prix propage dans la replique")
    assert api("commande", order_path)["montantTotalCentimes"] == 900
    print("OK - Le prix d'achat reste fige malgre la mise a jour du catalogue")
    rejected = order + "-refus"
    api("commande", "/commandes", dict(request, commandeId=rejected,
                                      lignes=[dict(produitId=product, quantite=3)]), token=student)
    wait_for(lambda: api("commande", "/commandes/" + rejected)["statut"] == "REFUSEE",
             "Seconde commande refusee sans survente")
    api("commande", order_path + "/statut", {"statut": "PRETE"}, "PATCH", seller)
    wait_for(lambda: any(n["commandeId"] == order and n["type"] == "CommandePrete"
                        for n in api("notification", "/notifications")),
             "Notification preparee dans un autre service")
    withdrawn = api("commande", order_path + "/statut", {"statut": "RETIREE"}, "PATCH", seller)
    # La route top 5 peut exclure un produit si la base contient deja beaucoup de ventes.
    # Lire la projection cible via une requete filtree par produit.
    stats = wait_for(lambda: next((s for s in api("statistique", stats_path)
                                  if s["produitId"] == product), None),
                     "Projection statistique disponible")
    assert (stats["quantiteVendue"], stats["chiffreAffairesCentimes"], stats["nombreCommandes"]) == (2, 900, 1)

    replayed = api("commande", "/commandes", request, token=student)
    assert replayed == withdrawn
    for service in URLS:
        wait_for(lambda service=service: api(service, "/operations")["outboxPending"] == 0,
                 "Outbox vide : " + service)
    current = next(p for p in api("catalogue", "/produits") if p["produitId"] == product)
    assert current["stockDisponible"] == 2
    assert api("statistique", stats_path) == [stats]
    print("OK - Commande renvoyee : stock et statistiques inchanges")
    print("SUCCES : 2 produits, 900 centimes, 1 commande. Identifiant :", identifier)


if __name__ == "__main__":
    main()
