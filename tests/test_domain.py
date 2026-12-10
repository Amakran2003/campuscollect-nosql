import json
import tempfile
import unittest
from pathlib import Path
from services.domain import Domain, Invalid, Conflict
from services.store import Store


class DomainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "db", "catalogue")
        self.domain = Domain(self.store)
        self.domain.create_product(dict(produitId="p1", nom="Repas", prixCentimes=450, stockDisponible=2))

    def reserve(self, identifier, qty):
        request = dict(commandeId=identifier, lignes=[dict(produitId="p1", quantite=qty)])
        with self.store.transaction() as db:
            self.domain.reserve(db, request)

    def test_stock_is_never_negative_and_reservation_idempotent(self):
        self.reserve("c1", 2)
        self.reserve("c1", 2)
        self.reserve("c2", 1)
        with self.store.transaction() as db:
            self.assertEqual(self.store.get(db, "produit", "p1")["stockDisponible"], 0)
            self.assertFalse(self.store.get(db, "reservation", "c2")["acceptee"])
            events = [json.loads(r[0])["type"] for r in db.execute("SELECT payload FROM outbox")]
            self.assertEqual(events.count("StockReserve"), 1)

    def test_all_lines_reserved_or_none(self):
        with self.store.transaction() as db:
            self.domain.reserve(db, dict(commandeId="c1", lignes=[
                dict(produitId="p1", quantite=1), dict(produitId="absent", quantite=1)]))
        with self.store.transaction() as db:
            self.assertEqual(self.store.get(db, "produit", "p1")["stockDisponible"], 2)

    def test_order_idempotency_and_invalid_transition(self):
        request = dict(commandeId="c1", utilisateurId="u1", creneauRetrait="2027-01-01T12:00:00Z",
                       lignes=[dict(produitId="p1", quantite=1)])
        self.assertTrue(self.domain.request_order(request)[1])
        self.assertFalse(self.domain.request_order(request)[1])
        with self.assertRaises(Conflict):
            self.domain.request_order(dict(request, utilisateurId="u2"))
        with self.assertRaises(Conflict):
            self.domain.transition("c1", "RETIREE")

    def test_validation(self):
        with self.assertRaises(Invalid):
            self.domain.create_product(dict(produitId="p2", nom="Repas", prixCentimes=True, stockDisponible=1))
        with self.assertRaises(Invalid):
            self.domain.request_order(dict(commandeId="c1", utilisateurId="u1",
                creneauRetrait="2027-01-01T12:00:00Z", lignes=[dict(produitId="p1", quantite=-1)]))

    def test_projection_business_idempotency(self):
        order = dict(commandeId="c1", dateRetrait="2027-01-01T12:00:00+00:00", lignes=[
            dict(produitId="p1", quantite=1, prixUnitaireCentimes=450),
            dict(produitId="p1", quantite=2, prixUnitaireCentimes=450)])
        with self.store.transaction() as db:
            self.domain.project(db, order)
            self.domain.project(db, order)
            stats = self.store.get(db, "statistique", "2027-01-01:p1")
            self.assertEqual((stats["quantiteVendue"], stats["chiffreAffairesCentimes"],
                              stats["nombreCommandes"]), (3, 1350, 1))


if __name__ == "__main__":
    unittest.main()
