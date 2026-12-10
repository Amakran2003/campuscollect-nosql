import json
import tempfile
import unittest
from pathlib import Path
from services.messaging import publish_one, receive
from services.store import Store


class Broker:
    def __init__(self):
        self.messages, self.acks = [], []
        self.offline = False

    def xadd(self, stream, payload):
        if self.offline:
            raise ConnectionError("Redis arrete")
        self.messages.append(payload)

    def xack(self, *args):
        self.acks.append(args)


def crash():
    raise RuntimeError("panne injectee")


class MessagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "producer", "commande")
        self.receiver = Store(Path(self.temp.name) / "consumer", "notification")
        self.broker = Broker()
        with self.store.transaction() as db:
            self.store.emit(db, "CommandePrete", "c1", dict(commandeId="c1",
                utilisateurId="u1", statut="PRETE", version=2), ["notification"])

    def test_outage_retains_event_then_retries(self):
        self.broker.offline = True
        with self.assertRaises(ConnectionError):
            publish_one(self.store, self.broker)
        self.broker.offline = False
        self.assertTrue(publish_one(self.store, self.broker))
        self.assertFalse(publish_one(self.store, self.broker))

    def test_crash_after_publish_preserves_event_id(self):
        with self.assertRaises(RuntimeError):
            publish_one(self.store, self.broker, crash)
        publish_one(self.store, self.broker)
        self.assertEqual(self.broker.messages[0], self.broker.messages[1])
        for index, fields in enumerate(self.broker.messages):
            receive(self.receiver, self.broker, str(index), fields)
        with self.receiver.transaction() as db:
            self.assertEqual(len(self.receiver.all(db, "notification")), 1)
        self.assertEqual(len(self.broker.acks), 2)

    def test_crash_after_effect_before_ack(self):
        publish_one(self.store, self.broker)
        with self.assertRaises(RuntimeError):
            receive(self.receiver, self.broker, "1-0", self.broker.messages[0], crash)
        self.assertEqual(self.broker.acks, [])
        # Une nouvelle instance conserve son inbox et son effet metier.
        restarted = Store(self.receiver.path, "notification")
        receive(restarted, self.broker, "1-0", self.broker.messages[0])
        with restarted.transaction() as db:
            self.assertEqual(len(restarted.all(db, "notification")), 1)
        self.assertEqual(len(self.broker.acks), 1)

    def test_bad_message_quarantined_before_ack(self):
        receive(self.receiver, self.broker, "bad", {"payload": "{"})
        with self.receiver.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM dead_letters").fetchone()[0], 1)
        self.assertEqual(len(self.broker.acks), 1)

    def test_distinct_event_ids_are_not_deduplicated(self):
        publish_one(self.store, self.broker)
        fields = self.broker.messages[0]
        receive(self.receiver, self.broker, "1", fields)
        event = json.loads(fields["payload"])
        event["eventId"] = "another-event"
        receive(self.receiver, self.broker, "2", {"payload": json.dumps(event)})
        with self.receiver.transaction() as db:
            self.assertEqual(len(self.receiver.all(db, "notification")), 2)
