import tempfile
import unittest
from pathlib import Path
from services.store import Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "db.sqlite", "commande")

    def test_aggregate_and_event_rollback_together(self):
        with self.assertRaises(RuntimeError):
            with self.store.transaction() as db:
                self.store.put(db, "commande", "1", {"statut": "PRETE"})
                self.store.emit(db, "CommandePrete", "1", {}, ["notification"])
                raise RuntimeError("panne avant commit")
        with self.store.transaction() as db:
            self.assertIsNone(self.store.get(db, "commande", "1"))
            self.assertEqual(db.execute("SELECT count(*) FROM outbox").fetchone()[0], 0)

    def test_inbox_and_effect_commit_together(self):
        event = {"eventId": "e1"}
        def effect(db, _):
            self.store.put(db, "notification", "1", {"message": "prete"})
        def crash():
            raise RuntimeError("panne")
        with self.assertRaises(RuntimeError):
            self.store.consume(event, effect, crash)
        with self.store.transaction() as db:
            self.assertIsNone(self.store.get(db, "notification", "1"))
        self.assertTrue(self.store.consume(event, effect))
        self.assertFalse(self.store.consume(event, effect))


if __name__ == "__main__":
    unittest.main()
