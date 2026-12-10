import tempfile
import unittest
from pathlib import Path
from services.api import create_app
from services.store import Store


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        store = Store(Path(self.temp.name) / "db", "commande")
        self.client = create_app(store).test_client()

    def test_bad_json_and_unknown_routes(self):
        self.assertEqual(self.client.post("/commandes", json=[]).status_code, 400)
        self.assertEqual(self.client.post("/commandes", json={}).status_code, 400)
        self.assertEqual(self.client.post("/produits", json={}).status_code, 405)
        self.assertEqual(self.client.get("/commandes/absente").status_code, 404)

    def test_order_returns_accepted_and_idempotent_response(self):
        request = dict(commandeId="c1", utilisateurId="u1", creneauRetrait="2027-01-01T12:00:00Z",
                       lignes=[dict(produitId="p1", quantite=1)])
        self.assertEqual(self.client.post("/commandes", json=request).status_code, 202)
        self.assertEqual(self.client.post("/commandes", json=request).status_code, 200)
        self.assertEqual(self.client.get("/operations").json["outboxPending"], 1)
