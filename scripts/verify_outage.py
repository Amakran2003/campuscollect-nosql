"""Arrete uniquement le Redis de compose.services.yaml puis verifie la reprise."""
from pathlib import Path
import subprocess
import uuid
from verify_services import api, wait_for

ROOT = Path(__file__).resolve().parents[1]


def compose(*args):
    subprocess.run(["docker", "compose", "-f", "compose.services.yaml", *args],
                   cwd=ROOT, check=True, timeout=60)


def main():
    identifier = "outage-" + uuid.uuid4().hex[:12]
    seller = api("catalogue", "/auth/token", {
        "utilisateurId": "vendeur-demo", "motDePasse": "vendeur"})["token"]
    try:
        compose("stop", "redis")
        api("catalogue", "/produits", dict(produitId=identifier, nom="Produit pendant panne",
                                          prixCentimes=300, stockDisponible=1), token=seller)
        assert api("catalogue", "/operations")["outboxPending"] >= 1
        assert any(p["produitId"] == identifier for p in api("catalogue", "/produits"))
        print("OK - Agregat et outbox valides alors que Redis est arrete")
    finally:
        compose("start", "redis")
    wait_for(lambda: any(p["produitId"] == identifier for p in api("commande", "/produits")),
             "Evenement publie apres reprise, replique creee")
    wait_for(lambda: api("catalogue", "/operations")["outboxPending"] == 0,
             "Outbox vide apres reprise")


if __name__ == "__main__":
    main()
