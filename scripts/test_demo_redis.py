"""Tests d'integration, a lancer avec Redis actif : python3 scripts/test_demo_redis.py."""
import copy
import json
import unittest
import uuid

import demo_redis as demo


class RedisScenarioTests(unittest.TestCase):
    def setUp(self):
        demo.PREFIX = "training:campuscollect:test-" + uuid.uuid4().hex[:12] + ":"
        self.events = json.loads(
            (demo.ROOT / "docs/evenements-replication.json").read_text()
        )["evenements"]

    def test_replica_requires_creation_and_preserves_fields(self):
        with self.assertRaises(ValueError):
            demo.apply_replica(self.events[1], "commande:replica:prod-001")
        demo.apply_replica(self.events[0], "commande:replica:prod-001")
        demo.apply_replica(self.events[1], "commande:replica:prod-001")
        self.assertFalse(demo.apply_replica(self.events[1], "commande:replica:prod-001"))
        replica = demo.get("commande:replica:prod-001")
        self.assertEqual(replica["prixCentimes"], 450)
        self.assertEqual(replica["stockDisponible"], 23)

    def test_projection_groups_lines_and_ignores_replay(self):
        event = copy.deepcopy(self.events[-1])
        event["nouvelleValeur"]["lignes"].append({
            "produitId": "prod-001", "nomProduitAchat": "Sandwich poulet",
            "prixUnitaireCentimes": 450, "quantite": 1
        })
        event["nouvelleValeur"]["montantTotalCentimes"] = 1350
        self.assertTrue(demo.project(event))
        self.assertFalse(demo.project(event))
        stats = demo.key("statistique:produit:2026-10-08:prod-001")
        self.assertEqual(
            demo.redis("HMGET", stats, "quantiteVendue", "chiffreAffairesCentimes", "nombreCommandes"),
            ["3", "1350", "1"]
        )


if __name__ == "__main__":
    unittest.main()
