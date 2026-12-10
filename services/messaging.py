"""Outbox vers Streams, reprise des pending et acquittement apres commit."""
import json
import logging
import os
import socket
import threading
from services.domain import Domain, Invalid
from services.store import now

LOG = logging.getLogger(__name__)
STREAM = os.getenv("EVENT_STREAM", "campuscollect:v2:events")


def publish_one(store, broker, after_publish=None):
    # Un seul relais par service; le verrou local preserve l'ordre d'emission.
    # Le delai reseau est borne par les timeouts du client Redis.
    with store.transaction() as db:
        row = db.execute("SELECT * FROM outbox WHERE sent_at IS NULL ORDER BY sequence LIMIT 1").fetchone()
        if row is None:
            return False
        broker.xadd(STREAM, {"payload": row["payload"]})
        if after_publish:
            after_publish()
        db.execute("UPDATE outbox SET sent_at=? WHERE sequence=?", (now(), row["sequence"]))
    return True


def receive(store, broker, message_id, fields, after_commit=None):
    raw = fields.get("payload", "")
    try:
        event = json.loads(raw)
        if not isinstance(event, dict) or event.get("eventVersion") != 1:
            raise Invalid("Version de contrat absente ou non supportee")
        for field in ("eventId", "type", "serviceEmetteur", "agregatId", "occurredAt"):
            if not isinstance(event.get(field), str) or not event[field]:
                raise Invalid("Champ absent ou invalide : " + field)
        if not isinstance(event.get("serviceRecepteurs"), list) or not isinstance(event.get("data"), dict):
            raise Invalid("Destinataires ou donnees invalides")
        if store.service in event["serviceRecepteurs"]:
            store.consume(event, Domain(store).handle)
    except (ValueError, KeyError, TypeError) as error:
        # Conserver le message invalide durablement avant de l'acquitter.
        with store.transaction() as db:
            db.execute("INSERT OR IGNORE INTO dead_letters VALUES (?,?,?,?)",
                       (message_id, raw, str(error), now()))
        LOG.error("Message %s en quarantaine : %s", message_id, error)
    if after_commit:
        after_commit()
    broker.xack(STREAM, store.service, message_id)


def start_workers(store):
    import redis
    broker = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379/0"),
                                 decode_responses=True, socket_timeout=5,
                                 socket_connect_timeout=3)
    stopped = threading.Event()

    def relay():
        while not stopped.is_set():
            try:
                if publish_one(store, broker):
                    continue
            except Exception:
                LOG.exception("Publication differee; evenement conserve dans l'outbox")
            stopped.wait(1)

    def consumer():
        cursor = "0-0"
        consumer_id = socket.gethostname()
        while not stopped.is_set():
            try:
                try:
                    broker.xgroup_create(STREAM, store.service, id="0-0", mkstream=True)
                except redis.ResponseError as error:
                    if "BUSYGROUP" not in str(error):
                        raise
                result = broker.xautoclaim(STREAM, store.service, consumer_id,
                                          min_idle_time=5000, start_id=cursor, count=20)
                cursor, pending = result[0], result[1]
                for message_id, fields in pending:
                    receive(store, broker, message_id, fields)
                for _, messages in broker.xreadgroup(
                        store.service, consumer_id, {STREAM: ">"}, count=20, block=1000):
                    for message_id, fields in messages:
                        receive(store, broker, message_id, fields)
            except Exception:
                LOG.exception("Consommation interrompue; reprise des pending au prochain passage")
                stopped.wait(1)

    for target in (relay, consumer):
        threading.Thread(target=target, daemon=True).start()
    return stopped
