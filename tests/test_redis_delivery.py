"""Integration reelle optionnelle : RUN_REDIS_TESTS=1."""
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from services import messaging
from services.store import Store


@unittest.skipUnless(os.getenv("RUN_REDIS_TESTS") == "1", "Redis integration non activee")
class RedisDeliveryTests(unittest.TestCase):
    def test_pending_recovery_after_commit_before_ack(self):
        import redis
        broker = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"),
                                      decode_responses=True)
        previous = messaging.STREAM
        messaging.STREAM = "training:campuscollect:delivery:" + uuid.uuid4().hex
        self.addCleanup(setattr, messaging, "STREAM", previous)
        self.addCleanup(broker.delete, messaging.STREAM)
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db", "notification")
            broker.xgroup_create(messaging.STREAM, "notification", id="0-0", mkstream=True)
            event = dict(eventId="event-1", eventVersion=1, type="CommandePrete",
                serviceEmetteur="commande", serviceRecepteurs=["notification"],
                agregatId="c1", occurredAt="2027-01-01T12:00:00Z",
                data=dict(commandeId="c1", utilisateurId="u1", statut="PRETE", version=2))
            broker.xadd(messaging.STREAM, {"payload": json.dumps(event)})
            messages = broker.xreadgroup("notification", "old", {messaging.STREAM: ">"})
            mid, fields = messages[0][1][0]
            def crash():
                raise RuntimeError("panne apres commit")
            with self.assertRaises(RuntimeError):
                messaging.receive(store, broker, mid, fields, crash)
            self.assertEqual(broker.xpending(messaging.STREAM, "notification")["pending"], 1)
            claimed = broker.xautoclaim(messaging.STREAM, "notification", "new", 0, "0-0")
            self.assertEqual(len(claimed[1]), 1)
            for mid, fields in claimed[1]:
                messaging.receive(Store(store.path, "notification"), broker, mid, fields)
            self.assertEqual(broker.xpending(messaging.STREAM, "notification")["pending"], 0)
            with store.transaction() as db:
                self.assertEqual(len(store.all(db, "notification")), 1)
