import json
import tempfile
import unittest
from pathlib import Path

from services.domain import Domain
from services.store import Store


class CancellationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.catalogue = Store(Path(self.temp.name) / "catalogue", "catalogue")
        self.domain = Domain(self.catalogue)
        self.domain.create_product(dict(produitId="p1", nom="Repas", prixCentimes=450, stockDisponible=2))

    def test_cancel_before_preparation_is_allowed(self):
        command_store = Store(Path(self.temp.name) / "commande", "commande")
        domain = Domain(command_store)
        order = dict(commandeId="c1", utilisateurId="u1", statut="EN_ATTENTE_STOCK", version=1)
        with command_store.transaction() as db:
            command_store.put(db, "commande", "c1", order)
        self.assertEqual(domain.transition("c1", "ANNULEE")["statut"], "ANNULEE")
        with command_store.transaction() as db:
            event = json.loads(db.execute("SELECT payload FROM outbox").fetchone()[0])
        self.assertEqual(event["type"], "CommandeAnnulee")

    def test_cancel_after_preparation_restores_stock_once(self):
        with self.catalogue.transaction() as db:
            self.domain.reserve(db, dict(commandeId="c1", lignes=[dict(produitId="p1", quantite=2)]))
        with self.catalogue.transaction() as db:
            self.domain.release(db, dict(commandeId="c1", statut="ANNULEE"))
            self.domain.release(db, dict(commandeId="c1", statut="ANNULEE"))
            product = self.catalogue.get(db, "produit", "p1")
            reservation = self.catalogue.get(db, "reservation", "c1")
            events = [json.loads(row[0])["type"] for row in db.execute("SELECT payload FROM outbox")]
        self.assertEqual(product["stockDisponible"], 2)
        self.assertTrue(reservation["remboursee"])
        self.assertEqual(events.count("StockRestitue"), 1)


if __name__ == "__main__":
    unittest.main()
