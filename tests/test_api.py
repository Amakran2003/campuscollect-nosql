import tempfile
import unittest
from pathlib import Path
from services.api import create_app
from services.store import Store


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "db", "commande")
        self.client = create_app(self.store).test_client()
        response = self.client.post("/auth/token", json={"utilisateurId": "admin-demo", "motDePasse": "admin"})
        self.auth = {"Authorization": "Bearer " + response.json["token"]}

    def test_bad_json_and_unknown_routes(self):
        self.assertEqual(self.client.post("/commandes", json={}).status_code, 401)
        self.assertEqual(self.client.post("/commandes", json=[], headers=self.auth).status_code, 400)
        self.assertEqual(self.client.post("/commandes", json={}, headers=self.auth).status_code, 400)
        self.assertEqual(self.client.post("/produits", json={}).status_code, 405)
        self.assertEqual(self.client.get("/commandes/absente").status_code, 404)

    def test_order_returns_accepted_and_idempotent_response(self):
        request = dict(commandeId="c1", utilisateurId="u1", creneauRetrait="2027-01-01T12:00:00Z",
                       lignes=[dict(produitId="p1", quantite=1)])
        self.assertEqual(self.client.post("/commandes", json=request, headers=self.auth).status_code, 202)
        self.assertEqual(self.client.post("/commandes", json=request, headers=self.auth).status_code, 200)
        self.assertEqual(self.client.get("/operations").json["outboxPending"], 1)

    def test_student_cannot_change_status_of_another_order(self):
        student = self.client.post("/auth/token", json={"utilisateurId": "etudiant-demo", "motDePasse": "etudiant"})
        headers = {"Authorization": "Bearer " + student.json["token"]}
        order = dict(commandeId="c2", utilisateurId="other", creneauRetrait="2027-01-01T12:00:00Z",
                     lignes=[dict(produitId="p1", quantite=1)])
        self.client.post("/commandes", json=order, headers=self.auth)
        self.assertEqual(self.client.patch("/commandes/c2/statut", json={"statut": "ANNULEE"},
                                           headers=headers).status_code, 403)

    def test_invalid_status_leaves_retired_order_unchanged(self):
        order = dict(commandeId="c1", statut="RETIREE", version=4,
                     dateRetrait="2027-01-01T12:00:00+00:00")
        with self.store.transaction() as db:
            self.store.put(db, "commande", "c1", order)

        for payload in ({}, {"statut": None}, {"statut": " "}, {"statut": []}):
            with self.subTest(payload=payload):
                response = self.client.patch("/commandes/c1/statut", json=payload, headers=self.auth)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.client.get("/commandes/c1").json, order)
                self.assertEqual(self.client.get("/operations").json["outboxPending"], 0)
